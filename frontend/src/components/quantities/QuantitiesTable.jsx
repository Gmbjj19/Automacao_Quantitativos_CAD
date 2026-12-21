import React, { useMemo, useState } from 'react';
import { ArrowUpDown, CheckCircle2, Edit3, Eye, Search } from 'lucide-react';
import { StatusBadge } from '../common/StatusBadge';

const TYPE_LABELS = {
  PILLAR: 'Pilar',
  BEAM: 'Viga',
  SLAB: 'Laje',
  RAMP: 'Laje Rampa',
};

const TYPE_BADGE_COLORS = {
  PILLAR: 'bg-techblue-500/15 text-techblue-400 border-techblue-500/35',
  BEAM: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  SLAB: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/35',
  RAMP: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
};

function formatDims(el) {
  const d = el.dimensions || {};
  if (el.element_type === 'BEAM') {
    const bw = d.width_m ? `${(d.width_m * 100).toFixed(1)}` : '?';
    const bh = d.height_m ? `${(d.height_m * 100).toFixed(1)}` : 'PEND';
    const len = d.length_m ? ` × C=${d.length_m.toFixed(2)}m` : '';
    return `${bw}×${bh} cm${len}`;
  }
  if (el.element_type === 'RAMP') {
    const area = (d.section_area_m2 || 0).toFixed(2);
    const slope = el.raw_metadata?.slope_pct;
    const sStr = slope !== null && slope !== undefined ? ` (i=${slope}%)` : ' (i=PEND)';
    const th = d.thickness_m ? ` × h=${(d.thickness_m * 100).toFixed(0)}cm` : ' × h=PEND';
    return `A_real=${area} m²${sStr}${th}`;
  }
  if (el.element_type === 'SLAB') {
    const area = (d.section_area_m2 || 0).toFixed(2);
    const th = d.thickness_m ? ` × h=${(d.thickness_m * 100).toFixed(0)}cm` : ' × h=PEND';
    return `A=${area} m²${th}`;
  }
  const h = d.height_m ? ` × H=${d.height_m.toFixed(2)}m` : ' × H=PEND';
  if (el.subtype === 'CIRCULAR' && d.diameter_m) {
    return `Ø${(d.diameter_m * 100).toFixed(1)} cm${h}`;
  }
  if (d.width_m && d.length_m) {
    const pfx = el.subtype === 'L_SHAPED' ? 'L ' : el.subtype === 'POLYGONAL' ? 'Polig. ' : '';
    return `${pfx}${(d.width_m * 100).toFixed(1)}×${(d.length_m * 100).toFixed(1)} cm${h}`;
  }
  return `A=${(d.section_area_m2 || 0).toFixed(4)}m²${h}`;
}

