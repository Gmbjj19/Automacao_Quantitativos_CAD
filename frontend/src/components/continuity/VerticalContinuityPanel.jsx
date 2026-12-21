import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpDown,
  Building2,
  CheckCircle2,
  Eye,
  Layers,
  RefreshCw,
  Search,
  Sparkles,
} from 'lucide-react';
import { api } from '../../api/client';

const CONT_STYLE = {
  NASCE: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  SEGUE: 'bg-techblue-500/15 text-techblue-300 border-techblue-500/30',
  MORRE: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
  INDEFINIDO: 'bg-white/[0.05] text-silver-400 border-white/[0.08]',
};

const SEV_STYLE = {
  CRITICAL: 'bg-rose-500/15 text-rose-300 border-rose-500/35',
  WARNING: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
  INFO: 'bg-techblue-500/15 text-techblue-300 border-techblue-500/30',
};

export function VerticalContinuityPanel({
  revisionId,
  canEdit,
  onJumpToElement,
  onHeightsApplied,
}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const [onlyIssues, setOnlyIssues] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await api.getVerticalContinuity(revisionId);
      setData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [revisionId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleApplyDeltaZ = async () => {
    setApplying(true);
    setError('');
    setNotice('');
    try {
      const res = await api.applyVerticalDeltaZ(revisionId);
      setNotice(res.message);
      await loadData();
      if (onHeightsApplied) await onHeightsApplied();
    } catch (err) {
      setError(err.message);
    } finally {
      setApplying(false);
    }
  };

  const filteredShafts = useMemo(() => {
    if (!data?.vertical_columns) return [];
    return data.vertical_columns.filter((sh) => {
      if (onlyIssues && (!sh.issues || sh.issues.length === 0)) return false;
      if (query.trim()) {
        const q = query.trim().toLowerCase();
        return (sh.canonical_tag || '').toLowerCase().includes(q);
      }
      return true;
    });
  }, [data, query, onlyIssues]);

  if (loading) {
    return (
      <div className="sqi-card p-8 text-center text-xs text-silver-400 animate-pulse">
        Analisando continuidade vertical 3D e cotas ΔZ entre pavimentos...
      </div>
    );
  }

  if (error) {
    return (
      <div className="sqi-card p-5 border-rose-500/30 bg-rose-500/10 text-xs text-rose-200">
        {error}
      </div>
    );
  }

  const s = data?.summary || {};
  const floors = data?.floors_ordered || [];
  const findings = data?.findings || [];

  return (
    <div className="space-y-5">
      {/* Header & 1-Click ΔZ Apply */}
      <div className="sqi-card relative overflow-hidden p-5">
        <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-techblue-500 via-indigo-400 to-emerald-400 opacity-80" />
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="h-10 w-10 rounded-xl bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-300">
              <Building2 className="h-5 w-5" />
            </span>
            <div>
              <h3 className="text-sm font-display font-bold text-white">
                Continuidade Vertical 3D Multi-Pavimentos &amp; Auditoria de Prumadas
              </h3>
              <p className="text-xs text-silver-400 mt-0.5">
                Alinha pilares por tag e coordenadas (X, Y) entre pavimentos, calcula pés-direitos ΔZ por cotas de nível e valida coerência NASCE / SEGUE / MORRE.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button onClick={loadData} className="sqi-btn-ghost text-xs py-2">
              <RefreshCw className="h-3.5 w-3.5" /> Reanalisar
            </button>
            {canEdit && s.delta_z_computed_floors > 0 && (
              <button
                onClick={handleApplyDeltaZ}
                disabled={applying}
                className="sqi-btn-primary text-xs py-2"
              >
                <Sparkles className="h-3.5 w-3.5" />
                {applying ? 'Aplicando ΔZ...' : `Aplicar ΔZ Automático (${s.delta_z_computed_floors} pav.)`}
              </button>
            )}
          </div>
        </div>

        {notice && (
          <div className="mt-4 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
            {notice}
          </div>
        )}
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <div className="sqi-card p-4">
          <div className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">Pavimentos Ordenados</div>
          <div className="mt-1.5 text-xl font-mono font-bold text-white tabular-nums">{s.floors_analyzed || 0}</div>
          <div className="text-[11px] text-silver-500 mt-1">
            {s.multi_floor_ready ? 'Análise inter-pavimentos ativa' : 'Importe ≥ 2 pavimentos ou IFC 3D'}
          </div>
        </div>
        <div className="sqi-card p-4">
          <div className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">Prumadas Rastreadas</div>
          <div className="mt-1.5 text-xl font-mono font-bold text-techblue-300 tabular-nums">{s.shafts_tracked || 0}</div>
          <div className="text-[11px] text-silver-500 mt-1">
            {s.shafts_with_issues || 0} com alerta de continuidade
          </div>
        </div>
        <div className="sqi-card p-4">
          <div className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">Pés-Direitos ΔZ</div>
          <div className="mt-1.5 text-xl font-mono font-bold text-emerald-300 tabular-nums">
            {s.delta_z_computed_floors || 0}
          </div>
          <div className="text-[11px] text-silver-500 mt-1">Calculados via Z superior − Z inferior</div>
        </div>
        <div className="sqi-card p-4">
          <div className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold">Alertas Verticais</div>
          <div
            className={`mt-1.5 text-xl font-mono font-bold tabular-nums ${
              s.findings_critical > 0
                ? 'text-rose-400'
                : s.findings_warning > 0
                ? 'text-amber-300'
                : 'text-emerald-300'
            }`}
          >
            {s.findings_total || 0}
          </div>
          <div className="text-[11px] text-silver-500 mt-1">
            {s.findings_critical || 0} crítico(s) • {s.findings_warning || 0} atenção
          </div>
        </div>
      </div>

      {/* Floor Elevation Tower Table */}
      <div className="sqi-card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-white/[0.06] flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-display font-bold text-white">
            <ArrowUpDown className="h-4 w-4 text-techblue-400" />
            Pilha Vertical de Pavimentos &amp; Cotas ΔZ (Base → Topo)
          </div>
          <span className="text-[11px] font-mono text-silver-500">{floors.length} nível(is)</span>
        </div>

        {floors.length === 0 ? (
          <div className="p-8 text-center text-xs text-silver-400">
            Nenhum pavimento com elementos reconhecidos nesta revisão. Importe pranchas DXF/PDF por pavimento ou um modelo BIM .IFC.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-white/[0.06] bg-graphite-950/60 text-[10px] uppercase tracking-wider text-silver-400">
                  <th className="py-2.5 px-4">Nível</th>
                  <th className="py-2.5 px-4">Pavimento / Prancha</th>
                  <th className="py-2.5 px-4 font-mono">Cota Z (m)</th>
                  <th className="py-2.5 px-4 font-mono">ΔZ Calculado</th>
                  <th className="py-2.5 px-4 font-mono">H Atual Pilares</th>
                  <th className="py-2.5 px-4 font-mono text-right">Pilares</th>
                  <th className="py-2.5 px-4 font-mono text-right">Concreto (m³)</th>
                  <th className="py-2.5 px-4 font-mono text-right">Fôrma (m²)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.04]">
                {floors.map((fl) => (
                  <tr key={fl.level_key} className="hover:bg-white/[0.02]">
                    <td className="py-2.5 px-4 font-mono text-silver-400">N{fl.level_index + 1}</td>
                    <td className="py-2.5 px-4 font-medium text-white">
                      {fl.name}
                      {fl.elevation_source === 'CAD_EXTRACTED' && (
                        <span className="ml-2 text-[10px] font-mono px-1.5 py-0.5 rounded bg-techblue-500/15 text-techblue-300 border border-techblue-500/25">
                          Cota CAD
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-silver-200 tabular-nums">
                      {fl.effective_elevation_m !== null && fl.effective_elevation_m !== undefined
                        ? `${fl.effective_elevation_m.toFixed(2)} m`
                        : '—'}
                    </td>
                    <td className="py-2.5 px-4 font-mono tabular-nums">
                      {fl.computed_delta_z_m ? (
                        <span className="text-emerald-300 font-semibold">{fl.computed_delta_z_m.toFixed(2)} m</span>
                      ) : (
                        <span className="text-silver-500">—</span>
                      )}
                    </td>
                    <td className="py-2.5 px-4 font-mono tabular-nums">
                      <span className={fl.height_mismatch ? 'text-amber-300 font-semibold' : 'text-silver-300'}>
                        {fl.median_pillar_height_m
                          ? `${fl.median_pillar_height_m.toFixed(2)} m`
                          : fl.configured_height_m
                          ? `${fl.configured_height_m.toFixed(2)} m`
                          : '—'}
                      </span>
                      {fl.height_mismatch && (
                        <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                          Diverge ΔZ
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-right text-silver-200 tabular-nums">{fl.pillars_count}</td>
                    <td className="py-2.5 px-4 font-mono text-right text-techblue-300 tabular-nums">
                      {fl.concrete_m3.toFixed(3)}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-right text-emerald-300 tabular-nums">
                      {fl.formwork_m2.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Vertical Audit Findings */}
      {findings.length > 0 && (
        <div className="sqi-card p-5 space-y-3">
          <div className="flex items-center gap-2 text-xs font-display font-bold text-white">
            <AlertTriangle className="h-4 w-4 text-amber-400" />
            Ocorrências de Auditoria Vertical 3D ({findings.length})
          </div>
          <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
            {findings.map((f, idx) => (
              <div
                key={`${f.code}-${idx}`}
                className="p-3 rounded-xl bg-graphite-950/75 border border-white/[0.06] flex flex-wrap items-start justify-between gap-3"
              >
                <div className="space-y-1 min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`text-[10px] font-mono font-semibold px-2 py-0.5 rounded-md border ${SEV_STYLE[f.severity] || SEV_STYLE.INFO}`}>
                      {f.severity}
                    </span>
                    <span className="font-mono text-[10px] text-silver-400">{f.code}</span>
                    {f.shaft_tag && (
                      <span className="font-mono text-[11px] font-bold text-techblue-300">{f.shaft_tag}</span>
                    )}
                    <span className="text-xs font-semibold text-white">{f.title}</span>
                  </div>
                  <p className="text-[11px] text-silver-400 leading-relaxed">{f.description}</p>
                </div>
                {f.element_ids?.[0] && onJumpToElement && (
                  <button
                    onClick={() => onJumpToElement(f.element_ids[0])}
                    className="sqi-btn-ghost text-[11px] py-1 px-2.5 shrink-0"
                  >
                    <Eye className="h-3 w-3" /> Inspecionar
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Pillar Shaft Matrix */}
      {floors.length > 0 && (
        <div className="sqi-card overflow-hidden">
          <div className="px-5 py-3.5 border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs font-display font-bold text-white">
              <Layers className="h-4 w-4 text-techblue-400" />
              Matriz de Prumadas de Pilares ({filteredShafts.length} de {data.vertical_columns.length})
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="h-3.5 w-3.5 text-silver-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filtrar pilar (P01...)"
                  className="sqi-input pl-8 py-1.5 text-xs w-44"
                />
              </div>
              <label className="inline-flex items-center gap-1.5 text-xs text-silver-300 cursor-pointer select-none px-2.5 py-1.5 rounded-lg bg-graphite-950/80 border border-white/[0.08]">
                <input
                  type="checkbox"
                  checked={onlyIssues}
                  onChange={(e) => setOnlyIssues(e.target.checked)}
                  className="rounded border-white/20 bg-graphite-900 text-techblue-500"
                />
                Apenas com alertas
              </label>
            </div>
          </div>

          {filteredShafts.length === 0 ? (
            <div className="p-8 text-center text-xs text-silver-400">
              Nenhuma prumada encontrada para o filtro atual.
            </div>
          ) : (
            <div className="overflow-x-auto max-h-[460px]">
              <table className="w-full text-xs text-left">
                <thead className="sticky top-0 z-10 bg-graphite-950 border-b border-white/[0.07]">
                  <tr className="text-[10px] uppercase tracking-wider text-silver-400">
                    <th className="py-2.5 px-4">Prumada</th>
                    <th className="py-2.5 px-3">Status</th>
                    {floors.map((fl) => (
                      <th key={fl.level_key} className="py-2.5 px-3 font-mono whitespace-nowrap">
                        {fl.name}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.04]">
                  {filteredShafts.slice(0, 160).map((sh) => {
                    const byLvl = {};
                    sh.levels.forEach((lv) => {
                      byLvl[lv.level_index] = lv;
                    });
                    const hasIssue = sh.issues && sh.issues.length > 0;
                    return (
                      <tr key={sh.shaft_id} className="hover:bg-white/[0.02]">
                        <td className="py-2.5 px-4 font-mono font-bold text-white whitespace-nowrap">
                          {sh.canonical_tag}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap">
                          {hasIssue ? (
                            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                              {sh.issues.length} alerta(s)
                            </span>
                          ) : (
                            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/25">
                              OK
                            </span>
                          )}
                        </td>
                        {floors.map((fl) => {
                          const cell = byLvl[fl.level_index];
                          if (!cell) {
                            return (
                              <td key={fl.level_key} className="py-2.5 px-3 text-silver-600 font-mono">
                                —
                              </td>
                            );
                          }
                          return (
                            <td key={fl.level_key} className="py-2 px-3 whitespace-nowrap">
                              <button
                                type="button"
                                onClick={() => cell.element_id && onJumpToElement?.(cell.element_id)}
                                className="text-left group rounded-lg px-2 py-1 hover:bg-white/[0.05] transition-colors"
                                title="Clique para inspecionar no Visualizador Técnico"
                              >
                                <div className="font-mono text-[11px] text-silver-100 group-hover:text-techblue-300">
                                  {cell.dims_label}
                                </div>
                                <div className="flex items-center gap-1 mt-0.5">
                                  <span
                                    className={`text-[9px] font-mono px-1.5 py-0.5 rounded border ${
                                      CONT_STYLE[cell.continuity] || CONT_STYLE.INDEFINIDO
                                    }`}
                                  >
                                    {cell.continuity}
                                  </span>
                                  {cell.xy_shift_m > 0.05 && (
                                    <span className="text-[9px] font-mono text-amber-300">
                                      Δxy={cell.xy_shift_m.toFixed(2)}m
                                    </span>
                                  )}
                                </div>
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
