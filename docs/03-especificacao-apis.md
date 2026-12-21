# 03 — Definição das APIs REST, Contratos e Integração Base44

**Base URL:** `/api/v1`  
**Formato:** `application/json` (exceto upload `multipart/form-data` e downloads binários `.xlsx` / `.pdf`)  
**Autenticação:** `Authorization: Bearer <JWT>` + cabeçalho de escopo multiempresa `X-Company-Id: <company_uuid>`  
**Documentação interativa automática:** `/docs` (Swagger/OpenAPI 3.1) e `/redoc`

---

## 1. Catálogo de Endpoints (Etapa 01 + MVP DXF → Pilares → Excel)

### 1.1. Autenticação, Empresas e RBAC

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Público (onboarding) | Cria usuário + primeira empresa (`COMPANY_ADMIN`) ou vincula mediante convite |
| `POST` | `/api/v1/auth/login` | Público | Valida credenciais (Argon2id) e emite JWT com claims de sessão e empresas |
| `GET` | `/api/v1/auth/me` | Autenticado | Retorna perfil, empresas vinculadas e permissões efetivas no tenant ativo |
| `GET` | `/api/v1/companies` | Autenticado | Lista apenas as empresas às quais o usuário pertence (ou todas para `SUPER_ADMIN`) |
| `POST` | `/api/v1/companies` | `SUPER_ADMIN` / `COMPANY_ADMIN` | Cria nova organização SaaS isolada |
| `GET` | `/api/v1/companies/{company_id}/members` | `COMPANY_ADMIN` | Lista membros e papéis da empresa |
| `POST` | `/api/v1/companies/{company_id}/members` | `COMPANY_ADMIN` | Adiciona usuário com papel RBAC específico |

### 1.2. Dashboard Real (Zero Indicadores Fictícios)

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `GET` | `/api/v1/dashboard/summary` | `VIEWER` | Agrega somente dados reais do tenant: projetos ativos, arquivos processados, elementos identificados, concreto total (m³), fôrma total (m²), pendências abertas por severidade, últimos jobs e últimas atividades auditadas |

### 1.3. Obras, Projetos, Pavimentos e Revisões

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `GET` / `POST` | `/api/v1/works` | `VIEWER` / `ENGINEER` | Lista e cadastra obras da empresa ativa |
| `GET` / `POST` | `/api/v1/projects` | `VIEWER` / `ENGINEER` | Lista e cria projetos estruturais (vinculados a uma obra) |
| `GET` | `/api/v1/projects/{project_id}` | `VIEWER` | Detalha projeto, pavimentos, revisões e critérios de medição |
| `POST` | `/api/v1/projects/{project_id}/floors` | `ENGINEER` | Cadastra pavimento (nome, ordem, cota inicial/final, pé-direito `m`) |
| `POST` | `/api/v1/projects/{project_id}/revisions` | `ENGINEER` | Cria nova revisão (`R00`, `R01`, ...) com snapshot dos critérios de medição |
| `GET` / `PUT` | `/api/v1/companies/criteria` | `VIEWER` / `ENGINEER` | Consulta e configura critérios determinísticos de fôrma, concreto, arredondamento e tabelas de aço |

### 1.4. Central de Importação Inteligente e Jobs Assíncronos

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `POST` | `/api/v1/revisions/{revision_id}/files` | `ANALYST` | Upload de arquivo técnico (`.dxf` ativo no MVP; validação e registro preparado para `.pdf`, `.ifc`, `.png`, `.jpg`, `.dwg`). Recebe `floor_id`, `unit_override` (opcional), `scale_override` (opcional), `default_height_m` (opcional). Dispara pipeline assíncrono e retorna `202 Accepted` com `file` + `job`. |
| `GET` | `/api/v1/revisions/{revision_id}/files` | `VIEWER` | Lista histórico de importações, versões, hash SHA-256 e relatório de pré-voo |
| `GET` | `/api/v1/jobs/{job_id}` | `VIEWER` | Consulta status em tempo real (`QUEUED`, `RUNNING`, `COMPLETED`, `COMPLETED_WITH_WARNINGS`, `FAILED`), progresso `%`, etapa atual e logs detalhados |
| `POST` | `/api/v1/files/{file_id}/reprocess` | `ANALYST` | Reprocessa arquivo existente com novos parâmetros (ex.: após ajustar unidade/pé-direito), registrando auditoria |

### 1.5. Visualizador Técnico, Quantitativos e Memória de Cálculo

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `GET` | `/api/v1/revisions/{revision_id}/workspace` | `VIEWER` | Retorna visão consolidada da revisão: resumo de quantitativos, lista de elementos com memória de cálculo, achados de auditoria e arquivos disponíveis |
| `GET` | `/api/v1/files/{file_id}/viewer-geometry` | `VIEWER` | Retorna payload vetorial normalizado (camadas, linhas, polilinhas, círculos, textos, bounding box, e polígonos destacados dos elementos reconhecidos) |
| `GET` | `/api/v1/elements/{element_id}` | `VIEWER` | Retorna inspeção completa do elemento: dimensões, geometria, memórias de cálculo (concreto/fôrma/aço), origem DXF (prancha, layer, handle) e pendências associadas |
| `PATCH` | `/api/v1/elements/{element_id}` | `ENGINEER` | **Edição controlada:** altera tag, pavimento, continuidade ou dimensões com `override_reason` obrigatório; executa recálculo determinístico imediato e re-auditoria |
| `POST` | `/api/v1/elements/{element_id}/validate` | `ENGINEER` | Promove elemento para `VALIDATED` **somente se não houver achado `CRITICAL` aberto** (caso contrário retorna `409 Conflict`) |

