"""Multi-tenant isolation, RBAC enforcement and full E2E MVP + Excel export tests."""

from __future__ import annotations

import io
from pathlib import Path

from openpyxl import load_workbook


FIXTURES_DIR = Path(__file__).resolve().parents[3] / "fixtures"


def _auth_headers(token: str, company_id: str | None = None) -> dict[str, str]:
    h = {"Authorization": f"Bearer {token}"}
    if company_id:
        h["X-Company-Id"] = company_id
    return h


def test_full_mvp_dxf_to_excel_and_critical_lock_flow(isolated_env):
    client, _, _ = isolated_env

    # 1. Register Company A (Company Admin)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Eng. Responsável",
            "email": "eng@marcon-test.com",
            "password": "StrongPassword123!",
            "company_name": "Marcon Estruturas Teste",
            "company_cnpj": "12.345.678/0001-90",
        },
    )
    assert reg.status_code == 201
    token_a = reg.json()["access_token"]
    company_a_id = reg.json()["user"]["active_company_id"]
    headers_a = _auth_headers(token_a, company_a_id)

    # 2. Verify empty Dashboard shows zero fake metrics
    dash_empty = client.get("/api/v1/dashboard/summary", headers=headers_a)
    assert dash_empty.status_code == 200
    assert dash_empty.json()["is_empty_workspace"] is True
    assert dash_empty.json()["kpis"]["total_concrete_m3"] == 0.0

    # 3. Create Work -> Project -> Floor
    work = client.post(
        "/api/v1/works",
        headers=headers_a,
        json={"code": "OBR-01", "name": "Edifício Horizonte", "location": "São Paulo / SP"},
    ).json()
    project = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={
            "work_id": work["id"],
            "code": "EST-01",
            "name": "Torre A — Estrutura",
            "default_floor_height_m": 3.00,
        },
    ).json()
    rev_id = project["revisions"][0]["id"]
    floor = client.post(
        f"/api/v1/projects/{project['id']}/floors",
        headers=headers_a,
        json={"name": "Pavimento Tipo 01", "sequence_order": 1, "elevation_start_m": 3.0, "elevation_end_m": 6.0},
    ).json()
    assert floor["ceiling_height_m"] == 3.0

    # 4. Upload clean DXF (run_sync=true for deterministic test timing)
    dxf_bytes = (FIXTURES_DIR / "ed_horizonte_tipo_pilares.dxf").read_bytes()
    upload_res = client.post(
        f"/api/v1/revisions/{rev_id}/files",
        headers=headers_a,
        files={"file": ("ed_horizonte_tipo_pilares.dxf", dxf_bytes, "application/dxf")},
        data={"floor_id": floor["id"], "run_sync": "true"},
    )
    assert upload_res.status_code == 202
    upload_body = upload_res.json()
    assert upload_body["job"]["status"] in ("COMPLETED", "COMPLETED_WITH_WARNINGS")
    assert upload_body["job"]["result_summary"]["pillars_active"] == 8
    assert upload_body["job"]["result_summary"]["beams_active"] >= 1
    assert upload_body["job"]["result_summary"]["slabs_active"] >= 1
    file_id = upload_body["file"]["id"]

    # 5. Inspect Viewer Geometry & Workspace
    vg = client.get(f"/api/v1/files/{file_id}/viewer-geometry", headers=headers_a)
    assert vg.status_code == 200
    assert "EST-PILARES" in vg.json()["viewer_geometry"]["layers"]

    ws = client.get(f"/api/v1/revisions/{rev_id}/workspace", headers=headers_a).json()
    pillars_ws = [e for e in ws["elements"] if e["element_type"] == "PILLAR"]
    assert len(pillars_ws) == 8
    assert ws["summary"]["open_findings_critical"] == 0
    pillars_vol = sum(e["quantities"]["concrete_volume_m3"] for e in pillars_ws)
    assert abs(pillars_vol - 4.2285) < 0.005

    # 6. Controlled Edit on P01 + Validate P01
    p01 = next(e for e in pillars_ws if e["tag"] == "P01")
    edit_res = client.patch(
        f"/api/v1/elements/{p01['id']}",
        headers=headers_a,
        json={"height_m": 3.20, "override_reason": "Ajuste conforme corte AA da prancha"},
    )
    assert edit_res.status_code == 200
    edited = edit_res.json()
    assert edited["quantities"]["concrete_volume_m3"] == 0.48  # 0.25 * 0.60 * 3.20
    assert edited["quantities"]["formwork_area_m2"] == 5.44  # 1.70 * 3.20
    assert edited["calculation_memories"][0]["is_manual_override"] is True

    val_res = client.post(f"/api/v1/elements/{p01['id']}/validate", headers=headers_a)
    assert val_res.status_code == 200
    assert val_res.json()["validation_status"] == "VALIDATED"

    # 7. Export Excel Enterprise & Verify Workbook Sheets and Formulas
    exp_res = client.post(f"/api/v1/revisions/{rev_id}/exports/excel", headers=headers_a)
    assert exp_res.status_code == 201
    exp_id = exp_res.json()["id"]

    dl_res = client.get(f"/api/v1/exports/{exp_id}/download", headers=headers_a)
    assert dl_res.status_code == 200

    wb = load_workbook(io.BytesIO(dl_res.content), data_only=False)
    expected_sheets = [
        "Capa e Identificação",
        "Resumo Executivo",
        "Quantitativos Concreto",
        "Quantitativos Fôrmas",
        "Quantitativos Aço",
        "Memória de Cálculo",
        "Detalhamento Elementos",
        "Consolidação Pavimentos",
        "Auditoria e Pendências",
        "Histórico de Revisões",
    ]
    assert wb.sheetnames == expected_sheets
    # Verify live Excel formulas exist in Executive Summary (overall + per-type breakdown) & Concrete Total
    assert str(wb["Resumo Executivo"]["B9"].value).startswith("=SUM('Quantitativos Concreto'!")
    assert str(wb["Resumo Executivo"]["D15"].value).startswith("=SUMIF('Quantitativos Concreto'!")
    active_count = ws["summary"]["elements_active"]
    assert str(wb["Quantitativos Concreto"][f"H{5 + active_count}"].value).startswith("=SUM(H5:")
    # Verify calculation memories are populated (2 metrics per active element)
    assert wb["Memória de Cálculo"].max_row == 4 + active_count * 2

    # 8. Upload Audit Stress Plan on Revision R01 -> verify CRITICAL_BLOCKED cannot be validated!
    rev2 = client.post(
        f"/api/v1/projects/{project['id']}/revisions",
        headers=headers_a,
        json={"revision_code": "R01", "description": "Teste auditoria crítica"},
    ).json()
    stress_bytes = (FIXTURES_DIR / "ed_horizonte_auditoria_casos.dxf").read_bytes()
    client.post(
        f"/api/v1/revisions/{rev2['id']}/files",
        headers=headers_a,
        files={"file": ("ed_horizonte_auditoria_casos.dxf", stress_bytes, "application/dxf")},
        data={"run_sync": "true"},
    )
    ws_r1 = client.get(f"/api/v1/revisions/{rev2['id']}/workspace", headers=headers_a).json()
    assert ws_r1["summary"]["open_findings_critical"] >= 3
    assert ws_r1["summary"]["elements_excluded_duplicates"] == 1

    blocked_el = next(e for e in ws_r1["elements"] if e["validation_status"] == "CRITICAL_BLOCKED")
    blocked_try = client.post(f"/api/v1/elements/{blocked_el['id']}/validate", headers=headers_a)
    assert blocked_try.status_code == 409


