"""Tenant-isolated file vault with SHA-256 integrity and path-traversal protection."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
import uuid

from app.core.config import get_settings


_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    base = Path(filename).name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or f"file_{uuid.uuid4().hex[:8]}"


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class StorageService:
    def __init__(self, root_dir: Path | None = None):
        self.root = (root_dir or get_settings().storage_path).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, relative_key: str) -> Path:
        target = (self.root / relative_key).resolve()
        if self.root not in target.parents and target != self.root:
            raise ValueError("Invalid storage key: path traversal detected.")
        return target

    def save_bytes(
        self,
        company_id: str,
        category: str,
        scope_id: str,
        original_filename: str,
        content: bytes,
    ) -> tuple[str, str, int]:
        """Store file under <company_id>/<category>/<scope_id>/<hash12>_<safe_name>."""
        sha256 = compute_sha256(content)
        safe_name = sanitize_filename(original_filename)
        unique_prefix = f"{sha256[:12]}_{uuid.uuid4().hex[:6]}"
        rel_key = f"{company_id}/{category}/{scope_id}/{unique_prefix}_{safe_name}"
        full_path = self._resolve_safe_path(rel_key)
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)
        return rel_key, sha256, len(content)

    def get_file_path(self, company_id: str, storage_key: str) -> Path:
        """Enforce tenant prefix isolation on read."""
        normalized_key = storage_key.replace("\\", "/")
        if not normalized_key.startswith(f"{company_id}/"):
            raise PermissionError("Storage access denied for cross-tenant key.")
        full_path = self._resolve_safe_path(normalized_key)
        if not full_path.exists():
            raise FileNotFoundError(f"Stored file not found: {storage_key}")
        return full_path
