import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  CheckCircle2,
  Copy,
  Crosshair,
  Edit3,
  Eye,
  EyeOff,
  Layers,
  Maximize2,
  Search,
  ShieldAlert,
  Sparkles,
  X,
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
  PILLAR: {
    label: 'Pilares',
    singular: 'Pilar',
    color: '#38BDF8',
    bar: 'from-techblue-500 via-techblue-400 to-transparent',
    chip: 'bg-techblue-500/15 border-techblue-400/35 text-techblue-300',
  },
  BEAM: {
    label: 'Vigas',
    singular: 'Viga',
    color: '#10B981',
    bar: 'from-emerald-500 via-emerald-400 to-transparent',
    chip: 'bg-emerald-500/15 border-emerald-400/35 text-emerald-300',
  },
  SLAB: {
    label: 'Lajes',
    singular: 'Laje',
    color: '#818CF8',
    bar: 'from-indigo-500 via-indigo-400 to-transparent',
    chip: 'bg-indigo-500/15 border-indigo-400/35 text-indigo-300',
  },
  RAMP: {
    label: 'Rampas',
    singular: 'Laje Rampa',
    color: '#F59E0B',
    bar: 'from-amber-500 via-amber-400 to-transparent',
    chip: 'bg-amber-500/15 border-amber-400/35 text-amber-300',
  },
  FOUNDATION: {
    label: 'Fundações',
    singular: 'Fundação',
    color: '#14B8A6',
    bar: 'from-teal-500 via-teal-400 to-transparent',
    chip: 'bg-teal-500/15 border-teal-400/35 text-teal-300',
  },
};

const CONFIDENCE_LABELS = {
  geometry: 'Geometria',
  tag_match: 'Rótulo',
  dim_consistency: 'Cotas',
  topology: 'Topologia',
  section_height: 'Seção b/h',
  width_consistency: 'Largura bw',
  slope_precision: 'Declividade',
};

function getElementOverlayStyle(el, isSelected, isHovered) {
  const boost = isSelected || isHovered;
  if (el.is_excluded_from_totals) {
    return {
      fill: boost ? 'rgba(245, 158, 11, 0.38)' : 'rgba(245, 158, 11, 0.14)',
      stroke: isSelected ? '#FDE68A' : '#F59E0B',
      dash: '0.08 0.06',
    };
  }
  if (el.validation_status === 'CRITICAL_BLOCKED') {
    return {
      fill: boost ? 'rgba(244, 63, 94, 0.45)' : 'rgba(244, 63, 94, 0.22)',
      stroke: boost ? '#FDA4AF' : '#F43F5E',
      dash: el.element_type === 'RAMP' ? '0.16 0.08' : undefined,
    };
  }
  if (el.validation_status === 'VALIDATED') {
    return {
      fill: boost ? 'rgba(16, 185, 129, 0.45)' : 'rgba(16, 185, 129, 0.22)',
      stroke: boost ? '#6EE7B7' : '#10B981',
      dash: el.element_type === 'RAMP' ? '0.16 0.08' : undefined,
    };
  }
  if (el.element_type === 'RAMP') {
    return {
      fill: boost ? 'rgba(245, 158, 11, 0.48)' : 'rgba(245, 158, 11, 0.24)',
      stroke: boost ? '#FDE68A' : '#F59E0B',
      dash: '0.18 0.08',
    };
  }
  if (el.element_type === 'SLAB') {
    return {
      fill: boost ? 'rgba(129, 140, 248, 0.36)' : 'rgba(99, 102, 241, 0.12)',
      stroke: boost ? '#C7D2FE' : '#6366F1',
      dash: undefined,
    };
  }
  if (el.element_type === 'FOUNDATION') {
    return {
      fill: boost ? 'rgba(20, 184, 166, 0.48)' : 'rgba(20, 184, 166, 0.22)',
      stroke: boost ? '#5EEAD4' : '#14B8A6',
      dash: undefined,
    };
  }
  if (el.element_type === 'BEAM') {
    return {
      fill: boost ? 'rgba(16, 185, 129, 0.50)' : 'rgba(16, 185, 129, 0.22)',
      stroke: boost ? '#6EE7B7' : '#10B981',
      dash: undefined,
    };
  }
  return {
    fill: boost ? 'rgba(56, 189, 248, 0.50)' : 'rgba(37, 99, 235, 0.30)',
    stroke: boost ? '#7DD3FC' : '#38BDF8',
    dash: undefined,
  };
}

function getElementBoundsAndCenter(el) {
  const g = el?.geometry || {};
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;

  const pushPt = ([x, y]) => {
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  };

  if (g.kind === 'circle' && g.center && g.radius) {
    minX = g.center[0] - g.radius;
    maxX = g.center[0] + g.radius;
    minY = g.center[1] - g.radius;
    maxY = g.center[1] + g.radius;
  } else if (g.kind === 'multipolygon' && g.polygons?.length) {
    g.polygons.forEach((ring) => ring.forEach(pushPt));
  } else if (g.points?.length) {
    g.points.forEach(pushPt);
  } else if (g.centroid?.length === 2) {
    minX = g.centroid[0] - 0.5;
    maxX = g.centroid[0] + 0.5;
    minY = g.centroid[1] - 0.5;
    maxY = g.centroid[1] + 0.5;
  }

  if (!Number.isFinite(minX)) return null;
  const cx = g.centroid?.length === 2 ? g.centroid[0] : (minX + maxX) / 2;
  const cy = g.centroid?.length === 2 ? g.centroid[1] : (minY + maxY) / 2;
  const span = Math.max(maxX - minX, maxY - minY, 0.6);
  return { cx, cy, span };
}

