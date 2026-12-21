import React, { useMemo, useState } from 'react';
import { ArrowUpDown, CheckCircle2, Edit3, Eye, FilterX, Search } from 'lucide-react';
import { StatusBadge } from '../common/StatusBadge';

const TYPE_META = {
  PILLAR: {
    label: 'Pilar',
    plural: 'Pilares',
    badge: 'bg-techblue-500/15 text-techblue-300 border-techblue-400/35',
    bar: 'from-techblue-500 via-techblue-400 to-transparent',
    dot: 'bg-techblue-400',
  },
  BEAM: {
    label: 'Viga',
    plural: 'Vigas',
    badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/35',
    bar: 'from-emerald-500 via-emerald-400 to-transparent',
    dot: 'bg-emerald-400',
  },
  SLAB: {
    label: 'Laje',
    plural: 'Lajes',
    badge: 'bg-indigo-500/15 text-indigo-300 border-indigo-400/35',
    bar: 'from-indigo-500 via-indigo-400 to-transparent',
    dot: 'bg-indigo-400',
  },
  RAMP: {
    label: 'Laje Rampa',
    plural: 'Lajes Rampa',
    badge: 'bg-amber-500/15 text-amber-300 border-amber-400/35',
    bar: 'from-amber-500 via-amber-400 to-transparent',
    dot: 'bg-amber-400',
  },
  FOUNDATION: {
    label: 'Fundação',
    plural: 'Fundações',
    badge: 'bg-teal-500/15 text-teal-300 border-teal-400/35',
    bar: 'from-teal-500 via-teal-400 to-transparent',
    dot: 'bg-teal-400',
  },
  SPECIAL: {
    label: 'Armadura / Esp.',
    plural: 'Aço / Especiais',
    badge: 'bg-purple-500/15 text-purple-300 border-purple-400/35',
    bar: 'from-purple-500 via-purple-400 to-transparent',
    dot: 'bg-purple-400',
  },
};

