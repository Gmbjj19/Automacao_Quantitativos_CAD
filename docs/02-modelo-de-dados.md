# 02 — Modelo de Dados Relacional e Governança Multi-Tenant

**SGBD Alvo:** PostgreSQL 16+ (com Row-Level Security / RLS em produção)  
**ORM / Migrations:** SQLAlchemy 2.0 + Alembic (compatível com SQLite local para execução imediata em dev/CI)

---

## 1. Diagrama Entidade-Relacionamento (ERD)

```mermaid
erDiagram
    COMPANIES ||--o{ COMPANY_MEMBERSHIPS : has
    USERS ||--o{ COMPANY_MEMBERSHIPS : belongs
    COMPANIES ||--o{ WORKS : owns
    WORKS ||--o{ STRUCTURAL_PROJECTS : contains
    STRUCTURAL_PROJECTS ||--o{ FLOORS : defines
    STRUCTURAL_PROJECTS ||--o{ PROJECT_REVISIONS : versions
    PROJECT_REVISIONS ||--o{ PROJECT_FILES : ingests
    PROJECT_REVISIONS ||--o{ PROCESSING_JOBS : executes
    PROJECT_REVISIONS ||--o{ STRUCTURAL_ELEMENTS : extracts
    FLOORS ||--o{ STRUCTURAL_ELEMENTS : locates
    STRUCTURAL_ELEMENTS ||--o{ CALCULATION_MEMORIES : computes
    PROJECT_REVISIONS ||--o{ AUDIT_FINDINGS : flags
    STRUCTURAL_ELEMENTS ||--o{ AUDIT_FINDINGS : references
    PROJECT_REVISIONS ||--o{ EXPORT_ARTIFACTS : produces
    COMPANIES ||--o{ MEASUREMENT_CRITERIA : configures
    COMPANIES ||--o{ OPERATION_AUDIT_LOGS : records

    COMPANIES {
        uuid id PK
        string name
        string slug UK
        string cnpj
        string plan_tier
        int retention_days
        boolean is_active
        timestamp created_at
    }

    USERS {
        uuid id PK
        string email UK
        string full_name
        string password_hash
        boolean is_super_admin
        boolean is_active
        timestamp created_at
    }

    COMPANY_MEMBERSHIPS {
        uuid id PK
        uuid company_id FK
        uuid user_id FK
        string role "SUPER_ADMIN|COMPANY_ADMIN|ENGINEER|ANALYST|VIEWER"
        boolean is_active
    }

    WORKS {
        uuid id PK
        uuid company_id FK
        string code
        string name
        string client_name
        string location
        string status
        timestamp created_at
    }

    STRUCTURAL_PROJECTS {
        uuid id PK
        uuid company_id FK
        uuid work_id FK
        string code
        string name
        string discipline
        string design_standard "NBR 6118"
        float default_floor_height_m
        float default_fck_mpa
        timestamp created_at
    }

    FLOORS {
        uuid id PK
        uuid company_id FK
        uuid project_id FK
        string name
        int sequence_order
        float elevation_start_m
        float elevation_end_m
        float ceiling_height_m
    }

    PROJECT_REVISIONS {
        uuid id PK
        uuid company_id FK
        uuid project_id FK
        string revision_code "R00, R01..."
        string description
        string status "DRAFT|PROCESSING|PENDING_VALIDATION|VALIDATED|SUPERSEDED"
        jsonb measurement_criteria_snapshot
        timestamp created_at
    }

    PROJECT_FILES {
        uuid id PK
        uuid company_id FK
        uuid revision_id FK
        uuid floor_id FK
        string original_filename
        string file_format "DXF|PDF_VECTOR|PDF_SCAN|IFC|PNG|JPG|DWG"
        int version_number
        string sha256_hash
        bigint size_bytes
        string storage_key
        string detected_unit "mm|cm|m|in|ft|unknown"
        float detected_scale
        jsonb preflight_report
        jsonb viewer_geometry_json
        string status "UPLOADED|VALIDATED|REJECTED|PROCESSED"
    }

    PROCESSING_JOBS {
        uuid id PK
        uuid company_id FK
        uuid revision_id FK
        uuid file_id FK
        string job_type "DXF_PIPELINE|PDF_PIPELINE|IFC_PIPELINE|AI_ASSIST"
        string status "QUEUED|RUNNING|COMPLETED|COMPLETED_WITH_WARNINGS|FAILED"
        int progress_pct
        string current_stage
        jsonb stage_logs
        text error_message
        timestamp started_at
        timestamp finished_at
    }

    STRUCTURAL_ELEMENTS {
        uuid id PK
        uuid company_id FK
        uuid revision_id FK
        uuid floor_id FK
        uuid source_file_id FK
        string element_type "PILLAR|BEAM|SLAB|FOUNDATION|SPECIAL"
        string subtype "RECTANGULAR|CIRCULAR|L_SHAPED|POLYGONAL|CONVENTIONAL|INVERTED|SOLID|..."
        string tag "P01, P02, V01..."
        string continuity "NASCIMENTO|SEGUE|MORRE|INDEFINIDO"
        float width_m
        float length_m
        float height_m
        float diameter_m
        float section_area_m2
        float perimeter_m
        float level_start_m
        float level_end_m
        int quantity
        float concrete_volume_m3
        float formwork_area_m2
        float steel_weight_kg
        string steel_source "DETAILED|ESTIMATED|NONE"
        string recognition_source "DXF_DETERMINISTIC|IFC_BIM|AI_ASSISTED|MANUAL_OVERRIDE"
        float confidence_score
        string validation_status "VALIDATED|PENDING_VALIDATION|CRITICAL_BLOCKED"
        string source_layer
        string source_handle
        jsonb geometry_json
        jsonb raw_metadata_json
    }

    CALCULATION_MEMORIES {
        uuid id PK
        uuid company_id FK
        uuid element_id FK
        string metric_type "CONCRETE_VOLUME|FORMWORK_AREA|STEEL_WEIGHT"
        jsonb inputs_json
        string formula_expression
        float raw_result
        float final_result
        string unit "m3|m2|kg"
        string source_origin
        string algorithm_version
        string validation_status
        boolean is_manual_override
        text override_reason
        timestamp calculated_at
    }

    AUDIT_FINDINGS {
        uuid id PK
        uuid company_id FK
        uuid revision_id FK
        uuid element_id FK
        uuid file_id FK
        string code "DUP_TAG|UNTAGGED_ELEMENT|MISSING_HEIGHT|OVERLAP_GEOMETRY|..."
        string severity "INFO|WARNING|CRITICAL|PENDING_VALIDATION"
        string title
        text description
        jsonb evidence_json
        string status "OPEN|RESOLVED|ACKNOWLEDGED"
        uuid resolved_by FK
        text resolution_note
        timestamp created_at
        timestamp resolved_at
    }

    EXPORT_ARTIFACTS {
        uuid id PK
        uuid company_id FK
        uuid revision_id FK
        string export_format "EXCEL|PDF"
        string filename
        string sha256_hash
        string storage_key
        uuid generated_by FK
        timestamp created_at
    }

    OPERATION_AUDIT_LOGS {
        uuid id PK
        uuid company_id FK
        uuid actor_user_id FK
        string action
        string resource_type
        string resource_id
        string ip_address
        jsonb details_json
        timestamp created_at
    }
```

