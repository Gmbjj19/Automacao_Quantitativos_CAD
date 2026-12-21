import React, { useState } from 'react';
import {
  Activity,
  CheckCircle2,
  FileCode2,
  Layers,
  RefreshCw,
  ShieldCheck,
  UploadCloud,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { StatusBadge } from '../common/StatusBadge';

export function ImportCenterPanel({
  revisionId,
  floors,
  defaultProjectHeight,
  files,
  jobs,
  canUpload,
  onUploadCompleted,
}) {
  const [selectedFile, setSelectedFile] = useState(null);
  const [floorId, setFloorId] = useState(floors?.[0]?.id || '');
  const [unitOverride, setUnitOverride] = useState('');
  const [scaleOverride, setScaleOverride] = useState('1.0');
  const [heightOverride, setHeightOverride] = useState(defaultProjectHeight ? String(defaultProjectHeight) : '');
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [activeJob, setActiveJob] = useState(null);
  const [error, setError] = useState('');

  const pollJobUntilDone = async (jobId) => {
    for (let attempt = 0; attempt < 180; attempt += 1) {
      const statusData = await api.getJob(jobId);
      setActiveJob(statusData);
      if (['COMPLETED', 'COMPLETED_WITH_WARNINGS', 'FAILED'].includes(statusData.status)) {
        return statusData;
      }
      await new Promise((r) => setTimeout(r, 800));
    }
    return null;
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!selectedFile) return;
    setError('');
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('file', selectedFile);
      if (floorId) fd.append('floor_id', floorId);
      if (unitOverride) fd.append('unit_override', unitOverride);
      if (scaleOverride && Number(scaleOverride) > 0) fd.append('scale_override', scaleOverride);
      if (heightOverride && Number(heightOverride) > 0) fd.append('default_height_m', heightOverride);

      const res = await api.uploadRevisionFile(revisionId, fd);
      setActiveJob(res.job);
      if (res.job?.id && ['QUEUED', 'RUNNING'].includes(res.job.status)) {
        await pollJobUntilDone(res.job.id);
      }
      setSelectedFile(null);
      await onUploadCompleted(res.file?.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleReprocess = async (fileItem) => {
    setError('');
    setUploading(true);
    try {
      const fd = new FormData();
      if (unitOverride) fd.append('unit_override', unitOverride);
      if (scaleOverride && Number(scaleOverride) > 0) fd.append('scale_override', scaleOverride);
      if (heightOverride && Number(heightOverride) > 0) fd.append('default_height_m', heightOverride);
      const job = await api.reprocessFile(fileItem.id, fd);
      setActiveJob(job);
      await pollJobUntilDone(job.id);
      await onUploadCompleted(fileItem.id);
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Upload Dropzone Card */}
      <form onSubmit={handleUpload} className="sqi-card relative overflow-hidden p-5 sm:p-6 space-y-5">
        <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-techblue-500 via-cyan-400 to-transparent" />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="h-9 w-9 rounded-xl bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-300">
              <UploadCloud className="h-[18px] w-[18px]" />
            </span>
            <div>
              <h3 className="text-sm font-display font-bold text-white">Central de Importação Inteligente</h3>
              <p className="text-xs text-silver-400 mt-0.5">
                Pipeline geométrico ativo para <span className="font-mono text-techblue-300">.DXF</span>,{' '}
                <span className="font-mono text-techblue-300">.DWG</span>,{' '}
                <span className="font-mono text-emerald-300">.IFC (BIM 3D)</span> e{' '}
                <span className="font-mono text-amber-300">.PDF (Vetorial)</span> + cofre SHA-256 para{' '}
                <span className="font-mono text-silver-300">.PNG, .JPG</span>.
              </p>
            </div>
          </div>
        </div>

        {/* Interactive Blueprint Dropzone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const f = e.dataTransfer.files?.[0];
            if (f) setSelectedFile(f);
          }}
          className={`rounded-2xl border-2 border-dashed p-8 text-center transition-all ${
            dragOver
              ? 'border-techblue-400 bg-techblue-500/[0.12] blueprint-ambient shadow-glow'
              : selectedFile
              ? 'border-techblue-400/50 bg-techblue-500/[0.06]'
              : 'border-white/[0.12] bg-graphite-950/75 hover:border-techblue-400/40 hover:bg-graphite-950'
          }`}
        >
          <div className="h-12 w-12 rounded-2xl bg-techblue-500/15 border border-techblue-400/30 text-techblue-300 flex items-center justify-center mx-auto mb-3">
            <UploadCloud className="h-6 w-6" />
          </div>

          {selectedFile ? (
            <div className="inline-flex items-center gap-2.5 px-4 py-2 rounded-xl bg-graphite-900 border border-techblue-400/35 text-xs font-mono text-techblue-200">
              <FileCode2 className="h-4 w-4 text-techblue-400 shrink-0" />
              <span>
                {selectedFile.name}{' '}
                <span className="text-silver-400">({(selectedFile.size / 1024).toFixed(1)} KB)</span>
              </span>
              <button
                type="button"
                onClick={() => setSelectedFile(null)}
                className="text-silver-400 hover:text-white ml-1"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <div className="text-sm font-medium text-silver-100">
              Arraste sua prancha <span className="font-mono text-techblue-300">.DXF</span>,{' '}
              <span className="font-mono text-techblue-300">.DWG</span>, modelo{' '}
              <span className="font-mono text-emerald-300">.IFC</span> ou{' '}
              <span className="font-mono text-amber-300">.PDF vetorial</span> aqui
            </div>
          )}

          <div className="mt-3">
            <label className="sqi-btn-ghost text-xs cursor-pointer">
              Escolher Arquivo Técnico
              <input
                type="file"
                accept=".dxf,.pdf,.ifc,.png,.jpg,.jpeg,.dwg"
                className="hidden"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              />
            </label>
          </div>
        </div>

        {/* Parameters Row */}
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Pavimento de Referência</label>
            <select value={floorId} onChange={(e) => setFloorId(e.target.value)} className="sqi-input">
              <option value="">Sem pavimento específico</option>
              {(floors || []).map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} {f.ceiling_height_m ? `(H=${f.ceiling_height_m}m)` : ''}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Unidade CAD (Opcional)</label>
            <select value={unitOverride} onChange={(e) => setUnitOverride(e.target.value)} className="sqi-input">
              <option value="">Automático ($INSUNITS)</option>
              <option value="mm">Milímetros (mm)</option>
              <option value="cm">Centímetros (cm)</option>
              <option value="m">Metros (m)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Fator de Escala</label>
            <input
              type="number"
              step="0.01"
              value={scaleOverride}
              onChange={(e) => setScaleOverride(e.target.value)}
              className="sqi-input font-mono"
            />
          </div>
          <div>
            <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Pé-Direito Padrão (m)</label>
            <input
              type="number"
              step="0.01"
              placeholder="Ex.: 3.00"
              value={heightOverride}
              onChange={(e) => setHeightOverride(e.target.value)}
              className="sqi-input font-mono"
            />
          </div>
        </div>

        {error && (
          <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-center justify-between gap-3">
            <span>{error}</span>
            <button type="button" onClick={() => setError('')} className="text-rose-300 hover:text-white">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <div className="flex items-center justify-end pt-1">
          <button
            type="submit"
            disabled={!selectedFile || uploading || !canUpload}
            className="sqi-btn-primary text-xs px-5"
          >
            <FileCode2 className="h-4 w-4" />
            {uploading ? 'Processando Pipeline Geométrico...' : 'Importar e Processar Prancha'}
          </button>
        </div>
      </form>

      {/* Active Async Job Tracker */}
      {activeJob && (
        <div className="sqi-card border-techblue-400/35 p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-white flex items-center gap-2">
              <Activity className="h-4 w-4 text-techblue-400" />
              Job Assíncrono — Etapa:{' '}
              <span className="font-mono text-techblue-300">{activeJob.current_stage}</span>
            </div>
            <div className="flex items-center gap-2.5">
              <span className="font-mono text-xs text-techblue-300 font-semibold tabular-nums">
                {activeJob.progress_pct || 0}%
              </span>
              <StatusBadge value={activeJob.status} />
            </div>
          </div>
          <div className="w-full h-2 rounded-full bg-graphite-950 border border-white/[0.06] overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-techblue-500 via-techblue-400 to-emerald-400 transition-all duration-300"
              style={{ width: `${activeJob.progress_pct || 0}%` }}
            />
          </div>
          <div className="rounded-xl bg-graphite-950/90 border border-white/[0.06] p-3 space-y-1 max-h-36 overflow-y-auto">
            {(activeJob.stage_logs || []).map((log, i) => (
              <div key={i} className="text-[11px] font-mono text-silver-400">
                <span className="text-techblue-400">[{log.progress_pct}%]</span> {log.stage}:{' '}
                <span className="text-silver-200">{log.message}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Versioned File History & Pre-Flight Report */}
      <div className="sqi-card overflow-hidden">
        <div className="px-5 py-4 border-b border-white/[0.06] flex items-center justify-between">
          <h3 className="text-sm font-display font-semibold text-white flex items-center gap-2.5">
            <span className="h-7 w-7 rounded-lg bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-300">
              <ShieldCheck className="h-3.5 w-3.5" />
            </span>
            Histórico de Importações & Pré-Voo Técnico
          </h3>
          <span className="text-[11px] font-mono text-silver-400 px-2 py-0.5 rounded-md bg-white/[0.03] border border-white/[0.06]">
            {files.length} arquivo(s)
          </span>
        </div>

        {files.length === 0 ? (
          <div className="p-8 text-center text-xs text-silver-500">
            Nenhum arquivo importado nesta revisão.
          </div>
        ) : (
          <div className="divide-y divide-white/[0.05]">
            {files.map((pf) => {
              const pfReport = pf.preflight_report || {};
              return (
                <div
                  key={pf.id}
                  className="p-5 flex flex-wrap items-start justify-between gap-4 text-xs hover:bg-white/[0.02] transition-colors"
                >
                  <div className="space-y-2.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-white">{pf.original_filename}</span>
                      <span className="px-2 py-0.5 rounded-full bg-white/[0.05] border border-white/[0.09] font-mono text-[10px] text-silver-300">
                        v{pf.version_number}
                      </span>
                      <StatusBadge value={pf.status} />
                    </div>

                    {/* Engineering Pre-flight Metadata Pills */}
                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                      <MetaPill label="Formato" value={pf.file_format} />
                      <MetaPill label="Unidade" value={pf.effective_unit || pf.detected_unit || '-'} />
                      <MetaPill label="Escala" value={pf.detected_scale || 1} />
                      {(pfReport.cad_profile || pfReport.cad_convention) && (
                        <MetaPill
                          label="Perfil CAD"
                          value={pfReport.cad_profile || pfReport.cad_convention}
                          accent
                        />
                      )}
                      {pfReport.custom_layer_mapping_active && (
                        <MetaPill label="Template" value="Layers da Organização" accent />
                      )}
                      {pfReport.reader_mode && (
                        <MetaPill
                          label="Leitor"
                          value={
                            pfReport.reader_mode === 'FAST_STREAMING_ASCII'
                              ? 'Fast Stream v2'
                              : pfReport.reader_mode === 'IFCOPENSHELL_BIM_3D'
                              ? 'IfcOpenShell BIM 3D'
                              : pfReport.reader_mode === 'PYMUPDF_VECTOR_IR'
                              ? 'PyMuPDF Vetorial'
                              : pfReport.reader_mode === 'PYMUPDF_RASTER_SCAN'
                              ? 'PDF Raster (Scan)'
                              : 'ezdxf Full'
                          }
                          accent
                        />
                      )}
                      {pfReport.storeys_count > 0 && (
                        <MetaPill label="Pavimentos BIM" value={`${pfReport.storeys_count} nível(is)`} accent />
                      )}
                      {pfReport.pdf_scale_denominator && (
                        <MetaPill label="Escala PDF" value={`1:${Math.round(pfReport.pdf_scale_denominator)}`} accent />
                      )}
                      {pfReport.detail_regions_excluded_count > 0 && (
                        <MetaPill
                          label="Cortes/Detalhes Isolados"
                          value={`${pfReport.detail_regions_excluded_count} região(ões)`}
                        />
                      )}
                      {pfReport.detected_floor_elevation_m !== undefined &&
                        pfReport.detected_floor_elevation_m !== null && (
                          <MetaPill label="Cota Nível" value={`${pfReport.detected_floor_elevation_m} m`} accent />
                        )}
                      <MetaPill label="Pavimento" value={pf.floor_name || 'N/A'} />
                      <MetaPill label="SHA-256" value={`${pf.sha256_hash.slice(0, 12)}…`} />
                    </div>

                    {pfReport.checks && (
                      <div className="flex flex-wrap gap-1.5">
                        {Object.entries(pfReport.checks).map(([k, v]) => (
                          <span
                            key={k}
                            className={`px-2 py-0.5 rounded-full text-[10px] font-mono border ${
                              v === 'PASS'
                                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                                : v === 'FAIL'
                                ? 'bg-rose-500/10 border-rose-500/30 text-rose-300'
                                : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                            }`}
                          >
                            {k}: {v}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  {canUpload && ['DXF', 'DWG', 'IFC', 'PDF'].includes(pf.file_format) && (
                    <button
                      onClick={() => handleReprocess(pf)}
                      disabled={uploading}
                      className="sqi-btn-ghost text-xs py-1.5 shrink-0"
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${uploading ? 'animate-spin' : ''}`} />
                      Reprocessar
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Recent Jobs Table */}
      {jobs?.length > 0 && (
        <div className="sqi-card overflow-hidden">
          <div className="px-5 py-3.5 border-b border-white/[0.06] flex items-center gap-2 text-xs font-display font-semibold text-white">
            <Layers className="h-3.5 w-3.5 text-techblue-400" />
            Jobs Executados nesta Revisão
          </div>
          <div className="divide-y divide-white/[0.05] text-xs">
            {jobs.slice(0, 6).map((j) => {
              const rs = j.result_summary || {};
              const activeCount = rs.elements_active ?? rs.pillars_active;
              return (
                <div
                  key={j.id}
                  className="px-5 py-3 flex items-center justify-between gap-3 hover:bg-white/[0.02] transition-colors"
                >
                  <div className="font-mono text-[11px] text-silver-300 flex flex-wrap items-center gap-2">
                    <span className="px-2 py-0.5 rounded bg-white/[0.05] text-white">{j.current_stage}</span>
                    <span className="text-techblue-300 tabular-nums">{j.progress_pct}%</span>
                    {activeCount !== undefined && (
                      <span className="text-silver-400">
                        • {activeCount} elem. ativos
                        {rs.concrete_volume_m3 !== undefined && ` • ${Number(rs.concrete_volume_m3).toFixed(2)} m³`}
                      </span>
                    )}
                  </div>
                  <StatusBadge value={j.status} />
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

function MetaPill({ label, value, accent = false }) {
  return (
    <span
      className={`px-2 py-0.5 rounded-lg border ${
        accent
          ? 'bg-techblue-500/10 border-techblue-400/25 text-techblue-200'
          : 'bg-graphite-950/80 border-white/[0.07] text-silver-300'
      }`}
    >
      <span className="text-silver-500">{label}: </span>
      {value}
    </span>
  );
}
