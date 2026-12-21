import React, { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Eye } from 'lucide-react';
import { StatusBadge } from '../common/StatusBadge';

export function AuditPendenciesPanel({ findings, onJumpToElement, onResolveFinding, canResolve }) {
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('OPEN');
  const [resolvingId, setResolvingId] = useState(null);
  const [note, setNote] = useState('');
  const [error, setError] = useState('');

  const filtered = useMemo(
    () =>
      findings.filter((f) => {
        if (severityFilter !== 'ALL' && f.severity !== severityFilter) return false;
        if (statusFilter !== 'ALL' && f.status !== statusFilter) return false;
        return true;
      }),
    [findings, severityFilter, statusFilter]
  );

  const handleConfirmResolve = async (findingId, targetStatus) => {
    setError('');
    if (note.trim().length < 4) {
      setError('Informe uma justificativa técnica com ao menos 4 caracteres.');
      return;
    }
    try {
      await onResolveFinding(findingId, { status: targetStatus, resolution_note: note.trim() });
      setResolvingId(null);
      setNote('');
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          {['ALL', 'CRITICAL', 'WARNING', 'PENDING_VALIDATION', 'INFO'].map((sev) => (
            <button
              key={sev}
              onClick={() => setSeverityFilter(sev)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
                severityFilter === sev
                  ? 'bg-techblue-500/20 border-techblue-500/50 text-white'
                  : 'bg-graphite-900 border-graphite-700 text-silver-400 hover:text-white'
              }`}
            >
              {sev === 'ALL' ? 'Todas' : sev}
            </button>
          ))}
        </div>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-1.5 rounded-lg bg-graphite-900 border border-graphite-700 text-xs text-silver-200"
        >
          <option value="OPEN">Abertas</option>
          <option value="RESOLVED">Resolvidas</option>
          <option value="ACKNOWLEDGED">Reconhecidas</option>
          <option value="ALL">Todos os Status</option>
        </select>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-10 text-center">
          <CheckCircle2 className="h-8 w-8 text-emerald-400 mx-auto mb-2" />
          <p className="text-sm font-medium text-silver-200">Nenhuma pendência para o filtro selecionado</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((f) => (
            <div
              key={f.id}
              className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-4 space-y-2.5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <AlertTriangle
                      className={`h-4 w-4 ${
                        f.severity === 'CRITICAL'
                          ? 'text-rose-400'
                          : f.severity === 'WARNING'
                          ? 'text-amber-400'
                          : 'text-techblue-400'
                      }`}
                    />
                    <StatusBadge value={f.severity} />
                    <span className="font-mono text-[11px] text-silver-400">{f.code}</span>
                    {f.element_tag && (
                      <span className="px-2 py-0.5 rounded bg-graphite-850 border border-graphite-700 font-mono text-[11px] text-white">
                        {f.element_tag}
                      </span>
                    )}
                    <StatusBadge value={f.status} />
                  </div>
                  <h4 className="text-sm font-semibold text-white">{f.title}</h4>
                  <p className="text-xs text-silver-400 leading-relaxed">{f.description}</p>
                </div>

                <div className="flex items-center gap-2">
                  {f.element_id && (
                    <button
                      onClick={() => onJumpToElement(f.element_id)}
                      className="px-3 py-1.5 rounded-lg bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-xs text-techblue-400 flex items-center gap-1.5"
                    >
                      <Eye className="h-3.5 w-3.5" /> Ver na Prancha
                    </button>
                  )}
                  {canResolve && f.status === 'OPEN' && resolvingId !== f.id && (
                    <button
                      onClick={() => {
                        setResolvingId(f.id);
                        setNote('');
                        setError('');
                      }}
                      className="px-3 py-1.5 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-xs font-semibold text-white"
                    >
                      Tratar Pendência
                    </button>
                  )}
                </div>
              </div>

              {f.resolution_note && (
                <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/25 text-xs text-emerald-200">
                  <span className="font-semibold">Resolução:</span> {f.resolution_note}
                </div>
              )}

              {resolvingId === f.id && (
                <div className="pt-2 border-t border-graphite-700/70 space-y-2">
                  <textarea
                    rows={2}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Descreva a verificação técnica realizada na prancha/projeto..."
                    className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-xs text-white"
                  />
                  {error && <div className="text-xs text-rose-400">{error}</div>}
                  <div className="flex items-center justify-end gap-2">
                    <button
                      onClick={() => setResolvingId(null)}
                      className="px-3 py-1.5 rounded-lg bg-graphite-850 border border-graphite-700 text-xs text-silver-300"
                    >
                      Cancelar
                    </button>
                    <button
                      onClick={() => handleConfirmResolve(f.id, 'ACKNOWLEDGED')}
                      className="px-3 py-1.5 rounded-lg bg-graphite-800 hover:bg-graphite-700 border border-graphite-600 text-xs text-silver-100"
                    >
                      Reconhecer
                    </button>
                    <button
                      onClick={() => handleConfirmResolve(f.id, 'RESOLVED')}
                      className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                    >
                      Marcar Resolvida
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