export function QuantitiesTable({
  elements,
  summaryByFloor,
  summaryByType,
  onInspectInViewer,
  onEditElement,
  onValidateElement,
  canEdit,
  canValidate,
  validatingId,
}) {
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [floorFilter, setFloorFilter] = useState('ALL');
  const [sortBy, setSortBy] = useState('tag');
  const [sortDir, setSortDir] = useState('asc');

  const floors = useMemo(() => {
    const set = new Set(elements.map((e) => e.floor_name || 'Sem pavimento'));
    return Array.from(set);
  }, [elements]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = elements.filter((el) => {
      if (typeFilter !== 'ALL' && el.element_type !== typeFilter) return false;
      if (statusFilter !== 'ALL' && el.validation_status !== statusFilter) return false;
      const fn = el.floor_name || 'Sem pavimento';
      if (floorFilter !== 'ALL' && fn !== floorFilter) return false;
      if (q) {
        const hay = `${el.tag || ''} ${el.element_type} ${el.subtype} ${fn} ${el.origin?.source_filename || ''} ${el.origin?.source_handle || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    list.sort((a, b) => {
      let va;
      let vb;
      if (sortBy === 'concrete') {
        va = a.quantities.concrete_volume_m3 || 0;
        vb = b.quantities.concrete_volume_m3 || 0;
      } else if (sortBy === 'formwork') {
        va = a.quantities.formwork_area_m2 || 0;
        vb = b.quantities.formwork_area_m2 || 0;
      } else {
        va = `${a.element_type}_${a.tag || 'ZZZ'}`;
        vb = `${b.element_type}_${b.tag || 'ZZZ'}`;
      }
      if (va < vb) return sortDir === 'asc' ? -1 : 1;
      if (va > vb) return sortDir === 'asc' ? 1 : -1;
      return 0;
    });
    return list;
  }, [elements, search, typeFilter, statusFilter, floorFilter, sortBy, sortDir]);

  const toggleSort = (field) => {
    if (sortBy === field) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    else {
      setSortBy(field);
      setSortDir('asc');
    }
  };

  return (
    <div className="space-y-4">
      {/* Consolidation by Structural Type */}
      {summaryByType?.length > 0 && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {['PILLAR', 'BEAM', 'SLAB', 'RAMP'].map((tKey) => {
            const item = summaryByType.find((x) => x.element_type === tKey);
            const active = typeFilter === tKey;
            return (
              <button
                key={tKey}
                onClick={() => setTypeFilter(active ? 'ALL' : tKey)}
                className={`text-left rounded-xl border p-3.5 transition-colors ${
                  active
                    ? 'border-techblue-500 bg-techblue-500/10'
                    : 'border-graphite-700/80 bg-graphite-900 hover:border-graphite-600'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className={`px-2 py-0.5 rounded text-[10px] font-semibold border ${TYPE_BADGE_COLORS[tKey]}`}>
                    {TYPE_LABELS[tKey]}s
                  </span>
                  <span className="font-mono text-xs text-silver-400">{item?.elements_count || 0} un</span>
                </div>
                <div className="mt-2.5 flex items-baseline justify-between font-mono text-xs tabular-nums">
                  <span className="text-techblue-400 font-semibold">{(item?.concrete_m3 || 0).toFixed(3)} m³</span>
                  <span className="text-silver-200">{(item?.formwork_m2 || 0).toFixed(2)} m²</span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="h-4 w-4 text-silver-500 absolute left-3 top-2.5" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filtrar por tag (P01, V19, L44, LR01), subtipo ou handle..."
            className="w-full pl-9 pr-3 py-2 rounded-lg bg-graphite-900 border border-graphite-700 text-xs text-white focus:outline-none focus:border-techblue-500"
          />
        </div>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="px-3 py-2 rounded-lg bg-graphite-900 border border-graphite-700 text-xs text-silver-200"
        >
          <option value="ALL">Todos os Tipos</option>
          <option value="PILLAR">Pilares</option>
          <option value="BEAM">Vigas</option>
          <option value="SLAB">Lajes</option>
          <option value="RAMP">Lajes Rampa</option>
        </select>
        <select
          value={floorFilter}
          onChange={(e) => setFloorFilter(e.target.value)}
          className="px-3 py-2 rounded-lg bg-graphite-900 border border-graphite-700 text-xs text-silver-200"
        >
          <option value="ALL">Todos os Pavimentos</option>
          {floors.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 rounded-lg bg-graphite-900 border border-graphite-700 text-xs text-silver-200"
        >
          <option value="ALL">Todos os Status</option>
          <option value="VALIDATED">Validado</option>
          <option value="PENDING_VALIDATION">Pendente Validação</option>
          <option value="CRITICAL_BLOCKED">Crítico Bloqueado</option>
        </select>
      </div>

      {/* Main Enterprise Quantity Table */}
      <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-graphite-700/80 bg-graphite-850 text-[11px] uppercase tracking-wider text-silver-400">
              <th className="py-3 px-3">
                <button onClick={() => toggleSort('tag')} className="inline-flex items-center gap-1 hover:text-white">
                  Elemento <ArrowUpDown className="h-3 w-3" />
                </button>
              </th>
              <th className="py-3 px-3">Tipo</th>
              <th className="py-3 px-3">Pavimento</th>
              <th className="py-3 px-3">Dimensões</th>
              <th className="py-3 px-3 text-center">Qtd</th>
              <th className="py-3 px-3 text-right">
                <button onClick={() => toggleSort('concrete')} className="inline-flex items-center gap-1 hover:text-white">
                  Concreto (m³) <ArrowUpDown className="h-3 w-3" />
                </button>
              </th>
              <th className="py-3 px-3 text-right">
                <button onClick={() => toggleSort('formwork')} className="inline-flex items-center gap-1 hover:text-white">
                  Fôrma (m²) <ArrowUpDown className="h-3 w-3" />
                </button>
              </th>
              <th className="py-3 px-3 text-right">Aço (kg)</th>
              <th className="py-3 px-3">Status</th>
              <th className="py-3 px-3">Origem</th>
              <th className="py-3 px-3 text-right">Ações</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-graphite-700/50">
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={11} className="py-10 text-center text-silver-500">
                  Nenhum elemento estrutural encontrado para os filtros aplicados.
                </td>
              </tr>
            ) : (
              filtered.map((el) => (
                <tr
                  key={el.id}
                  className={`hover:bg-graphite-850/80 transition-colors ${
                    el.is_excluded_from_totals ? 'opacity-60' : ''
                  }`}
                >
                  <td className="py-2.5 px-3 font-mono font-semibold text-white">
                    {el.tag || <span className="text-amber-400">SEM_TAG</span>}
                    {el.is_excluded_from_totals && (
                      <span className="ml-1.5 text-[10px] text-amber-400 font-normal">(DUP)</span>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-silver-300">
                    <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-semibold border ${TYPE_BADGE_COLORS[el.element_type] || ''}`}>
                      {TYPE_LABELS[el.element_type] || el.element_type}
                    </span>
                    <div className="text-[10px] text-silver-500 mt-0.5">
                      {el.subtype}
                      {el.element_type === 'PILLAR' ? ` • ${el.continuity}` : ''}
                    </div>
                  </td>
                  <td className="py-2.5 px-3 text-silver-300">{el.floor_name || 'Sem pavimento'}</td>
                  <td className="py-2.5 px-3 font-mono text-silver-200">{formatDims(el)}</td>
                  <td className="py-2.5 px-3 text-center font-mono">{el.quantity}</td>
                  <td className="py-2.5 px-3 text-right font-mono font-semibold text-techblue-400 tabular-nums">
                    {el.quantities.concrete_volume_m3 !== null
                      ? el.quantities.concrete_volume_m3.toFixed(4)
                      : '—'}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono text-silver-100 tabular-nums">
                    {el.quantities.formwork_area_m2 !== null
                      ? el.quantities.formwork_area_m2.toFixed(4)
                      : '—'}
                  </td>
                  <td className="py-2.5 px-3 text-right font-mono text-silver-400 tabular-nums">
                    {(el.quantities.steel_weight_kg || 0).toFixed(2)}
                  </td>
                  <td className="py-2.5 px-3">
                    <StatusBadge value={el.validation_status} />
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[11px] text-silver-400 max-w-[160px] truncate">
                    {el.origin?.source_filename || '-'} #{el.origin?.source_handle || '-'}
                  </td>
                  <td className="py-2.5 px-3 text-right">
                    <div className="inline-flex items-center gap-1">
                      <button
                        onClick={() => onInspectInViewer(el)}
                        title="Localizar no Visualizador Técnico"
                        className="p-1.5 rounded bg-graphite-850 hover:bg-techblue-500/20 text-techblue-400 border border-graphite-700"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>
                      {canEdit && (
                        <button
                          onClick={() => onEditElement(el)}
                          title="Edição Controlada"
                          className="p-1.5 rounded bg-graphite-850 hover:bg-graphite-700 text-silver-200 border border-graphite-700"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                      )}
                      {canValidate && el.validation_status === 'PENDING_VALIDATION' && (
                        <button
                          onClick={() => onValidateElement(el.id)}
                          disabled={validatingId === el.id}
                          title="Validar Elemento"
                          className="p-1.5 rounded bg-emerald-600/20 hover:bg-emerald-600/35 text-emerald-300 border border-emerald-500/30"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Floor Consolidation Strip */}
      {summaryByFloor?.length > 0 && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 pt-1">
          {summaryByFloor.map((fl) => (
            <div
              key={fl.floor_name}
              className="rounded-xl border border-graphite-700/70 bg-graphite-900/70 p-3 flex items-center justify-between text-xs"
            >
              <span className="font-medium text-silver-300">{fl.floor_name}</span>
              <span className="font-mono text-silver-400 tabular-nums">
                {fl.concrete_m3.toFixed(2)} m³ • {fl.formwork_m2.toFixed(1)} m²
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
