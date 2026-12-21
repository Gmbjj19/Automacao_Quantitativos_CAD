# 04 — Estratégia de Processamento Geométrico, Motor Matemático e Governança da IA

## 1. Pipeline de Pré-Voo (Pre-Flight Engineering Gate)

Antes de qualquer reconhecimento ou cálculo, todo arquivo importado passa por validação obrigatória em 5 verificações determinísticas:

1. **Integridade de Formato e Checksum:** cálculo SHA-256, validação de assinatura mágica/cabeçalho (`ezdxf.readfile` / parser PDF / header IFC), rejeição de arquivos corrompidos ou com extensão divergente.
2. **Detecção de Unidade CAD (`$INSUNITS`):**
   - Mapeamento oficial AutoCAD/DXF: `1=inches`, `2=feet`, `4=mm`, `5=cm`, `6=m`.
   - Quando `$INSUNITS = 0` (Unitless — muito comum em plantas exportadas do TQS/Eberick/AutoCAD): o motor analisa a distribuição estatística dos lados dos candidatos estruturais e o bounding box total da prancha, **reporta explicitamente** a ausência de `$INSUNITS` como pendência de auditoria (`UNITLESS_DRAWING`), aplica a unidade configurada pelo usuário (`unit_override`) ou marca como `PENDING_VALIDATION` — nunca assume silenciosamente sem registro.
3. **Verificação de Escala:** leitura de metadados de escala / `scale_override` (fator padrão `1.0` no Model Space) e checagem contra faixas físicas plausíveis de engenharia civil (pilares entre `0,10 m` e `4,00 m`). Dimensões fora da faixa física geram alerta `CRITICAL` (`IMPLAUSIBLE_DIMENSION` ou `SCALE_SUSPECT`) impedindo validação automática.
4. **Sistema de Coordenadas e Integridade Geométrica:**
   - Cálculo do Bounding Box global da prancha e normalização de coordenadas para renderização sem perda de precisão (inclusive projetos georreferenciados com coordenadas UTM de milhões de metros).
   - Verificação de polígonos fechados válidos (`shapely.is_valid`), auto-interseções, segmentos degenerados (comprimento zero) e entidades duplicadas sobrepostas.
5. **Suficiência de Informação:** checagem de presença de pé-direito/altura do pavimento (extraído de anotação `H=3.00`, níveis de pavimento ou configuração explícita da prancha). **Sem altura confirmada, o volume e a fôrma NÃO são inventados:** o elemento é criado como `CRITICAL_BLOCKED` com achado `MISSING_HEIGHT`.

---

## 2. Algoritmo de Reconhecimento de Pilares (MVP — Etapa 02/03)

O reconhecedor opera sobre entidades geométricas já normalizadas em **metros**:

1. **Filtragem Semântica de Camadas (Layers):**
   - Prioriza camadas compatíveis com padrões brasileiros e internacionais (`PILAR`, `PILARES`, `EST-PILAR`, `ESTR-PIL`, `COL`, `COLUMN`, `S-COLS`, `P_CONC`, etc.).
   - Também inspeciona geometrias fechadas plausíveis em camadas genéricas (`0`, `ESTRUTURA`) quando acompanhadas de rótulo `P\d+`, registrando nível de confiança (`confidence_score`) e origem exata (`layer` + `handle`).
2. **Classificação Geométrica Determinística (via `shapely`):**
   - **Pilar Circular (`CIRCULAR`):** entidade `CIRCLE` (ou polilinha fechada com circularidade `4πA / P² ≥ 0.96`), extraindo `diameter_m = 2r`, `section_area_m2 = π r²`, `perimeter_m = 2πr`.
   - **Pilar Retangular (`RECTANGULAR`):** polígono fechado cuja razão `area / minimum_rotated_rectangle.area ≥ 0.97` e 4 vértices efetivos (após simplificação tolerante a ruído de `1 mm`), extraindo `width_m = min(l1, l2)` e `length_m = max(l1, l2)` independentemente de rotação em planta.
   - **Pilar em L / T / U / Poligonal Irregular (`L_SHAPED` / `POLYGONAL`):** polígonos fechados côncavos ou multi-vértices válidos (`area / bbox_area < 0.97`), preservando **área exata da seção por decomposição planar (Shoelace/Shapely)** e **perímetro real**, sem aproximação grosseira por retângulo envolvente!
3. **Associação Espacial de Rótulos (`P01`, `P02`, `P12A`) e Metadados Textuais:**
   - Extrai todos os `TEXT` e `MTEXT` próximos (raio adaptativo proporcional ao porte do pilar + verificação de contenção dentro do contorno).
   - Faz parsing de convenções reais de engenharia:
     - Tag: `P1`, `P01`, `P-01`, `P12A` (normalizado mantendo o texto original em `raw_metadata`).
     - Seção declarada em texto: ex.: `P01 (20x50)`, `P02 25/60`, `P05 Ø40` — **confrontada automaticamente** com a geometria desenhada! Se a cota textual divergir da geometria medida em mais de `1,5 cm` (configurável), gera achado de auditoria `DIMENSION_TEXT_MISMATCH`.
     - Continuidade estrutural: detecção de palavras-chave e símbolos textuais (`NASCE`, `N`, `SEGUE`, `S`, `MORRE`, `M`, `TRANSICAO`).
     - Pé-direito em texto (quando presente): ex.: `H=3.00m`, `H=280cm`.
