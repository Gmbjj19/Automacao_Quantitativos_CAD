# 06 — Plano de Testes Automatizados e Roadmap de Desenvolvimento

## 1. Plano de Testes Automatizados (Qualidade e Confiabilidade)

Nenhuma funcionalidade do motor matemático ou do pipeline CAD é considerada concluída sem validação automatizada com casos conhecidos de engenharia.

### 1.1. Matriz de Cobertura (MVP + Base Extensível)

| Suíte de Testes | Escopo Verificado | Casos de Referência |
|---|---|---|
| **1. Conversão de Unidades (`test_units.py`)** | `$INSUNITS` (mm, cm, m, in, ft), escala, tolerâncias e sinalização de `unitless` | `250 mm = 0.2500 m`, `25 cm = 0.2500 m`, `12 in = 0.3048 m`, detecção de desenho sem unidade |
| **2. Motor Matemático (`test_math_engine.py`)** | Concreto, Fôrmas, Aço (NBR 7480), arredondamento `Decimal`, imutabilidade da Memória de Cálculo | Pilar retangular `0.25 × 0.60 × 3.00 = 0.4500 m³` / `5.1000 m²`; Pilar circular `D=0.50, H=3.00 = 0.5890 m³` / `4.7124 m²`; Pilar em L `0.60×0.60` menos recorte `0.35×0.35 = 0.2375 m² × 3.00 = 0.7125 m³`, perímetro `2.40 m`, fôrma `7.20 m²`; Viga com desconto de laje; Laje com desconto de abertura; Bloco/Sapata tronco de pirâmide; Massa linear de aço NBR 7480 |
| **3. Parser DXF & Reconhecimento de Pilares (`test_dxf_pipeline.py`)** | Pré-voo DXF, extração de polígonos/círculos, associação de tags `P01..P08`, rotação de pilares, continuidade (`NASCE`/`SEGUE`/`MORRE`) | Planta realista `ed_horizonte_tipo_pilares.dxf` com 8 pilares (retangulares, rotacionados, circulares, em L) validando 100% das dimensões extraídas vs gabarito exato |
| **4. Auditoria Técnica (`test_auditor.py`)** | Regras anti-erro e bloqueio de validação crítica | Planta `ed_horizonte_auditoria_casos.dxf` testando: duplicidade de tag (`P01` repetido), sobreposição geométrica (evitando dupla contagem), pilar sem tag, divergência entre texto `(30x60)` e desenho `20x60`, ausência de altura (`CRITICAL_BLOCKED` impedindo `validate`) |
| **5. Segurança Multi-Tenant & RBAC (`test_security_multitenant.py`)** | Isolamento total entre Empresa A e Empresa B + bloqueio por papel | Usuário da Empresa B recebe `404` ao consultar projeto/elemento/exportação da Empresa A; `VIEWER` recebe `403` em upload, edição e exportação; `ANALYST` recebe `403` em validação crítica |
| **6. Fluxo E2E & Exportação Excel (`test_e2e_mvp.py`)** | Fluxo completo: Registro → Obra → Projeto → Pavimento → Revisão → Upload DXF → Job → Workspace → Visualizador → Validação → Excel | Abre o `.xlsx` gerado com `openpyxl`, valida presença das 8 abas, fórmulas `SUM` ativas, valores exatos de concreto/fôrma e correspondência 1:1 com a memória de cálculo |

---

## 2. Roadmap de Desenvolvimento em 8 Etapas

```mermaid
flowchart LR
    E1["Etapa 01<br/>Fundação & Multi-Tenant"] --> E2["Etapa 02<br/>Processamento CAD & Viewer"]
    E2 --> E3["Etapa 03<br/>Reconhecimento Estrutural"]
    E3 --> E4["Etapa 04<br/>Motor Matemático"]
    E4 --> E5["Etapa 05<br/>IA Multimodal & OCR"]
    E5 --> E6["Etapa 06<br/>Auditoria & Revisões"]
    E6 --> E7["Etapa 07<br/>Exportação Enterprise"]
    E7 --> E8["Etapa 08<br/>Escala SaaS & Billing"]
```

| Etapa | Escopo Principal | Status Atual | Critério de Auditoria da Etapa |
|---|---|---|---|
| **Etapa 01 — Fundação** | Arquitetura, PostgreSQL/Alembic, Auth Argon2/JWT, Multi-Tenant, RBAC 5 perfis, Dashboard real, Obras/Projetos/Pavimentos/Revisões, Central de Importação | **ENTREGUE NESTA MISSÃO** | Testes multi-tenant + RBAC + build limpo |
| **Etapa 02 — Processamento CAD** | Parser `ezdxf` + `shapely`, pré-voo unidades/escala/coordenadas, normalização vetorial, Visualizador Técnico interativo | **ENTREGUE NO MVP (DXF)** | Extração fiel de entidades + zoom/pan/seleção 1:1 |
| **Etapa 03 — Reconhecimento Estrutural** | **MVP:** Pilares (retangular, circular, L/poligonal, tags, continuidade). **Próximo incremento:** Vigas, Lajes, Fundações e Especiais | **PILARES NO MVP** / Vigas-Lajes-Fundações a seguir | Recall/precisão verificável em plantas reais |
| **Etapa 04 — Motor Matemático** | Concreto, Fôrmas e estrutura NBR 7480 de Aço com Memória de Cálculo determinística e critérios configuráveis | **CONCRETO + FÔRMAS + BASE AÇO NO MVP** | 100% dos casos matemáticos validados com precisão `1e-4` |
| **Etapa 05 — Inteligência Artificial** | Visão computacional, OCR em PDFs/imagens (`PyMuPDF`/`OpenCV`), classificação contextual, leitura de cotas, contratos anti-alucinação | Arquitetura & interfaces prontas; modelos na Etapa 05 | Zero dimensões inventadas; triagem auditável |
| **Etapa 06 — Auditoria** | Detecção de duplicidades, sobreposições, cotas divergentes, bloqueio crítico, painel de pendências. **Próximo:** Diff visual entre revisões R00 vs R01 e plantas vs cortes | **CORE NO MVP** / Diff R00×R01 na Etapa 06 | Nenhum item crítico validável sem resolução |
| **Etapa 07 — Exportação** | **MVP:** Exportador Excel Enterprise multi-abas com fórmulas nativas. **Próximo:** Relatório PDF técnico com capa, pranchas anotadas e memórias | **EXCEL ENTERPRISE NO MVP** / PDF na Etapa 07 | Planilhas abrem sem erro e conferem com memória |
| **Etapa 08 — SaaS** | Planos e limites, SSO Base44 completo, Celery+Redis distribuído, S3/MinIO, RLS PostgreSQL ativo, observabilidade Prometheus/OpenTelemetry, política automática de retenção | Fundação preparada | Isolamento validado + carga horizontal |
