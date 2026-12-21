"""Authentication, multi-company management, RBAC memberships and criteria endpoints."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_current_user, get_tenant_context, require_permission
from app.core.database import get_db
from app.core.security import ROLE_PERMISSIONS, Role, create_access_token, hash_password, verify_password
from app.models.project import DEFAULT_MEASUREMENT_CRITERIA, MeasurementCriteria
from app.models.tenant import Company, CompanyMembership, User
from app.schemas.auth import (
    AddMemberRequest,
    CompanyOut,
    CreateCompanyRequest,
    LoginRequest,
    MemberOut,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.schemas.project import CriteriaUpdateRequest
from app.services.audit_log_service import record_operation_audit


router = APIRouter(tags=["Autenticação & Empresas"])


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"{slug or 'org'}-{uuid.uuid4().hex[:6]}"


def _build_user_out(db: Session, user: User, active_company_id: str | None = None) -> UserOut:
    memberships = (
        db.query(CompanyMembership, Company)
        .join(Company, CompanyMembership.company_id == Company.id)
        .filter(
            CompanyMembership.user_id == user.id,
            CompanyMembership.is_active.is_(True),
            Company.is_active.is_(True),
        )
        .all()
    )
    companies = [
        CompanyOut(
            id=comp.id,
            name=comp.name,
            slug=comp.slug,
            cnpj=comp.cnpj,
            plan_tier=comp.plan_tier,
            retention_days=comp.retention_days,
            role="SUPER_ADMIN" if user.is_super_admin else mem.role,
        )
        for mem, comp in memberships
    ]
    resolved_cid = active_company_id or (companies[0].id if companies else None)
    active_role = None
    perms: list[str] = []
    if user.is_super_admin:
        active_role = Role.SUPER_ADMIN.value
        perms = ["*"]
    elif resolved_cid:
        match = next((c for c in companies if c.id == resolved_cid), None)
        if match and match.role:
            active_role = match.role
            perms = sorted(ROLE_PERMISSIONS.get(Role(match.role), set()))

    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_super_admin=user.is_super_admin,
        companies=companies,
        active_company_id=resolved_cid,
        active_role=active_role,
        permissions=perms,
    )


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="E-mail já cadastrado.")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        is_super_admin=False,
        is_active=True,
    )
    db.add(user)
    db.flush()

    company = Company(
        name=payload.company_name.strip(),
        slug=_slugify(payload.company_name),
        cnpj=payload.company_cnpj.strip() if payload.company_cnpj else None,
        plan_tier="ENTERPRISE_INTERNAL",
    )
    db.add(company)
    db.flush()

    db.add(CompanyMembership(company_id=company.id, user_id=user.id, role=Role.COMPANY_ADMIN.value, is_active=True))
    db.add(
        MeasurementCriteria(
            company_id=company.id,
            name="Padrão ABNT / Empresa",
            is_default=True,
            rules_json=dict(DEFAULT_MEASUREMENT_CRITERIA),
        )
    )
    record_operation_audit(
        db,
        action="COMPANY_AND_ADMIN_REGISTERED",
        resource_type="company",
        resource_id=company.id,
        company_id=company.id,
        actor_user_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"email": email, "company_name": company.name},
    )
    db.commit()

    token = create_access_token(
        subject=user.id,
        email=user.email,
        is_super_admin=user.is_super_admin,
        default_company_id=company.id,
    )
    return TokenResponse(access_token=token, user=_build_user_out(db, user, company.id))


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email, User.is_active.is_(True)).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciais inválidas.")

    user_out = _build_user_out(db, user)
    token = create_access_token(
        subject=user.id,
        email=user.email,
        is_super_admin=user.is_super_admin,
        default_company_id=user_out.active_company_id,
    )
    record_operation_audit(
        db,
        action="USER_LOGIN",
        resource_type="user",
        resource_id=user.id,
        company_id=user_out.active_company_id,
        actor_user_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"email": email},
    )
    db.commit()
    return TokenResponse(access_token=token, user=user_out)


@router.get("/auth/me", response_model=UserOut)
def get_me(ctx: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)):
    return _build_user_out(db, ctx.user, ctx.company_id)


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _build_user_out(db, user).companies


@router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(
    payload: CreateCompanyRequest,
    ctx: TenantContext = Depends(require_permission("company:manage")),
    db: Session = Depends(get_db),
):
    company = Company(
        name=payload.name.strip(),
        slug=_slugify(payload.name),
        cnpj=payload.cnpj.strip() if payload.cnpj else None,
        plan_tier=payload.plan_tier,
    )
    db.add(company)
    db.flush()
    db.add(CompanyMembership(company_id=company.id, user_id=ctx.user.id, role=Role.COMPANY_ADMIN.value, is_active=True))
    db.add(
        MeasurementCriteria(
            company_id=company.id,
            name="Padrão ABNT / Empresa",
            is_default=True,
            rules_json=dict(DEFAULT_MEASUREMENT_CRITERIA),
        )
    )
    record_operation_audit(
        db,
        action="COMPANY_CREATED",
        resource_type="company",
        resource_id=company.id,
        company_id=company.id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"name": company.name},
    )
    db.commit()
    return CompanyOut(
        id=company.id,
        name=company.name,
        slug=company.slug,
        cnpj=company.cnpj,
        plan_tier=company.plan_tier,
        retention_days=company.retention_days,
        role=Role.COMPANY_ADMIN.value,
    )


@router.get("/companies/members", response_model=list[MemberOut])
def list_company_members(
    ctx: TenantContext = Depends(require_permission("company:members:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(CompanyMembership, User)
        .join(User, CompanyMembership.user_id == User.id)
        .filter(CompanyMembership.company_id == ctx.company_id)
        .order_by(CompanyMembership.created_at.asc())
        .all()
    )
    return [
        MemberOut(
            membership_id=mem.id,
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=mem.role,
            is_active=mem.is_active,
            created_at=mem.created_at,
        )
        for mem, u in rows
    ]


@router.post("/companies/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_company_member(
    payload: AddMemberRequest,
    ctx: TenantContext = Depends(require_permission("company:members:write")),
    db: Session = Depends(get_db),
):
    email = payload.email.strip().lower()
    target_user = db.query(User).filter(User.email == email).first()
    if not target_user:
        if not payload.password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Senha obrigatória ao criar um novo usuário.",
            )
        target_user = User(
            email=email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            is_super_admin=False,
            is_active=True,
        )
        db.add(target_user)
        db.flush()

    existing = (
        db.query(CompanyMembership)
        .filter(CompanyMembership.company_id == ctx.company_id, CompanyMembership.user_id == target_user.id)
        .first()
    )
    if existing:
        existing.role = payload.role
        existing.is_active = True
        membership = existing
    else:
        membership = CompanyMembership(
            company_id=ctx.company_id,
            user_id=target_user.id,
            role=payload.role,
            is_active=True,
        )
        db.add(membership)
        db.flush()

    record_operation_audit(
        db,
        action="COMPANY_MEMBER_UPSERTED",
        resource_type="company_membership",
        resource_id=membership.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"target_email": email, "role": payload.role},
    )
    db.commit()
    return MemberOut(
        membership_id=membership.id,
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role=membership.role,
        is_active=membership.is_active,
        created_at=membership.created_at,
    )


@router.get("/companies/criteria")
def get_company_criteria(
    ctx: TenantContext = Depends(require_permission("projects:read")),
    db: Session = Depends(get_db),
):
    crit = (
        db.query(MeasurementCriteria)
        .filter(MeasurementCriteria.company_id == ctx.company_id, MeasurementCriteria.is_default.is_(True))
        .first()
    )
    rules = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if crit:
        rules.update(crit.rules_json or {})
    return {"company_id": ctx.company_id, "name": crit.name if crit else "Padrão ABNT / Empresa", "rules": rules}


@router.put("/companies/criteria")
def update_company_criteria(
    payload: CriteriaUpdateRequest,
    ctx: TenantContext = Depends(require_permission("criteria:write")),
    db: Session = Depends(get_db),
):
    crit = (
        db.query(MeasurementCriteria)
        .filter(MeasurementCriteria.company_id == ctx.company_id, MeasurementCriteria.is_default.is_(True))
        .first()
    )
    merged = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if crit:
        merged.update(crit.rules_json or {})
        merged.update(payload.rules)
        crit.rules_json = merged
    else:
        merged.update(payload.rules)
        crit = MeasurementCriteria(
            company_id=ctx.company_id,
            name="Padrão ABNT / Empresa",
            is_default=True,
            rules_json=merged,
        )
        db.add(crit)

    record_operation_audit(
        db,
        action="MEASUREMENT_CRITERIA_UPDATED",
        resource_type="measurement_criteria",
        resource_id=crit.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"rules": merged},
    )
    db.commit()
    return {"company_id": ctx.company_id, "name": crit.name, "rules": merged}
