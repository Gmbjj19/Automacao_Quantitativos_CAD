import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Download,
  FileSpreadsheet,
  GitCompareArrows,
  Plus,
  Search,
} from 'lucide-react';
import { api } from '../../api/client';

const DIFF_BADGE = {
  ADDED: { label: 'ADICIONADO', cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35' },
  REMOVED: { label: 'REMOVIDO', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/35' },
  MODIFIED: { label: 'MODIFICADO', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/35' },
  UNCHANGED: { label: 'INALTERADO', cls: 'bg-white/[0.05] text-silver-400 border-white/[0.08]' },
};

function formatDelta(val, decimals = 3, unit = '') {
  const n = Number(val || 0);
  const sign = n > 0 ? '+' : '';
  return `${sign}${n.toFixed(decimals)}${unit ? ` ${unit}` : ''}`;
}

export function RevisionComparePanel({
  projectId,
  revisions,
  currentRevisionId,
  canExport,
  canCreateRevision,
  onCreateRevision,
}) {
  const revList = revisions || [];
  const defaultBase = useMemo(() => {
    if (revList.length < 2) return revList[0]?.id || '';
    const older = revList.find((r) => r.id !== currentRevisionId);
    return older?.id || revList[revList.length - 1]?.id || '';
  }, [revList, currentRevisionId]);

  const [baseId, setBaseId] = useState(defaultBase);
  const [targetId, setTargetId] = useState(currentRevisionId || revList[0]?.id || '');
  const [diff, setDiff] = useState(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState('');
  const [statusFilter, setStatusFilter] = useState('CHANGED');
  const [search, setSearch] = useState('');

  useEffect(() => {
    if (!baseId && defaultBase) setBaseId(defaultBase);
    if (!targetId && currentRevisionId) setTargetId(currentRevisionId);
  }, [baseId, targetId, defaultBase, currentRevisionId]);

  const runCompare = useCallback(async () => {
    if (!baseId || !targetId || revList.length < 2) return;
    setLoading(true);
    setError('');
    try {
      const res = await api.compareRevisions(projectId, baseId, targetId);
      setDiff(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [projectId, baseId, targetId, revList.length]);

  useEffect(() => {
    runCompare();
  }, [runCompare]);

  const handleExportDiff = async () => {
    if (!baseId || !targetId) return;
    setExporting(true);
    setError('');
    try {
      const art = await api.exportRevisionDiffExcel(projectId, baseId, targetId);
      const blob = await api.downloadExportBlob(art.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = art.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    } finally {
      setExporting(false);
    }
  };

  const filteredItems = useMemo(() => {
    if (!diff?.items) return [];
    return diff.items.filter((it) => {
      if (statusFilter === 'CHANGED' && it.status === 'UNCHANGED') return false;
      if (statusFilter !== 'ALL' && statusFilter !== 'CHANGED' && it.status !== statusFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        return (
          (it.tag || '').toLowerCase().includes(q) ||
          (it.floor_name || '').toLowerCase().includes(q) ||
          (it.element_type || '').toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [diff, statusFilter, search]);

  if (revList.length < 2) {
    return (
      <div className="sqi-card p-10 text-center space-y-4">
        <div className="h-12 w-12 rounded-2xl bg-techblue-500/15 border border-techblue-400/30 text-techblue-300 flex items-center justify-center mx-auto">
          <GitCompareArrows className="h-6 w-6" />
        </div>
        <div>
          <h3 className="text-sm font-display font-bold text-white">
            Comparativo Inter-Revisões (R00 vs R01)
          </h3>
          <p className="text-xs text-silver-400 max-w-md mx-auto mt-1.5 leading-relaxed">
            Este projeto possui apenas 1 revisão cadastrada ({revList[0]?.revision_code || 'R00'}). Crie uma nova revisão técnica (ex.: R01) e importe as pranchas atualizadas para rastrear automaticamente acréscimos, remoções e deltas de concreto, fôrma e aço.
          </p>
        </div>
        {canCreateRevision && onCreateRevision && (
          <button onClick={onCreateRevision} className="sqi-btn-primary text-xs py-2 mx-auto">
            <Plus className="h-3.5 w-3.5" /> Criar Próxima Revisão
          </button>
        )}
      </div>
    );
  }

  const s = diff?.summary;

  return (
    <div className="space-y-5">
      {/* Comparison Selector Bar */}
      <div className="sqi-card relative overflow-hidden p-5">
        <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-amber-400 via-techblue-400 to-emerald-400 opacity-80" />
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <span className="h-9 w-9 rounded-xl bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-300">
              <GitCompareArrows className="h-4 w-4" />
            </span>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-silver-400 font-medium">Base:</span>
              <select
                value={baseId}
                onChange={(e) => setBaseId(e.target.value)}
                className="sqi-input w-44 py-1.5 font-mono text-xs"
              >
                {revList.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.revision_code} ({r.status})
                  </option>
                ))}
              </select>
              <ArrowRight className="h-4 w-4 text-silver-500" />
              <span className="text-silver-400 font-medium">Comparada:</span>
              <select
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                className="sqi-input w-44 py-1.5 font-mono text-xs"
              >
                {revList.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.revision_code} ({r.status})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {canExport && diff && (
            <button
              onClick={handleExportDiff}
              disabled={exporting}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-b from-emerald-500 to-emerald-600 hover:from-emerald-400 hover:to-emerald-500 disabled:opacity-50 text-white text-xs font-semibold shadow-card transition-all"
            >
              {exporting ? <Download className="h-3.5 w-3.5 animate-bounce" /> : <FileSpreadsheet className="h-4 w-4" />}
              {exporting ? 'Gerando Excel Diff...' : 'Exportar Excel Comparativo'}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="sqi-card p-4 border-rose-500/30 bg-rose-500/10 text-xs text-rose-200">{error}</div>
      )}

      {loading && (
        <div className="sqi-card p-8 text-center text-xs text-silver-400 animate-pulse">
          Calculando diferenças determinísticas entre revisões...
        </div>
      )}

      {!loading && s && (
        <>
          {/* Delta KPI Cards */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
            <DeltaCard
              label="Variação de Concreto"
              delta={formatDelta(s.delta_concrete_m3, 3, 'm³')}
              pct={s.delta_concrete_pct}
              sub={`${s.base_concrete_m3.toFixed(2)} → ${s.target_concrete_m3.toFixed(2)} m³`}
              rawDelta={s.delta_concrete_m3}
            />
            <DeltaCard
              label="Variação de Fôrma"
              delta={formatDelta(s.delta_formwork_m2, 2, 'm²')}
              pct={s.delta_formwork_pct}
              sub={`${s.base_formwork_m2.toFixed(2)} → ${s.target_formwork_m2.toFixed(2)} m²`}
              rawDelta={s.delta_formwork_m2}
            />
            <DeltaCard
              label="Variação de Aço"
              delta={formatDelta(s.delta_steel_kg, 1, 'kg')}
              pct={s.delta_steel_pct}
              sub={`${s.base_steel_kg.toFixed(1)} → ${s.target_steel_kg.toFixed(1)} kg`}
              rawDelta={s.delta_steel_kg}
            />
            <div className="sqi-card p-4">
              <div className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">
                Alterações Estruturais
              </div>
              <div className="mt-2 flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  +{s.added_count} novos
                </span>
                <span className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                  ~{s.modified_count} alt.
                </span>
                <span className="px-2 py-0.5 rounded bg-rose-500/15 text-rose-300 border border-rose-500/30">
                  -{s.removed_count} rem.
                </span>
              </div>
              <div className="text-[11px] text-silver-500 mt-1.5 font-mono">
                {s.unchanged_count} elemento(s) inalterado(s)
              </div>
            </div>
          </div>

          {/* Rollup by Element Type */}
          {diff.by_type?.length > 0 && (
            <div className="sqi-card overflow-hidden">
              <div className="px-5 py-3 border-b border-white/[0.06] text-xs font-display font-bold text-white">
                Consolidação de Deltas por Tipologia Estrutural
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-white/[0.06] bg-graphite-950/60 text-[10px] uppercase tracking-wider text-silver-400">
                      <th className="py-2 px-4">Tipologia</th>
                      <th className="py-2 px-4 font-mono text-right">Concreto Base</th>
                      <th className="py-2 px-4 font-mono text-right">Concreto Comp.</th>
                      <th className="py-2 px-4 font-mono text-right">Δ Concreto (m³)</th>
                      <th className="py-2 px-4 font-mono text-right">Δ Fôrma (m²)</th>
                      <th className="py-2 px-4 font-mono text-right">Novos / Alt. / Rem.</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.04]">
                    {diff.by_type.map((row) => (
                      <tr key={row.key} className="hover:bg-white/[0.02]">
                        <td className="py-2.5 px-4 font-mono font-semibold text-white">{row.key}</td>
                        <td className="py-2.5 px-4 font-mono text-right text-silver-300 tabular-nums">
                          {row.base_concrete_m3.toFixed(3)}
                        </td>
                        <td className="py-2.5 px-4 font-mono text-right text-silver-200 tabular-nums">
                          {row.target_concrete_m3.toFixed(3)}
                        </td>
                        <td
                          className={`py-2.5 px-4 font-mono text-right font-semibold tabular-nums ${
                            row.delta_concrete_m3 > 0
                              ? 'text-amber-300'
                              : row.delta_concrete_m3 < 0
                              ? 'text-emerald-300'
                              : 'text-silver-400'
                          }`}
                        >
                          {formatDelta(row.delta_concrete_m3, 3)}
                        </td>
                        <td className="py-2.5 px-4 font-mono text-right text-silver-200 tabular-nums">
                          {formatDelta(row.delta_formwork_m2, 2)}
                        </td>
                        <td className="py-2.5 px-4 font-mono text-right text-silver-400 tabular-nums">
                          +{row.added} / ~{row.modified} / -{row.removed}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Element-by-Element Diff Table */}
          <div className="sqi-card overflow-hidden">
            <div className="px-5 py-3.5 border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-1.5">
                {[
                  { id: 'CHANGED', label: `Alterados (${s.added_count + s.modified_count + s.removed_count})` },
                  { id: 'MODIFIED', label: `Modificados (${s.modified_count})` },
                  { id: 'ADDED', label: `Adicionados (${s.added_count})` },
                  { id: 'REMOVED', label: `Removidos (${s.removed_count})` },
                  { id: 'ALL', label: `Todos (${diff.items.length})` },
                ].map((f) => (
                  <button
                    key={f.id}
                    onClick={() => setStatusFilter(f.id)}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-colors ${
                      statusFilter === f.id
                        ? 'bg-techblue-500/20 text-techblue-200 border border-techblue-400/40'
                        : 'text-silver-400 hover:text-white bg-white/[0.03] border border-white/[0.06]'
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
              <div className="relative">
                <Search className="h-3.5 w-3.5 text-silver-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filtrar tag ou pavimento..."
                  className="sqi-input pl-8 py-1.5 text-xs w-52"
                />
              </div>
            </div>

            {filteredItems.length === 0 ? (
              <div className="p-8 text-center text-xs text-silver-400">
                Nenhuma diferença encontrada para o filtro selecionado.
              </div>
            ) : (
              <div className="overflow-x-auto max-h-[460px]">
                <table className="w-full text-xs text-left">
                  <thead className="sticky top-0 z-10 bg-graphite-950 border-b border-white/[0.07]">
                    <tr className="text-[10px] uppercase tracking-wider text-silver-400">
                      <th className="py-2.5 px-4">Status</th>
                      <th className="py-2.5 px-3">Elemento</th>
                      <th className="py-2.5 px-3">Tipo</th>
                      <th className="py-2.5 px-3">Pavimento</th>
                      <th className="py-2.5 px-3 font-mono">Dimensões ({diff.base_revision.revision_code} → {diff.target_revision.revision_code})</th>
                      <th className="py-2.5 px-3 font-mono text-right">Δ Concreto (m³)</th>
                      <th className="py-2.5 px-4 font-mono text-right">Δ Fôrma (m²)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.04]">
                    {filteredItems.slice(0, 300).map((it, idx) => {
                      const b = DIFF_BADGE[it.status] || DIFF_BADGE.UNCHANGED;
                      return (
                        <tr key={`${it.tag}-${it.floor_name}-${idx}`} className="hover:bg-white/[0.02]">
                          <td className="py-2.5 px-4 whitespace-nowrap">
                            <span className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded border ${b.cls}`}>
                              {b.label}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 font-mono font-bold text-white whitespace-nowrap">{it.tag}</td>
                          <td className="py-2.5 px-3 font-mono text-silver-300">{it.element_type}</td>
                          <td className="py-2.5 px-3 text-silver-300">{it.floor_name}</td>
                          <td className="py-2.5 px-3 font-mono text-[11px] text-silver-300">
                            <span>{it.base_dims}</span>
                            <span className="text-silver-500 mx-1.5">→</span>
                            <span className="text-white">{it.target_dims}</span>
                          </td>
                          <td
                            className={`py-2.5 px-3 font-mono text-right font-semibold tabular-nums ${
                              it.delta_concrete_m3 > 0
                                ? 'text-amber-300'
                                : it.delta_concrete_m3 < 0
                                ? 'text-emerald-300'
                                : 'text-silver-500'
                            }`}
                          >
                            {formatDelta(it.delta_concrete_m3, 4)}
                          </td>
                          <td className="py-2.5 px-4 font-mono text-right text-silver-200 tabular-nums">
                            {formatDelta(it.delta_formwork_m2, 2)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function DeltaCard({ label, delta, pct, sub, rawDelta }) {
  const tone =
    rawDelta > 0.001
      ? 'text-amber-300'
      : rawDelta < -0.001
      ? 'text-emerald-300'
      : 'text-silver-200';
  return (
    <div className="sqi-card p-4">
      <div className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">{label}</div>
      <div className="mt-1.5 flex items-baseline gap-2">
        <span className={`text-lg font-mono font-bold tabular-nums ${tone}`}>{delta}</span>
        {pct !== null && pct !== undefined && (
          <span className="text-[11px] font-mono text-silver-400">
            ({pct > 0 ? '+' : ''}
            {pct.toFixed(1)}%)
          </span>
        )}
      </div>
      <div className="text-[11px] text-silver-500 mt-1 font-mono">{sub}</div>
    </div>
  );
}
