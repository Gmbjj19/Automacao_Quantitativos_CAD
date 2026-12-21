# 01 — Documento de Arquitetura, Diagrama de Componentes e Estrutura de Diretórios

**Produto:** AI Structural Quantity Intelligence  
**Classificação:** Enterprise | Engineering Intelligence | AI-Powered SaaS  
**Versão da Arquitetura:** `1.0.0-foundation`  
**Status:** Aprovado para implementação — Etapa 01 (Fundação) + MVP DXF → Pilares → Excel

---

## 1. Princípios Arquiteturais Fundamentais

Esta plataforma nasce do zero (greenfield), totalmente desacoplada de sistemas convencionais de medição ou estruturas legadas. Toda decisão estrutural obedece a seis invariantes de engenharia:

1. **Separação Estrita de Responsabilidades (SoC):**
   - **Camada de Aplicação (Base44 / React Enterprise UI):** gestão administrativa, UX técnica de alta precisão, autenticação federada/adapter, visualização vetorial interativa, painéis de auditoria e fluxos operacionais.
   - **Camada de Processamento Técnico (Python / FastAPI Engine):** parsing CAD/BIM/PDF, geometria computacional (`ezdxf`, `shapely`, `numpy`), reconhecimento estrutural, motor matemático determinístico, auditoria técnica e geração de relatórios Excel/PDF.
   - **Camada de Inteligência Artificial (Desacoplada / Etapa 05+):** serviços multimodais, OCR e classificação contextual atuando exclusivamente como **camada auxiliar de interpretação** — **nunca** como geradora de medidas inexistentes ou substituta do motor matemático.
2. **Determinismo Matemático Auditável:** todo quantitativo (concreto em m³, fôrma em m², aço em kg) é produzido por funções puras e determinísticas a partir de primitivas geométricas validadas, acompanhadas de **Memória de Cálculo** imutável (`inputs`, `formula`, `result`, `unit`, `source_origin`, `algorithm_version`, `validation_status`).
3. **Rastreabilidade Ponta a Ponta (Lineage):** cada número em uma tabela ou planilha Excel aponta para o elemento estrutural, que aponta para as entidades geométricas/handle DXF originais, revisão, prancha e arquivo importado (com hash SHA-256).
4. **Governança Anti-Erro (Fail-Closed Validation):** itens com achados de auditoria de severidade `CRITICAL` (ex.: dimensões ausentes, sobreposição severa, duplicidade de tag, unidade/escala não resolvida) **não podem** ser promovidos ao status `VALIDATED` até resolução explícita e auditada.
5. **Multi-Tenancy por Construção (Tenant Isolation by Design):** todas as tabelas de negócio carregam `company_id` obrigatório, validado no backend em toda consulta, mutação, download de arquivo e execução de job, preparado para PostgreSQL Row-Level Security (RLS).
6. **Processamento Assíncrono com Observabilidade:** jobs de importação, interpretação geométrica e exportação rodam de forma assíncrona com rastreamento de progresso, etapas, logs estruturados e idempotência por revisão.

---

## 2. Diagrama de Componentes

