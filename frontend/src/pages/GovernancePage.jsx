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