4. **Detecção Anti-Duplicidade e Sobreposição Geométrica:**
   - **Sobreposição Espacial (`IoU` / interseção > 5% da menor área):** detecta contornos duplicados no mesmo ponto (`DUPLICATE_GEOMETRY`) ou pilares se sobrepondo fisicamente (`OVERLAP_GEOMETRY`), evitando dupla contagem de concreto e fôrma.
   - **Duplicidade de Identificação (`DUPLICATE_TAG`):** dois elementos distintos no mesmo pavimento com a mesma tag `P01`.

---

## 3. Motor Matemático Determinístico (Independente da IA)

Versão inicial: `math-engine-1.0.0`. Utiliza aritmética `Decimal` internamente para eliminar ruído binário de ponto flutuante e grava **Memória de Cálculo** completa por métrica.

### 3.1. Concreto (`m³`)

| Elemento / Subtipo | Fórmula Determinística | Observações |
|---|---|---|
| **Pilar Retangular** | `V = L × C × H × Qtd` | `L` = largura, `C` = comprimento, `H` = altura livre/total conforme critério |
| **Pilar Circular** | `V = (π × D² / 4) × H × Qtd` | `D` = diâmetro |
| **Pilar em L / Poligonal Irregular** | `V = Área_Seção_Exata × H × Qtd` | `Área_Seção_Exata` via decomposição geométrica GEOS/Shapely |
| **Viga** | `V = (L × H_efetiva × C - Descontos_Interseção) × Qtd` | Critério configurável de desconto de altura da laje / encontro com pilar |
| **Laje** | `V = (Área_Bruta - Área_Aberturas) × Espessura × Qtd` | Com suporte a rebaixos e aberturas poligonais |
| **Bloco / Sapata** | `V = C × L × H × Qtd` (ou tronco de pirâmide para sapata escalonada/chanfrada) | `V_tronco = (H/3) × (A1 + A2 + √(A1 × A2))` |

### 3.2. Fôrmas (`m²`)

Critérios **configuráveis por empresa e congelados no snapshot da revisão** (`measurement_criteria_snapshot`):

| Elemento | Fórmula Base | Parâmetros Configuráveis |
|---|---|---|
| **Pilar (qualquer seção)** | `A_forma = (Perímetro × H_forma - Desconto_Aberturas_Encontros) × Qtd` | `pillar_deduct_beam_intersections`, `pillar_height_mode` (`FLOOR_TO_FLOOR` ou `CLEAR_HEIGHT`) |
| **Viga** | `A_forma = ((2 × H_lateral × C) + (L_fundo × C) - Desconto_Laje) × Qtd` | `beam_deduct_slab_thickness_on_sides`, `beam_include_bottom` |
| **Laje** | `A_forma = (Área_Inferior_Líquida + Perímetro_Borda × Espessura) × Qtd` | `slab_include_side_edges`, `slab_opening_min_deduct_area_m2` |

### 3.3. Aço (`kg`) — Arquitetura Pronta com Tabela NBR 7480

Módulo `steel_tables.py` com massa linear oficial NBR 7480 (`5.0mm=0.154`, `6.3mm=0.245`, `8.0mm=0.395`, `10.0mm=0.617`, `12.5mm=0.963`, `16.0mm=1.578`, `20.0mm=2.466`, `25.0mm=3.853`, `32.0mm=6.313 kg/m`), distinguindo obrigatoriamente `steel_source = DETAILED` (extraído de detalhamento de barras/estribos) vs `ESTIMATED` (taxa kg/m³ explicitamente sinalizada) vs `NONE`.

---

## 4. Governança da Inteligência Artificial (Etapa 05)

A interface `app/engine/ai_interface.py` formaliza o contrato de IA multimodal (Visão Computacional + OCR + Classificação Contextual):
- **O que a IA PODE fazer:** ler carimbos e cotas em PDFs digitalizados/imagens (OCR), sugerir classificação de elementos ambíguos (ex.: viga invertida vs convencional), apontar divergências textuais entre planta e corte.
- **O que a IA NUNCA pode fazer:** inventar dimensões faltantes, preencher volumes/fôrmas diretamente ou auto-aprovar achados críticos. Toda sugestão da IA entra com `recognition_source = AI_ASSISTED` e `validation_status = PENDING_VALIDATION`, exigindo confirmação do engenheiro antes do cálculo definitivo.