```mermaid
flowchart TB
    subgraph Client["Camada de Aplicação — Base44 / React Enterprise UI"]
        UI_Auth["Auth & Multi-Tenant Context<br/>(Base44 Adapter + JWT RBAC)"]
        UI_Dash["Dashboard Executivo<br/>(Sem indicadores fictícios)"]
        UI_Import["Central de Importação<br/>(DXF, PDF, IFC, PNG/JPG + Pré-voo)"]
        UI_Viewer["Visualizador Técnico Vetorial<br/>(Zoom, Pan, Camadas, Seleção, Memória)"]
        UI_Qty["Central de Quantitativos<br/>(Tabela Interativa, Filtros, Edição Controlada)"]
        UI_Audit["Painel de Auditoria e Pendências<br/>(Info, Atenção, Crítico, Pendente)"]
    end

    subgraph Gateway["API REST Segura & Orquestração — FastAPI"]
        API_Auth["Auth / RBAC / Tenant Guard"]
        API_Core["CRUD Empresas, Obras, Projetos, Revisões"]
        API_Ingest["Ingestão, Hash SHA-256 & Versionamento"]
        API_Jobs["Orquestrador de Jobs Assíncronos<br/>(Background Workers / Celery-Redis Ready)"]
        API_Export["Serviço de Exportação<br/>(Excel Enterprise / PDF Técnico)"]
    end

    subgraph Engine["Núcleo de Engenharia — Python Deterministic Engine"]
        CAD_Parser["Parser DXF / Geométrico<br/>(ezdxf + Shapely + Pré-voo Unidades/Escala)"]
        Rec_Struct["Reconhecedor Estrutural<br/>(Pilares MVP → Vigas, Lajes, Fundações)"]
        Math_Core["Motor Matemático Determinístico<br/>(Concreto m³, Fôrmas m², Aço kg + Memória)"]
        Audit_Core["Auditor Técnico Automático<br/>(Duplicidades, Sobreposições, Cotas, Níveis)"]
        AI_Assist["Camada Auxiliar de IA Multimodal<br/>(Etapa 05: OCR, Visão, Classificação — Nunca Inventa Cotas)"]
    end

    subgraph Data["Persistência, Storage & Observabilidade"]
        DB[("PostgreSQL 16 (Prod)<br/>SQLAlchemy 2.0 + Alembic<br/>(SQLite Fallback Dev Local)")]
        Storage[("Object Storage Isolado por Tenant<br/>(Local Vault / S3-MinIO Ready)")]
        AuditLog[("Trilha de Auditoria Imutável<br/>(Operações, Alterações, Revisões)")]
    end

    Client <-->|"HTTPS / JSON + Bearer JWT + X-Company-Id"| Gateway
    UI_Import --> API_Ingest
    UI_Viewer --> API_Core
    UI_Qty --> API_Core
    UI_Qty --> API_Export
    UI_Audit --> API_Core

    API_Ingest --> Storage
    API_Ingest --> API_Jobs
    API_Jobs --> CAD_Parser
    CAD_Parser --> Rec_Struct
    Rec_Struct -.->|"Sinaliza incerteza para revisão/IA"| AI_Assist
    Rec_Struct --> Math_Core
    Math_Core --> Audit_Core
    Audit_Core --> DB
    API_Core --> DB
    API_Auth --> DB
    API_Auth --> AuditLog
    API_Export --> DB
    API_Export --> Storage
```

---

## 3. Fluxo do Primeiro MVP Técnico (End-to-End)

```mermaid
sequenceDiagram
    actor Eng as Engenheiro Estrutural
    participant UI as Frontend Enterprise (Base44/React)
    participant API as FastAPI REST Gateway
    participant Job as Async Job Runner
    participant DXF as DXF Parser (ezdxf + Shapely)
    participant Rec as Pillar Recognizer
    participant Math as Deterministic Math Engine
    participant Aud as Technical Auditor
    participant DB as PostgreSQL / SQLite
    participant XLS as Excel Exporter (openpyxl)

    Eng->>UI: Seleciona Obra/Projeto/Pavimento e arrasta arquivo .DXF
    UI->>API: POST /api/v1/projects/{id}/files (multipart/form-data)
    API->>API: Valida extensão, tamanho, SHA-256, tenant & permissão RBAC
    API->>DB: Cria ProjectFile (versionado) + ProcessingJob (QUEUED)
    API-->>UI: 202 Accepted { file_id, job_id, status: "QUEUED" }
    API->>Job: Dispara pipeline assíncrono

    Job->>DXF: 1. Pré-voo: $INSUNITS, escala, bounding box, camadas, integridade
    DXF->>DXF: 2. Extrai polígonos fechados, círculos, textos, cotas, eixos
    DXF->>Rec: 3. Envia primitivas normalizadas em metros
    Rec->>Rec: 4. Classifica Pilares (retangular, circular, L/poligonal), associa P01/P02 e nível
    Rec->>Math: 5. Envia geometrias estruturais + critérios configuráveis de medição
    Math->>Math: 6. Calcula Volume Concreto (m³), Área Fôrma (m²) + Memória de Cálculo
    Math->>Aud: 7. Executa regras de auditoria (duplicidade, sobreposição, altura ausente, sem tag)
    Aud->>DB: 8. Persiste StructuralElements, CalculationMemories, AuditFindings, ViewerPayload
    Job->>DB: Marca ProcessingJob como COMPLETED (ou COMPLETED_WITH_WARNINGS)

    UI->>API: Polling / Status do Job → GET /projects/{id}/revisions/{rev}/workspace
    API-->>UI: Geometria vetorial + Pilares + Quantitativos + Pendências de Auditoria
    Eng->>UI: Clica no Pilar P01 sobre a prancha
    UI-->>Eng: Destaca contorno no DXF + abre Memória de Cálculo + origem (handle/layer)
    Eng->>UI: Clica em "Exportar Excel"
    UI->>API: POST /api/v1/revisions/{rev}/exports/excel
    API->>XLS: Gera pasta .xlsx multi-abas com fórmulas nativas e auditoria
    API-->>UI: Download do arquivo .xlsx auditável
```