function quickDimSummary(el) {
  const d = el?.dimensions || {};
  if (el.element_type === 'FOUNDATION') {
    if (el.subtype === 'PILE' && d.diameter_m) {
      return `Estaca Ø${(d.diameter_m * 100).toFixed(0)}cm • L=${d.height_m ? `${d.height_m.toFixed(1)}m` : 'PEND'}`;
    }
    return `${(d.width_m ? d.width_m * 100 : 0).toFixed(0)}×${(d.length_m ? d.length_m * 100 : 0).toFixed(0)}cm • H=${d.height_m ? `${d.height_m.toFixed(2)}m` : 'PEND'}`;
  }
  if (el.element_type === 'BEAM') {
    const bw = d.width_m ? (d.width_m * 100).toFixed(0) : '?';
    const bh = d.height_m
      ? (d.height_m * 100).toFixed(0)
      : el.raw_metadata?.is_variable_height
      ? 'VAR'
      : 'PEND';
    return `${bw}×${bh}cm • C=${(d.length_m || 0).toFixed(2)}m`;
  }
  if (el.element_type === 'RAMP') {
    const slope = el.raw_metadata?.slope_pct;
    return `A=${(d.section_area_m2 || 0).toFixed(1)}m²${slope != null ? ` • i=${slope}%` : ''}`;
  }
  if (el.element_type === 'SLAB') {
    return `A=${(d.section_area_m2 || 0).toFixed(1)}m² • h=${d.thickness_m ? `${(d.thickness_m * 100).toFixed(0)}cm` : 'PEND'}`;
  }
  if (el.subtype === 'CIRCULAR' && d.diameter_m) {
    return `Ø${(d.diameter_m * 100).toFixed(0)}cm • H=${d.height_m ? `${d.height_m.toFixed(2)}m` : 'PEND'}`;
  }
  if (d.width_m && d.length_m) {
    return `${(d.width_m * 100).toFixed(0)}×${(d.length_m * 100).toFixed(0)}cm • H=${d.height_m ? `${d.height_m.toFixed(2)}m` : 'PEND'}`;
  }
  return `A=${(d.section_area_m2 || 0).toFixed(3)}m²`;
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
  const viewportRef = useRef(null);
  const canvasRef = useRef(null);
  const svgRef = useRef(null);
  const lastLocalClickIdRef = useRef(null);

  const [viewportSize, setViewportSize] = useState({ width: 800, height: 600 });
  const [hiddenLayers, setHiddenLayers] = useState({});
  const [visibleTypes, setVisibleTypes] = useState({
    PILLAR: true,
    BEAM: true,
    SLAB: true,
    RAMP: true,
    FOUNDATION: true,
  });
  const [showOverlay, setShowOverlay] = useState(true);
  const [showCadTexts, setShowCadTexts] = useState(false);
  const [showLayerPanel, setShowLayerPanel] = useState(true);
  const [cursorCoords, setCursorCoords] = useState(null);
  const [hoveredElementId, setHoveredElementId] = useState(null);
  const [copiedMemoryId, setCopiedMemoryId] = useState(null);

  // Quick element jump search
  const [jumpQuery, setJumpQuery] = useState('');
  const [jumpOpen, setJumpOpen] = useState(false);

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const dragStartRef = useRef({ clientX: 0, clientY: 0, panX: 0, panY: 0 });

  const geom = viewerData?.viewer_geometry;
  // Prefer segmented Main Structural Plan bounds so huge margin cuts don't shrink the plan!
  const bounds = geom?.main_plan_bounds_m || geom?.bounds_m || { min_x: 0, min_y: 0, max_x: 20, max_y: 12 };

  // Observe container resize so Canvas 2D stays razor-sharp (HiDPI) and synced to SVG
  useEffect(() => {
    const node = viewportRef.current;
    if (!node || typeof ResizeObserver === 'undefined') return undefined;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(100, Math.round(entry.contentRect.width));
        const h = Math.max(100, Math.round(entry.contentRect.height));
        setViewportSize((prev) => (prev.width === w && prev.height === h ? prev : { width: w, height: h }));
      }
    });
    ro.observe(node);
    return () => ro.disconnect();
  }, [showLayerPanel, files?.length]);

  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setHiddenLayers({});
    setHoveredElementId(null);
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

  const viewBoxObj = useMemo(() => {
    const vw = baseView.w / zoom;
    const vh = baseView.h / zoom;
    const cx = baseView.x + baseView.w / 2 - pan.x;
    const cy = baseView.y + baseView.h / 2 - pan.y;
    return { vx: cx - vw / 2, vy: cy - vh / 2, vw, vh };
  }, [baseView, zoom, pan]);

  const currentViewBox = `${viewBoxObj.vx} ${viewBoxObj.vy} ${viewBoxObj.vw} ${viewBoxObj.vh}`;

  const strokeUnit = useMemo(() => {
    const base = Math.max(baseView.w, baseView.h) / 520;
    return Math.max(0.006, base / Math.sqrt(zoom));
  }, [baseView, zoom]);

  const layerColorMap = useMemo(() => {
    const map = {};
    (geom?.layers || []).forEach((l, i) => {
      const u = l.toUpperCase();
      if (u.includes('PILAR') || ['2', '02', '3', '03', '4', '04'].includes(l)) map[l] = '#60A5FA';
      else if (u.includes('VIGA') || ['1', '01'].includes(l)) map[l] = '#34D399';
      else if (u.includes('LAJE') || ['18', '19', '64', '66'].includes(l)) map[l] = '#818CF8';
      else if (u.includes('EIXO')) map[l] = '#334155';
      else map[l] = LAYER_COLORS[i % LAYER_COLORS.length];
    });
    return map;
  }, [geom]);

  // Pre-group background CAD primitives by layer for ultra-fast batched Canvas 2D rendering
  const batchedCadByLayer = useMemo(() => {
    if (!geom) return [];
    const groups = new Map();
    const ensure = (ly) => {
      if (!groups.has(ly)) groups.set(ly, { layer: ly, lines: [], polylines: [], circles: [] });
      return groups.get(ly);
    };
    (geom.lines || []).forEach((ln) => ensure(ln.layer).lines.push(ln));
    (geom.polylines || []).forEach((pl) => ensure(pl.layer).polylines.push(pl));
    (geom.circles || []).forEach((ci) => ensure(ci.layer).circles.push(ci));
    return Array.from(groups.values());
  }, [geom]);

  // 60 FPS HiDPI Canvas 2D CAD Background Renderer (synced pixel-exact with SVG xMidYMid meet!)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const { width: rectW, height: rectH } = viewportSize;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const targetW = Math.round(rectW * dpr);
    const targetH = Math.round(rectH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rectW, rectH);

    if (!batchedCadByLayer.length) return;

    const { vx, vy, vw, vh } = viewBoxObj;
    const scale = Math.min(rectW / vw, rectH / vh);
    const offsetX = (rectW - vw * scale) / 2;
    const offsetY = (rectH - vh * scale) / 2;

    // Visible world viewport bounds for fast culling
    const visMinX = vx - offsetX / scale;
    const visMaxX = visMinX + rectW / scale;
    const visMinY = vy - offsetY / scale;
    const visMaxY = visMinY + rectH / scale;

    ctx.save();
    ctx.translate(offsetX - vx * scale, offsetY - vy * scale);
    ctx.scale(scale, scale);
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    const baseLineW = Math.max(strokeUnit * 0.75, 0.9 / scale);

    for (const grp of batchedCadByLayer) {
      if (hiddenLayers[grp.layer]) continue;
      ctx.strokeStyle = layerColorMap[grp.layer] || '#475569';
      ctx.globalAlpha = grp.layer === '99' ? 0.25 : 0.68;

      if (grp.lines.length > 0) {
        ctx.lineWidth = baseLineW;
        ctx.beginPath();
        for (let i = 0; i < grp.lines.length; i += 1) {
          const ln = grp.lines[i];
          const y1 = -ln.y1;
          const y2 = -ln.y2;
          // Fast frustum culling
          if (
            (ln.x1 < visMinX && ln.x2 < visMinX) ||
            (ln.x1 > visMaxX && ln.x2 > visMaxX) ||
            (y1 < visMinY && y2 < visMinY) ||
            (y1 > visMaxY && y2 > visMaxY)
          ) {
            continue;
          }
          ctx.moveTo(ln.x1, y1);
          ctx.lineTo(ln.x2, y2);
        }
        ctx.stroke();
      }

      if (grp.polylines.length > 0) {
        ctx.lineWidth = baseLineW * 1.15;
        ctx.beginPath();
        for (let i = 0; i < grp.polylines.length; i += 1) {
          const pts = grp.polylines[i].points;
          if (!pts || pts.length < 2) continue;
          ctx.moveTo(pts[0][0], -pts[0][1]);
          for (let k = 1; k < pts.length; k += 1) {
            ctx.lineTo(pts[k][0], -pts[k][1]);
          }
        }
        ctx.stroke();
      }

      if (grp.circles.length > 0) {
        ctx.lineWidth = baseLineW * 1.15;
        ctx.beginPath();
        for (let i = 0; i < grp.circles.length; i += 1) {
          const ci = grp.circles[i];
          const cy = -ci.cy;
          if (ci.cx + ci.r < visMinX || ci.cx - ci.r > visMaxX || cy + ci.r < visMinY || cy - ci.r > visMaxY) {
            continue;
          }
          ctx.moveTo(ci.cx + ci.r, cy);
          ctx.arc(ci.cx, cy, ci.r, 0, Math.PI * 2);
        }
        ctx.stroke();
      }
    }

    ctx.restore();
  }, [batchedCadByLayer, hiddenLayers, layerColorMap, viewBoxObj, viewportSize, strokeUnit]);

  const focusCameraOnElement = useCallback(
    (el) => {
      if (!el) return;
      const boxInfo = getElementBoundsAndCenter(el);
      if (!boxInfo) return;
      const fitRatio = Math.min(baseView.w, baseView.h) / Math.max(boxInfo.span * 3.2, 2.5);
      const targetZoom = Math.max(1.6, Math.min(11, fitRatio));
      const baseCx = baseView.x + baseView.w / 2;
      const baseCy = baseView.y + baseView.h / 2;
      setZoom(targetZoom);
      setPan({
        x: baseCx - boxInfo.cx,
        y: baseCy + boxInfo.cy,
      });
    },
    [baseView]
  );

  // All elements belonging to current file
  const allFileElements = useMemo(
    () => elements.filter((e) => !selectedFileId || e.origin?.source_file_id === selectedFileId),
    [elements, selectedFileId]
  );

  // Auto-focus camera when selectedElementId changes externally (Table / Audit / Search)
  useEffect(() => {
    if (!selectedElementId || !geom) return;
    if (lastLocalClickIdRef.current === selectedElementId) {
      lastLocalClickIdRef.current = null;
      return;
    }
    const target = allFileElements.find((e) => e.id === selectedElementId);
    if (target) {
      if (visibleTypes[target.element_type] === false) {
        setVisibleTypes((prev) => ({ ...prev, [target.element_type]: true }));
      }
      setShowOverlay(true);
      focusCameraOnElement(target);
    }
  }, [selectedElementId, geom, allFileElements, focusCameraOnElement]);

  // Render order: Slabs -> Ramps -> Beams -> Pillars
  const fileElements = useMemo(() => {
    const zOrder = { SLAB: 0, RAMP: 1, BEAM: 2, PILLAR: 3 };
    return allFileElements
      .filter((e) => visibleTypes[e.element_type] !== false)
      .sort((a, b) => (zOrder[a.element_type] ?? 4) - (zOrder[b.element_type] ?? 4));
  }, [allFileElements, visibleTypes]);

  const countsByType = useMemo(() => {
    const c = { PILLAR: 0, BEAM: 0, SLAB: 0, RAMP: 0, FOUNDATION: 0 };
    allFileElements.forEach((e) => {
      if (c[e.element_type] !== undefined) c[e.element_type] += 1;
    });
    return c;
  }, [allFileElements]);

  const jumpMatches = useMemo(() => {
    const q = jumpQuery.trim().toLowerCase();
    if (!q) return [];
    return allFileElements
      .filter((el) => {
        const hay = `${el.tag || ''} ${el.element_type} ${el.subtype} ${el.origin?.source_handle || ''}`.toLowerCase();
        return hay.includes(q);
      })
      .slice(0, 8);
  }, [allFileElements, jumpQuery]);

  const selectedElement = useMemo(
    () => elements.find((e) => e.id === selectedElementId) || null,
    [elements, selectedElementId]
  );

  const hoveredElement = useMemo(
    () => (hoveredElementId ? allFileElements.find((e) => e.id === hoveredElementId) || null : null),
    [allFileElements, hoveredElementId]
  );

  const handleWheel = (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.18 : 0.85;
    setZoom((z) => Math.max(0.35, Math.min(28, z * factor)));
  };

  const handleMouseDown = (e) => {
    if (e.button !== 0) return;
    setDragging(true);
    dragStartRef.current = { clientX: e.clientX, clientY: e.clientY, panX: pan.x, panY: pan.y };
  };

  const handleMouseMove = (e) => {
    if (svgRef.current) {
      const rect = svgRef.current.getBoundingClientRect();
      const { vx, vy, vw, vh } = viewBoxObj;
      const scale = Math.min(rect.width / vw, rect.height / vh);
      const offsetX = (rect.width - vw * scale) / 2;
      const offsetY = (rect.height - vh * scale) / 2;
      const worldX = vx + (e.clientX - rect.left - offsetX) / scale;
      const worldY = -(vy + (e.clientY - rect.top - offsetY) / scale);
      setCursorCoords({ x: worldX, y: worldY });

      if (dragging) {
        const dxPx = e.clientX - dragStartRef.current.clientX;
        const dyPx = e.clientY - dragStartRef.current.clientY;
        setPan({
          x: dragStartRef.current.panX + dxPx / scale,
          y: dragStartRef.current.panY + dyPx / scale,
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

  const handleJumpSelect = (el) => {
    if (visibleTypes[el.element_type] === false) {
      setVisibleTypes((prev) => ({ ...prev, [el.element_type]: true }));
    }
    setShowOverlay(true);
    lastLocalClickIdRef.current = null;
    onSelectElement(el.id);
    focusCameraOnElement(el);
    setJumpQuery('');
    setJumpOpen(false);
  };

  const handleCopyFormula = async (mem) => {
    try {
      await navigator.clipboard.writeText(
        `${mem.metric_type}: ${mem.formula_expression} = ${mem.final_result} ${mem.unit}`
      );
      setCopiedMemoryId(mem.id);
      setTimeout(() => setCopiedMemoryId((cur) => (cur === mem.id ? null : cur)), 1600);
    } catch {
      // Clipboard API unavailable
    }
  };

  if (!files || files.length === 0) {
    return (
      <div className="sqi-card p-12 text-center">
        <div className="h-12 w-12 rounded-2xl bg-techblue-500/15 border border-techblue-400/25 text-techblue-300 flex items-center justify-center mx-auto mb-4">
          <Layers className="h-6 w-6" />
        </div>
        <p className="text-sm font-display font-semibold text-white">
          Nenhuma prancha DXF/DWG processada nesta revisão
        </p>
        <p className="text-xs text-silver-400 mt-1.5">
          Vá até a aba <span className="text-techblue-300 font-semibold">Central de Importação</span> para enviar um arquivo{' '}
          <span className="font-mono text-techblue-300">.dxf</span> ou <span className="font-mono text-techblue-300">.dwg</span>.
        </p>
      </div>
    );
  }

  const selTypeMeta = selectedElement ? TYPE_META[selectedElement.element_type] || TYPE_META.PILLAR : null;
  const confBreakdown = selectedElement?.raw_metadata?.confidence_breakdown;

  return (
    <div className="grid lg:grid-cols-12 gap-4">
      {/* Main CAD Canvas */}
      <div className="lg:col-span-8 flex flex-col sqi-card overflow-hidden">
        {/* Top Engineering Toolbar */}
        <div className="px-4 py-3 border-b border-white/[0.06] bg-graphite-900/95 flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedFileId || ''}
              onChange={(e) => onSelectFile(e.target.value)}
              className="bg-graphite-950/90 border border-white/[0.09] rounded-xl px-3 py-1.5 text-xs font-mono text-silver-100 focus:outline-none focus:border-techblue-400/70 max-w-[235px]"
            >
              {files.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.original_filename} (v{f.version_number} • {f.effective_unit || f.file_format})
                </option>
              ))}
            </select>

            {/* Quick Element Jump Search */}
            <div className="relative">
              <Search className="h-3.5 w-3.5 text-silver-500 absolute left-2.5 top-2 pointer-events-none" />
              <input
                value={jumpQuery}
                onFocus={() => setJumpOpen(true)}
                onBlur={() => setTimeout(() => setJumpOpen(false), 160)}
                onChange={(e) => {
                  setJumpQuery(e.target.value);
                  setJumpOpen(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && jumpMatches.length > 0) {
                    e.preventDefault();
                    handleJumpSelect(jumpMatches[0]);
                  }
                  if (e.key === 'Escape') {
                    setJumpQuery('');
                    setJumpOpen(false);
                  }
                }}
                placeholder="Ir para P01, V19, L44..."
                className="w-44 focus:w-52 transition-all pl-8 pr-7 py-1.5 rounded-xl bg-graphite-950/90 border border-white/[0.09] text-xs font-mono text-white placeholder:text-silver-500 focus:outline-none focus:border-techblue-400/70"
              />
              {jumpQuery && (
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    setJumpQuery('');
                  }}
                  className="absolute right-2 top-2 text-silver-500 hover:text-white"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}

              {jumpOpen && jumpQuery.trim().length > 0 && (
                <div className="absolute left-0 top-full mt-1.5 w-64 rounded-xl border border-white/[0.1] bg-graphite-900/95 backdrop-blur-xl shadow-surface z-30 overflow-hidden">
                  {jumpMatches.length === 0 ? (
                    <div className="px-3 py-2.5 text-[11px] text-silver-500">
                      Nenhum elemento encontrado nesta prancha.
                    </div>
                  ) : (
                    <div className="divide-y divide-white/[0.05]">
                      {jumpMatches.map((m) => {
                        const meta = TYPE_META[m.element_type] || TYPE_META.PILLAR;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            onMouseDown={(e) => {
                              e.preventDefault();
                              handleJumpSelect(m);
                            }}
                            className="w-full px-3 py-2 text-left hover:bg-white/[0.05] flex items-center justify-between gap-2 transition-colors"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <span
                                className="h-2 w-2 rounded-full shrink-0"
                                style={{ backgroundColor: meta.color }}
                              />
                              <span className="font-mono text-xs font-semibold text-white truncate">
                                {m.tag || `#${m.origin?.source_handle}`}
                              </span>
                              <span className="text-[10px] text-silver-500 truncate">{meta.singular}</span>
                            </div>
                            <span className="font-mono text-[10px] text-techblue-300 tabular-nums shrink-0">
                              {m.quantities?.concrete_volume_m3 != null
                                ? `${m.quantities.concrete_volume_m3.toFixed(2)} m³`
                                : 'PEND'}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Right Controls */}
          <div className="flex flex-wrap items-center gap-1.5">
            <div className="flex items-center gap-1 p-0.5 rounded-xl bg-graphite-950/90 border border-white/[0.07]">
              {Object.entries(TYPE_META).map(([key, meta]) => {
                const active = visibleTypes[key];
                return (
                  <button
                    key={key}
                    onClick={() => toggleType(key)}
                    className={`px-2 py-1 rounded-lg text-[11px] font-medium flex items-center gap-1.5 transition-all ${
                      active ? 'bg-white/[0.08] text-white' : 'text-silver-500 hover:text-silver-300'
                    }`}
                  >
                    <span
                      className="h-2 w-2 rounded-full transition-opacity"
                      style={{
                        backgroundColor: active ? meta.color : '#334155',
                        boxShadow: active ? `0 0 8px ${meta.color}` : 'none',
                      }}
                    />
                    {meta.label}
                    <span className="font-mono text-[10px] text-silver-400 tabular-nums">
                      {countsByType[key]}
                    </span>
                  </button>
                );
              })}
            </div>

            <button
              onClick={() => setShowOverlay((v) => !v)}
              className={`px-2.5 py-1.5 rounded-xl text-[11px] font-medium border transition-colors ${
                showOverlay
                  ? 'bg-techblue-500/15 border-techblue-400/40 text-techblue-300'
                  : 'bg-white/[0.03] border-white/[0.08] text-silver-400 hover:text-white'
              }`}
            >
              Sobreposição
            </button>
            <button
              onClick={() => setShowLayerPanel((v) => !v)}
              className={`px-2.5 py-1.5 rounded-xl text-[11px] font-medium border flex items-center gap-1.5 transition-colors ${
                showLayerPanel
                  ? 'bg-white/[0.09] border-white/[0.15] text-white'
                  : 'bg-white/[0.03] border-white/[0.08] text-silver-400 hover:text-white'
              }`}
            >
              <Layers className="h-3.5 w-3.5" /> Camadas
            </button>
          </div>
        </div>

        {/* Viewport + Layer Drawer */}
        <div className="relative flex-1 min-h-[600px] flex cad-grid-bg">
          {showLayerPanel && geom?.layers?.length > 0 && (
            <div className="w-48 shrink-0 border-r border-white/[0.06] bg-graphite-900/95 backdrop-blur-md p-3 overflow-y-auto max-h-[600px]">
              <div className="text-[10px] uppercase tracking-widest font-semibold text-silver-500 mb-2.5 px-1">
                Camadas DXF ({geom.layers.length})
              </div>
              <div className="space-y-1">
                {geom.layers.map((layer) => {
                  const hidden = Boolean(hiddenLayers[layer]);
                  return (
                    <button
                      key={layer}
                      onClick={() => toggleLayer(layer)}
                      className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-[11px] font-mono transition-colors ${
                        hidden
                          ? 'text-silver-500 bg-transparent hover:bg-white/[0.02]'
                          : 'text-silver-200 bg-white/[0.04] hover:bg-white/[0.07]'
                      }`}
                    >
                      <span className="flex items-center gap-2 truncate">
                        <span
                          className="h-2 w-2 rounded-full shrink-0"
                          style={{ backgroundColor: hidden ? '#334155' : layerColorMap[layer] }}
                        />
                        <span className="truncate">{layer}</span>
                      </span>
                      {hidden ? (
                        <EyeOff className="h-3 w-3 shrink-0 opacity-60" />
                      ) : (
                        <Eye className="h-3 w-3 shrink-0 text-silver-400" />
                      )}
                    </button>
                  );
                })}
              </div>

              <div className="mt-4 pt-3 border-t border-white/[0.06]">
                <label className="flex items-center gap-2 text-[11px] text-silver-300 cursor-pointer select-none px-1">
                  <input
                    type="checkbox"
                    checked={showCadTexts}
                    onChange={(e) => setShowCadTexts(e.target.checked)}
                    className="rounded border-white/20 bg-graphite-950 text-techblue-500 focus:ring-0"
                  />
                  Textos CAD originais
                </label>
              </div>

              <div className="mt-4 pt-3 border-t border-white/[0.06] space-y-1.5 text-[10px] text-silver-400 px-1">
                <div className="font-semibold uppercase tracking-wider text-silver-500">
                  Legenda Estrutural
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-sm bg-techblue-500/40 border border-techblue-400" /> Pilares
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500/40 border border-emerald-400" /> Vigas
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-sm bg-indigo-500/30 border border-indigo-400" /> Lajes
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-sm bg-amber-500/40 border border-amber-400 border-dashed" /> Lajes Rampa
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-sm bg-teal-500/40 border border-teal-400" /> Fundações
                </div>
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-sm bg-rose-500/40 border border-rose-400" /> Crítico Bloqueado
                </div>
              </div>
            </div>
          )}

          {/* Hybrid 60 FPS Canvas 2D Background + Interactive SVG Overlay */}
          <div ref={viewportRef} className="relative flex-1 h-[600px] overflow-hidden">
            {/* GPU-accelerated Canvas layer for all CAD background lines/polylines/circles */}
            <canvas
              ref={canvasRef}
              className="absolute inset-0 w-full h-full pointer-events-none"
            />

            {/* Transparent interactive SVG layer exclusively for semantic elements & CAD texts */}
            <svg
              ref={svgRef}
              viewBox={currentViewBox}
              onWheel={handleWheel}
              onMouseDown={handleMouseDown}
              onMouseMove={handleMouseMove}
              onMouseUp={handleMouseUp}
              onMouseLeave={() => {
                handleMouseUp();
                setHoveredElementId(null);
              }}
              className={`relative z-10 w-full h-full select-none ${dragging ? 'cursor-grabbing' : 'cursor-grab'}`}
            >
              {/* Optional CAD Texts */}
              {showCadTexts &&
                (geom?.texts || []).map((t, idx) =>
                  hiddenLayers[t.layer] ? null : (
                    <text
                      key={`tx-${t.handle}-${idx}`}
                      x={t.x}
                      y={-t.y}
                      fill="#94A3B8"
                      fontSize={Math.max(0.14, Math.min(0.3, t.height_m || 0.18))}
                      fontFamily="JetBrains Mono, monospace"
                      style={{ pointerEvents: 'none' }}
                    >
                      {t.text}
                    </text>
                  )
                )}

              {/* Semantic Recognized Elements Overlay */}
              {showOverlay &&
                fileElements.map((el) => {
                  const isSelected = el.id === selectedElementId;
                  const isHovered = el.id === hoveredElementId;
                  const style = getElementOverlayStyle(el, isSelected, isHovered);
                  const g = el.geometry || {};
                  const centroid = g.centroid || [0, 0];
                  const labelText =
                    el.element_type === 'RAMP' && el.raw_metadata?.slope_pct
                      ? `${el.tag || 'RAMPA'} (${el.raw_metadata.slope_pct}%)`
                      : el.tag || 'S/TAG';

                  return (
                    <g
                      key={el.id}
                      onMouseEnter={() => setHoveredElementId(el.id)}
                      onMouseLeave={() => setHoveredElementId((cur) => (cur === el.id ? null : cur))}
                      onClick={(e) => {
                        e.stopPropagation();
                        lastLocalClickIdRef.current = el.id;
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
                          strokeWidth={isSelected ? strokeUnit * 3.5 : isHovered ? strokeUnit * 2.6 : strokeUnit * 1.8}
                          strokeDasharray={style.dash}
                        />
                      ) : g.kind === 'multipolygon' && g.polygons?.length ? (
                        g.polygons.map((ring, rIdx) => (
                          <polygon
                            key={`${el.id}-p-${rIdx}`}
                            points={ring.map(([x, y]) => `${x},${-y}`).join(' ')}
                            fill={style.fill}
                            stroke={style.stroke}
                            strokeWidth={isSelected ? strokeUnit * 3.4 : isHovered ? strokeUnit * 2.4 : strokeUnit * 1.5}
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
                              ? strokeUnit * 3.5
                              : isHovered
                              ? strokeUnit * 2.6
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
                          r={Math.max(0.45, strokeUnit * 18)}
                          fill="none"
                          stroke="#38BDF8"
                          strokeWidth={strokeUnit * 1.8}
                          strokeDasharray={`${strokeUnit * 4.5} ${strokeUnit * 3}`}
                        />
                      )}

                      {(el.element_type !== 'BEAM' || isSelected || isHovered || zoom >= 2.2) && (
                        <text
                          x={centroid[0]}
                          y={-centroid[1]}
                          textAnchor="middle"
                          dominantBaseline="central"
                          fill={
                            el.element_type === 'SLAB'
                              ? '#C7D2FE'
                              : el.element_type === 'RAMP'
                              ? '#FDE68A'
                              : '#FFFFFF'
                          }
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

            {/* Floating Hover Element HUD (Top-Right) */}
            {hoveredElement && (
              <div className="pointer-events-none absolute top-3 right-3 z-20 px-3.5 py-2.5 rounded-xl bg-graphite-950/90 backdrop-blur-xl border border-white/[0.12] shadow-surface text-xs max-w-xs">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: (TYPE_META[hoveredElement.element_type] || TYPE_META.PILLAR).color }}
                    />
                    <span className="font-mono font-bold text-white">
                      {hoveredElement.tag || `#${hoveredElement.origin?.source_handle}`}
                    </span>
                    <span className="text-[10px] text-silver-400">
                      {(TYPE_META[hoveredElement.element_type] || TYPE_META.PILLAR).singular}
                    </span>
                  </div>
                  <StatusBadge value={hoveredElement.validation_status} />
                </div>
                <div className="mt-1.5 font-mono text-[11px] text-silver-300">
                  {quickDimSummary(hoveredElement)}
                </div>
                <div className="mt-1.5 pt-1.5 border-t border-white/[0.06] flex items-center gap-3 font-mono text-[11px] tabular-nums">
                  <span className="text-techblue-300 font-semibold">
                    {hoveredElement.quantities?.concrete_volume_m3 != null
                      ? `${hoveredElement.quantities.concrete_volume_m3.toFixed(3)} m³`
                      : 'Concreto PEND'}
                  </span>
                  <span className="text-silver-300">
                    {hoveredElement.quantities?.formwork_area_m2 != null
                      ? `${hoveredElement.quantities.formwork_area_m2.toFixed(2)} m²`
                      : 'Fôrma PEND'}
                  </span>
                </div>
              </div>
            )}

            {/* Floating Bottom-Left Coordinate HUD */}
            <div className="absolute bottom-3 left-3 z-20 px-3.5 py-1.5 rounded-xl bg-graphite-950/90 backdrop-blur-xl border border-white/[0.09] text-[11px] font-mono text-silver-300 flex flex-wrap items-center gap-x-4 gap-y-1 shadow-card">
              <span className="text-techblue-300 font-semibold tabular-nums">{(zoom * 100).toFixed(0)}%</span>
              <span>Unid: {viewerData?.effective_unit || '-'}</span>
              <span>Visíveis: {fileElements.length}</span>
              <span className="text-emerald-400/90 hidden sm:inline">Canvas 60fps</span>
              {cursorCoords && (
                <span className="tabular-nums text-silver-400">
                  X: <span className="text-silver-200">{cursorCoords.x.toFixed(2)}</span> m | Y:{' '}
                  <span className="text-silver-200">{cursorCoords.y.toFixed(2)}</span> m
                </span>
              )}
            </div>

            {/* Floating Bottom-Right Camera Controls Pill */}
            <div className="absolute bottom-3 right-3 z-20 p-1 rounded-xl bg-graphite-950/90 backdrop-blur-xl border border-white/[0.09] shadow-card flex items-center gap-1">
              <button
                onClick={() => setZoom((z) => Math.min(28, z * 1.3))}
                title="Aumentar zoom"
                className="p-1.5 rounded-lg hover:bg-white/[0.08] text-silver-200 transition-colors"
              >
                <ZoomIn className="h-4 w-4" />
              </button>
              <button
                onClick={() => setZoom((z) => Math.max(0.35, z * 0.77))}
                title="Diminuir zoom"
                className="p-1.5 rounded-lg hover:bg-white/[0.08] text-silver-200 transition-colors"
              >
                <ZoomOut className="h-4 w-4" />
              </button>
              <div className="w-px h-4 bg-white/[0.08] mx-0.5" />
              {selectedElement && (
                <button
                  onClick={() => focusCameraOnElement(selectedElement)}
                  title="Focar elemento selecionado"
                  className="p-1.5 rounded-lg hover:bg-techblue-500/20 text-techblue-300 transition-colors"
                >
                  <Crosshair className="h-4 w-4" />
                </button>
              )}
              <button
                onClick={() => {
                  setZoom(1);
                  setPan({ x: 0, y: 0 });
                }}
                title="Enquadrar planta principal"
                className="p-1.5 rounded-lg hover:bg-white/[0.08] text-silver-200 transition-colors"
              >
                <Maximize2 className="h-4 w-4" />
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Right Inspector & Auditable Calculation Memory */}
      <div className="lg:col-span-4 sqi-card relative flex flex-col max-h-[662px] overflow-hidden">
        {selTypeMeta && (
          <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${selTypeMeta.bar}`} />
        )}

        <div className="px-4 py-3.5 border-b border-white/[0.06] bg-graphite-900/95 flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="text-[10px] uppercase tracking-widest text-techblue-400 font-semibold flex items-center gap-1.5">
              <Sparkles className="h-3 w-3" />
              Inspeção & Memória de Cálculo
            </div>
            <div className="text-sm font-display font-bold text-white mt-0.5 flex items-center gap-2 truncate">
              {selectedElement ? (
                <>
                  <span className="font-mono">{selectedElement.tag || 'Sem Tag'}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-sans font-semibold border ${
                      selTypeMeta?.chip || ''
                    }`}
                  >
                    {selTypeMeta?.singular || selectedElement.element_type}
                  </span>
                </>
              ) : (
                'Selecione um Elemento'
              )}
            </div>
          </div>
          {selectedElement && (
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                onClick={() => focusCameraOnElement(selectedElement)}
                title="Centralizar elemento na prancha"
                className="p-1.5 rounded-lg bg-white/[0.04] hover:bg-techblue-500/20 border border-white/[0.08] text-techblue-300 transition-colors"
              >
                <Crosshair className="h-3.5 w-3.5" />
              </button>
              <StatusBadge value={selectedElement.validation_status} />
            </div>
          )}
        </div>

        {!selectedElement ? (
          <div className="p-6 text-xs text-silver-400 space-y-4 flex-1 flex flex-col justify-center">
            <div className="p-4 rounded-xl bg-graphite-950/70 border border-white/[0.06] space-y-2.5">
              <p className="text-silver-200 font-medium">
                Clique sobre qualquer <span className="text-techblue-300">Pilar</span>,{' '}
                <span className="text-emerald-300">Viga</span>, <span className="text-indigo-300">Laje</span> ou{' '}
                <span className="text-amber-300">Laje Rampa</span> na prancha (ou use a busca rápida acima):
              </p>
              <ul className="space-y-1.5 text-[11px] text-silver-400">
                <li className="flex items-start gap-2">
                  <span className="h-1.5 w-1.5 rounded-full bg-techblue-400 mt-1.5 shrink-0" />
                  Identificação, tipologia e geometria medida em metros
                </li>
                <li className="flex items-start gap-2">
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-400 mt-1.5 shrink-0" />
                  Declividade real (i%) e fator √(1+i²) nas Lajes Rampa
                </li>
                <li className="flex items-start gap-2">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 mt-1.5 shrink-0" />
                  Descontos laterais assimétricos de lajes e nós Viga × Viga
                </li>
                <li className="flex items-start gap-2">
                  <span className="h-1.5 w-1.5 rounded-full bg-indigo-400 mt-1.5 shrink-0" />
                  Origem exata (Arquivo, Layer, Handle DXF) e Score Explicável
                </li>
              </ul>
            </div>
          </div>
        ) : (
          <div className="p-4 space-y-4 overflow-y-auto flex-1 text-xs">
            {/* Key Metric Trio */}
            <div className="grid grid-cols-3 gap-2">
              <div className="p-2.5 rounded-xl bg-graphite-950/90 border border-white/[0.07]">
                <div className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold">Concreto</div>
                <div className="text-sm font-mono font-bold text-techblue-300 mt-1 tabular-nums">
                  {selectedElement.quantities.concrete_volume_m3 !== null
                    ? `${selectedElement.quantities.concrete_volume_m3.toFixed(4)} m³`
                    : 'Bloqueado'}
                </div>
              </div>
              <div className="p-2.5 rounded-xl bg-graphite-950/90 border border-white/[0.07]">
                <div className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold">Fôrma</div>
                <div className="text-sm font-mono font-bold text-silver-100 mt-1 tabular-nums">
                  {selectedElement.quantities.formwork_area_m2 !== null
                    ? `${selectedElement.quantities.formwork_area_m2.toFixed(4)} m²`
                    : 'Bloqueado'}
                </div>
              </div>
              <div className="p-2.5 rounded-xl bg-graphite-950/90 border border-white/[0.07]">
                <div className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold truncate">
                  Aço ({selectedElement.quantities.steel_source})
                </div>
                <div className="text-sm font-mono font-bold text-silver-300 mt-1 tabular-nums">
                  {(selectedElement.quantities.steel_weight_kg || 0).toFixed(2)} kg
                </div>
              </div>
            </div>

            {selectedElement.is_excluded_from_totals && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
                Registro excluído automaticamente dos totais por regra de auditoria / transição ou duplicidade geométrica.
              </div>
            )}

            {/* Traceable Specifications */}
            <div className="rounded-xl bg-graphite-950/80 border border-white/[0.07] p-3.5 space-y-2">
              <div className="text-[10px] uppercase tracking-widest text-silver-500 font-semibold">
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
                    v={
                      selectedElement.dimensions.height_m
                        ? `${selectedElement.dimensions.height_m.toFixed(3)} m`
                        : 'AUSENTE'
                    }
                  />
                </>
              )}

              {selectedElement.element_type === 'BEAM' && (
                <>
                  <RowKV
                    k="Seção (L × H)"
                    v={`${((selectedElement.dimensions.width_m || 0) * 100).toFixed(1)} × ${
                      selectedElement.dimensions.height_m
                        ? `${(selectedElement.dimensions.height_m * 100).toFixed(1)} cm`
                        : selectedElement.raw_metadata?.is_variable_height
                        ? 'VARIÁVEL (VAR)'
                        : 'AUSENTE'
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
                  {selectedElement.raw_metadata?.beam_intersection_deduction_m3 > 0 && (
                    <RowKV
                      k="Desconto Nós Viga×Viga"
                      v={`-${Number(selectedElement.raw_metadata.beam_intersection_deduction_m3).toFixed(4)} m³ (${(selectedElement.raw_metadata.intersected_primary_beams || []).join(', ')})`}
                      mono
                    />
                  )}
                </>
              )}

              {(selectedElement.element_type === 'SLAB' || selectedElement.element_type === 'RAMP') && (
                <>
                  {selectedElement.element_type === 'RAMP' && (
                    <>
                      <RowKV
                        k="Área Projetada"
                        v={`${Number(selectedElement.raw_metadata?.projected_area_m2 || selectedElement.dimensions.section_area_m2 || 0).toFixed(2)} m²`}
                      />
                      <RowKV
                        k="Declividade (i%)"
                        v={
                          selectedElement.raw_metadata?.slope_pct !== null &&
                          selectedElement.raw_metadata?.slope_pct !== undefined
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
                    v={
                      selectedElement.dimensions.thickness_m
                        ? `${(selectedElement.dimensions.thickness_m * 100).toFixed(1)} cm`
                        : 'AUSENTE'
                    }
                  />
                  <RowKV k="Perímetro" v={`${(selectedElement.dimensions.perimeter_m || 0).toFixed(2)} m`} />
                </>
              )}

              {selectedElement.element_type === 'FOUNDATION' && (
                <>
                  {selectedElement.subtype === 'PILE' ? (
                    <RowKV
                      k="Diâmetro × Comprimento"
                      v={`Ø ${((selectedElement.dimensions.diameter_m || 0) * 100).toFixed(0)} cm × ${
                        selectedElement.dimensions.height_m ? `${selectedElement.dimensions.height_m.toFixed(2)} m` : 'AUSENTE'
                      }`}
                    />
                  ) : (
                    <>
                      <RowKV
                        k="Base (L × C)"
                        v={`${((selectedElement.dimensions.width_m || 0) * 100).toFixed(1)} × ${((selectedElement.dimensions.length_m || 0) * 100).toFixed(1)} cm`}
                      />
                      <RowKV
                        k="Altura (H)"
                        v={selectedElement.dimensions.height_m ? `${selectedElement.dimensions.height_m.toFixed(3)} m` : 'AUSENTE'}
                      />
                      {selectedElement.raw_metadata?.top_width_m && (
                        <RowKV
                          k="Topo Tronco (a2 × b2)"
                          v={`${(selectedElement.raw_metadata.top_width_m * 100).toFixed(0)} × ${(selectedElement.raw_metadata.top_length_m * 100).toFixed(0)} cm (h0=${((selectedElement.raw_metadata.base_skirt_height_m || 0) * 100).toFixed(0)}cm)`}
                        />
                      )}
                      {selectedElement.raw_metadata?.nested_piles_count > 0 && (
                        <RowKV
                          k="Estacas no Bloco"
                          v={`${selectedElement.raw_metadata.nested_piles_count} un${
                            selectedElement.raw_metadata.nested_pile_diameter_m
                              ? ` (Ø${(selectedElement.raw_metadata.nested_pile_diameter_m * 100).toFixed(0)}cm)`
                              : ''
                          }`}
                        />
                      )}
                    </>
                  )}
                </>
              )}

              <RowKV k="Prancha Origem" v={selectedElement.origin?.source_filename || '-'} mono />
              <RowKV
                k="Layer / Handle DXF"
                v={`${selectedElement.origin?.source_layer || '-'} • #${selectedElement.origin?.source_handle || '-'}`}
                mono
              />

              {/* Calibrated Confidence Breakdown */}
              <div className="pt-1.5 border-t border-white/[0.06] space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-silver-400">Confiança Calibrada</span>
                  <div className="flex items-center gap-2">
                    <div className="w-20 h-1.5 rounded-full bg-graphite-800 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-techblue-400"
                        style={{ width: `${Math.round((selectedElement.confidence_score || 0) * 100)}%` }}
                      />
                    </div>
                    <span className="font-mono text-silver-100 font-semibold tabular-nums">
                      {Math.round((selectedElement.confidence_score || 0) * 100)}%
                    </span>
                  </div>
                </div>
                {confBreakdown && (
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {Object.entries(confBreakdown).map(([k, v]) => (
                      <span
                        key={k}
                        className="px-1.5 py-0.5 rounded bg-white/[0.03] border border-white/[0.06] text-[10px] font-mono text-silver-400"
                      >
                        {CONFIDENCE_LABELS[k] || k}:{' '}
                        <span className="text-silver-200">{Math.round(Number(v) * 100)}%</span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Calculation Memories */}
            <div className="space-y-2.5">
              <div className="text-[10px] uppercase tracking-widest text-silver-500 font-semibold">
                Memória de Cálculo Determinística
              </div>
              {selectedElement.calculation_memories?.length === 0 ? (
                <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200 text-[11px]">
                  Sem memória de cálculo (dimensão obrigatória ausente). Use Edição Controlada para informar e recalcular.
                </div>
              ) : (
                selectedElement.calculation_memories.map((m) => (
                  <div
                    key={m.id}
                    className="p-3 rounded-xl bg-graphite-950/80 border border-white/[0.07] space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-silver-200">{m.metric_type}</span>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-techblue-300 font-bold tabular-nums">
                          {m.final_result} {m.unit}
                        </span>
                        <button
                          type="button"
                          onClick={() => handleCopyFormula(m)}
                          title="Copiar fórmula da memória"
                          className="p-1 rounded-md hover:bg-white/[0.07] text-silver-400 hover:text-white transition-colors"
                        >
                          {copiedMemoryId === m.id ? (
                            <Check className="h-3.5 w-3.5 text-emerald-400" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                    </div>
                    <div className="font-mono text-[11px] text-silver-300 bg-graphite-900/90 p-2.5 rounded-lg border border-white/[0.06] break-words leading-relaxed">
                      {m.formula_expression}
                    </div>
                    <div className="text-[10px] text-silver-500 flex items-center justify-between">
                      <span className="font-mono">{m.algorithm_version}</span>
                      {m.is_manual_override && (
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 font-medium">
                          Edição Controlada
                        </span>
                      )}
                    </div>
                    {m.override_reason && (
                      <div className="text-[10px] text-amber-300/90">Motivo: {m.override_reason}</div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* Sticky Inspector Action Footer */}
        {selectedElement && (
          <div className="p-3.5 border-t border-white/[0.06] bg-graphite-900/95 flex items-center gap-2">
            {canEdit && (
              <button onClick={() => onEditElement(selectedElement)} className="flex-1 sqi-btn-ghost text-xs py-2">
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
                className="flex-1 py-2 px-3 rounded-xl bg-gradient-to-b from-emerald-500 to-emerald-600 hover:from-emerald-400 hover:to-emerald-500 disabled:from-graphite-800 disabled:to-graphite-800 disabled:text-silver-500 text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition-all"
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
        )}
      </div>
    </div>
  );
}

function RowKV({ k, v, mono = false }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <span className="text-silver-400 shrink-0">{k}</span>
      <span className={`text-right text-silver-100 break-all ${mono ? 'font-mono text-[11px]' : ''}`}>{v}</span>
    </div>
  );
}
