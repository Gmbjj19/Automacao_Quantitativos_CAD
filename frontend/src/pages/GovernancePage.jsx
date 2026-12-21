import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Lock,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  UserPlus,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';

const ROLE_STYLES = {
  SUPER_ADMIN: 'bg-purple-500/15 border-purple-400/35 text-purple-300',
  COMPANY_ADMIN: 'bg-techblue-500/15 border-techblue-400/35 text-techblue-300',
  ENGINEER: 'bg-emerald-500/15 border-emerald-400/35 text-emerald-300',
  ANALYST: 'bg-amber-500/15 border-amber-400/35 text-amber-300',
  VIEWER: 'bg-slate-500/15 border-slate-400/30 text-silver-300',
};

export function GovernancePage() {
  const { hasPermission } = useAuth();
  const canEditCriteria = hasPermission('criteria:write');
  const canManageMembers = hasPermission('company:members:read');
  const canReadAudit = hasPermission('company:audit_logs:read');

  const [rules, setRules] = useState(null);
  const [members, setMembers] = useState([]);
  const [logs, setLogs] = useState([]);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  // Add member form
  const [mName, setMName] = useState('');
  const [mEmail, setMEmail] = useState('');
  const [mPass, setMPass] = useState('');
  const [mRole, setMRole] = useState('ENGINEER');

  const load = async () => {
    setError('');
    try {
      const crit = await api.getCriteria();
      setRules(crit.rules);
      if (canManageMembers) setMembers(await api.listMembers());
      if (canReadAudit) setLogs(await api.listAuditLogs(40));
    } catch (err) {
      setError(err.message);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleSaveCriteria = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    try {
      const res = await api.updateCriteria(rules);
      setRules(res.rules);
      setNotice('Critérios determinísticos salvos. Serão congelados automaticamente nas novas revisões.');
      if (canReadAudit) setLogs(await api.listAuditLogs(40));
    } catch (err) {
      setError(err.message);
    }
  };

  const handleAddMember = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    try {
      await api.addMember({ full_name: mName, email: mEmail, password: mPass, role: mRole });
      setMName('');
      setMEmail('');
      setMPass('');
      setNotice('Membro adicionado/atualizado com perfil RBAC.');
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  const parseCsvLayers = (str) =>
    String(str || '')
      .split(/[,;\n]+/)
      .map((s) => s.trim())
      .filter(Boolean);

  const layerMap = rules?.cad_layer_mapping || {};
  const setLayerKey = (key, rawText) => {
    setRules((prev) => ({
      ...prev,
      cad_layer_mapping: {
        ...(prev?.cad_layer_mapping || {}),
        [key]: parseCsvLayers(rawText),
      },
    }));
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-techblue-500/10 border border-techblue-400/20 text-[10px] font-semibold uppercase tracking-widest text-techblue-300 mb-2">
          <span className="h-1.5 w-1.5 rounded-full bg-techblue-400" />
          Configuração Técnica & Segurança SaaS
        </div>
        <h1 className="text-2xl sm:text-3xl font-display font-bold text-white tracking-tight">
          Critérios de Medição, RBAC & Auditoria
        </h1>
        <p className="text-xs text-silver-400 mt-1">
          Parâmetros determinísticos congelados por revisão, controle de acesso multi-tenant e trilha imutável.
        </p>
      </div>

      {notice && (
        <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between gap-3">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
            {notice}
          </span>
          <button onClick={() => setNotice('')} className="text-emerald-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-center justify-between gap-3">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-rose-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Configurable Measurement Criteria */}
      {rules && (
        <form onSubmit={handleSaveCriteria} className="sqi-card relative overflow-hidden p-5 sm:p-6 space-y-5 text-xs">
          <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-techblue-500 via-techblue-400 to-transparent" />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="h-9 w-9 rounded-xl bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-300">
                <SlidersHorizontal className="h-4 w-4" />
              </span>
              <div>
                <h2 className="text-sm font-display font-semibold text-white">
                  Critérios Determinísticos de Medição
                </h2>
                <p className="text-[11px] text-silver-400">
                  Aplicados no motor matemático e congelados como snapshot imutável em cada nova revisão.
                </p>
              </div>
            </div>
            {canEditCriteria && (
              <button type="submit" className="sqi-btn-primary text-xs">
                <Save className="h-3.5 w-3.5" /> Salvar Critérios
              </button>
            )}
          </div>

          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
            <NumField
              label="Casas decimais Concreto (m³)"
              value={rules.concrete_round_decimals}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, concrete_round_decimals: Number(v) })}
            />
            <NumField
              label="Casas decimais Fôrma (m²)"
              value={rules.formwork_round_decimals}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, formwork_round_decimals: Number(v) })}
            />
            <NumField
              label="Tolerância Cota Texto vs CAD (m)"
              step="0.001"
              value={rules.text_dimension_mismatch_tolerance_m}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, text_dimension_mismatch_tolerance_m: Number(v) })}
            />
            <NumField
              label="Lado mínimo Pilar (m)"
              step="0.01"
              value={rules.min_pillar_side_m}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, min_pillar_side_m: Number(v) })}
            />
            <NumField
              label="Lado máximo Pilar (m)"
              step="0.1"
              value={rules.max_pillar_side_m}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, max_pillar_side_m: Number(v) })}
            />
            <NumField
              label="Limiar Sobreposição (IoU)"
              step="0.01"
              value={rules.overlap_iou_threshold}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, overlap_iou_threshold: Number(v) })}
            />
            <NumField
              label="Fator Concreto Laje Nervurada"
              step="0.05"
              value={rules.slab_ribbed_concrete_factor ?? 0.65}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, slab_ribbed_concrete_factor: Number(v) })}
            />
            <NumField
              label="Fator Concreto Laje Treliçada / Pré-Moldada"
              step="0.05"
              value={rules.slab_trelicada_concrete_factor ?? 0.55}
              disabled={!canEditCriteria}
              onChange={(v) => setRules({ ...rules, slab_trelicada_concrete_factor: Number(v) })}
            />
            <div className="p-3 rounded-xl bg-graphite-950/60 border border-white/[0.06] flex flex-col justify-center gap-2.5">
              <label className="flex items-center gap-2 text-silver-200 cursor-pointer select-none">
                <input
                  type="checkbox"
                  disabled={!canEditCriteria}
                  checked={Boolean(rules.beam_inverted_full_side_formwork)}
                  onChange={(e) => setRules({ ...rules, beam_inverted_full_side_formwork: e.target.checked })}
                  className="rounded border-white/20 bg-graphite-950 text-techblue-500"
                />
                Fôrma lateral integral em Viga Invertida
              </label>
              <label className="flex items-center gap-2 text-silver-200 cursor-pointer select-none">
                <input
                  type="checkbox"
                  disabled={!canEditCriteria}
                  checked={Boolean(rules.foundation_pile_include_formwork)}
                  onChange={(e) => setRules({ ...rules, foundation_pile_include_formwork: e.target.checked })}
                  className="rounded border-white/20 bg-graphite-950 text-techblue-500"
                />
                Contabilizar fôrma lateral em Estacas
              </label>
            </div>
          </div>

          {/* Optional Labeled Steel Estimation Rates */}
          <div className="pt-4 border-t border-white/[0.06] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2.5 text-xs font-semibold text-white cursor-pointer select-none">
                <input
                  type="checkbox"
                  disabled={!canEditCriteria}
                  checked={Boolean(rules.steel_estimation_enabled)}
                  onChange={(e) => setRules({ ...rules, steel_estimation_enabled: e.target.checked })}
                  className="rounded border-white/20 bg-graphite-950 text-amber-500"
                />
                Habilitar Taxa Estimada de Aço (kg/m³) quando não houver detalhamento
              </label>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-400/30 text-amber-300">
                Sempre rotulado como ESTIMATED (nunca misturado com DETAILED)
              </span>
            </div>
            {rules.steel_estimation_enabled && (
              <div className="grid sm:grid-cols-4 gap-3">
                <NumField
                  label="Taxa Pilares (kg/m³)"
                  step="1"
                  value={rules.steel_rate_pillar_kg_m3 ?? 115}
                  disabled={!canEditCriteria}
                  onChange={(v) => setRules({ ...rules, steel_rate_pillar_kg_m3: Number(v) })}
                />
                <NumField
                  label="Taxa Vigas (kg/m³)"
                  step="1"
                  value={rules.steel_rate_beam_kg_m3 ?? 95}
                  disabled={!canEditCriteria}
                  onChange={(v) => setRules({ ...rules, steel_rate_beam_kg_m3: Number(v) })}
                />
                <NumField
                  label="Taxa Lajes / Rampas (kg/m³)"
                  step="1"
                  value={rules.steel_rate_slab_kg_m3 ?? 75}
                  disabled={!canEditCriteria}
                  onChange={(v) => setRules({ ...rules, steel_rate_slab_kg_m3: Number(v) })}
                />
                <NumField
                  label="Taxa Fundações (kg/m³)"
                  step="1"
                  value={rules.steel_rate_foundation_kg_m3 ?? 70}
                  disabled={!canEditCriteria}
                  onChange={(v) => setRules({ ...rules, steel_rate_foundation_kg_m3: Number(v) })}
                />
              </div>
            )}
          </div>

          {/* Organization Multi-CAD Custom Layer Mapping Template */}
          <div className="pt-4 border-t border-white/[0.06] space-y-3">
            <div>
              <div className="text-xs font-display font-semibold text-white">
                Mapeador de Layers CAD da Organização (Template Multi-CAD)
              </div>
              <p className="text-[11px] text-silver-400 mt-0.5">
                Perfis nativos ativos: <span className="font-mono text-techblue-300">TQS</span>,{' '}
                <span className="font-mono text-techblue-300">Eberick</span>,{' '}
                <span className="font-mono text-techblue-300">CYPECAD</span> e{' '}
                <span className="font-mono text-techblue-300">Revit</span>. Informe layers personalizados do seu escritório separados por vírgula:
              </p>
            </div>
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {[
                ['pillar_layers', 'Layers de Pilares', 'Ex.: CONC_PIL, P_ESTR'],
                ['beam_layers', 'Layers de Vigas', 'Ex.: CONC_VIG, V_ESTR'],
                ['slab_layers', 'Layers de Lajes', 'Ex.: CONC_LAJ, LAJE_CONT'],
                ['slab_border_layers', 'Bordas / Rebaixos', 'Ex.: DEGRAU, REBAIXO'],
                ['opening_layers', 'Furos / Aberturas', 'Ex.: SHAFT, FURO_LAJ'],
                ['foundation_layers', 'Fundações (Blocos/Sapatas/Estacas)', 'Ex.: FUND_BL, SAPATA_01'],
                ['rebar_layers', 'Armaduras / Quadro de Aço', 'Ex.: ACO_QUADRO, FERRO'],
              ].map(([k, lbl, ph]) => (
                <div key={k} className="p-3 rounded-xl bg-graphite-950/60 border border-white/[0.06]">
                  <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">{lbl}</label>
                  <input
                    type="text"
                    disabled={!canEditCriteria}
                    defaultValue={(layerMap[k] || []).join(', ')}
                    key={`${k}-${(layerMap[k] || []).join(',')}`}
                    onBlur={(e) => setLayerKey(k, e.target.value)}
                    placeholder={ph}
                    className="sqi-input font-mono text-[11px] disabled:opacity-50"
                  />
                </div>
              ))}
            </div>
          </div>
        </form>
      )}

      {/* Company Members & RBAC */}
      {canManageMembers && (
        <div className="sqi-card p-5 sm:p-6 space-y-5 text-xs">
          <div className="flex items-center gap-3">
            <span className="h-9 w-9 rounded-xl bg-emerald-500/15 border border-emerald-400/25 flex items-center justify-center text-emerald-300">
              <ShieldCheck className="h-4 w-4" />
            </span>
            <div>
              <h2 className="text-sm font-display font-semibold text-white">
                Controle de Acesso por Função (RBAC)
              </h2>
              <p className="text-[11px] text-silver-400">
                Isolamento estrito por empresa com verificação de permissões no backend FastAPI.
              </p>
            </div>
          </div>

          <form onSubmit={handleAddMember} className="grid sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
            <input
              required
              value={mName}
              onChange={(e) => setMName(e.target.value)}
              placeholder="Nome completo"
              className="sqi-input"
            />
            <input
              required
              type="email"
              value={mEmail}
              onChange={(e) => setMEmail(e.target.value)}
              placeholder="E-mail corporativo"
              className="sqi-input"
            />
            <input
              required
              type="password"
              minLength={8}
              value={mPass}
              onChange={(e) => setMPass(e.target.value)}
              placeholder="Senha inicial (8+)"
              className="sqi-input"
            />
            <select
              value={mRole}
              onChange={(e) => setMRole(e.target.value)}
              className="sqi-input font-mono"
            >
              <option value="COMPANY_ADMIN">COMPANY_ADMIN</option>
              <option value="ENGINEER">ENGINEER</option>
              <option value="ANALYST">ANALYST</option>
              <option value="VIEWER">VIEWER</option>
            </select>
            <button type="submit" className="sqi-btn-primary text-xs">
              <UserPlus className="h-3.5 w-3.5" /> Adicionar
            </button>
          </form>

          <div className="divide-y divide-white/[0.05] border border-white/[0.07] rounded-xl overflow-hidden bg-graphite-950/60">
            {members.map((m) => {
              const initials = (m.full_name || 'U')
                .split(' ')
                .slice(0, 2)
                .map((p) => p[0])
                .join('')
                .toUpperCase();
              const roleCls = ROLE_STYLES[m.role] || ROLE_STYLES.VIEWER;
              const parseCsvLayers = (str) =>
    String(str || '')
      .split(/[,;\n]+/)
      .map((s) => s.trim())
      .filter(Boolean);

  const layerMap = rules?.cad_layer_mapping || {};
  const setLayerKey = (key, rawText) => {
    setRules((prev) => ({
      ...prev,
      cad_layer_mapping: {
        ...(prev?.cad_layer_mapping || {}),
        [key]: parseCsvLayers(rawText),
      },
    }));
  };

  return (
                <div
                  key={m.membership_id}
                  className="px-4 py-3 flex flex-wrap items-center justify-between gap-3 hover:bg-white/[0.02] transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="h-8 w-8 rounded-full bg-gradient-to-br from-techblue-500/25 to-graphite-800 border border-white/[0.1] flex items-center justify-center text-[11px] font-semibold text-white shrink-0">
                      {initials}
                    </div>
                    <div className="min-w-0">
                      <div className="font-medium text-white truncate">{m.full_name}</div>
                      <div className="text-[11px] text-silver-400 truncate">{m.email}</div>
                    </div>
                  </div>
                  <span className={`font-mono text-[10px] font-semibold px-2.5 py-0.5 rounded-full border ${roleCls}`}>
                    {m.role}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Operation Audit Trail */}
      {canReadAudit && (
        <div className="sqi-card overflow-hidden">
          <div className="px-5 py-4 border-b border-white/[0.06] flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <span className="h-7 w-7 rounded-lg bg-indigo-500/15 border border-indigo-400/25 flex items-center justify-center text-indigo-300">
                <Lock className="h-3.5 w-3.5" />
              </span>
              <span className="text-sm font-display font-semibold text-white">
                Trilha Imutável de Auditoria de Operações
              </span>
            </div>
            <span className="text-[11px] font-mono text-silver-400 px-2 py-0.5 rounded-md bg-white/[0.03] border border-white/[0.06]">
              {logs.length} evento(s)
            </span>
          </div>
          <div className="divide-y divide-white/[0.05] max-h-80 overflow-y-auto text-xs">
            {logs.map((l) => (
              <div
                key={l.id}
                className="px-5 py-3 flex flex-wrap items-center justify-between gap-2 hover:bg-white/[0.02] transition-colors"
              >
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <span className="font-mono text-[11px] px-2 py-0.5 rounded-md bg-techblue-500/10 border border-techblue-400/20 text-techblue-300">
                    {l.action}
                  </span>
                  <span className="text-silver-400 text-[11px]">{l.resource_type}</span>
                  <span className="text-silver-500 font-mono text-[11px] truncate max-w-md">
                    {JSON.stringify(l.details).slice(0, 120)}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-silver-500 tabular-nums shrink-0">
                  {new Date(l.created_at).toLocaleString('pt-BR')}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function NumField({ label, value, onChange, step = '1', disabled }) {
  const parseCsvLayers = (str) =>
    String(str || '')
      .split(/[,;\n]+/)
      .map((s) => s.trim())
      .filter(Boolean);

  const layerMap = rules?.cad_layer_mapping || {};
  const setLayerKey = (key, rawText) => {
    setRules((prev) => ({
      ...prev,
      cad_layer_mapping: {
        ...(prev?.cad_layer_mapping || {}),
        [key]: parseCsvLayers(rawText),
      },
    }));
  };

  return (
    <div className="p-3 rounded-xl bg-graphite-950/60 border border-white/[0.06]">
      <label className="block text-[11px] text-silver-400 mb-1.5 font-medium">{label}</label>
      <input
        type="number"
        step={step}
        disabled={disabled}
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value)}
        className="sqi-input font-mono disabled:opacity-50"
      />
    </div>
  );
}
