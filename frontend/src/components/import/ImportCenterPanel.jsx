import React, { useState } from 'react';
import { CheckCircle2, FileCode2, RefreshCw, UploadCloud } from 'lucide-react';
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
      {/* Upload Dropzone */}
      <form
        onSubmit={handleUpload}
        className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-5 space-y-4"
      >
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-white">Central de Importação Inteligente</h3>
            <p className="text-xs text-silver-400 mt-0.5">
              Formatos aceitos: <span className="font-mono text-techblue-400">.DXF</span> (pipeline completo ativo no MVP),{' '}
              <span className="font-mono text-silver-300">.PDF, .IFC, .PNG, .JPG, .DWG</span> (versionamento SHA-256 + roteamento).
            </p>
          </div>
        </div>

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
          className={`rounded-xl border-2 border-dashed p-7 text-center transition-colors ${
            dragOver
              ? 'border-techblue-400 bg-techblue-500/10'
              : 'border-graphite-700 bg-graphite-950/70 hover:border-graphite-600'
          }`}
        >
          <UploadCloud className="h-8 w-8 text-techblue-400 mx-auto mb-2" />
          <div className="text-sm font-medium text-silver-100">
            {selectedFile ? (
              <span className="font-mono text-techblue-400">
                {selectedFile.name} ({(selectedFile.size / 1024).toFixed(1)} KB)
              </span>
            ) : (
              'Arraste sua prancha estrutural (.DXF) aqui ou selecione do computador'
            )}
          </div>
          <label className="mt-3 inline-block px-4 py-1.5 rounded-lg bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-xs text-silver-200 cursor-pointer">
            Escolher Arquivo Técnico
            <input
              type="file"
              accept=".dxf,.pdf,.ifc,.png,.jpg,.jpeg,.dwg"
              className="hidden"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
            />
          </label>
        </div>

        <div className="grid sm:grid-cols-4 gap-3 text-xs">
          <div>
            <label className="block text-silver-400 mb-1">Pavimento de Referência</label>
            <select
              value={floorId}
              onChange={(e) => setFloorId(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            >
              <option value="">Sem pavimento específico</option>
              {(floors || []).map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name} {f.ceiling_height_m ? `(H=${f.ceiling_height_m}m)` : ''}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-silver-400 mb-1">Unidade CAD (Opcional)</label>
            <select
              value={unitOverride}
              onChange={(e) => setUnitOverride(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            >
              <option value="">Automático ($INSUNITS)</option>
              <option value="mm">Milímetros (mm)</option>
              <option value="cm">Centímetros (cm)</option>
              <option value="m">Metros (m)</option>
            </select>
          </div>
          <div>
            <label className="block text-silver-400 mb-1">Fator de Escala</label>
            <input
              type="number"
              step="0.01"
              value={scaleOverride}
              onChange={(e) => setScaleOverride(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            />
          </div>
          <div>
            <label className="block text-silver-400 mb-1">Pé-Direito Padrão (m)</label>
            <input
              type="number"
              step="0.01"
              placeholder="Ex.: 3.00"
              value={heightOverride}
              onChange={(e) => setHeightOverride(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            />
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {error}
          </div>
        )}

        <div className="flex items-center justify-end">
          <button
            type="submit"
            disabled={!selectedFile || uploading || !canUpload}
            className="px-5 py-2.5 rounded-lg bg-techblue-500 hover:bg-techblue-600 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-2"
          >
            <FileCode2 className="h-4 w-4" />
            {uploading ? 'Processando Pipeline Geométrico...' : 'Importar e Processar Prancha'}
          </button>
        </div>
      </form>

      {/* Active Async Job Tracker */}
      {activeJob && (
        <div className="rounded-xl border border-techblue-500/40 bg-graphite-900 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-xs font-semibold text-white flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-techblue-400" />
              Job Assíncrono — Etapa: <span className="font-mono text-techblue-400">{activeJob.current_stage}</span>
            </div>
            <StatusBadge value={activeJob.status} />
          </div>
          <div className="w-full h-2 rounded-full bg-graphite-950 overflow-hidden">
            <div
              className="h-full bg-techblue-500 transition-all duration-300"
              style={{ width: `${activeJob.progress_pct || 0}%` }}
            />
          </div>
          <div className="space-y-1 max-h-32 overflow-y-auto">
            {(activeJob.stage_logs || []).map((log, i) => (
              <div key={i} className="text-[11px] font-mono text-silver-400">
                [{log.progress_pct}%] {log.stage}: <span className="text-silver-200">{log.message}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Versioned File History & Pre-Flight Report */}
      <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
        <div className="px-5 py-3.5 border-b border-graphite-700/70 flex items-center justify-between">
          <h3 className="text-sm font-semibold text-white">Histórico de Importações & Pré-Voo</h3>
          <span className="text-[11px] font-mono text-silver-500">{files.length} arquivo(s)</span>
        </div>
        {files.length === 0 ? (
          <div className="p-6 text-xs text-silver-500">Nenhum arquivo importado nesta revisão.</div>
        ) : (
          <div className="divide-y divide-graphite-700/60">
            {files.map((pf) => (
              <div key={pf.id} className="p-4 flex flex-wrap items-center justify-between gap-4 text-xs">
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold text-white">{pf.original_filename}</span>
                    <span className="px-1.5 py-0.5 rounded bg-graphite-850 border border-graphite-700 font-mono text-[10px] text-silver-300">
                      v{pf.version_number}
                    </span>
                    <StatusBadge value={pf.status} />
                  </div>
                  <div className="text-[11px] text-silver-400 font-mono flex flex-wrap gap-x-4 gap-y-1">
                    <span>Formato: {pf.file_format}</span>
                    <span>Unidade: {pf.effective_unit || pf.detected_unit || '-'}</span>
                    <span>Escala: {pf.detected_scale || 1}</span>
                    <span>Pavimento: {pf.floor_name || 'N/A'}</span>
                    <span>SHA-256: {pf.sha256_hash.slice(0, 16)}…</span>
                  </div>
                  {pf.preflight_report?.checks && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {Object.entries(pf.preflight_report.checks).map(([k, v]) => (
                        <span
                          key={k}
                          className={`px-2 py-0.5 rounded text-[10px] font-mono border ${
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
                {canUpload && ['DXF', 'DWG'].includes(pf.file_format) && (
                  <button
                    onClick={() => handleReprocess(pf)}
                    disabled={uploading}
                    className="px-3 py-1.5 rounded-lg bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-silver-200 flex items-center gap-1.5"
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Reprocessar
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recent Jobs Table */}
      {jobs?.length > 0 && (
        <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
          <div className="px-5 py-3 border-b border-graphite-700/70 text-xs font-semibold text-silver-300">
            Jobs Executados nesta Revisão
          </div>
          <div className="divide-y divide-graphite-700/50 text-xs">
            {jobs.slice(0, 6).map((j) => (
              <div key={j.id} className="px-5 py-2.5 flex items-center justify-between gap-3">
                <div className="font-mono text-[11px] text-silver-300">
                  {j.current_stage} • {j.progress_pct}%{' '}
                  {j.result_summary?.pillars_active !== undefined &&
                    `• ${j.result_summary.pillars_active} pilares ativos`}
                </div>
                <StatusBadge value={j.status} />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
