import React, { useEffect, useState } from 'react';
import { Save, ShieldCheck, SlidersHorizontal, UserPlus } from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';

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
      <div>
        <p className="text-xs uppercase tracking-wider text-techblue-400 font-semibold">
          Configuração Técnica & Segurança SaaS
        </p>
        <h1 className="text-2xl font-semibold text-white mt-0.5">Critérios de Medição, RBAC & Auditoria</h1>
      </div>

      {notice && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
          {notice}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Configurable Measurement Criteria */}
      {rules && (
        <form
          onSubmit={handleSaveCriteria}
          className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-5 space-y-4 text-xs"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <SlidersHorizontal className="h-4 w-4 text-techblue-400" /> Critérios Determinísticos de Medição
            </h2>
            {canEditCriteria && (
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white font-semibold flex items-center gap-1.5"
              >
                <Save className="h-3.5 w-3.5" /> Salvar Critérios
              </button>
            )}
          </div>

          <div className="grid sm:grid-cols-3 gap-4">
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
        <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-5 space-y-4 text-xs">
          <h2 className="text-sm font-semibold text-white flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-techblue-400" /> Controle de Acesso por Função (RBAC)
          </h2>

          <form onSubmit={handleAddMember} className="grid sm:grid-cols-5 gap-2.5">
            <input
              required
              value={mName}
              onChange={(e) => setMName(e.target.value)}
              placeholder="Nome completo"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
            <input
              required
              type="email"
              value={mEmail}
              onChange={(e) => setMEmail(e.target.value)}
              placeholder="E-mail"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
            <input
              required
              type="password"
              minLength={8}
              value={mPass}
              onChange={(e) => setMPass(e.target.value)}
              placeholder="Senha inicial (8+)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
            <select
              value={mRole}
              onChange={(e) => setMRole(e.target.value)}
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            >
              <option value="COMPANY_ADMIN">COMPANY_ADMIN</option>
              <option value="ENGINEER">ENGINEER</option>
              <option value="ANALYST">ANALYST</option>
              <option value="VIEWER">VIEWER</option>
            </select>
            <button
              type="submit"
              className="px-3 py-2 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white font-semibold flex items-center justify-center gap-1.5"
            >
              <UserPlus className="h-3.5 w-3.5" /> Adicionar
            </button>
          </form>

          <div className="divide-y divide-graphite-700/60 border border-graphite-700/70 rounded-lg overflow-hidden">
            {members.map((m) => (
              <div key={m.membership_id} className="px-4 py-2.5 flex items-center justify-between bg-graphite-950/60">
                <div>
                  <span className="font-medium text-white">{m.full_name}</span>
                  <span className="text-silver-400 ml-2">{m.email}</span>
                </div>
                <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-techblue-500/15 border border-techblue-500/35 text-techblue-400">
                  {m.role}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Operation Audit Trail */}
      {canReadAudit && (
        <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
          <div className="px-5 py-3.5 border-b border-graphite-700/70 text-sm font-semibold text-white">
            Trilha Imutável de Auditoria de Operações ({logs.length})
          </div>
          <div className="divide-y divide-graphite-700/50 max-h-72 overflow-y-auto text-xs">
            {logs.map((l) => (
              <div key={l.id} className="px-5 py-2.5 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono text-techblue-400">{l.action}</span>
                  <span className="text-silver-500 ml-2">{l.resource_type}</span>
                  <span className="text-silver-400 ml-2 font-mono text-[11px]">
                    {JSON.stringify(l.details).slice(0, 120)}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-silver-500">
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
    <div>
      <label className="block text-silver-400 mb-1">{label}</label>
      <input
        type="number"
        step={step}
        disabled={disabled}
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value)}
        className="w-full px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono disabled:opacity-50"
      />
    </div>
  );
}
