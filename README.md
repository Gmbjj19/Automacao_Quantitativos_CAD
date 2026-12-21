# AI Structural Quantity Intelligence

**Plataforma Enterprise de Interpretação Automatizada de Projetos e Quantitativos Estruturais**

Sistema greenfield orientado a automação, geometria computacional determinística, rastreabilidade técnica ponta a ponta e governança multi-tenant SaaS.

---

## Arquitetura do Projeto

- **`docs/`** — Documentação técnica completa (arquitetura, componentes, modelo de dados, APIs, processamento geométrico, segurança SaaS, testes e roadmap).
- **`backend/`** — Motor de processamento estrutural e API REST segura em Python (`FastAPI`, `SQLAlchemy 2.0`, `Alembic`, `ezdxf`, `shapely`, `openpyxl`, `Argon2id`, `JWT`).
- **`frontend/`** — Camada de aplicação Enterprise em React + Vite + Tailwind CSS (pronta para integração com **Base44** via `base44/config.jsonc` e `src/adapters/base44Adapter.js`).
- **`fixtures/`** — Gerador e plantas DXF estruturais realistas (padrão ABNT/TQS/Eberick) para validação reproduzível e testes automatizados.

---

## Execução Rápida Local

### 1. Backend (Python + FastAPI)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

- Swagger / OpenAPI: `http://localhost:8000/docs`
- Healthcheck: `http://localhost:8000/health`
- Banco padrão em dev local: SQLite automático (`backend/data/sqi_dev.db`).
- Para PostgreSQL em produção: defina `DATABASE_URL=postgresql+psycopg://sqi:sqi@localhost:5432/sqi_db` e rode `alembic upgrade head`.

### 2. Frontend Enterprise (React + Vite — Base44 Ready)

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Acesse `http://localhost:5174`.

### 3. Testes Automatizados

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### 4. Stack Completa com PostgreSQL via Docker

```bash
docker compose up --build
```
