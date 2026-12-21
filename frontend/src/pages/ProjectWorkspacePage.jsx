import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  Boxes,
  Building2,
  CheckCircle2,
  Cuboid,
  Download,
  FileSpreadsheet,
  FileText,
  GitCompareArrows,
  Layers,
  Plus,
  Ruler,
  Table2,
  UploadCloud,
  Wrench,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { StatusBadge } from '../components/common/StatusBadge';
import { CadTechnicalViewer } from '../components/viewer/CadTechnicalViewer';
import { QuantitiesTable } from '../components/quantities/QuantitiesTable';
import { ElementEditModal } from '../components/quantities/ElementEditModal';
import { ImportCenterPanel } from '../components/import/ImportCenterPanel';
import { AuditPendenciesPanel } from '../components/audit/AuditPendenciesPanel';
import { VerticalContinuityPanel } from '../components/continuity/VerticalContinuityPanel';
import { RevisionComparePanel } from '../components/revisions/RevisionComparePanel';

const DIST_META = {
  PILLAR: { label: 'Pilares', bar: 'bg-techblue-400', dot: 'bg-techblue-400', text: 'text-techblue-300' },
  BEAM: { label: 'Vigas', bar: 'bg-emerald-400', dot: 'bg-emerald-400', text: 'text-emerald-300' },
  SLAB: { label: 'Lajes', bar: 'bg-indigo-400', dot: 'bg-indigo-400', text: 'text-indigo-300' },
  RAMP: { label: 'Lajes Rampa', bar: 'bg-amber-400', dot: 'bg-amber-400', text: 'text-amber-300' },
  FOUNDATION: { label: 'Fundações', bar: 'bg-teal-400', dot: 'bg-teal-400', text: 'text-teal-300' },
};