---

## 4. Estrutura de Diretórios do Produto

```text
ai-structural-quantity-intelligence/
├── README.md                              # Guia operacional, setup local e produção
├── docker-compose.yml                     # Stack PostgreSQL 16 + Backend + Frontend
├── docs/                                  # Entregáveis técnicos de arquitetura (Seção 16)
│   ├── 01-arquitetura-e-componentes.md
│   ├── 02-modelo-de-dados.md
│   ├── 03-especificacao-apis.md
│   ├── 04-estrategia-processamento-ia.md
│   ├── 05-plano-seguranca-saas.md
│   └── 06-plano-testes-e-roadmap.md
├── fixtures/                              # Plantas DXF técnicas realistas (ABNT/TQS/Eberick)
│   ├── generate_fixtures.py               # Gerador determinístico de plantas estruturais DXF
│   ├── ed_horizonte_tipo_pilares.dxf      # Planta estrutural padrão (retangulares, circulares, L)
│   └── ed_horizonte_auditoria_casos.dxf   # Planta com casos críticos de auditoria (duplicidade, sobreposição, sem tag)
├── backend/                               # Camada de Processamento & API REST (Python/FastAPI)
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/                           # Migrations versionadas (PostgreSQL / SQLite)
│   │   ├── env.py
│   │   └── versions/
│   └── app/
│       ├── main.py                        # Bootstrap FastAPI, CORS, middleware de auditoria e rotas
│       ├── core/
│       │   ├── config.py                  # Settings tipados via pydantic-settings
│       │   ├── database.py                # Engine SQLAlchemy 2.0 (PostgreSQL prod / SQLite dev)
│       │   ├── security.py                # Argon2id password hashing, JWT HS256, RBAC Matrix
│       │   └── logging.py                 # Logging estruturado JSON com correlation_id
│       ├── models/                        # Entidades ORM multi-tenant (14 tabelas core)
│       │   ├── base.py
│       │   ├── tenant.py                  # Company, User, CompanyMembership
│       │   ├── project.py                 # Work (Obra), StructuralProject, Floor (Pavimento), ProjectRevision
│       │   ├── ingestion.py               # ProjectFile, ProcessingJob
│       │   ├── structural.py              # StructuralElement, CalculationMemory, MeasurementCriteria
│       │   └── governance.py              # AuditFinding, OperationAuditLog, ExportArtifact
│       ├── schemas/                       # Contratos Pydantic v2 (Request/Response)
│       ├── services/
│       │   ├── auth_service.py
│       │   ├── storage_service.py         # Vault isolado por company_id + SHA-256
│       │   ├── job_runner.py              # Pipeline assíncrono com atualização incremental de status
│       │   └── project_service.py
│       ├── engine/                        # Motor de Engenharia Independente de Framework Web
│       │   ├── units.py                   # Conversão determinística de unidades CAD ($INSUNITS)
│       │   ├── dxf_parser.py              # Leitura ezdxf, pré-voo, normalização geométrica e payload vetorial
│       │   ├── pillar_recognizer.py       # Reconhecimento de pilares (retangular, circular, poligonal/L, tags, continuidade)
│       │   ├── math_engine.py             # Motor matemático puro (Concreto, Fôrma, Aço) + Memória de Cálculo
│       │   ├── steel_tables.py            # Tabela configurável NBR 7480 (massa linear kg/m por bitola)
│       │   ├── auditor.py                 # Motor de auditoria técnica (regras determinísticas + bloqueio crítico)
│       │   └── ai_interface.py            # Contratos da camada auxiliar de IA (Etapa 05 — anti-alucinação)
│       ├── exporters/
│       │   └── excel_exporter.py          # Gerador Excel Enterprise multi-abas com fórmulas nativas (openpyxl)
│       ├── api/
│       │   ├── deps.py                    # Injeção de usuário, tenant, RBAC e sessão DB
│       │   └── v1/                        # Endpoints versionados (/api/v1/*)
│       └── tests/                         # Suite automatizada pytest (matemática, CAD, auditoria, segurança, E2E)
└── frontend/                              # Camada de Aplicação Enterprise (React/Vite/Tailwind — Base44 Ready)
    ├── base44/
    │   └── config.jsonc                   # Manifesto pronto para vínculo Base44
    ├── package.json
    ├── vite.config.js
    ├── tailwind.config.js
    ├── index.html
    └── src/
        ├── adapters/
        │   └── base44Adapter.js           # Ponte desacoplada para Base44 SDK / Auth / Storage
        ├── api/
        │   └── client.js                  # Cliente HTTP tipado com JWT + X-Company-Id
        ├── context/
        │   └── AuthContext.jsx            # Sessão, empresa ativa e verificação de permissões RBAC
        ├── components/
        │   ├── layout/                    # Shell Enterprise grafite/prata/azul
        │   ├── viewer/                    # Visualizador Técnico CAD interativo (SVG vetorial, zoom/pan, camadas)
        │   ├── quantities/                # Central de Quantitativos + Modal Memória de Cálculo + Edição Controlada
        │   ├── audit/                     # Painel de Auditoria e Resolução de Pendências
        │   └── import/                    # Central de Importação DXF com drag-and-drop e pré-voo
        └── pages/
            ├── LoginPage.jsx
            ├── DashboardPage.jsx
            ├── ProjectsPage.jsx
            └── ProjectWorkspacePage.jsx
```