### 1.6. Auditoria Técnica e Pendências

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `GET` | `/api/v1/revisions/{revision_id}/audit-findings` | `VIEWER` | Lista todas as ocorrências com filtro por severidade (`INFO`, `WARNING`, `CRITICAL`, `PENDING_VALIDATION`) e status |
| `POST` | `/api/v1/audit-findings/{finding_id}/resolve` | `ENGINEER` | Resolve ou reconhece pendência com justificativa técnica obrigatória (gravada em `operation_audit_logs`) |
| `GET` | `/api/v1/audit-logs` | `COMPANY_ADMIN` | Consulta trilha de auditoria de operações da empresa |

### 1.7. Exportação Profissional

| Método | Rota | Perfil Mínimo | Descrição |
|---|---|---|---|
| `POST` | `/api/v1/revisions/{revision_id}/exports/excel` | `ANALYST` | Gera pasta `.xlsx` Enterprise multi-abas (Capa, Resumo Executivo com fórmulas, Concreto, Fôrmas, Memória de Cálculo, Detalhamento por Elemento, Consolidação por Pavimento, Auditoria e Revisões), grava `ExportArtifact` com SHA-256 e retorna metadados + URL de download |
| `GET` | `/api/v1/exports/{export_id}/download` | `VIEWER` | Faz download seguro do arquivo gerado (validando `company_id` do token) |

---

## 2. Contrato de Resposta — Elemento com Memória de Cálculo

```json
{
  "id": "b19d2038-...",
  "tag": "P01",
  "element_type": "PILLAR",
  "subtype": "RECTANGULAR",
  "floor_name": "Pavimento Tipo 01",
  "continuity": "SEGUE",
  "dimensions": {
    "width_m": 0.25,
    "length_m": 0.60,
    "height_m": 3.00,
    "diameter_m": null,
    "section_area_m2": 0.15,
    "perimeter_m": 1.70
  },
  "quantity": 1,
  "quantities": {
    "concrete_volume_m3": 0.45,
    "formwork_area_m2": 5.10,
    "steel_weight_kg": 0.0,
    "steel_source": "NONE"
  },
  "validation_status": "PENDING_VALIDATION",
  "origin": {
    "source_file_id": "9f11...",
    "source_filename": "ed_horizonte_tipo_pilares.dxf",
    "source_layer": "EST-PILARES",
    "source_handle": "2A4"
  },
  "calculation_memories": [
    {
      "metric_type": "CONCRETE_VOLUME",
      "inputs": { "width_m": 0.25, "length_m": 0.60, "height_m": 3.00, "quantity": 1 },
      "formula_expression": "V = L × C × H × Qtd = 0.2500 × 0.6000 × 3.0000 × 1",
      "final_result": 0.45,
      "unit": "m3",
      "source_origin": "DXF:ed_horizonte_tipo_pilares.dxf#handle:2A4@layer:EST-PILARES",
      "algorithm_version": "math-engine-1.0.0",
      "validation_status": "PENDING_VALIDATION"
    },
    {
      "metric_type": "FORMWORK_AREA",
      "inputs": { "perimeter_m": 1.70, "height_m": 3.00, "deduction_m2": 0.0, "quantity": 1 },
      "formula_expression": "A_forma = (Perímetro × H - Descontos) × Qtd = (1.7000 × 3.0000 - 0.0000) × 1",
      "final_result": 5.10,
      "unit": "m2",
      "source_origin": "DXF:ed_horizonte_tipo_pilares.dxf#handle:2A4@layer:EST-PILARES",
      "algorithm_version": "math-engine-1.0.0",
      "validation_status": "PENDING_VALIDATION"
    }
  ]
}
```

---

## 3. Estratégia de Integração com Base44

A camada `frontend/src/adapters/base44Adapter.js` implementa o padrão **Adapter**:
- **Modo `standalone_api` (padrão local imediato):** autentica e consome diretamente a API REST FastAPI com JWT + `X-Company-Id`, sem exigir conta Base44 ou CLI local.
- **Modo `base44_hybrid` (produção Base44):** usa `@base44/sdk` para SSO/gestão administrativa de usuários/entidades leves no Base44 e troca o token de sessão por acesso autenticado ao motor Python FastAPI (via endpoint backend seguro ou Base44 Function proxy com segredo HMAC compartilhado). Nenhuma lógica geométrica ou matemática executa no frontend ou em funções serverless leves.
