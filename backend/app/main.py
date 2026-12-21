"""AI Structural Quantity Intelligence — FastAPI Application Entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import engine
from app.core.logging import configure_logging
from app.models import Base


settings = get_settings()
logger = configure_logging()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    logger.info("SQI backend started", extra={"app_version": settings.app_version})
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Plataforma Enterprise de Interpretação Automatizada de Projetos e Quantitativos Estruturais. "
        "Motor geométrico DXF/DWG determinístico, memória de cálculo auditável, governança multi-tenant e exportação Excel."
    ),
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled server error", extra={"request_id": str(request.url.path)})
    return JSONResponse(
        status_code=500,
        content={
            "detail": f"Erro interno no servidor ao processar a solicitação: {type(exc).__name__}: {exc}"
        },
    )


app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/health", tags=["Sistema"])
def health_check():
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "algorithm_version": settings.algorithm_version,
        "database_dialect": engine.dialect.name,
    }
