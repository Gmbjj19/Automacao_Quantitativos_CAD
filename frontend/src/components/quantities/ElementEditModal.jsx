import React, { useState } from 'react';
import { X } from 'lucide-react';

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

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-2xl border border-graphite-700 bg-graphite-900 shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-graphite-700/70 flex items-center justify-between">
          <div>
            <div className="text-[11px] uppercase tracking-wider text-techblue-400 font-semibold">
              Edição Controlada e Recálculo Determinístico
            </div>
            <h3 className="text-base font-semibold text-white">
              {element.tag || `Handle #${element.origin?.source_handle}`} ({element.element_type} • {element.subtype})
            </h3>
          </div>
          <button onClick={onClose} className="text-silver-400 hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4 text-xs">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-silver-300 mb-1">Identificação (Tag)</label>
              <input
                value={tag}
                onChange={(e) => setTag(e.target.value)}
                placeholder="P01 / V19 / L44 / LR01"
                className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
              />
            </div>
            {element.element_type === 'PILLAR' ? (
              <div>
                <label className="block text-silver-300 mb-1">Continuidade Estrutural</label>
                <select
                  value={continuity}
                  onChange={(e) => setContinuity(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
                >
                  <option value="INDEFINIDO">INDEFINIDO</option>
                  <option value="NASCE">NASCE</option>
                  <option value="SEGUE">SEGUE</option>
                  <option value="MORRE">MORRE</option>
                </select>
              </div>
            ) : (
              <div>
                <label className="block text-silver-300 mb-1">Quantidade</label>
                <input
                  type="number"
                  min={1}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-silver-300 mb-1">Pavimento</label>
              <select
                value={floorId}
                onChange={(e) => setFloorId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
              >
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
                <label className="block text-silver-300 mb-1">Quantidade</label>
                <input
                  type="number"
                  min={1}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
            )}
          </div>

          {/* Element-Specific Dimension Inputs */}
          {element.element_type === 'PILLAR' && (
            <div className="grid grid-cols-3 gap-3">
              {element.subtype === 'CIRCULAR' ? (
                <div>
                  <label className="block text-silver-300 mb-1">Diâmetro (m)</label>
                  <input
                    type="number"
                    step="0.001"
                    value={diameterM}
                    onChange={(e) => setDiameterM(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                  />
                </div>
              ) : (
                <>
                  <div>
                    <label className="block text-silver-300 mb-1">Largura L (m)</label>
                    <input
                      type="number"
                      step="0.001"
                      disabled={element.subtype !== 'RECTANGULAR'}
                      value={widthM}
                      onChange={(e) => setWidthM(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono disabled:opacity-50"
                    />
                  </div>
                  <div>
                    <label className="block text-silver-300 mb-1">Comprimento C (m)</label>
                    <input
                      type="number"
                      step="0.001"
                      disabled={element.subtype !== 'RECTANGULAR'}
                      value={lengthM}
                      onChange={(e) => setLengthM(e.target.value)}
                      className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono disabled:opacity-50"
                    />
                  </div>
                </>
              )}
              <div>
                <label className="block text-silver-300 mb-1">Altura H (m)</label>
                <input
                  type="number"
                  step="0.001"
                  value={heightM}
                  onChange={(e) => setHeightM(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
            </div>
          )}

          {element.element_type === 'BEAM' && (
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-silver-300 mb-1">Largura bw (m)</label>
                <input
                  type="number"
                  step="0.005"
                  value={widthM}
                  onChange={(e) => setWidthM(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-silver-300 mb-1">Altura H (m)</label>
                <input
                  type="number"
                  step="0.005"
                  value={heightM}
                  onChange={(e) => setHeightM(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-silver-300 mb-1">Comprimento C (m)</label>
                <input
                  type="number"
                  step="0.01"
                  value={lengthM}
                  onChange={(e) => setLengthM(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
            </div>
          )}

          {(element.element_type === 'SLAB' || element.element_type === 'RAMP') && (
            <div className={`grid ${element.element_type === 'RAMP' ? 'grid-cols-3' : 'grid-cols-2'} gap-3`}>
              <div>
                <label className="block text-silver-300 mb-1">
                  {element.element_type === 'RAMP' ? 'Área Projetada (m²)' : 'Área Bruta (m²)'}
                </label>
                <input
                  type="number"
                  step="0.01"
                  value={areaM2}
                  onChange={(e) => setAreaM2(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
              <div>
                <label className="block text-silver-300 mb-1">Espessura h (m)</label>
                <input
                  type="number"
                  step="0.005"
                  value={thicknessM}
                  onChange={(e) => setThicknessM(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                />
              </div>
              {element.element_type === 'RAMP' && (
                <div>
                  <label className="block text-silver-300 mb-1">Declividade i (%)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={slopePct}
                    onChange={(e) => setSlopePct(e.target.value)}
                    placeholder="20.0"
                    className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
                  />
                </div>
              )}
            </div>
          )}

          <label className="flex items-center gap-2 text-silver-300 cursor-pointer">
            <input
              type="checkbox"
              checked={excluded}
              onChange={(e) => setExcluded(e.target.checked)}
              className="rounded border-graphite-600 bg-graphite-950"
            />
            Excluir dos totais (ex.: cópia duplicada)
          </label>

          <div>
            <label className="block text-silver-300 mb-1">
              Justificativa Técnica Obrigatória (Audit Log)
            </label>
            <textarea
              required
              minLength={4}
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Ex.: Confirmada seção 19×50 / espessura h=12cm / declividade i=20% conforme prancha."
              className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
          </div>

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300">{error}</div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg bg-graphite-850 border border-graphite-700 text-silver-300"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white font-semibold disabled:opacity-50"
            >
              {saving ? 'Recalculando...' : 'Salvar e Recalcular'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