---

## 5. Decisões Tecnológicas e Alternativas Fundamentadas

| Domínio | Decisão | Justificativa Técnica |
|---|---|---|
| **Processamento CAD** | `ezdxf` + `shapely` em Python | `ezdxf` oferece acesso completo a entidades DXF (`LWPOLYLINE`, `POLYLINE`, `CIRCLE`, `TEXT`, `MTEXT`, `INSERT`, `DIMENSION`, `$INSUNITS`, `handles`); `shapely` garante precisão geométrica (área, perímetro, convex hull, interseções, sobreposições e polígonos com furos/em L) via GEOS em C++. |
| **Suporte DWG (Roadmap)** | Conversão externa via ODA File Converter / Autodesk Platform Services (APS) | Nenhuma biblioteca Python open-source oferece leitura nativa fiel de DWG binário proprietário. A arquitetura prevê um estágio `ConverterAdapter` explícito antes do parser DXF — sem improvisos. |
| **Banco de Dados** | PostgreSQL 16 (produção) via SQLAlchemy 2.0 + Alembic, com fallback SQLite local | Permite validação imediata em máquinas sem Docker/Postgres instalado preservando 100% do schema relacional, chaves estrangeiras, índices compostos por `company_id` e migrações Alembic para produção PostgreSQL. |
| **Visualizador Técnico** | Canvas/SVG Vetorial normalizado em coordenadas métricas reais | Renderiza diretamente o payload vetorial extraído do DXF com zoom/pan suave (roda do mouse + arraste), controle de camadas originais + sobreposição semântica (pilares validados/pendentes/críticos) e vínculo 1:1 via `element_id` e `dxf_handle`. |
| **Integração Base44** | Arquitetura híbrida com `base44Adapter` + JWT RBAC no motor Python | Mantém a velocidade administrativa do Base44 na camada de aplicação sem jamais colocar parsing CAD ou matemática pesada em funções serverless inadequadas. |
