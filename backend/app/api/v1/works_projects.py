"""Works, Structural Projects, Floors and Project Revisions endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, require_permission
from app.core.database import get_db
from app.models.project import (
    DEFAULT_MEASUREMENT_CRITERIA,
    Floor,
    MeasurementCriteria,
    ProjectRevision,
    StructuralProject,
    Work,
)
from app.schemas.project import (
    FloorCreate,
    FloorOut,
    ProjectCreate,
    ProjectOut,
    RevisionCreate,
    RevisionOut,
    WorkCreate,
    WorkOut,
)
from app.services.audit_log_service import record_operation_audit


router = APIRouter(tags=["Obras & Projetos"])


def _serialize_project(project: StructuralProject, work_name: str | None = None) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        company_id=project.company_id,
        work_id=project.work_id,
        work_name=work_name or (project.work.name if project.work else None),
        code=project.code,
        name=project.name,
        discipline=project.discipline,
        design_standard=project.design_standard,
        default_floor_height_m=project.default_floor_height_m,
        default_fck_mpa=project.default_fck_mpa,
        description=project.description,
        floors=[
            FloorOut(
                id=f.id,
                project_id=f.project_id,
                name=f.name,
                sequence_order=f.sequence_order,
                elevation_start_m=f.elevation_start_m,
                elevation_end_m=f.elevation_end_m,
                ceiling_height_m=f.ceiling_height_m,
            )
            for f in project.floors
        ],
        revisions=[
            RevisionOut(
                id=r.id,
                project_id=r.project_id,
                revision_code=r.revision_code,
                description=r.description,
                status=r.status,
                measurement_criteria_snapshot=r.measurement_criteria_snapshot,
                created_at=r.created_at,
            )
            for r in project.revisions
        ],
        created_at=project.created_at,
    )


@router.get("/works", response_model=list[WorkOut])
def list_works(
    ctx: TenantContext = Depends(require_permission("works:read")),
    db: Session = Depends(get_db),
):
    works = (
        db.query(Work)
        .filter(Work.company_id == ctx.company_id)
        .order_by(Work.created_at.desc())
        .all()
    )
    counts = dict(
        db.query(StructuralProject.work_id, func.count(StructuralProject.id))
        .filter(StructuralProject.company_id == ctx.company_id)
        .group_by(StructuralProject.work_id)
        .all()
    )
    return [
        WorkOut(
            id=w.id,
            company_id=w.company_id,
            code=w.code,
            name=w.name,
            client_name=w.client_name,
            location=w.location,
            status=w.status,
            projects_count=counts.get(w.id, 0),
            created_at=w.created_at,
        )
        for w in works
    ]


@router.post("/works", response_model=WorkOut, status_code=status.HTTP_201_CREATED)
def create_work(
    payload: WorkCreate,
    ctx: TenantContext = Depends(require_permission("works:write")),
    db: Session = Depends(get_db),
):
    work = Work(
        company_id=ctx.company_id,
        code=payload.code.strip(),
        name=payload.name.strip(),
        client_name=payload.client_name.strip() if payload.client_name else None,
        location=payload.location.strip() if payload.location else None,
        status="ACTIVE",
    )
    db.add(work)
    db.flush()
    record_operation_audit(
        db,
        action="WORK_CREATED",
        resource_type="work",
        resource_id=work.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"code": work.code, "name": work.name},
    )
    db.commit()
    return WorkOut(
        id=work.id,
        company_id=work.company_id,
        code=work.code,
        name=work.name,
        client_name=work.client_name,
        location=work.location,
        status=work.status,
        projects_count=0,
        created_at=work.created_at,
    )


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(
    work_id: str | None = None,
    ctx: TenantContext = Depends(require_permission("projects:read")),
    db: Session = Depends(get_db),
):
    q = db.query(StructuralProject).filter(StructuralProject.company_id == ctx.company_id)
    if work_id:
        q = q.filter(StructuralProject.work_id == work_id)
    projects = q.order_by(StructuralProject.created_at.desc()).all()
    return [_serialize_project(p) for p in projects]


@router.post("/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    ctx: TenantContext = Depends(require_permission("projects:write")),
    db: Session = Depends(get_db),
):
    work = (
        db.query(Work)
        .filter(Work.id == payload.work_id, Work.company_id == ctx.company_id)
        .first()
    )
    if not work:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Obra não encontrada.")

    project = StructuralProject(
        company_id=ctx.company_id,
        work_id=work.id,
        code=payload.code.strip(),
        name=payload.name.strip(),
        discipline=payload.discipline.strip(),
        design_standard=payload.design_standard.strip(),
        default_floor_height_m=payload.default_floor_height_m,
        default_fck_mpa=payload.default_fck_mpa,
        description=payload.description,
    )
    db.add(project)
    db.flush()

    # Load company default measurement criteria for initial revision R00 snapshot
    crit = (
        db.query(MeasurementCriteria)
        .filter(MeasurementCriteria.company_id == ctx.company_id, MeasurementCriteria.is_default.is_(True))
        .first()
    )
    snapshot = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if crit and crit.rules_json:
        snapshot.update(crit.rules_json)

    initial_rev = ProjectRevision(
        company_id=ctx.company_id,
        project_id=project.id,
        revision_code="R00",
        description="Revisão inicial do projeto estrutural",
        status="DRAFT",
        measurement_criteria_snapshot=snapshot,
    )
    db.add(initial_rev)

    record_operation_audit(
        db,
        action="PROJECT_CREATED",
        resource_type="structural_project",
        resource_id=project.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"code": project.code, "name": project.name, "work_id": work.id},
    )
    db.commit()
    db.refresh(project)
    return _serialize_project(project, work_name=work.name)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(
    project_id: str,
    ctx: TenantContext = Depends(require_permission("projects:read")),
    db: Session = Depends(get_db),
):
    project = (
        db.query(StructuralProject)
        .filter(StructuralProject.id == project_id, StructuralProject.company_id == ctx.company_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto não encontrado.")
    return _serialize_project(project)


@router.post("/projects/{project_id}/floors", response_model=FloorOut, status_code=status.HTTP_201_CREATED)
def create_floor(
    project_id: str,
    payload: FloorCreate,
    ctx: TenantContext = Depends(require_permission("projects:write")),
    db: Session = Depends(get_db),
):
    project = (
        db.query(StructuralProject)
        .filter(StructuralProject.id == project_id, StructuralProject.company_id == ctx.company_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto não encontrado.")

    dup = db.query(Floor).filter(Floor.project_id == project.id, Floor.name == payload.name.strip()).first()
    if dup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Pavimento com este nome já existe no projeto.")

    ceiling = payload.ceiling_height_m
    if ceiling is None and payload.elevation_start_m is not None and payload.elevation_end_m is not None:
        delta = round(payload.elevation_end_m - payload.elevation_start_m, 4)
        if delta > 0:
            ceiling = delta

    floor = Floor(
        company_id=ctx.company_id,
        project_id=project.id,
        name=payload.name.strip(),
        sequence_order=payload.sequence_order,
        elevation_start_m=payload.elevation_start_m,
        elevation_end_m=payload.elevation_end_m,
        ceiling_height_m=ceiling,
    )
    db.add(floor)
    db.flush()
    record_operation_audit(
        db,
        action="FLOOR_CREATED",
        resource_type="floor",
        resource_id=floor.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"project_id": project.id, "name": floor.name, "ceiling_height_m": floor.ceiling_height_m},
    )
    db.commit()
    return FloorOut(
        id=floor.id,
        project_id=floor.project_id,
        name=floor.name,
        sequence_order=floor.sequence_order,
        elevation_start_m=floor.elevation_start_m,
        elevation_end_m=floor.elevation_end_m,
        ceiling_height_m=floor.ceiling_height_m,
    )


@router.post("/projects/{project_id}/revisions", response_model=RevisionOut, status_code=status.HTTP_201_CREATED)
def create_revision(
    project_id: str,
    payload: RevisionCreate,
    ctx: TenantContext = Depends(require_permission("projects:write")),
    db: Session = Depends(get_db),
):
    project = (
        db.query(StructuralProject)
        .filter(StructuralProject.id == project_id, StructuralProject.company_id == ctx.company_id)
        .first()
    )
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto não encontrado.")

    code = payload.revision_code.strip().upper()
    if db.query(ProjectRevision).filter(ProjectRevision.project_id == project.id, ProjectRevision.revision_code == code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Revisão {code} já existe.")

    crit = (
        db.query(MeasurementCriteria)
        .filter(MeasurementCriteria.company_id == ctx.company_id, MeasurementCriteria.is_default.is_(True))
        .first()
    )
    snapshot = dict(DEFAULT_MEASUREMENT_CRITERIA)
    if crit and crit.rules_json:
        snapshot.update(crit.rules_json)

    rev = ProjectRevision(
        company_id=ctx.company_id,
        project_id=project.id,
        revision_code=code,
        description=payload.description,
        status="DRAFT",
        measurement_criteria_snapshot=snapshot,
    )
    db.add(rev)
    db.flush()
    record_operation_audit(
        db,
        action="REVISION_CREATED",
        resource_type="project_revision",
        resource_id=rev.id,
        company_id=ctx.company_id,
        actor_user_id=ctx.user.id,
        ip_address=ctx.ip_address,
        details={"project_id": project.id, "revision_code": code},
    )
    db.commit()
    return RevisionOut(
        id=rev.id,
        project_id=rev.project_id,
        revision_code=rev.revision_code,
        description=rev.description,
        status=rev.status,
        measurement_criteria_snapshot=rev.measurement_criteria_snapshot,
        created_at=rev.created_at,
    )
