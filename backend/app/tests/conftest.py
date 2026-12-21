"""Pytest fixtures providing isolated in-memory/temp DB and isolated file vault per test session."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.models import Base
from app.services import storage_service


FIXTURES_DIR = Path(__file__).resolve().parents[3] / "fixtures"


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch):
    """Create a completely clean SQLite DB and file vault for each test."""
    db_file = tmp_path / "test_sqi.db"
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir(parents=True, exist_ok=True)

    test_engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(test_engine, "connect")
    def _pragmas(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=test_engine)
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setenv("STORAGE_ROOT", str(vault_dir))
    get_settings.cache_clear()

    # Patch StorageService default root & job_runner SessionLocal
    from app.services import job_runner

    monkeypatch.setattr(job_runner, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(storage_service, "get_settings", get_settings)
    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield client, TestingSessionLocal, vault_dir

    app.dependency_overrides.clear()
    get_settings.cache_clear()
    test_engine.dispose()
