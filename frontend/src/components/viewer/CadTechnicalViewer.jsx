import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  Edit3,
  Eye,
  EyeOff,
  Layers,
  Maximize2,
  ShieldAlert,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { StatusBadge } from '../common/StatusBadge';

const LAYER_COLORS = [
  '#475569',
  '#64748B',
  '#38BDF8',
  '#94A3B8',
  '#60A5FA',
  '#818CF8',
  '#A78BFA',
];

const TYPE_META = {
  PILLAR: { label: 'Pilares', color: '#38BDF8' },
  BEAM: { label: 'Vigas', color: '#10B981' },
  SLAB: { label: 'Lajes', color: '#818CF8' },
  RAMP: { label: 'Rampas', color: '#F59E0B' },
};

function getElementOverlayStyle(el, isSelected) {
  if (el.is_excluded_from_totals) {
    return {
      fill: isSelected ? 'rgba(245, 158, 11, 0.38)' : 'rgba(245, 158, 11, 0.14)',
      stroke: '#F59E0B',
      dash: '0.08 0.06',
    };
  }
  if (el.validation_status === 'CRITICAL_BLOCKED') {
    return {
      fill: isSelected ? 'rgba(244, 63, 94, 0.45)' : 'rgba(244, 63, 94, 0.22)',
      stroke: isSelected ? '#FDA4AF' : '#F43F5E',
      dash: el.element_type === 'RAMP' ? '0.16 0.08' : undefined,
    };
  }
  if (el.validation_status === 'VALIDATED') {
    return {
      fill: isSelected ? 'rgba(16, 185, 129, 0.45)' : 'rgba(16, 185, 129, 0.22)',
      stroke: isSelected ? '#6EE7B7' : '#10B981',
      dash: el.element_type === 'RAMP' ? '0.16 0.08' : undefined,
    };
  }
  if (el.element_type === 'RAMP') {
    return {
      fill: isSelected ? 'rgba(245, 158, 11, 0.48)' : 'rgba(245, 158, 11, 0.24)',
      stroke: isSelected ? '#FDE68A' : '#F59E0B',
      dash: '0.18 0.08',
    };
  }
  if (el.element_type === 'SLAB') {
    return {
      fill: isSelected ? 'rgba(129, 140, 248, 0.36)' : 'rgba(99, 102, 241, 0.12)',
      stroke: isSelected ? '#C7D2FE' : '#6366F1',
      dash: undefined,
    };
  }
  if (el.element_type === 'BEAM') {
    return {
      fill: isSelected ? 'rgba(16, 185, 129, 0.50)' : 'rgba(16, 185, 129, 0.22)',
      stroke: isSelected ? '#6EE7B7' : '#10B981',
      dash: undefined,
    };
  }
  return {
    fill: isSelected ? 'rgba(56, 189, 248, 0.50)' : 'rgba(37, 99, 235, 0.30)',
    stroke: isSelected ? '#7DD3FC' : '#38BDF8',
    dash: undefined,
  };
}

