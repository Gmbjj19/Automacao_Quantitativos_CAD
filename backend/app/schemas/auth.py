"""Auth, tenant and RBAC schemas."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=180)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    company_name: str = Field(min_length=2, max_length=180)
    company_cnpj: str | None = Field(default=None, max_length=32)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class CompanyOut(BaseModel):
    id: str
    name: str
    slug: str
    cnpj: str | None
    plan_tier: str
    retention_days: int
    role: str | None = None


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    is_super_admin: bool
    companies: list[CompanyOut]
    active_company_id: str | None = None
    active_role: str | None = None
    permissions: list[str] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class CreateCompanyRequest(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    cnpj: str | None = Field(default=None, max_length=32)
    plan_tier: str = Field(default="ENTERPRISE_INTERNAL", max_length=40)


class AddMemberRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    full_name: str = Field(min_length=2, max_length=180)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: str = Field(pattern="^(COMPANY_ADMIN|ENGINEER|ANALYST|VIEWER)$")


class MemberOut(BaseModel):
    membership_id: str
    user_id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
