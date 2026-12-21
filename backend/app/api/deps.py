"""FastAPI authentication, multi-tenant isolation and RBAC dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy.orm import Session

from app.core.database import apply_tenant_rls_context, get_db
from app.core.security import ROLE_PERMISSIONS, Role, decode_access_token, has_permission
from app.models.tenant import Company, CompanyMembership, User


bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class TenantContext:
    user: User
    company: Company
    role: Role
    ip_address: str | None = None

    @property
    def company_id(self) -> str:
        return self.company.id

    @property
    def permissions(self) -> list[str]:
        return sorted(ROLE_PERMISSIONS.get(self.role, set()))


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação obrigatória.",
        )
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acesso inválido ou expirado.",
        ) from exc

    user_id = payload.get("sub")
    user = db.get(User, user_id) if user_id else None
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário inativo ou inexistente.",
        )
    return user


def get_tenant_context(
    request: Request,
    x_company_id: str | None = Header(default=None, alias="X-Company-Id"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Resolve and strictly enforce active company tenant isolation."""
    client_ip = request.client.host if request.client else None

    memberships = (
        db.query(CompanyMembership)
        .filter(CompanyMembership.user_id == user.id, CompanyMembership.is_active.is_(True))
        .all()
    )

    target_company_id = x_company_id
    if not target_company_id:
        if memberships:
            target_company_id = memberships[0].company_id
        elif user.is_super_admin:
            first_company = db.query(Company).filter(Company.is_active.is_(True)).first()
            if first_company:
                target_company_id = first_company.id

    if not target_company_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nenhuma empresa ativa vinculada ao usuário.",
        )

    company = db.get(Company, target_company_id)
    if not company or not company.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa não encontrada ou inativa.",
        )

    if user.is_super_admin:
        role = Role.SUPER_ADMIN
    else:
        membership = next((m for m in memberships if m.company_id == company.id), None)
        if not membership:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado: usuário não pertence à organização solicitada.",
            )
        role = Role(membership.role)

    apply_tenant_rls_context(db, company.id)
    return TenantContext(user=user, company=company, role=role, ip_address=client_ip)


def require_permission(permission: str) -> Callable[..., TenantContext]:
    def _checker(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not has_permission(ctx.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permissão insuficiente ({permission}) para o perfil '{ctx.role.value}'.",
            )
        return ctx

    return _checker
