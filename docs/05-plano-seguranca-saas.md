# 05 — Plano de Segurança, Isolamento Multi-Tenant e Compliance SaaS

## 1. Modelo de Isolamento Multi-Empresa

A arquitetura foi desenhada desde o dia 1 para uso híbrido (operação interna de empresa de engenharia + comercialização SaaS multi-tenant):

1. **Tenant Scoping Obrigatório em Toda Requisição:**
   - Toda rota autenticada exige um contexto explícito de empresa (`X-Company-Id` ou empresa padrão do token quando o usuário possui vínculo único).
   - A dependência `get_tenant_context` no FastAPI valida no banco se `CompanyMembership(user_id, company_id, is_active=True)` existe (exceto `SUPER_ADMIN` em rotas administrativas explícitas).
   - Toda query SQL filtra obrigatoriamente por `Model.company_id == tenant.company_id`. Acesso cruzado a IDs de outro tenant retorna `404 Not Found` (para não vazar existência do recurso) e registra tentativa em log de segurança.
2. **Isolamento de Arquivos no Storage:**
   - Arquivos originais (DXF, PDF, IFC) e artefatos exportados (`.xlsx`, `.pdf`) são armazenados em diretórios/prefixos segregados: `<vault_root>/<company_id>/<project_id>/<revision_id>/<sha256>_<sanitized_name>`.
   - Downloads passam exclusivamente por endpoint autenticado que verifica pertencimento ao `company_id` — nunca via arquivos estáticos públicos.
3. **PostgreSQL Row-Level Security (RLS) em Produção:**
   - A sessão SQLAlchemy injeta `SET LOCAL app.current_company_id = :company_id` quando conectada a PostgreSQL, garantindo defesa em profundidade diretamente no SGBD.

---

## 2. Matriz RBAC (Controle de Acesso Baseado em Função)

Validação executada **sempre no backend** (o frontend apenas adapta a visibilidade da UI):

| Capacidade / Operação | `SUPER_ADMIN` | `COMPANY_ADMIN` | `ENGINEER` | `ANALYST` | `VIEWER` |
|---|:---:|:---:|:---:|:---:|:---:|
| Gerenciar múltiplas empresas e planos SaaS | ✅ | ❌ | ❌ | ❌ | ❌ |
| Gerenciar usuários/membros da própria empresa | ✅ | ✅ | ❌ | ❌ | ❌ |
| Consultar logs de auditoria da empresa | ✅ | ✅ | ❌ | ❌ | ❌ |
| Criar/editar Obras, Projetos, Pavimentos, Revisões | ✅ | ✅ | ✅ | ❌ | ❌ |
| Configurar Critérios de Medição (concreto/fôrma/aço) | ✅ | ✅ | ✅ | ❌ | ❌ |
| Importar arquivos técnicos (DXF/PDF/IFC) e reprocessar | ✅ | ✅ | ✅ | ✅ | ❌ |
| Edição controlada de elementos + Validar quantitativos | ✅ | ✅ | ✅ | ❌ | ❌ |
| Resolver pendências críticas de auditoria | ✅ | ✅ | ✅ | ❌ | ❌ |
| Exportar relatórios Excel / PDF | ✅ | ✅ | ✅ | ✅ | ❌ |
| Visualizar dashboard, pranchas, quantitativos e memórias | ✅ | ✅ | ✅ | ✅ | ✅ |

---

## 3. Segurança de Credenciais, API e Arquivos

- **Senhas:** hash exclusivo com **Argon2id** (`argon2-cffi`), nunca texto puro nem SHA/MD5.
- **Tokens:** JWT assinados (`HS256` com chave secreta obrigatória de alta entropia via variável de ambiente `JWT_SECRET_KEY`, expiração configurável, validação de `sub`, `exp`, `iat`, `jti`).
- **Upload Seguro:**
  - Whitelist estrita de extensões (`.dxf`, `.pdf`, `.ifc`, `.png`, `.jpg`, `.jpeg`, `.dwg`).
  - Limite configurável de tamanho (`MAX_UPLOAD_MB = 100`).
  - Sanitização total de nome de arquivo contra *path traversal* (`../`, caracteres de controle).
  - Verificação estrutural do conteúdo antes da persistência definitiva.
- **Trilha de Auditoria (`operation_audit_logs`):**
  - Registra login, criação de empresa/usuário, upload de arquivo, disparo de processamento, edição manual de elemento (com diff antes/depois e motivo), validação de elemento, resolução de achado de auditoria e exportação de documento.
- **Política de Retenção:** cada empresa possui `retention_days` configurável (padrão `1825` dias / 5 anos — alinhado à guarda técnica de documentação de engenharia) com rotina agendada de expurgo/arquivamento previsto para Etapa 08.