---

## 2. Convenções de Precisão Numérica e Rastreabilidade

| Campo | Unidade Canônica no Banco | Precisão de Cálculo | Arredondamento de Apresentação |
|---|---|---|---|
| Dimensões lineares (`width_m`, `length_m`, `height_m`, `diameter_m`, `perimeter_m`) | Metro (`m`) | IEEE-754 `float64` / `Decimal` interno | 4 casas (0,1 mm) |
| Área de seção e fôrma (`section_area_m2`, `formwork_area_m2`) | Metro quadrado (`m²`) | `Decimal` interno | 4 casas (memória) / 2 casas (resumo) |
| Volume de concreto (`concrete_volume_m3`) | Metro cúbico (`m³`) | `Decimal` interno | 4 casas (memória) / 3 casas (resumo) |
| Massa de aço (`steel_weight_kg`) | Quilograma (`kg`) | `Decimal` interno | 3 casas (memória) / 2 casas (resumo) |

## 3. Regras de Integridade e Isolamento

1. **Chave de Tenant em todas as entidades de negócio:** índices compostos `(company_id, id)` e `(company_id, revision_id)` aceleram consultas filtradas por tenant e preparam a ativação direta de políticas `ROW LEVEL SECURITY` no PostgreSQL:
   ```sql
   ALTER TABLE structural_elements ENABLE ROW LEVEL SECURITY;
   CREATE POLICY tenant_isolation_elements ON structural_elements
     USING (company_id = current_setting('app.current_company_id', true)::uuid);
   ```
2. **Versionamento Imutável de Revisões e Arquivos:** o upload de um arquivo com mesmo nome gera `version_number = anterior + 1`, preservando o histórico completo e o hash `sha256_hash`.
3. **Bloqueio de Validação em Ocorrências Críticas:** nenhum elemento com `AuditFinding` aberto de severidade `CRITICAL` pode ter `validation_status` alterado para `VALIDATED` pela API ou pela interface.
4. **Rastreabilidade de Edição Controlada:** qualquer edição manual de dimensão ou critério pelo engenheiro:
   - recalcula deterministicamente a `CalculationMemory` (nunca aceita volume/fôrma digitados sem recálculo);
   - exige `override_reason`;
   - grava evento completo (antes/depois) em `operation_audit_logs`.