function formatDims(el) {
  const d = el.dimensions || {};
  if (el.element_type === 'FOUNDATION') {
    const h = d.height_m ? ` × H=${d.height_m.toFixed(2)}m` : ' × H=PEND';
    if (el.subtype === 'PILE' && d.diameter_m) {
      return `Estaca Ø${(d.diameter_m * 100).toFixed(0)} cm${h}`;
    }
    if (d.width_m && d.length_m) {
      const pfx = el.subtype === 'FOOTING_TRUNCATED' ? 'Sap.Tronco ' : el.subtype === 'PILE_CAP' ? 'Bloco ' : 'Sapata ';
      return `${pfx}${(d.width_m * 100).toFixed(0)}×${(d.length_m * 100).toFixed(0)} cm${h}`;
    }
    return `${el.subtype}${h}`;
  }
  if (el.element_type === 'SPECIAL') {
    return `${el.subtype} (${el.quantity} pos.)`;
  }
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
  totalConcreteM3 = 0,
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
  const [showAllRows, setShowAllRows] = useState(false);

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
      } else if (sortBy === 'confidence') {
        va = a.confidence_score ?? 1.0;
        vb = b.confidence_score ?? 1.0;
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

  const hasActiveFilter =
    search.trim() !== '' || typeFilter !== 'ALL' || statusFilter !== 'ALL' || floorFilter !== 'ALL';

  const visibleRows = showAllRows ? filtered : filtered.slice(0, 60);

  const toggleSort = (field) => {
    if (sortBy === field) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    else {
      setSortBy(field);
      setSortDir('asc');
    }
  };

  const resetFilters = () => {
    setSearch('');
    setTypeFilter('ALL');
    setStatusFilter('ALL');
    setFloorFilter('ALL');
  };

  return (
    <div className="space-y-4">
      {/* Interactive Consolidation Cards by Structural Type */}
      {summaryByType?.length > 0 && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
          {['PILLAR', 'BEAM', 'SLAB', 'RAMP', 'FOUNDATION'].map((tKey) => {
            const meta = TYPE_META[tKey];
            const item = summaryByType.find((x) => x.element_type === tKey);
            const active = typeFilter === tKey;
            const sharePct =
              totalConcreteM3 > 0 && item?.concrete_m3
                ? ((item.concrete_m3 / totalConcreteM3) * 100).toFixed(1)
                : '0.0';
            return (
              <button
                key={tKey}
                onClick={() => setTypeFilter(active ? 'ALL' : tKey)}
                className={`sqi-card-interactive relative overflow-hidden text-left p-4 ${
                  active ? '!border-techblue-400/60 !bg-techblue-500/[0.08] shadow-glow' : ''
                }`}
              >
                <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${meta.bar} opacity-85`} />
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-semibold border ${meta.badge}`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
                    {meta.plural}
                  </span>
                  <span className="font-mono text-xs text-silver-400 tabular-nums">
                    {item?.elements_count || 0} un
                  </span>
                </div>
                <div className="mt-3 flex items-baseline justify-between font-mono tabular-nums">
                  <span className="text-base font-bold text-techblue-300">
                    {(item?.concrete_m3 || 0).toFixed(3)} <span className="text-[11px] font-normal text-silver-400">m³</span>
                  </span>
                  <span className="text-xs text-silver-300">{(item?.formwork_m2 || 0).toFixed(2)} m²</span>
                </div>
                <div className="mt-2 flex items-center justify-between text-[10px] text-silver-500 font-mono">
                  <span>Participação no concreto</span>
                  <span className="text-silver-300">{sharePct}%</span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Filter Bar */}
      <div className="sqi-card p-3 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[230px]">
          <Search className="h-4 w-4 text-silver-500 absolute left-3 top-2.5 pointer-events-none" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filtrar por tag (P01, V19, L44, LR01), subtipo ou handle..."
            className="sqi-input pl-9 py-2 text-xs"
          />
        </div>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="sqi-input w-auto py-2 text-xs text-silver-200"
        >
          <option value="ALL">Todos os Tipos</option>
          <option value="PILLAR">Pilares</option>
          <option value="BEAM">Vigas</option>
          <option value="SLAB">Lajes</option>
          <option value="RAMP">Lajes Rampa</option>
          <option value="FOUNDATION">Fundações</option>
          <option value="SPECIAL">Armaduras / Especiais</option>
        </select>
        <select
          value={floorFilter}
          onChange={(e) => setFloorFilter(e.target.value)}
          className="sqi-input w-auto py-2 text-xs text-silver-200"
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
          className="sqi-input w-auto py-2 text-xs text-silver-200"
        >
          <option value="ALL">Todos os Status</option>
          <option value="VALIDATED">Validado</option>
          <option value="PENDING_VALIDATION">Pendente Validação</option>
          <option value="CRITICAL_BLOCKED">Crítico Bloqueado</option>
        </select>

        <button
          type="button"
          onClick={() => {
            if (sortBy === 'confidence' && sortDir === 'asc') {
              setSortBy('tag');
              setSortDir('asc');
            } else {
              setSortBy('confidence');
              setSortDir('asc');
            }
          }}
          className={`px-3 py-2 rounded-xl text-xs font-medium border transition-colors inline-flex items-center gap-1.5 ${
            sortBy === 'confidence'
              ? 'bg-amber-500/20 border-amber-400/50 text-amber-200'
              : 'bg-white/[0.03] border-white/[0.08] text-silver-300 hover:text-white hover:bg-white/[0.06]'
          }`}
          title="Ordena os elementos com menor confiança do motor no topo para auditoria rápida"
        >
          <ArrowUpDown className="h-3.5 w-3.5" />
          Menor Confiança
        </button>

        {hasActiveFilter && (
          <button onClick={resetFilters} className="sqi-btn-ghost text-xs py-2 text-techblue-300">
            <FilterX className="h-3.5 w-3.5" /> Limpar ({filtered.length})
          </button>
        )}
      </div>

      {/* Main Enterprise Quantity Table */}
      <div className="sqi-card overflow-hidden">
        <div className="overflow-x-auto max-h-[620px] overflow-y-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead className="sticky top-0 z-10 bg-graphite-900/95 backdrop-blur-md border-b border-white/[0.08]">
              <tr className="text-[10px] uppercase tracking-widest text-silver-400">
                <th className="py-3.5 px-3.5">
                  <button
                    onClick={() => toggleSort('tag')}
                    className="inline-flex items-center gap-1 hover:text-white transition-colors"
                  >
                    Elemento <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="py-3.5 px-3">Tipo</th>
                <th className="py-3.5 px-3">Pavimento</th>
                <th className="py-3.5 px-3">Dimensões</th>
                <th className="py-3.5 px-3 text-center">Qtd</th>
                <th className="py-3.5 px-3 text-right">
                  <button
                    onClick={() => toggleSort('concrete')}
                    className="inline-flex items-center gap-1 hover:text-white transition-colors"
                  >
                    Concreto (m³) <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="py-3.5 px-3 text-right">
                  <button
                    onClick={() => toggleSort('formwork')}
                    className="inline-flex items-center gap-1 hover:text-white transition-colors"
                  >
                    Fôrma (m²) <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="py-3.5 px-3 text-right">Aço (kg)</th>
                <th className="py-3.5 px-3">Status</th>
                <th className="py-3.5 px-3">Origem</th>
                <th className="py-3.5 px-3.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={11} className="py-12 text-center text-silver-500">
                    Nenhum elemento estrutural encontrado para os filtros aplicados.
                  </td>
                </tr>
              ) : (
                visibleRows.map((el) => {
                  const meta = TYPE_META[el.element_type];
                  return (
                    <tr
                      key={el.id}
                      className={`hover:bg-white/[0.03] transition-colors ${
                        el.is_excluded_from_totals ? 'opacity-55' : ''
                      }`}
                    >
                      <td className="py-3 px-3.5 font-mono font-semibold text-white whitespace-nowrap">
                        {el.tag || <span className="text-amber-400">SEM_TAG</span>}
                        {el.is_excluded_from_totals && (
                          <span className="ml-1.5 px-1.5 py-0.5 rounded bg-amber-500/15 text-[9px] text-amber-300 font-normal">
                            EXCL
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-3 text-silver-300 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                            meta?.badge || ''
                          }`}
                        >
                          {meta?.label || el.element_type}
                        </span>
                        <div className="text-[10px] text-silver-500 mt-0.5">
                          {el.subtype}
                          {el.element_type === 'PILLAR' ? ` • ${el.continuity}` : ''}
                        </div>
                      </td>
                      <td className="py-3 px-3 text-silver-300 whitespace-nowrap">
                        {el.floor_name || 'Sem pavimento'}
                      </td>
                      <td className="py-3 px-3 font-mono text-silver-200 whitespace-nowrap">{formatDims(el)}</td>
                      <td className="py-3 px-3 text-center font-mono text-silver-300">{el.quantity}</td>
                      <td className="py-3 px-3 text-right font-mono font-semibold text-techblue-300 tabular-nums whitespace-nowrap">
                        {el.quantities.concrete_volume_m3 !== null
                          ? el.quantities.concrete_volume_m3.toFixed(4)
                          : '—'}
                      </td>
                      <td className="py-3 px-3 text-right font-mono text-silver-100 tabular-nums whitespace-nowrap">
                        {el.quantities.formwork_area_m2 !== null
                          ? el.quantities.formwork_area_m2.toFixed(4)
                          : '—'}
                      </td>
                      <td className="py-3 px-3 text-right font-mono text-silver-300 tabular-nums whitespace-nowrap">
                        <div>{(el.quantities.steel_weight_kg || 0).toFixed(2)}</div>
                        {el.quantities.steel_source && el.quantities.steel_source !== 'NONE' && (
                          <span
                            className={`inline-block mt-0.5 px-1.5 py-0.5 rounded text-[9px] font-sans font-semibold ${
                              el.quantities.steel_source === 'DETAILED'
                                ? 'bg-emerald-500/15 text-emerald-300'
                                : 'bg-amber-500/15 text-amber-300'
                            }`}
                          >
                            {el.quantities.steel_source === 'DETAILED' ? 'NBR 7480' : 'ESTIMADO'}
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap">
                        <StatusBadge value={el.validation_status} />
                      </td>
                      <td className="py-3 px-3 font-mono text-[11px] text-silver-400 max-w-[165px] truncate">
                        {el.origin?.source_filename || '-'} #{el.origin?.source_handle || '-'}
                      </td>
                      <td className="py-3 px-3.5 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <button
                            onClick={() => onInspectInViewer(el)}
                            title="Localizar e focar no Visualizador Técnico"
                            className="p-1.5 rounded-lg bg-white/[0.04] hover:bg-techblue-500/20 text-techblue-300 border border-white/[0.08] transition-colors"
                          >
                            <Eye className="h-3.5 w-3.5" />
                          </button>
                          {canEdit && (
                            <button
                              onClick={() => onEditElement(el)}
                              title="Edição Controlada"
                              className="p-1.5 rounded-lg bg-white/[0.04] hover:bg-white/[0.1] text-silver-200 border border-white/[0.08] transition-colors"
                            >
                              <Edit3 className="h-3.5 w-3.5" />
                            </button>
                          )}
                          {canValidate && el.validation_status === 'PENDING_VALIDATION' && (
                            <button
                              onClick={() => onValidateElement(el.id)}
                              disabled={validatingId === el.id}
                              title="Validar Elemento"
                              className="p-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-400/30 transition-colors"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Table Footer / Row Limit Toggle */}
        <div className="px-4 py-3 border-t border-white/[0.06] bg-graphite-950/60 flex flex-wrap items-center justify-between gap-2 text-[11px] text-silver-400">
          <span className="font-mono tabular-nums">
            Exibindo <strong className="text-white">{visibleRows.length}</strong> de{' '}
            <strong className="text-white">{filtered.length}</strong> elemento(s)
            {filtered.length !== elements.length ? ` (${elements.length} no total)` : ''}
          </span>
          {filtered.length > 60 && (
            <button
              onClick={() => setShowAllRows((v) => !v)}
              className="text-techblue-300 hover:text-techblue-200 font-semibold transition-colors"
            >
              {showAllRows ? 'Recolher para 60 linhas' : `Exibir todos os ${filtered.length} elementos`}
            </button>
          )}
        </div>
      </div>

      {/* Floor Consolidation Strip */}
      {summaryByFloor?.length > 0 && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {summaryByFloor.map((fl) => (
            <div
              key={fl.floor_name}
              className="sqi-card px-4 py-3 flex items-center justify-between gap-3 text-xs"
            >
              <span className="font-medium text-silver-200 truncate">{fl.floor_name}</span>
              <span className="font-mono text-techblue-300 tabular-nums shrink-0">
                {fl.concrete_m3.toFixed(2)} m³ <span className="text-silver-500">•</span>{' '}
                <span className="text-silver-300">{fl.formwork_m2.toFixed(1)} m²</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
