import { base44Adapter } from '../adapters/base44Adapter';

const TOKEN_STORAGE_KEY = 'sqi_access_token';
const COMPANY_STORAGE_KEY = 'sqi_active_company_id';

export function getStoredToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token) {
  if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token);
  else localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export function getStoredCompanyId() {
  return localStorage.getItem(COMPANY_STORAGE_KEY);
}

export function setStoredCompanyId(companyId) {
  if (companyId) localStorage.setItem(COMPANY_STORAGE_KEY, companyId);
  else localStorage.removeItem(COMPANY_STORAGE_KEY);
}

async function request(path, options = {}) {
  const baseUrl = base44Adapter.getEngineBaseUrl();
  const token = getStoredToken();
  const companyId = getStoredCompanyId();

  const headers = new Headers(options.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (companyId && !headers.has('X-Company-Id')) {
    headers.set('X-Company-Id', companyId);
  }
  if (!(options.body instanceof FormData) && !headers.has('Content-Type') && options.body !== undefined) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${baseUrl}/api/v1${path}`, {
    ...options,
    headers,
  });

  if (options.rawResponse) {
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {
        // keep default detail
      }
      throw new Error(detail);
    }
    return res;
  }

  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text.slice(0, 300) };
    }
  }
  if (!res.ok) {
    const detail = data?.detail
      ? typeof data.detail === 'string'
        ? data.detail
        : JSON.stringify(data.detail)
      : `Erro HTTP ${res.status}`;
    const error = new Error(detail);
    error.status = res.status;
    throw error;
  }
  return data;
}

export const api = {
  // Auth & Companies
  register: (payload) => request('/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload) => request('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  me: () => request('/auth/me'),
  listCompanies: () => request('/companies'),
  createCompany: (payload) => request('/companies', { method: 'POST', body: JSON.stringify(payload) }),
  listMembers: () => request('/companies/members'),
  addMember: (payload) => request('/companies/members', { method: 'POST', body: JSON.stringify(payload) }),
  getCriteria: () => request('/companies/criteria'),
  updateCriteria: (rules) => request('/companies/criteria', { method: 'PUT', body: JSON.stringify({ rules }) }),

  // Dashboard
  getDashboardSummary: () => request('/dashboard/summary'),

  // Works & Projects
  listWorks: () => request('/works'),
  createWork: (payload) => request('/works', { method: 'POST', body: JSON.stringify(payload) }),
  listProjects: (workId) => request(`/projects${workId ? `?work_id=${encodeURIComponent(workId)}` : ''}`),
  createProject: (payload) => request('/projects', { method: 'POST', body: JSON.stringify(payload) }),
  getProject: (projectId) => request(`/projects/${projectId}`),
  createFloor: (projectId, payload) =>
    request(`/projects/${projectId}/floors`, { method: 'POST', body: JSON.stringify(payload) }),
  createRevision: (projectId, payload) =>
    request(`/projects/${projectId}/revisions`, { method: 'POST', body: JSON.stringify(payload) }),

  // Files & Async Jobs
  uploadRevisionFile: (revisionId, formData) =>
    request(`/revisions/${revisionId}/files`, { method: 'POST', body: formData }),
  listRevisionFiles: (revisionId) => request(`/revisions/${revisionId}/files`),
  getJob: (jobId) => request(`/jobs/${jobId}`),
  reprocessFile: (fileId, formData) =>
    request(`/files/${fileId}/reprocess`, { method: 'POST', body: formData }),
  getViewerGeometry: (fileId) => request(`/files/${fileId}/viewer-geometry`),
  calibrateRasterFile: (fileId, payload) =>
    request(`/files/${fileId}/calibrate-raster`, { method: 'POST', body: JSON.stringify(payload) }),

  // Workspace, Elements & Audit
  getRevisionWorkspace: (revisionId) => request(`/revisions/${revisionId}/workspace`),
  getVerticalContinuity: (revisionId) => request(`/revisions/${revisionId}/vertical-continuity`),
  applyVerticalDeltaZ: (revisionId) =>
    request(`/revisions/${revisionId}/vertical-continuity/apply-heights`, { method: 'POST' }),
  compareRevisions: (projectId, baseRevId, targetRevId) =>
    request(
      `/projects/${projectId}/revisions/compare?base_revision_id=${encodeURIComponent(baseRevId)}&target_revision_id=${encodeURIComponent(targetRevId)}`
    ),
  exportRevisionDiffExcel: (projectId, baseRevId, targetRevId) =>
    request(
      `/projects/${projectId}/revisions/compare/excel?base_revision_id=${encodeURIComponent(baseRevId)}&target_revision_id=${encodeURIComponent(targetRevId)}`,
      { method: 'POST' }
    ),
  getElementDetail: (elementId) => request(`/elements/${elementId}`),
  updateElement: (elementId, payload) =>
    request(`/elements/${elementId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  validateElement: (elementId) => request(`/elements/${elementId}/validate`, { method: 'POST' }),
  resolveAuditFinding: (findingId, payload) =>
    request(`/audit-findings/${findingId}/resolve`, { method: 'POST', body: JSON.stringify(payload) }),
  analyzePendingWithAI: (revisionId, limit = 12) =>
    request(`/revisions/${revisionId}/ai-assist/analyze?limit=${limit}`, { method: 'POST' }),
  acceptAIProposal: (elementId, payload) =>
    request(`/elements/${elementId}/ai-assist/accept`, { method: 'POST', body: JSON.stringify(payload) }),
  listAuditLogs: (limit = 50) => request(`/audit-logs?limit=${limit}`),

  // Exports
  exportRevisionExcel: (revisionId) => request(`/revisions/${revisionId}/exports/excel`, { method: 'POST' }),
  exportRevisionPdf: (revisionId) => request(`/revisions/${revisionId}/exports/pdf`, { method: 'POST' }),
  listRevisionExports: (revisionId) => request(`/revisions/${revisionId}/exports`),
  downloadExportBlob: async (exportId) => {
    const res = await request(`/exports/${exportId}/download`, { rawResponse: true });
    return res.blob();
  },
};
