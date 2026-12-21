import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  Download,
  FileSpreadsheet,
  Layers,
  Plus,
  Table2,
  UploadCloud,
} from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { StatusBadge } from '../components/common/StatusBadge';
import { CadTechnicalViewer } from '../components/viewer/CadTechnicalViewer';
import { QuantitiesTable } from '../components/quantities/QuantitiesTable';
import { ElementEditModal } from '../components/quantities/ElementEditModal';
import { ImportCenterPanel } from '../components/import/ImportCenterPanel';
import { AuditPendenciesPanel } from '../components/audit/AuditPendenciesPanel';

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

      const cadFiles = (ws.files || []).filter((f) => ['DXF', 'DWG'].includes(f.file_format));
      if (cadFiles.length > 0 && (!selectedFileId || !cadFiles.some((f) => f.id === selectedFileId))) {
        setSelectedFileId(cadFiles[0].id);
      } else if (cadFiles.length === 0) {
        setSelectedFileId(null);
        setViewerData(null);
        setActiveTab('import');
      }
    } catch (err) {
      setError(err.message);
    }
  }, [projectId, revisionId, selectedFileId]);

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
    const nextIdx = (projectMeta?.revisions?.length || 0);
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
      setNotice(`Planilha Enterprise '${art.filename}' gerada (SHA-256: ${art.sha256_hash.slice(0, 12)}…) e baixada.`);
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting(false);
    }
  };

  if (!workspace) {
    return (
      <div className="py-20 text-center text-sm text-silver-400">
        {error ? <span className="text-rose-400">{error}</span> : 'Carregando ambiente técnico da revisão...'}
      </div>
    );
  }

  const s = workspace.summary;
  const tabs = [
    { id: 'viewer', label: 'Visualizador Técnico', icon: Layers, badge: workspace.files.length },
    { id: 'quantities', label: 'Central de Quantitativos', icon: Table2, badge: s.elements_active },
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
      {/* Header Bar */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <button
            onClick={onBack}
            className="text-xs text-silver-400 hover:text-white flex items-center gap-1 mb-1.5"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Voltar para Obras & Projetos
          </button>
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="font-mono text-xs px-2 py-0.5 rounded bg-techblue-500/15 border border-techblue-500/40 text-techblue-400">
              {workspace.project?.code}
            </span>
            <h1 className="text-xl font-semibold text-white">{workspace.project?.name}</h1>
            <StatusBadge value={workspace.revision.status} />
          </div>
          <div className="text-xs text-silver-400 mt-1">
            Obra: {workspace.work?.name} • Norma: {workspace.project?.design_standard}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Revision Switcher */}
          <select
            value={revisionId}
            onChange={(e) => onChangeRevision(e.target.value)}
            className="px-3 py-2 rounded-lg bg-graphite-900 border border-graphite-700 text-xs font-mono text-white"
          >
            {(projectMeta?.revisions || []).map((r) => (
              <option key={r.id} value={r.id}>
                Revisão {r.revision_code} ({r.status})
              </option>
            ))}
          </select>

          {canWriteProj && (
            <>
              <button
                onClick={handleCreateNewRevision}
                className="px-3 py-2 rounded-lg bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-xs text-silver-200 flex items-center gap-1"
              >
                <Plus className="h-3.5 w-3.5" /> Revisão
              </button>
              <button
                onClick={() => setShowFloorForm((v) => !v)}
                className="px-3 py-2 rounded-lg bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-xs text-silver-200 flex items-center gap-1"
              >
                <Plus className="h-3.5 w-3.5" /> Pavimento
              </button>
            </>
          )}

          {canExport && (
            <button
              onClick={handleExportExcel}
              disabled={exporting}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5"
            >
              {exporting ? <Download className="h-3.5 w-3.5 animate-bounce" /> : <FileSpreadsheet className="h-4 w-4" />}
              {exporting ? 'Gerando Excel...' : 'Exportar Excel Enterprise'}
            </button>
          )}
        </div>
      </div>

      {/* Inline New Floor Form */}
      {showFloorForm && (
        <form
          onSubmit={handleAddFloor}
          className="rounded-xl border border-techblue-500/40 bg-graphite-900 p-4 flex flex-wrap items-center gap-3 text-xs"
        >
          <span className="font-semibold text-white">Novo Pavimento:</span>
          <input
            required
            value={floorName}
            onChange={(e) => setFloorName(e.target.value)}
            placeholder="Ex.: Pavimento Tipo 01"
            className="px-3 py-1.5 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
          />
          <input
            type="number"
            step="0.01"
            value={floorHeight}
            onChange={(e) => setFloorHeight(e.target.value)}
            placeholder="Pé-direito (m)"
            className="w-32 px-3 py-1.5 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
          />
          <button
            type="submit"
            className="px-4 py-1.5 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white font-semibold"
          >
            Adicionar
          </button>
          <button
            type="button"
            onClick={() => setShowFloorForm(false)}
            className="px-3 py-1.5 rounded-lg bg-graphite-850 text-silver-400"
          >
            Fechar
          </button>
        </form>
      )}

      {/* Alerts */}
      {notice && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
          {notice}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Real-Time Engineering KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <MiniKpi
          label="Elementos Ativos"
          value={s.elements_active}
          sub={
            (s.by_type || [])
              .map((t) => `${t.elements_count}${t.element_type[0]}`)
              .join(' • ') || `${s.elements_validated} validado(s)`
          }
        />
        <MiniKpi
          label="Concreto Total"
          value={`${s.concrete_volume_m3.toFixed(4)} m³`}
          sub="Sem dupla contagem"
          highlight
        />
        <MiniKpi label="Fôrmas Totais" value={`${s.formwork_area_m2.toFixed(2)} m²`} sub="Critérios congelados" />
        <MiniKpi label="Aço (NBR 7480)" value={`${s.steel_weight_kg.toFixed(2)} kg`} sub="Detalhado/Informado" />
        <MiniKpi
          label="Pendências Críticas"
          value={s.open_findings_critical}
          sub={`${s.open_findings_total} ocorrência(s) aberta(s)`}
          danger={s.open_findings_critical > 0}
        />
      </div>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-graphite-700/80 pb-2">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`px-3.5 py-2 rounded-lg text-xs font-medium flex items-center gap-2 transition-colors ${
                active
                  ? 'bg-techblue-500/20 text-white border border-techblue-500/50'
                  : 'text-silver-400 hover:text-white hover:bg-graphite-900 border border-transparent'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
              {tab.badge !== null && tab.badge !== undefined && (
                <span
                  className={`px-1.5 py-0.5 rounded font-mono text-[10px] ${
                    tab.danger
                      ? 'bg-rose-500/25 text-rose-300'
                      : 'bg-graphite-850 text-silver-300'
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
          files={workspace.files.filter((f) => ['DXF', 'DWG'].includes(f.file_format))}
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

      {activeTab === 'quantities' && (
        <QuantitiesTable
          elements={workspace.elements}
          summaryByFloor={s.by_floor}
          summaryByType={s.by_type}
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
          findings={workspace.audit_findings}
          canResolve={canResolve}
          onResolveFinding={handleResolveFinding}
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

function MiniKpi({ label, value, sub, highlight = false, danger = false }) {
  return (
    <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 px-4 py-3">
      <div className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold">{label}</div>
      <div
        className={`mt-1 text-lg font-mono font-semibold tabular-nums ${
          danger ? 'text-rose-400' : highlight ? 'text-techblue-400' : 'text-white'
        }`}
      >
        {value}
      </div>
      <div className="text-[11px] text-silver-500 mt-0.5">{sub}</div>
    </div>
  );
}