export function ProjectWorkspacePage({ projectId, revisionId, onBack, onChangeRevision }) {
  const { hasPermission } = useAuth();
  const canUpload = hasPermission('files:upload');
  const canEdit = hasPermission('elements:write');
  const canValidate = hasPermission('elements:validate');
  const canResolve = hasPermission('audit:resolve');
  const canExport = hasPermission('exports:generate');
  const canWriteProj = hasPermission('projects:write');

  const [projectMeta, setProjectMeta] = useState(null);
  const [workspace, setWorkspace] = useState(null);
  const [activeTab, setActiveTab] = useState('viewer');
  const [selectedFileId, setSelectedFileId] = useState(null);
  const [viewerData, setViewerData] = useState(null);
  const [selectedElementId, setSelectedElementId] = useState(null);
  const [editingElement, setEditingElement] = useState(null);
  const [validatingId, setValidatingId] = useState(null);
  const [exporting, setExporting] = useState(false);
  const [exportingPdf, setExportingPdf] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  // Quick Floor creation inline
  const [showFloorForm, setShowFloorForm] = useState(false);
  const [floorName, setFloorName] = useState('');
  const [floorHeight, setFloorHeight] = useState('3.00');

  const loadWorkspace = useCallback(async () => {
    setError('');
    try {
      const [proj, ws] = await Promise.all([
        api.getProject(projectId),
        api.getRevisionWorkspace(revisionId),
      ]);
      setProjectMeta(proj);
      setWorkspace(ws);

      const cadFiles = (ws.files || []).filter((f) => ['DXF', 'DWG', 'IFC', 'PDF'].includes(f.file_format));
      if (cadFiles.length > 0) {
        setSelectedFileId((prev) => (prev && cadFiles.some((f) => f.id === prev) ? prev : cadFiles[0].id));
      } else {
        setSelectedFileId(null);
        setViewerData(null);
        setActiveTab('import');
      }
    } catch (err) {
      setError(err.message);
    }
  }, [projectId, revisionId]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  useEffect(() => {
    if (!selectedFileId) {
      setViewerData(null);
      return;
    }
    api
      .getViewerGeometry(selectedFileId)
      .then(setViewerData)
      .catch((err) => setError(err.message));
  }, [selectedFileId]);

  const handleSaveElement = async (elementId, payload) => {
    await api.updateElement(elementId, payload);
    setNotice('Elemento atualizado e recalculado deterministicamente com registro em auditoria.');
    await loadWorkspace();
  };

  const handleValidateElement = async (elementId) => {
    setValidatingId(elementId);
    setError('');
    setNotice('');
    try {
      await api.validateElement(elementId);
      setNotice('Elemento promovido para status VALIDADO.');
      await loadWorkspace();
    } catch (err) {
      setError(err.message);
    } finally {
      setValidatingId(null);
    }
  };

  const handleResolveFinding = async (findingId, payload) => {
    setError('');
    await api.resolveAuditFinding(findingId, payload);
    setNotice('Pendência de auditoria atualizada.');
    await loadWorkspace();
  };

  const handleAddFloor = async (e) => {
    e.preventDefault();
    setError('');
    try {
      await api.createFloor(projectId, {
        name: floorName,
        sequence_order: (projectMeta?.floors?.length || 0) + 1,
        ceiling_height_m: floorHeight ? Number(floorHeight) : null,
      });
      setFloorName('');
      setShowFloorForm(false);
      setNotice('Pavimento cadastrado com sucesso.');
      await loadWorkspace();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateNewRevision = async () => {
    const nextIdx = projectMeta?.revisions?.length || 0;
    const nextCode = `R${String(nextIdx).padStart(2, '0')}`;
    try {
      const created = await api.createRevision(projectId, {
        revision_code: nextCode,
        description: `Nova revisão técnica ${nextCode}`,
      });
      onChangeRevision(created.id);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleExportExcel = async () => {
    setExporting(true);
    setError('');
    setNotice('');
    try {
      const art = await api.exportRevisionExcel(revisionId);
      const blob = await api.downloadExportBlob(art.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = art.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(
        `Planilha Enterprise '${art.filename}' gerada (SHA-256: ${art.sha256_hash.slice(0, 12)}…) e baixada.`
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting(false);
    }
  };

  const handleExportPdf = async () => {
    setExportingPdf(true);
    setError('');
    setNotice('');
    try {
      const art = await api.exportRevisionPdf(revisionId);
      const blob = await api.downloadExportBlob(art.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = art.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setNotice(
        `Relatório PDF Técnico '${art.filename}' gerado com mini-planta vetorial (SHA-256: ${art.sha256_hash.slice(0, 12)}…) e baixado.`
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setExportingPdf(false);
    }
  };

  if (!workspace) {
    return (
      <div className="space-y-5 animate-pulse">
        {error ? (
          <div className="sqi-card p-5 border-rose-500/30 bg-rose-500/10 text-sm text-rose-200 flex items-center justify-between gap-4">
            <span>{error}</span>
            <button onClick={loadWorkspace} className="sqi-btn-primary text-xs py-1.5 px-3 shrink-0">
              Tentar Novamente
            </button>
          </div>
        ) : (
          <>
            <div className="sqi-card h-24 bg-graphite-900/70" />
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              {Array.from({ length: 5 }).map((_, i) => (
                <div key={i} className="sqi-card h-24 bg-graphite-900/70" />
              ))}
            </div>
            <div className="sqi-card h-[480px] bg-graphite-900/70" />
          </>
        )}
      </div>
    );
  }

  const s = workspace.summary;
  const distTypes = ['PILLAR', 'BEAM', 'SLAB', 'RAMP', 'FOUNDATION']
    .map((key) => {
      const row = (s.by_type || []).find((x) => x.element_type === key);
      const vol = row?.concrete_m3 || 0;
      const pct = s.concrete_volume_m3 > 0 ? (vol / s.concrete_volume_m3) * 100 : 0;
      return { key, vol, pct, count: row?.elements_count || 0 };
    })
    .filter((d) => d.vol > 0);

  const tabs = [
    { id: 'viewer', label: 'Visualizador Técnico', icon: Layers, badge: workspace.files.length },
    { id: 'quantities', label: 'Central de Quantitativos', icon: Table2, badge: s.elements_active },
    { id: 'continuity', label: 'Continuidade 3D', icon: Building2, badge: workspace.project?.floors?.length || null },
    { id: 'compare', label: 'Comparar Revisões', icon: GitCompareArrows, badge: (projectMeta?.revisions?.length || 0) >= 2 ? projectMeta.revisions.length : null },
    { id: 'import', label: 'Central de Importação', icon: UploadCloud, badge: null },
    {
      id: 'audit',
      label: 'Auditoria & Pendências',
      icon: AlertTriangle,
      badge: s.open_findings_total,
      danger: s.open_findings_critical > 0,
    },
  ];

  return (
    <div className="space-y-5">
      {/* Workspace Header Card */}
      <div className="sqi-card relative overflow-hidden p-5">
        <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-techblue-500 via-techblue-400 to-emerald-400 opacity-80" />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <button
              onClick={onBack}
              className="text-xs text-silver-400 hover:text-white inline-flex items-center gap-1.5 mb-2 transition-colors"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Voltar para Obras & Projetos
            </button>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-[11px] font-semibold px-2.5 py-0.5 rounded-lg bg-techblue-500/15 border border-techblue-400/30 text-techblue-300">
                {workspace.project?.code}
              </span>
              <h1 className="text-xl sm:text-2xl font-display font-bold text-white tracking-tight">
                {workspace.project?.name}
              </h1>
              <StatusBadge value={workspace.revision.status} />
            </div>
            <div className="text-xs text-silver-400 mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>
                Obra: <strong className="text-silver-200 font-medium">{workspace.work?.name}</strong>
              </span>
              <span className="text-silver-600">•</span>
              <span>Norma: {workspace.project?.design_standard}</span>
              <span className="text-silver-600">•</span>
              <span className="font-mono">
                {s.elements_validated}/{s.elements_active} validado(s)
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Revision Switcher */}
            <select
              value={revisionId}
              onChange={(e) => onChangeRevision(e.target.value)}
              className="px-3 py-2 rounded-xl bg-graphite-950/90 border border-white/[0.1] text-xs font-mono text-white focus:outline-none focus:border-techblue-400/70"
            >
              {(projectMeta?.revisions || []).map((r) => (
                <option key={r.id} value={r.id}>
                  Revisão {r.revision_code} ({r.status})
                </option>
              ))}
            </select>

            {canWriteProj && (
              <>
                <button onClick={handleCreateNewRevision} className="sqi-btn-ghost text-xs py-2">
                  <Plus className="h-3.5 w-3.5" /> Revisão
                </button>
                <button
                  onClick={() => setShowFloorForm((v) => !v)}
                  className="sqi-btn-ghost text-xs py-2"
                >
                  <Plus className="h-3.5 w-3.5" /> Pavimento
                </button>
              </>
            )}

            {canExport && (
              <>
                <button
                  onClick={handleExportExcel}
                  disabled={exporting}
                  className="inline-flex items-center justify-center gap-2 px-3.5 py-2 rounded-xl bg-gradient-to-b from-emerald-500 to-emerald-600 hover:from-emerald-400 hover:to-emerald-500 disabled:opacity-50 text-white text-xs font-semibold shadow-card transition-all active:scale-[0.99]"
                >
                  {exporting ? (
                    <Download className="h-3.5 w-3.5 animate-bounce" />
                  ) : (
                    <FileSpreadsheet className="h-4 w-4" />
                  )}
                  {exporting ? 'Gerando Excel...' : 'Exportar Excel'}
                </button>
                <button
                  onClick={handleExportPdf}
                  disabled={exportingPdf}
                  className="inline-flex items-center justify-center gap-2 px-3.5 py-2 rounded-xl bg-gradient-to-b from-techblue-500 to-techblue-600 hover:from-techblue-400 hover:to-techblue-500 disabled:opacity-50 text-white text-xs font-semibold shadow-card transition-all active:scale-[0.99]"
                >
                  {exportingPdf ? (
                    <Download className="h-3.5 w-3.5 animate-bounce" />
                  ) : (
                    <FileText className="h-4 w-4" />
                  )}
                  {exportingPdf ? 'Gerando PDF...' : 'Relatório PDF'}
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Inline New Floor Form */}
      {showFloorForm && (
        <form
          onSubmit={handleAddFloor}
          className="sqi-card p-4 flex flex-wrap items-center gap-3 text-xs border-techblue-400/30"
        >
          <span className="font-display font-semibold text-white">Novo Pavimento:</span>
          <input
            required
            value={floorName}
            onChange={(e) => setFloorName(e.target.value)}
            placeholder="Ex.: Pavimento Tipo 01"
            className="sqi-input w-56 py-1.5"
          />
          <input
            type="number"
            step="0.01"
            value={floorHeight}
            onChange={(e) => setFloorHeight(e.target.value)}
            placeholder="Pé-direito (m)"
            className="sqi-input w-36 py-1.5 font-mono"
          />
          <button type="submit" className="sqi-btn-primary text-xs py-1.5">
            Adicionar
          </button>
          <button
            type="button"
            onClick={() => setShowFloorForm(false)}
            className="sqi-btn-ghost text-xs py-1.5"
          >
            Fechar
          </button>
        </form>
      )}

      {/* Alerts */}
      {notice && (
        <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between gap-3">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
            {notice}
          </span>
          <button onClick={() => setNotice('')} className="text-emerald-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
      {error && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-center justify-between gap-3">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-rose-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Real-Time Engineering KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3.5">
        <MiniKpi
          label="Elementos Ativos"
          value={s.elements_active}
          sub={
            (s.by_type || [])
              .map((t) => `${t.elements_count}${t.element_type[0]}`)
              .join(' • ') || `${s.elements_validated} validado(s)`
          }
          icon={Boxes}
          tone="indigo"
        />
        <MiniKpi
          label="Concreto Total"
          value={`${s.concrete_volume_m3.toFixed(4)} m³`}
          sub="Sem dupla contagem"
          icon={Cuboid}
          tone="tech"
        />
        <MiniKpi
          label="Fôrmas Totais"
          value={`${s.formwork_area_m2.toFixed(2)} m²`}
          sub="Critérios congelados"
          icon={Ruler}
          tone="emerald"
        />
        <MiniKpi
          label="Aço (NBR 7480)"
          value={`${s.steel_weight_kg.toFixed(2)} kg`}
          sub="Detalhado/Informado"
          icon={Wrench}
          tone="slate"
        />
        <MiniKpi
          label="Pendências Críticas"
          value={s.open_findings_critical}
          sub={`${s.open_findings_total} ocorrência(s) aberta(s)`}
          icon={AlertTriangle}
          tone={s.open_findings_critical > 0 ? 'rose' : 'emerald'}
        />
      </div>

      {/* Real Structural Concrete Distribution Bar (hidden when total concrete = 0) */}
      {distTypes.length > 0 && (
        <div className="sqi-card px-4 py-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span className="uppercase tracking-widest font-semibold text-silver-400">
              Composição Real do Volume de Concreto
            </span>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono tabular-nums">
              {distTypes.map((d) => {
                const m = DIST_META[d.key];
                return (
                  <span key={d.key} className="inline-flex items-center gap-1.5 text-silver-300">
                    <span className={`h-2 w-2 rounded-full ${m.dot}`} />
                    <span className="font-sans text-silver-400">{m.label}:</span>
                    <span className={`font-semibold ${m.text}`}>{d.vol.toFixed(2)} m³</span>
                    <span className="text-silver-500">({d.pct.toFixed(1)}%)</span>
                  </span>
                );
              })}
            </div>
          </div>
          <div className="h-2.5 w-full rounded-full bg-graphite-950 border border-white/[0.06] overflow-hidden flex gap-0.5 p-0.5">
            {distTypes.map((d) => (
              <div
                key={d.key}
                title={`${DIST_META[d.key].label}: ${d.vol.toFixed(3)} m³ (${d.pct.toFixed(1)}%)`}
                className={`h-full rounded-full transition-all duration-500 ${DIST_META[d.key].bar}`}
                style={{ width: `${Math.max(1.5, d.pct)}%` }}
              />
            ))}
          </div>
        </div>
      )}

      {/* Segmented Glass Navigation Tab Bar */}
      <div className="p-1.5 rounded-2xl bg-graphite-900/90 border border-white/[0.07] inline-flex flex-wrap gap-1 w-full sm:w-auto">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`px-4 py-2 rounded-xl text-xs font-medium flex items-center gap-2 transition-all ${
                active
                  ? 'bg-gradient-to-b from-techblue-500/25 to-techblue-600/15 text-white border border-techblue-400/40 shadow-card'
                  : 'text-silver-400 hover:text-white hover:bg-white/[0.04] border border-transparent'
              }`}
            >
              <Icon className={`h-3.5 w-3.5 ${active ? 'text-techblue-300' : ''}`} />
              {tab.label}
              {tab.badge !== null && tab.badge !== undefined && (
                <span
                  className={`px-1.5 py-0.5 rounded-full font-mono text-[10px] font-semibold tabular-nums ${
                    tab.danger
                      ? 'bg-rose-500/20 text-rose-300 border border-rose-500/35'
                      : active
                      ? 'bg-techblue-500/25 text-techblue-200'
                      : 'bg-white/[0.06] text-silver-300'
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {activeTab === 'viewer' && (
        <CadTechnicalViewer
          files={workspace.files.filter((f) => ['DXF', 'DWG', 'IFC', 'PDF'].includes(f.file_format))}
          selectedFileId={selectedFileId}
          onSelectFile={setSelectedFileId}
          viewerData={viewerData}
          elements={workspace.elements}
          selectedElementId={selectedElementId}
          onSelectElement={setSelectedElementId}
          onEditElement={setEditingElement}
          onValidateElement={handleValidateElement}
          canEdit={canEdit}
          canValidate={canValidate}
          validatingId={validatingId}
        />
      )}

      {activeTab === 'continuity' && (
        <VerticalContinuityPanel
          revisionId={revisionId}
          canEdit={canEdit}
          onHeightsApplied={loadWorkspace}
          onJumpToElement={(elId) => {
            const target = workspace.elements.find((e) => e.id === elId);
            if (target?.origin?.source_file_id) setSelectedFileId(target.origin.source_file_id);
            setSelectedElementId(elId);
            setActiveTab('viewer');
          }}
        />
      )}

      {activeTab === 'compare' && (
        <RevisionComparePanel
          projectId={projectId}
          revisions={projectMeta?.revisions || []}
          currentRevisionId={revisionId}
          canExport={canExport}
          canCreateRevision={canWriteProj}
          onCreateRevision={handleCreateNewRevision}
        />
      )}

      {activeTab === 'quantities' && (
        <QuantitiesTable
          elements={workspace.elements}
          summaryByFloor={s.by_floor}
          summaryByType={s.by_type}
          totalConcreteM3={s.concrete_volume_m3}
          onInspectInViewer={(el) => {
            if (el.origin?.source_file_id) setSelectedFileId(el.origin.source_file_id);
            setSelectedElementId(el.id);
            setActiveTab('viewer');
          }}
          onEditElement={setEditingElement}
          onValidateElement={handleValidateElement}
          canEdit={canEdit}
          canValidate={canValidate}
          validatingId={validatingId}
        />
      )}

      {activeTab === 'import' && (
        <ImportCenterPanel
          revisionId={revisionId}
          floors={workspace.project?.floors || []}
          defaultProjectHeight={workspace.project?.default_floor_height_m}
          files={workspace.files}
          jobs={workspace.jobs}
          canUpload={canUpload}
          onUploadCompleted={async (newFileId) => {
            await loadWorkspace();
            if (newFileId) {
              setSelectedFileId(newFileId);
              setActiveTab('viewer');
            }
          }}
        />
      )}

      {activeTab === 'audit' && (
        <AuditPendenciesPanel
          revisionId={revisionId}
          findings={workspace.audit_findings}
          canResolve={canResolve}
          canEdit={canEdit}
          onResolveFinding={handleResolveFinding}
          onProposalAccepted={loadWorkspace}
          onJumpToElement={(elId) => {
            const target = workspace.elements.find((e) => e.id === elId);
            if (target?.origin?.source_file_id) setSelectedFileId(target.origin.source_file_id);
            setSelectedElementId(elId);
            setActiveTab('viewer');
          }}
        />
      )}

      {editingElement && (
        <ElementEditModal
          element={editingElement}
          floors={workspace.project?.floors || []}
          onClose={() => setEditingElement(null)}
          onSave={handleSaveElement}
        />
      )}
    </div>
  );
}

const MINI_TONES = {
  indigo: {
    bar: 'from-indigo-400 to-transparent',
    icon: 'bg-indigo-500/15 border-indigo-400/25 text-indigo-300',
    val: 'text-white',
  },
  tech: {
    bar: 'from-techblue-400 via-cyan-400 to-transparent',
    icon: 'bg-techblue-500/15 border-techblue-400/30 text-techblue-300',
    val: 'text-techblue-300',
  },
  emerald: {
    bar: 'from-emerald-400 to-transparent',
    icon: 'bg-emerald-500/15 border-emerald-400/25 text-emerald-300',
    val: 'text-emerald-300',
  },
  slate: {
    bar: 'from-slate-400 to-transparent',
    icon: 'bg-white/[0.05] border-white/[0.09] text-silver-300',
    val: 'text-silver-100',
  },
  rose: {
    bar: 'from-rose-500 to-transparent',
    icon: 'bg-rose-500/15 border-rose-400/30 text-rose-300',
    val: 'text-rose-400',
  },
};

function MiniKpi({ label, value, sub, icon: Icon, tone = 'slate' }) {
  const t = MINI_TONES[tone] || MINI_TONES.slate;
  return (
    <div className="sqi-card relative overflow-hidden px-4 py-3.5">
      <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${t.bar} opacity-80`} />
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">{label}</span>
        {Icon && (
          <span className={`h-6 w-6 rounded-lg border flex items-center justify-center shrink-0 ${t.icon}`}>
            <Icon className="h-3.5 w-3.5" />
          </span>
        )}
      </div>
      <div className={`mt-2 text-lg font-mono font-bold tabular-nums leading-none ${t.val}`}>{value}</div>
      <div className="text-[11px] text-silver-500 mt-1.5 truncate">{sub}</div>
    </div>
  );
}