def test_multitenant_isolation_and_rbac_enforcement(isolated_env):
    client, _, _ = isolated_env

    # Register Company A
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Admin A",
            "email": "admin-a@companya.com",
            "password": "PasswordA123!",
            "company_name": "Empresa Alpha",
        },
    ).json()
    headers_a = _auth_headers(reg_a["access_token"], reg_a["user"]["active_company_id"])

    # Register Company B
    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Admin B",
            "email": "admin-b@companyb.com",
            "password": "PasswordB123!",
            "company_name": "Empresa Beta",
        },
    ).json()
    headers_b = _auth_headers(reg_b["access_token"], reg_b["user"]["active_company_id"])

    # Company A creates a Work and Project
    work_a = client.post("/api/v1/works", headers=headers_a, json={"code": "A-01", "name": "Obra Alpha"}).json()
    proj_a = client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"work_id": work_a["id"], "code": "PA-01", "name": "Projeto Confidencial Alpha"},
    ).json()

    # Cross-tenant isolation: Company B cannot read Company A's project or forge X-Company-Id
    assert client.get(f"/api/v1/projects/{proj_a['id']}", headers=headers_b).status_code == 404
    forged_headers = _auth_headers(reg_b["access_token"], reg_a["user"]["active_company_id"])
    assert client.get("/api/v1/projects", headers=forged_headers).status_code == 403

    # RBAC: Company A adds a VIEWER user
    add_viewer = client.post(
        "/api/v1/companies/members",
        headers=headers_a,
        json={
            "full_name": "Visualizador Alpha",
            "email": "viewer@companya.com",
            "password": "ViewerPass123!",
            "role": "VIEWER",
        },
    )
    assert add_viewer.status_code == 201

    login_viewer = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@companya.com", "password": "ViewerPass123!"},
    ).json()
    viewer_headers = _auth_headers(login_viewer["access_token"], reg_a["user"]["active_company_id"])

    # Viewer CAN read projects & dashboard
    assert client.get("/api/v1/projects", headers=viewer_headers).status_code == 200
    assert client.get("/api/v1/dashboard/summary", headers=viewer_headers).status_code == 200

    # Viewer CANNOT create works, upload files, edit elements, or export Excel
    assert client.post("/api/v1/works", headers=viewer_headers, json={"code": "X", "name": "Denied"}).status_code == 403
    rev_a_id = proj_a["revisions"][0]["id"]
    assert client.post(f"/api/v1/revisions/{rev_a_id}/exports/excel", headers=viewer_headers).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=viewer_headers).status_code == 403
