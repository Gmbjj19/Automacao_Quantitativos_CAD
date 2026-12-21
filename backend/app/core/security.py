"""Security utilities: Argon2id password hashing, JWT tokens, and RBAC permission matrix."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import jwt

from app.core.config import get_settings


_password_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)


class Role(str, Enum):
    SUPER_ADMIN = "SUPER_ADMIN"
    COMPANY_ADMIN = "COMPANY_ADMIN"
    ENGINEER = "ENGINEER"
    ANALYST = "ANALYST"
    VIEWER = "VIEWER"


ROLE_RANK: dict[Role, int] = {
    Role.VIEWER: 10,
    Role.ANALYST: 20,
    Role.ENGINEER: 30,
    Role.COMPANY_ADMIN: 40,
    Role.SUPER_ADMIN: 50,
}

ROLE_PERMISSIONS: dict[Role, set[str]] = {
    Role.VIEWER: {
        "dashboard:read",
        "works:read",
        "projects:read",
        "files:read",
        "elements:read",
        "audit:read",
        "exports:download",
    },
    Role.ANALYST: {
        "dashboard:read",
        "works:read",
        "projects:read",
        "files:read",
        "files:upload",
        "jobs:run",
        "elements:read",
        "audit:read",
        "exports:generate",
        "exports:download",
    },
    Role.ENGINEER: {
        "dashboard:read",
        "works:read",
        "works:write",
        "projects:read",
        "projects:write",
        "criteria:write",
        "files:read",
        "files:upload",
        "jobs:run",
        "elements:read",
        "elements:write",
        "elements:validate",
        "audit:read",
        "audit:resolve",
        "exports:generate",
        "exports:download",
    },
    Role.COMPANY_ADMIN: {
        "dashboard:read",
        "works:read",
        "works:write",
        "projects:read",
        "projects:write",
        "criteria:write",
        "files:read",
        "files:upload",
        "jobs:run",
        "elements:read",
        "elements:write",
        "elements:validate",
        "audit:read",
        "audit:resolve",
        "exports:generate",
        "exports:download",
        "company:members:read",
        "company:members:write",
        "company:audit_logs:read",
        "company:manage",
    },
    Role.SUPER_ADMIN: {
        "*",
    },
}


def has_permission(role: Role, permission: str) -> bool:
    perms = ROLE_PERMISSIONS.get(role, set())
    return "*" in perms or permission in perms


def hash_password(plain_password: str) -> str:
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(
    subject: str,
    email: str,
    is_super_admin: bool = False,
    default_company_id: str | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.jwt_access_token_expire_minutes))
    payload: dict[str, Any] = {
        "sub": subject,
        "email": email,
        "is_super_admin": is_super_admin,
        "default_company_id": default_company_id,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "exp", "iat"]},
    )