export function CadTechnicalViewer({
  files,
  selectedFileId,
  onSelectFile,
  viewerData,
  elements,
  selectedElementId,
  onSelectElement,
  onEditElement,
  onValidateElement,
  canEdit,
  canValidate,
  validatingId,
}) {
  const svgRef = useRef(null);
  const [hiddenLayers, setHiddenLayers] = useState({});
  const [visibleTypes, setVisibleTypes] = useState({
    PILLAR: true,
    BEAM: true,
    SLAB: true,
    RAMP: true,
  });
  const [showOverlay, setShowOverlay] = useState(true);
  const [showCadTexts, setShowCadTexts] = useState(false);
  const [showLayerPanel, setShowLayerPanel] = useState(true);
  const [cursorCoords, setCursorCoords] = useState(null);

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const dragStartRef = useRef({ clientX: 0, clientY: 0, panX: 0, panY: 0 });

  const geom = viewerData?.viewer_geometry;
  const bounds = geom?.bounds_m || { min_x: 0, min_y: 0, max_x: 20, max_y: 12 };

  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setHiddenLayers({});
  }, [selectedFileId]);

  const baseView = useMemo(() => {
    const w = Math.max(2, bounds.max_x - bounds.min_x);
    const h = Math.max(2, bounds.max_y - bounds.min_y);
    const pad = Math.max(w, h) * 0.08;
    return {
      x: bounds.min_x - pad,
      y: -(bounds.max_y + pad),
      w: w + pad * 2,
      h: h + pad * 2,
    };
  }, [bounds]);

  const currentViewBox = useMemo(() => {
    const vw = baseView.w / zoom;
    const vh = baseView.h / zoom;
    const cx = baseView.x + baseView.w / 2 - pan.x;
    const cy = baseView.y + baseView.h / 2 - pan.y;
    return `${cx - vw / 2} ${cy - vh / 2} ${vw} ${vh}`;
  }, [baseView, zoom, pan]);

  const strokeUnit = useMemo(() => {
    const base = Math.max(baseView.w, baseView.h) / 520;
    return Math.max(0.006, base / Math.sqrt(zoom));
  }, [baseView, zoom]);

  // Render order: Slabs -> Ramps -> Beams -> Pillars (so smaller elements stay clickable on top!)
  const fileElements = useMemo(() => {
    const zOrder = { SLAB: 0, RAMP: 1, BEAM: 2, PILLAR: 3 };
    return elements
      .filter((e) => !selectedFileId || e.origin?.source_file_id === selectedFileId)
      .filter((e) => visibleTypes[e.element_type] !== false)
      .sort((a, b) => (zOrder[a.element_type] ?? 4) - (zOrder[b.element_type] ?? 4));
  }, [elements, selectedFileId, visibleTypes]);

  const countsByType = useMemo(() => {
    const c = { PILLAR: 0, BEAM: 0, SLAB: 0, RAMP: 0 };
    elements
      .filter((e) => !selectedFileId || e.origin?.source_file_id === selectedFileId)
      .forEach((e) => {
        if (c[e.element_type] !== undefined) c[e.element_type] += 1;
      });
    return c;
  }, [elements, selectedFileId]);

  const selectedElement = useMemo(
    () => elements.find((e) => e.id === selectedElementId) || null,
    [elements, selectedElementId]
  );

  const handleWheel = (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.18 : 0.85;
    setZoom((z) => Math.max(0.4, Math.min(25, z * factor)));
  };

  const handleMouseDown = (e) => {
    if (e.button !== 0) return;
    setDragging(true);
    dragStartRef.current = { clientX: e.clientX, clientY: e.clientY, panX: pan.x, panY: pan.y };
  };

  const handleMouseMove = (e) => {
    if (svgRef.current) {
      const rect = svgRef.current.getBoundingClientRect();
      const vw = baseView.w / zoom;
      const vh = baseView.h / zoom;
      const cx = baseView.x + baseView.w / 2 - pan.x;
      const cy = baseView.y + baseView.h / 2 - pan.y;
      const nx = (e.clientX - rect.left) / rect.width;
      const ny = (e.clientY - rect.top) / rect.height;
      const worldX = cx - vw / 2 + nx * vw;
      const worldY = -(cy - vh / 2 + ny * vh);
      setCursorCoords({ x: worldX, y: worldY });

      if (dragging) {
        const dxPx = e.clientX - dragStartRef.current.clientX;
        const dyPx = e.clientY - dragStartRef.current.clientY;
        const scaleX = vw / rect.width;
        const scaleY = vh / rect.height;
        setPan({
          x: dragStartRef.current.panX + dxPx * scaleX,
          y: dragStartRef.current.panY + dyPx * scaleY,
        });
      }
    }
  };

  const handleMouseUp = () => setDragging(false);

  const toggleLayer = (layer) => {
    setHiddenLayers((prev) => ({ ...prev, [layer]: !prev[layer] }));
  };

  const toggleType = (typeKey) => {
    setVisibleTypes((prev) => ({ ...prev, [typeKey]: !prev[typeKey] }));
  };

  const layerColorMap = useMemo(() => {
    const map = {};
    (geom?.layers || []).forEach((l, i) => {
      const u = l.toUpperCase();
      if (u.includes('PILAR') || ['2', '02', '3', '4'].includes(l)) map[l] = '#60A5FA';
      else if (u.includes('VIGA') || l === '1') map[l] = '#34D399';
      else if (u.includes('LAJE') || ['64', '66'].includes(l)) map[l] = '#818CF8';
      else if (u.includes('EIXO')) map[l] = '#334155';
      else map[l] = LAYER_COLORS[i % LAYER_COLORS.length];
    });
    return map;
  }, [geom]);

  if (!files || files.length === 0) {
    return (
      <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-12 text-center">
        <p className="text-sm font-medium text-silver-200">Nenhuma prancha DXF/DWG processada nesta revisão</p>
        <p className="text-xs text-silver-400 mt-1">
          Vá até a aba <span className="text-techblue-400 font-medium">Central de Importação</span> para enviar um arquivo <span className="font-mono">.dxf</span> ou <span className="font-mono">.dwg</span>.
        </p>
      </div>
    );
  }

  return (
    <div className="grid lg:grid-cols-12 gap-4">
      {/* Main CAD Canvas */}
      <div className="lg:col-span-8 flex flex-col rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
        {/* Toolbar */}
        <div className="px-4 py-2.5 border-b border-graphite-700/70 bg-graphite-850 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedFileId || ''}
              onChange={(e) => onSelectFile(e.target.value)}
              className="bg-graphite-950 border border-graphite-700 rounded-md px-2.5 py-1.5 text-xs font-mono text-silver-100 focus:outline-none focus:border-techblue-500 max-w-[240px]"
            >
              {files.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.original_filename} (v{f.version_number} • {f.effective_unit || f.file_format})
                </option>
              ))}
            </select>

            {/* Structural Type Quick Filter Pills */}
            <div className="flex items-center gap-1">
              {Object.entries(TYPE_META).map(([key, meta]) => {
                const active = visibleTypes[key];
                return (
                  <button
                    key={key}
                    onClick={() => toggleType(key)}
                    className={`px-2 py-1 rounded text-[11px] font-medium border flex items-center gap-1.5 transition-colors ${
                      active
                        ? 'bg-graphite-950 border-graphite-600 text-white'
                        : 'bg-graphite-950/40 border-graphite-800 text-silver-500'
                    }`}
                  >
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: active ? meta.color : '#334155' }}
                    />
                    {meta.label}
                    <span className="font-mono text-[10px] text-silver-400">{countsByType[key]}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setZoom((z) => Math.min(25, z * 1.25))}
              title="Aumentar zoom"
              className="p-1.5 rounded bg-graphite-950 hover:bg-graphite-800 border border-graphite-700 text-silver-200"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => setZoom((z) => Math.max(0.4, z * 0.8))}
              title="Diminuir zoom"
              className="p-1.5 rounded bg-graphite-950 hover:bg-graphite-800 border border-graphite-700 text-silver-200"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => {
                setZoom(1);
                setPan({ x: 0, y: 0 });
              }}
              title="Enquadrar prancha"
              className="p-1.5 rounded bg-graphite-950 hover:bg-graphite-800 border border-graphite-700 text-silver-200"
            >
              <Maximize2 className="h-3.5 w-3.5" />
            </button>
            <button
              onClick={() => setShowOverlay((v) => !v)}
              className={`px-2.5 py-1 rounded text-[11px] font-medium border ${
                showOverlay
                  ? 'bg-techblue-500/20 border-techblue-500/50 text-techblue-400'
                  : 'bg-graphite-950 border-graphite-700 text-silver-400'
              }`}
            >
              Sobreposição
            </button>
            <button
              onClick={() => setShowLayerPanel((v) => !v)}
              className={`px-2.5 py-1 rounded text-[11px] font-medium border flex items-center gap-1 ${
                showLayerPanel
                  ? 'bg-graphite-800 border-graphite-600 text-white'
                  : 'bg-graphite-950 border-graphite-700 text-silver-400'
              }`}
            >
              <Layers className="h-3.5 w-3.5" /> Camadas
            </button>
          </div>
        </div>

        {/* Viewport + Layer Drawer */}
        <div className="relative flex-1 min-h-[560px] flex cad-grid-bg">
          {showLayerPanel && geom?.layers?.length > 0 && (
            <div className="w-48 shrink-0 border-r border-graphite-700/70 bg-graphite-900/95 p-3 overflow-y-auto max-h-[560px]">
              <div className="text-[10px] uppercase tracking-wider font-semibold text-silver-400 mb-2">
                Camadas DXF ({geom.layers.length})
              </div>
              <div className="space-y-1">
                {geom.layers.map((layer) => {
                  const hidden = Boolean(hiddenLayers[layer]);
                  return (
                    <button
                      key={layer}
                      onClick={() => toggleLayer(layer)}
                      className={`w-full flex items-center justify-between px-2 py-1.5 rounded text-[11px] font-mono transition-colors ${
                        hidden
                          ? 'text-silver-500 bg-graphite-950/40'
                          : 'text-silver-200 bg-graphite-850 hover:bg-graphite-800'
                      }`}
                    >
                      <span className="flex items-center gap-1.5 truncate">
                        <span
                          className="h-2 w-2 rounded-full shrink-0"
                          style={{ backgroundColor: hidden ? '#334155' : layerColorMap[layer] }}
                        />
                        <span className="truncate">{layer}</span>
                      </span>
                      {hidden ? <EyeOff className="h-3 w-3 shrink-0" /> : <Eye className="h-3 w-3 shrink-0" />}
                    </button>
                  );
                })}
              </div>
              <div className="mt-4 pt-3 border-t border-graphite-700/70">
                <label className="flex items-center gap-2 text-[11px] text-silver-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={showCadTexts}
                    onChange={(e) => setShowCadTexts(e.target.checked)}
                    className="rounded border-graphite-600 bg-graphite-950"
                  />
                  Textos CAD originais
                </label>
              </div>
              <div className="mt-4 pt-3 border-t border-graphite-700/70 space-y-1.5 text-[10px] text-silver-400">
                <div className="font-semibold uppercase text-silver-500">Legenda Estrutural</div>
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm bg-techblue-500/40 border border-techblue-400" /> Pilares
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500/40 border border-emerald-400" /> Vigas
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm bg-indigo-500/30 border border-indigo-400" /> Lajes
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm bg-amber-500/40 border border-amber-400 border-dashed" /> Lajes Rampa
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm bg-rose-500/40 border border-rose-400" /> Crítico Bloqueado
                </div>
              </div>
            </div>
          )}

          {/* Interactive SVG CAD Drawing */}
          <div className="relative flex-1 overflow-hidden">
            <svg
              ref={svgRef}
              viewBox={currentViewBox}
              onWheel={handleWheel}
              onMouseDown={handleMouseDown}
              onMouseMove={handleMouseMove}
              onMouseUp={handleMouseUp}
              onMouseLeave={handleMouseUp}
              className={`w-full h-[560px] select-none ${dragging ? 'cursor-grabbing' : 'cursor-grab'}`}
            >
              {/* CAD Lines */}
              {(geom?.lines || []).map((ln, idx) =>
                hiddenLayers[ln.layer] ? null : (
                  <line
                    key={`ln-${ln.handle}-${idx}`}
                    x1={ln.x1}
                    y1={-ln.y1}
                    x2={ln.x2}
                    y2={-ln.y2}
                    stroke={layerColorMap[ln.layer] || '#475569'}
                    strokeWidth={strokeUnit * 0.75}
                    opacity={ln.layer === '99' ? 0.25 : 0.65}
                  />
                )
              )}

              {/* CAD Polylines */}
              {(geom?.polylines || []).map((pl, idx) =>
                hiddenLayers[pl.layer] ? null : (
                  <polyline
                    key={`pl-${pl.handle}-${idx}`}
                    points={pl.points.map(([x, y]) => `${x},${-y}`).join(' ')}
                    fill="none"
                    stroke={layerColorMap[pl.layer] || '#64748B'}
                    strokeWidth={strokeUnit * 0.9}
                    opacity={0.7}
                  />
                )
              )}

              {/* CAD Circles */}
              {(geom?.circles || []).map((ci, idx) =>
                hiddenLayers[ci.layer] ? null : (
                  <circle
                    key={`ci-${ci.handle}-${idx}`}
                    cx={ci.cx}
                    cy={-ci.cy}
                    r={ci.r}
                    fill="none"
                    stroke={layerColorMap[ci.layer] || '#64748B'}
                    strokeWidth={strokeUnit * 0.9}
                  />
                )
              )}

              {/* CAD Texts */}
              {showCadTexts &&
                (geom?.texts || []).map((t, idx) =>
                  hiddenLayers[t.layer] ? null : (
                    <text
                      key={`tx-${t.handle}-${idx}`}
                      x={t.x}
                      y={-t.y}
                      fill="#94A3B8"
                      fontSize={Math.max(0.14, Math.min(0.30, t.height_m || 0.18))}
                      fontFamily="JetBrains Mono, monospace"
                    >
                      {t.text}
                    </text>
                  )
                )}

              {/* Semantic Recognized Elements Overlay (Slabs -> Ramps -> Beams -> Pillars) */}
              {showOverlay &&
                fileElements.map((el) => {
                  const isSelected = el.id === selectedElementId;
                  const style = getElementOverlayStyle(el, isSelected);
                  const g = el.geometry || {};
                  const centroid = g.centroid || [0, 0];
                  const labelText =
                    el.element_type === 'RAMP' && el.raw_metadata?.slope_pct
                      ? `${el.tag || 'RAMPA'} (${el.raw_metadata.slope_pct}%)`
                      : el.tag || 'S/TAG';

                  return (
                    <g
                      key={el.id}
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectElement(el.id);
                      }}
                      className="cursor-pointer"
                    >
                      {g.kind === 'circle' ? (
                        <circle
                          cx={g.center[0]}
                          cy={-g.center[1]}
                          r={g.radius}
                          fill={style.fill}
                          stroke={style.stroke}
                          strokeWidth={isSelected ? strokeUnit * 3.4 : strokeUnit * 1.8}
                          strokeDasharray={style.dash}
                        />
                      ) : g.kind === 'multipolygon' && g.polygons?.length ? (
                        g.polygons.map((ring, rIdx) => (
                          <polygon
                            key={`${el.id}-p-${rIdx}`}
                            points={ring.map(([x, y]) => `${x},${-y}`).join(' ')}
                            fill={style.fill}
                            stroke={style.stroke}
                            strokeWidth={isSelected ? strokeUnit * 3.2 : strokeUnit * 1.5}
                            strokeDasharray={style.dash}
                          />
                        ))
                      ) : g.points?.length ? (
                        <polygon
                          points={g.points.map(([x, y]) => `${x},${-y}`).join(' ')}
                          fill={style.fill}
                          stroke={style.stroke}
                          strokeWidth={
                            isSelected
                              ? strokeUnit * 3.4
                              : el.element_type === 'SLAB'
                              ? strokeUnit * 1.2
                              : strokeUnit * 2.0
                          }
                          strokeDasharray={style.dash}
                        />
                      ) : null}

                      {isSelected && (
                        <circle
                          cx={centroid[0]}
                          cy={-centroid[1]}
                          r={Math.max(0.42, strokeUnit * 16)}
                          fill="none"
                          stroke="#38BDF8"
                          strokeWidth={strokeUnit * 1.6}
                          strokeDasharray={`${strokeUnit * 4} ${strokeUnit * 3}`}
                        />
                      )}

                      {(el.element_type !== 'BEAM' || isSelected || zoom >= 2.2) && (
                        <text
                          x={centroid[0]}
                          y={-centroid[1]}
                          textAnchor="middle"
                          dominantBaseline="central"
                          fill={el.element_type === 'SLAB' ? '#C7D2FE' : el.element_type === 'RAMP' ? '#FDE68A' : '#FFFFFF'}
                          fontSize={
                            el.element_type === 'SLAB' || el.element_type === 'RAMP'
                              ? Math.max(0.24, strokeUnit * 9.5)
                              : Math.max(0.18, strokeUnit * 7.8)
                          }
                          fontWeight="700"
                          fontFamily="JetBrains Mono, monospace"
                          style={{ pointerEvents: 'none' }}
                        >
                          {labelText}
                        </text>
                      )}
                    </g>
                  );
                })}
            </svg>

            {/* Bottom Coordinate HUD */}
            <div className="absolute bottom-3 left-3 px-3 py-1.5 rounded-md bg-graphite-950/90 border border-graphite-700/80 text-[11px] font-mono text-silver-300 flex items-center gap-4">
              <span>Zoom: {(zoom * 100).toFixed(0)}%</span>
              <span>Unidade: {viewerData?.effective_unit || '-'}</span>
              <span>Visíveis: {fileElements.length}</span>
              {cursorCoords && (
                <span>
                  X: {cursorCoords.x.toFixed(2)} m | Y: {cursorCoords.y.toFixed(2)} m
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Right Inspector & Auditable Calculation Memory */}
      <div className="lg:col-span-4 rounded-xl border border-graphite-700/80 bg-graphite-900 flex flex-col max-h-[620px] overflow-hidden">
        <div className="px-4 py-3 border-b border-graphite-700/70 bg-graphite-850 flex items-center justify-between">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-techblue-400 font-semibold">
              Inspeção & Memória de Cálculo
            </div>
            <div className="text-sm font-semibold text-white">
              {selectedElement
                ? `${selectedElement.tag || 'Sem Tag'} (${TYPE_META[selectedElement.element_type]?.label || selectedElement.element_type})`
                : 'Selecione um Elemento na Prancha'}
            </div>
          </div>
          {selectedElement && <StatusBadge value={selectedElement.validation_status} />}
        </div>

        {!selectedElement ? (
          <div className="p-6 text-xs text-silver-400 space-y-2">
            <p>Clique diretamente sobre qualquer <strong>Pilar, Viga, Laje ou Laje Rampa</strong> na prancha para inspecionar:</p>
            <ul className="list-disc pl-4 space-y-1 text-silver-500">
              <li>Identificação, tipologia e geometria medida em metros</li>
              <li>Inclinação real (i%) e fator √(1+i²) nas Lajes Rampa</li>
              <li>Descontos laterais de lajes nas Vigas e aberturas nas Lajes</li>
              <li>Volume de concreto (m³), área de fôrma (m²) e aço (kg)</li>
              <li>Origem exata (Arquivo, Layer e Handle DXF) e Memória de Cálculo</li>
            </ul>
          </div>
        ) : (
          <div className="p-4 space-y-4 overflow-y-auto flex-1 text-xs">
            <div className="grid grid-cols-3 gap-2">
              <div className="p-2.5 rounded-lg bg-graphite-950 border border-graphite-700/70">
                <div className="text-[10px] text-silver-500">Concreto</div>
                <div className="text-sm font-mono font-semibold text-techblue-400 mt-0.5 tabular-nums">
                  {selectedElement.quantities.concrete_volume_m3 !== null
                    ? `${selectedElement.quantities.concrete_volume_m3.toFixed(4)} m³`
                    : 'Bloqueado'}
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-graphite-950 border border-graphite-700/70">
                <div className="text-[10px] text-silver-500">Fôrma</div>
                <div className="text-sm font-mono font-semibold text-silver-100 mt-0.5 tabular-nums">
                  {selectedElement.quantities.formwork_area_m2 !== null
                    ? `${selectedElement.quantities.formwork_area_m2.toFixed(4)} m²`
                    : 'Bloqueado'}
                </div>
              </div>
              <div className="p-2.5 rounded-lg bg-graphite-950 border border-graphite-700/70">
                <div className="text-[10px] text-silver-500">Aço ({selectedElement.quantities.steel_source})</div>
                <div className="text-sm font-mono font-semibold text-silver-300 mt-0.5 tabular-nums">
                  {(selectedElement.quantities.steel_weight_kg || 0).toFixed(2)} kg
                </div>
              </div>
            </div>

            {selectedElement.is_excluded_from_totals && (
              <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
                Registro excluído automaticamente dos totais por duplicidade geométrica.
              </div>
            )}

            <div className="rounded-lg bg-graphite-950 border border-graphite-700/70 p-3 space-y-1.5">
              <div className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold mb-1">
                Especificações & Origem Rastreável
              </div>
              <RowKV k="Tipo / Subtipo" v={`${selectedElement.element_type} • ${selectedElement.subtype}`} />
              <RowKV k="Pavimento" v={selectedElement.floor_name || 'Sem pavimento'} />

              {selectedElement.element_type === 'PILLAR' && (
                <>
                  <RowKV k="Continuidade" v={selectedElement.continuity} />
                  <RowKV
                    k="Seção Transversal"
                    v={
                      selectedElement.subtype === 'CIRCULAR' && selectedElement.dimensions.diameter_m
                        ? `Ø ${(selectedElement.dimensions.diameter_m * 100).toFixed(1)} cm`
                        : selectedElement.dimensions.width_m && selectedElement.dimensions.length_m
                        ? `${(selectedElement.dimensions.width_m * 100).toFixed(1)} × ${(selectedElement.dimensions.length_m * 100).toFixed(1)} cm`
                        : `Área ${selectedElement.dimensions.section_area_m2?.toFixed(4)} m²`
                    }
                  />
                  <RowKV
                    k="Altura (H)"
                    v={selectedElement.dimensions.height_m ? `${selectedElement.dimensions.height_m.toFixed(3)} m` : 'AUSENTE'}
                  />
                </>
              )}

              {selectedElement.element_type === 'BEAM' && (
                <>
                  <RowKV
                    k="Seção (L × H)"
                    v={`${((selectedElement.dimensions.width_m || 0) * 100).toFixed(1)} × ${
                      selectedElement.dimensions.height_m ? `${(selectedElement.dimensions.height_m * 100).toFixed(1)} cm` : 'AUSENTE'
                    }`}
                  />
                  <RowKV
                    k="Comprimento Total"
                    v={`${(selectedElement.dimensions.length_m || 0).toFixed(3)} m (${selectedElement.raw_metadata?.span_count || 1} vão(s))`}
                  />
                  <RowKV
                    k="Lajes Adjacentes (E/D)"
                    v={`h_esq=${((selectedElement.raw_metadata?.left_slab_thickness_m || 0) * 100).toFixed(0)}cm | h_dir=${((selectedElement.raw_metadata?.right_slab_thickness_m || 0) * 100).toFixed(0)}cm`}
                  />
                </>
              )}

              {(selectedElement.element_type === 'SLAB' || selectedElement.element_type === 'RAMP') && (
                <>
                  {selectedElement.element_type === 'RAMP' && (
                    <>
                      <RowKV
                        k="Área Projetada (Planta)"
                        v={`${Number(selectedElement.raw_metadata?.projected_area_m2 || selectedElement.dimensions.section_area_m2 || 0).toFixed(2)} m²`}
                      />
                      <RowKV
                        k="Declividade (i%)"
                        v={
                          selectedElement.raw_metadata?.slope_pct !== null && selectedElement.raw_metadata?.slope_pct !== undefined
                            ? `${selectedElement.raw_metadata.slope_pct}% (fator ${selectedElement.raw_metadata.slope_factor || 1})`
                            : 'NÃO INFORMADA (0%)'
                        }
                      />
                    </>
                  )}
                  <RowKV
                    k={selectedElement.element_type === 'RAMP' ? 'Área Inclinada Real' : 'Área da Laje'}
                    v={`${(selectedElement.dimensions.section_area_m2 || 0).toFixed(2)} m²`}
                  />
                  <RowKV
                    k="Espessura (h)"
                    v={selectedElement.dimensions.thickness_m ? `${(selectedElement.dimensions.thickness_m * 100).toFixed(1)} cm` : 'AUSENTE'}
                  />
                  <RowKV k="Perímetro" v={`${(selectedElement.dimensions.perimeter_m || 0).toFixed(2)} m`} />
                </>
              )}

              <RowKV k="Prancha Origem" v={selectedElement.origin?.source_filename || '-'} mono />
              <RowKV
                k="Layer / Handle DXF"
                v={`${selectedElement.origin?.source_layer || '-'} • #${selectedElement.origin?.source_handle || '-'}`}
                mono
              />
              <RowKV k="Confiança" v={`${Math.round((selectedElement.confidence_score || 0) * 100)}%`} mono />
            </div>

            {/* Calculation Memories */}
            <div className="space-y-2">
              <div className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold">
                Memória de Cálculo Determinística
              </div>
              {selectedElement.calculation_memories?.length === 0 ? (
                <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-[11px]">
                  Sem memória de cálculo (dimensão obrigatória ausente). Use Edição Controlada para informar e recalcular.
                </div>
              ) : (
                selectedElement.calculation_memories.map((m) => (
                  <div
                    key={m.id}
                    className="p-3 rounded-lg bg-graphite-950 border border-graphite-700/70 space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-silver-200">{m.metric_type}</span>
                      <span className="font-mono text-techblue-400 font-semibold">
                        {m.final_result} {m.unit}
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-silver-300 bg-graphite-900 p-2 rounded border border-graphite-800 break-words">
                      {m.formula_expression}
                    </div>
                    <div className="text-[10px] text-silver-500 flex items-center justify-between">
                      <span>Algoritmo: {m.algorithm_version}</span>
                      {m.is_manual_override && <span className="text-amber-400">Edição Controlada</span>}
                    </div>
                    {m.override_reason && (
                      <div className="text-[10px] text-amber-300/90">Motivo: {m.override_reason}</div>
                    )}
                  </div>
                ))
              )}
            </div>

            {/* Controlled Actions */}
            <div className="pt-2 border-t border-graphite-700/70 flex items-center gap-2">
              {canEdit && (
                <button
                  onClick={() => onEditElement(selectedElement)}
                  className="flex-1 py-2 px-3 rounded-lg bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-silver-100 font-medium flex items-center justify-center gap-1.5"
                >
                  <Edit3 className="h-3.5 w-3.5" /> Edição Controlada
                </button>
              )}
              {canValidate && selectedElement.validation_status !== 'VALIDATED' && (
                <button
                  onClick={() => onValidateElement(selectedElement.id)}
                  disabled={
                    selectedElement.validation_status === 'CRITICAL_BLOCKED' ||
                    validatingId === selectedElement.id
                  }
                  className="flex-1 py-2 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:bg-graphite-800 disabled:text-silver-500 text-white font-semibold flex items-center justify-center gap-1.5"
                >
                  {selectedElement.validation_status === 'CRITICAL_BLOCKED' ? (
                    <>
                      <ShieldAlert className="h-3.5 w-3.5" /> Bloqueado
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {validatingId === selectedElement.id ? 'Validando...' : 'Validar'}
                    </>
                  )}
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function RowKV({ k, v, mono = false }) {
  return (
    <div className="flex items-center justify-between gap-2 text-[11px]">
      <span className="text-silver-500 shrink-0">{k}</span>
      <span className={`text-silver-200 text-right truncate ${mono ? 'font-mono' : ''}`}>{v}</span>
    </div>
  );
}
