import React, { useState } from 'react';
import { Save, SlidersHorizontal, X } from 'lucide-react';

const TYPE_ACCENT = {
  PILLAR: 'from-techblue-500 via-techblue-400 to-transparent',
  BEAM: 'from-emerald-500 via-emerald-400 to-transparent',
  SLAB: 'from-indigo-500 via-indigo-400 to-transparent',
  RAMP: 'from-amber-500 via-amber-400 to-transparent',
  FOUNDATION: 'from-teal-500 via-teal-400 to-transparent',
};

export function ElementEditModal({ element, floors, onClose, onSave }) {
  const [tag, setTag] = useState(element.tag || '');
  const [floorId, setFloorId] = useState(element.floor_id || '');
  const [continuity, setContinuity] = useState(element.continuity || 'INDEFINIDO');
  const [widthM, setWidthM] = useState(element.dimensions?.width_m ?? '');
  const [lengthM, setLengthM] = useState(element.dimensions?.length_m ?? '');
  const [diameterM, setDiameterM] = useState(element.dimensions?.diameter_m ?? '');
  const [heightM, setHeightM] = useState(element.dimensions?.height_m ?? '');
  const [thicknessM, setThicknessM] = useState(element.dimensions?.thickness_m ?? '');
  const [areaM2, setAreaM2] = useState(
    element.element_type === 'RAMP'
      ? element.raw_metadata?.projected_area_m2 ?? element.dimensions?.section_area_m2 ?? ''
      : element.dimensions?.section_area_m2 ?? ''
  );
  const [slopePct, setSlopePct] = useState(element.raw_metadata?.slope_pct ?? '');
  const [quantity, setQuantity] = useState(element.quantity || 1);
  const [excluded, setExcluded] = useState(Boolean(element.is_excluded_from_totals));
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const payload = {
        tag: tag.trim() || null,
        floor_id: floorId || null,
        quantity: Number(quantity),
        is_excluded_from_totals: excluded,
        override_reason: reason.trim(),
      };

      if (element.element_type === 'PILLAR') {
        payload.continuity = continuity;
        if (heightM !== '' && heightM !== null) payload.height_m = Number(heightM);
        if (element.subtype === 'CIRCULAR' && diameterM !== '' && diameterM !== null) {
          payload.diameter_m = Number(diameterM);
        } else if (element.subtype === 'RECTANGULAR') {
          if (widthM !== '' && widthM !== null) payload.width_m = Number(widthM);
          if (lengthM !== '' && lengthM !== null) payload.length_m = Number(lengthM);
        }
      } else if (element.element_type === 'BEAM') {
        if (widthM !== '' && widthM !== null) payload.width_m = Number(widthM);
        if (heightM !== '' && heightM !== null) payload.height_m = Number(heightM);
        if (lengthM !== '' && lengthM !== null) payload.length_m = Number(lengthM);
      } else if (element.element_type === 'FOUNDATION') {
        if (heightM !== '' && heightM !== null) payload.height_m = Number(heightM);
        if (element.subtype === 'PILE' && diameterM !== '' && diameterM !== null) {
          payload.diameter_m = Number(diameterM);
        } else {
          if (widthM !== '' && widthM !== null) payload.width_m = Number(widthM);
          if (lengthM !== '' && lengthM !== null) payload.length_m = Number(lengthM);
        }
      } else if (element.element_type === 'SLAB' || element.element_type === 'RAMP') {
        if (thicknessM !== '' && thicknessM !== null) payload.thickness_m = Number(thicknessM);
        if (areaM2 !== '' && areaM2 !== null) payload.section_area_m2 = Number(areaM2);
        if (element.element_type === 'RAMP' && slopePct !== '' && slopePct !== null) {
          payload.slope_pct = Number(slopePct);
        }
      }

      await onSave(element.id, payload);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const accentBar = TYPE_ACCENT[element.element_type] || TYPE_ACCENT.PILLAR;

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-md flex items-center justify-center p-4">
      <div className="w-full max-w-lg sqi-card relative overflow-hidden shadow-surface border-white/[0.12]">
        <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${accentBar}`} />

        <div className="px-5 py-4 border-b border-white/[0.06] flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <span className="h-9 w-9 rounded-xl bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-300 shrink-0">
              <SlidersHorizontal className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <div className="text-[10px] uppercase tracking-widest text-techblue-400 font-semibold">
                Edição Controlada & Recálculo Determinístico
              </div>
              <h3 className="text-base font-display font-bold text-white truncate">
                {element.tag || `Handle #${element.origin?.source_handle}`}{' '}
                <span className="text-xs font-mono font-normal text-silver-400">
                  ({element.element_type} • {element.subtype})
                </span>
              </h3>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-silver-400 hover:text-white hover:bg-white/[0.06] transition-colors"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Identificação (Tag)</label>
              <input
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                placeholder="P01 / V19 / L44 / LR01"
                className="sqi-input font-mono"
              />
            </div>
            {element.element_type === 'PILLAR' ? (
              <div>
                <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">
                  Continuidade Estrutural
                </label>
                <select
                  value={continuity}
                  onChange={(e) => setContinuity(e.target.value)}
                  className="sqi-input"
                >
                  <option value="INDEFINIDO">INDEFINIDO</option>
                  <option value="NASCE">NASCE</option>
                  <option value="SEGUE">SEGUE</option>
                  <option value="MORRE">MORRE</option>
                </select>
              </div>
            ) : (
              <div>
                <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Quantidade</label>
                <input
                  type="number"
                  min={1}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="sqi-input font-mono"
                />
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Pavimento</label>
              <select value={floorId} onChange={(e) => setFloorId(e.target.value)} className="sqi-input">
                <option value="">Sem pavimento</option>
                {(floors || []).map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </div>
            {element.element_type === 'PILLAR' && (
              <div>
                <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">Quantidade</label>
                <input
                  type="number"
                  min={1}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="sqi-input font-mono"
                />
              </div>
            )}
          </div>

          {/* Element-Specific Dimension Inputs */}
          <div className="p-3.5 rounded-xl bg-graphite-950/70 border border-white/[0.06] space-y-2.5">
            <div className="text-[10px] uppercase tracking-widest text-silver-500 font-semibold">
              Dimensões Geométricas (em metros)
            </div>

            {element.element_type === 'PILLAR' && (
              <div className="grid grid-cols-3 gap-3">
                {element.subtype === 'CIRCULAR' ? (
                  <div>
                    <label className="block text-[11px] text-silver-400 mb-1">Diâmetro (m)</label>
                    <input
                      type="number"
                      step="0.001"
                      value={diameterM}
                      onChange={(e) => setDiameterM(e.target.value)}
                      className="sqi-input font-mono"
                    />
                  </div>
                ) : (
                  <>
                    <div>
                      <label className="block text-[11px] text-silver-400 mb-1">Largura L (m)</label>
                      <input
                        type="number"
                        step="0.001"
                        disabled={element.subtype !== 'RECTANGULAR'}
                        value={widthM}
                        onChange={(e) => setWidthM(e.target.value)}
                        className="sqi-input font-mono disabled:opacity-50"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-silver-400 mb-1">Comprimento C (m)</label>
                      <input
                        type="number"
                        step="0.001"
                        disabled={element.subtype !== 'RECTANGULAR'}
                        value={lengthM}
                        onChange={(e) => setLengthM(e.target.value)}
                        className="sqi-input font-mono disabled:opacity-50"
                      />
                    </div>
                  </>
                )}
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">Altura H (m)</label>
                  <input
                    type="number"
                    step="0.001"
                    value={heightM}
                    onChange={(e) => setHeightM(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
              </div>
            )}

            {element.element_type === 'BEAM' && (
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">Largura bw (m)</label>
                  <input
                    type="number"
                    step="0.005"
                    value={widthM}
                    onChange={(e) => setWidthM(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">Altura H (m)</label>
                  <input
                    type="number"
                    step="0.005"
                    value={heightM}
                    onChange={(e) => setHeightM(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">Comprimento C (m)</label>
                  <input
                    type="number"
                    step="0.01"
                    value={lengthM}
                    onChange={(e) => setLengthM(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
              </div>
            )}

            {element.element_type === 'FOUNDATION' && (
              <div className="grid grid-cols-3 gap-3">
                {element.subtype === 'PILE' ? (
                  <div>
                    <label className="block text-[11px] text-silver-400 mb-1">Diâmetro Ø (m)</label>
                    <input
                      type="number"
                      step="0.01"
                      value={diameterM}
                      onChange={(e) => setDiameterM(e.target.value)}
                      className="sqi-input font-mono"
                    />
                  </div>
                ) : (
                  <>
                    <div>
                      <label className="block text-[11px] text-silver-400 mb-1">Largura L (m)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={widthM}
                        onChange={(e) => setWidthM(e.target.value)}
                        className="sqi-input font-mono"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-silver-400 mb-1">Comprimento C (m)</label>
                      <input
                        type="number"
                        step="0.01"
                        value={lengthM}
                        onChange={(e) => setLengthM(e.target.value)}
                        className="sqi-input font-mono"
                      />
                    </div>
                  </>
                )}
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">
                    {element.subtype === 'PILE' ? 'Profundidade L (m)' : 'Altura H (m)'}
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    value={heightM}
                    onChange={(e) => setHeightM(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
              </div>
            )}

            {(element.element_type === 'SLAB' || element.element_type === 'RAMP') && (
              <div className={`grid ${element.element_type === 'RAMP' ? 'grid-cols-3' : 'grid-cols-2'} gap-3`}>
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">
                    {element.element_type === 'RAMP' ? 'Área Projetada (m²)' : 'Área Bruta (m²)'}
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    value={areaM2}
                    onChange={(e) => setAreaM2(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-silver-400 mb-1">Espessura h (m)</label>
                  <input
                    type="number"
                    step="0.005"
                    value={thicknessM}
                    onChange={(e) => setThicknessM(e.target.value)}
                    className="sqi-input font-mono"
                  />
                </div>
                {element.element_type === 'RAMP' && (
                  <div>
                    <label className="block text-[11px] text-silver-400 mb-1">Declividade i (%)</label>
                    <input
                      type="number"
                      step="0.1"
                      value={slopePct}
                      onChange={(e) => setSlopePct(e.target.value)}
                      placeholder="20.0"
                      className="sqi-input font-mono"
                    />
                  </div>
                )}
              </div>
            )}
          </div>

          <label className="flex items-center gap-2.5 text-silver-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={excluded}
              onChange={(e) => setExcluded(e.target.checked)}
              className="rounded border-white/20 bg-graphite-950 text-techblue-500 focus:ring-0"
            />
            Excluir dos totais (ex.: cópia duplicada ou detalhe ampliado)
          </label>

          <div>
            <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">
              Justificativa Técnica Obrigatória (Audit Log) *
            </label>
            <textarea
              required
              minLength={4}
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Ex.: Confirmada seção 19×50 / espessura h=12cm / declividade i=20% conforme prancha."
              className="sqi-input"
            />
          </div>

          {error && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-200">{error}</div>
          )}

          <div className="flex justify-end gap-2 pt-2 border-t border-white/[0.06]">
            <button type="button" onClick={onClose} className="sqi-btn-ghost text-xs">
              Cancelar
            </button>
            <button type="submit" disabled={saving} className="sqi-btn-primary text-xs">
              <Save className="h-3.5 w-3.5" />
              {saving ? 'Recalculando...' : 'Salvar e Recalcular'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
