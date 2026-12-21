import React, { useMemo, useState } from 'react';
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Eye,
  Info,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api } from '../../api/client';
import { StatusBadge } from '../common/StatusBadge';

const SEVERITY_CARDS = [
  {
    key: 'CRITICAL',
    label: 'Críticas',
    sub: 'Bloqueiam validação',
    icon: AlertOctagon,
    bar: 'from-rose-500 to-transparent',
    iconCls: 'bg-rose-500/15 border-rose-400/30 text-rose-300',
    valCls: 'text-rose-400',
    ring: '!border-rose-400/60 !bg-rose-500/[0.08]',
  },
  {
    key: 'WARNING',
    label: 'Atenção',
    sub: 'Divergências técnicas',
    icon: AlertTriangle,
    bar: 'from-amber-400 to-transparent',
    iconCls: 'bg-amber-500/15 border-amber-400/30 text-amber-300',
    valCls: 'text-amber-300',
    ring: '!border-amber-400/60 !bg-amber-500/[0.08]',
  },
  {
    key: 'PENDING_VALIDATION',
    label: 'Pendentes',
    sub: 'Aguardando aceite',
    icon: Clock,
    bar: 'from-techblue-400 to-transparent',
    iconCls: 'bg-techblue-500/15 border-techblue-400/30 text-techblue-300',
    valCls: 'text-techblue-300',
    ring: '!border-techblue-400/60 !bg-techblue-500/[0.08]',
  },
  {
    key: 'INFO',
    label: 'Informativas',
    sub: 'Notas de engenharia',
    icon: Info,
    bar: 'from-slate-400 to-transparent',
    iconCls: 'bg-white/[0.06] border-white/[0.1] text-silver-300',
    valCls: 'text-silver-200',
    ring: '!border-silver-400/50 !bg-white/[0.06]',
  },
];

const STRIPE_COLOR = {
  CRITICAL: 'border-l-rose-500',
  WARNING: 'border-l-amber-400',
  PENDING_VALIDATION: 'border-l-techblue-400',
  INFO: 'border-l-slate-500',
};

export function AuditPendenciesPanel({
  revisionId,
  findings,
  onJumpToElement,
  onResolveFinding,
  onProposalAccepted,
  canResolve,
  canEdit,
}) {
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('OPEN');
  const [resolvingId, setResolvingId] = useState(null);
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [aiResult, setAiResult] = useState(null);
  const [analyzingAi, setAnalyzingAi] = useState(false);
  const [acceptingId, setAcceptingId] = useState(null);
  const [aiNotice, setAiNotice] = useState('');

  const handleRunAiAssist = async () => {
    if (!revisionId) return;
    setAnalyzingAi(true);
    setError('');
    setAiNotice('');
    try {
      const res = await api.analyzePendingWithAI(revisionId, 12);
      setAiResult(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setAnalyzingAi(false);
    }
  };

  const handleAcceptProposal = async (prop) => {
    setAcceptingId(prop.element_id);
    setError('');
    setAiNotice('');
    try {
      await api.acceptAIProposal(prop.element_id, {
        finding_id: prop.finding_id,
        ...prop.proposed_fields,
        provider: prop.provider,
        rationale: prop.rationale,
      });
      setAiNotice(`Proposta confirmada para ${prop.element_tag || prop.element_id.slice(0, 8)} e recalculada pelo Motor Matemático.`);
      setAiResult((prev) =>
        prev
          ? { ...prev, proposals: prev.proposals.filter((p) => !(p.element_id === prop.element_id && p.finding_code === prop.finding_code)) }
          : null
      );
      if (onProposalAccepted) await onProposalAccepted();
    } catch (err) {
      setError(err.message);
    } finally {
      setAcceptingId(null);
    }
  };

  const countsBySeverity = useMemo(() => {
    const c = { CRITICAL: 0, WARNING: 0, PENDING_VALIDATION: 0, INFO: 0 };
    findings.forEach((f) => {
      if (statusFilter !== 'ALL' && f.status !== statusFilter) return;
      if (c[f.severity] !== undefined) c[f.severity] += 1;
    });
    return c;
  }, [findings, statusFilter]);

  const filtered = useMemo(
    () =>
      findings.filter((f) => {
        if (severityFilter !== 'ALL' && f.severity !== severityFilter) return false;
        if (statusFilter !== 'ALL' && f.status !== statusFilter) return false;
        return true;
      }),
    [findings, severityFilter, statusFilter]
  );

  const handleConfirmResolve = async (findingId, targetStatus) => {
    setError('');
    if (note.trim().length < 4) {
      setError('Informe uma justificativa técnica com ao menos 4 caracteres.');
      return;
    }
    try {
      await onResolveFinding(findingId, { status: targetStatus, resolution_note: note.trim() });
      setResolvingId(null);
      setNote('');
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-4">
      {/* Clickable Severity KPI Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {SEVERITY_CARDS.map((card) => {
          const Icon = card.icon;
          const active = severityFilter === card.key;
          return (
            <button
              key={card.key}
              onClick={() => setSeverityFilter(active ? 'ALL' : card.key)}
              className={`sqi-card-interactive relative overflow-hidden p-4 text-left ${active ? card.ring : ''}`}
            >
              <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${card.bar} opacity-85`} />
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] uppercase tracking-wider font-semibold text-silver-400">
                  {card.label}
                </span>
                <span className={`h-7 w-7 rounded-lg border flex items-center justify-center ${card.iconCls}`}>
                  <Icon className="h-3.5 w-3.5" />
                </span>
              </div>
              <div className={`mt-2.5 text-2xl font-display font-bold tabular-nums leading-none ${card.valCls}`}>
                {countsBySeverity[card.key]}
              </div>
              <div className="mt-1.5 text-[11px] text-silver-500">{card.sub}</div>
            </button>
          );
        })}
      </div>

      {/* Filter Bar */}
      <div className="sqi-card p-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            ['ALL', 'Todas'],
            ['CRITICAL', 'Críticas'],
            ['WARNING', 'Atenção'],
            ['PENDING_VALIDATION', 'Validação'],
            ['INFO', 'Informativas'],
          ].map(([key, label]) => (
            <button
              key={key}
              onClick={() => setSeverityFilter(key)}
              className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition-colors ${
                severityFilter === key
                  ? 'bg-techblue-500/20 border-techblue-400/45 text-white'
                  : 'bg-white/[0.02] border-white/[0.07] text-silver-400 hover:text-white hover:bg-white/[0.05]'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {revisionId && (
            <button
              onClick={handleRunAiAssist}
              disabled={analyzingAi}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-400/40 text-indigo-200 text-xs font-semibold transition-colors disabled:opacity-50"
            >
              <Sparkles className={`h-3.5 w-3.5 ${analyzingAi ? 'animate-spin' : ''}`} />
              {analyzingAi ? 'Inspecionando Recortes...' : 'Assistente IA Cirúrgico'}
            </button>
          )}
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="sqi-input w-auto py-1.5 text-xs text-silver-200"
          >
            <option value="OPEN">Abertas</option>
            <option value="RESOLVED">Resolvidas</option>
            <option value="ACKNOWLEDGED">Reconhecidas</option>
            <option value="ALL">Todos os Status</option>
          </select>
        </div>
      </div>

      {/* Surgical AI Disambiguation Panel (Strict Human-in-the-Loop Governance) */}
      {aiNotice && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          {aiNotice}
        </div>
      )}
      {aiResult && (
        <div className="sqi-card p-5 border-indigo-400/35 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <span className="h-8 w-8 rounded-xl bg-indigo-500/20 border border-indigo-400/35 text-indigo-300 flex items-center justify-center">
                <Sparkles className="h-4 w-4" />
              </span>
              <div>
                <div className="text-xs font-display font-bold text-white">
                  Revisão Cirúrgica Assistida ({aiResult.analyzed_count} analisada(s) • {aiResult.proposals_ready_count} proposta(s) com evidência literal)
                </div>
                <div className="text-[11px] text-silver-400">
                  Governança estrita: a IA nunca altera quantitativos sozinha. Revise o recorte 512×512 e confirme para recalcular no Motor Matemático.
                  {aiResult.gemini_vision_configured ? ' (Gemini Vision ativo)' : ' (Motor Contextual CAD local)'}
                </div>
              </div>
            </div>
            <button onClick={() => setAiResult(null)} className="sqi-btn-ghost text-[11px] py-1 px-2.5">
              Fechar Painel
            </button>
          </div>

          {aiResult.proposals.length === 0 ? (
            <div className="text-xs text-silver-400 bg-graphite-950/70 rounded-xl p-4 border border-white/[0.06]">
              Nenhuma pendência acionável aberta para análise assistida nesta revisão.
            </div>
          ) : (
            <div className="grid md:grid-cols-2 gap-3.5">
              {aiResult.proposals.map((prop, idx) => (
                <div
                  key={`${prop.element_id}-${prop.finding_code}-${idx}`}
                  className="rounded-xl bg-graphite-950/85 border border-white/[0.08] p-3.5 flex gap-3.5"
                >
                  {prop.crop_png_base64 && (
                    <img
                      src={`data:image/png;base64,${prop.crop_png_base64}`}
                      alt={`Recorte ${prop.element_tag || 'elemento'}`}
                      className="w-28 h-28 rounded-lg border border-white/[0.12] object-cover shrink-0 bg-graphite-900"
                    />
                  )}
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-xs font-bold text-white">
                        {prop.element_tag || 'SEM_TAG'}
                      </span>
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white/[0.06] text-silver-300">
                        {prop.finding_code}
                      </span>
                      {prop.status === 'PROPOSAL_READY' ? (
                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                          {Math.round(prop.confidence * 100)}% conf.
                        </span>
                      ) : (
                        <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                          Requer entrada manual
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-silver-300 leading-relaxed">{prop.rationale}</p>
                    {Object.keys(prop.proposed_fields || {}).length > 0 && (
                      <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                        {Object.entries(prop.proposed_fields).map(([k, v]) => (
                          <span key={k} className="px-2 py-0.5 rounded bg-techblue-500/15 text-techblue-200 border border-techblue-400/30">
                            {k}: <strong>{String(v)}</strong>
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {prop.status === 'PROPOSAL_READY' && canEdit && (
                        <button
                          onClick={() => handleAcceptProposal(prop)}
                          disabled={acceptingId === prop.element_id}
                          className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-[11px] font-semibold inline-flex items-center gap-1"
                        >
                          <CheckCircle2 className="h-3 w-3" />
                          {acceptingId === prop.element_id ? 'Recalculando...' : 'Aceitar & Recalcular'}
                        </button>
                      )}
                      {onJumpToElement && (
                        <button
                          onClick={() => onJumpToElement(prop.element_id)}
                          className="sqi-btn-ghost text-[11px] py-1 px-2"
                        >
                          <Eye className="h-3 w-3" /> Ver Prancha
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Findings List */}
      {filtered.length === 0 ? (
        <div className="sqi-card p-12 text-center">
          <div className="h-12 w-12 rounded-2xl bg-emerald-500/15 border border-emerald-400/30 text-emerald-300 flex items-center justify-center mx-auto mb-3">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <p className="text-sm font-display font-semibold text-white">
            Nenhuma pendência para o filtro selecionado
          </p>
          <p className="text-xs text-silver-400 mt-1">
            Todos os critérios aplicáveis a este filtro estão limpos.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((f) => (
            <div
              key={f.id}
              className={`sqi-card border-l-[3px] ${STRIPE_COLOR[f.severity] || 'border-l-slate-500'} p-4 space-y-3`}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1.5 min-w-0 flex-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <StatusBadge value={f.severity} />
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.07] text-silver-300">
                      {f.code}
                    </span>
                    {f.element_tag && (
                      <span className="px-2 py-0.5 rounded-md bg-techblue-500/15 border border-techblue-400/30 font-mono text-[11px] font-semibold text-techblue-200">
                        {f.element_tag}
                      </span>
                    )}
                    <StatusBadge value={f.status} />
                  </div>
                  <h4 className="text-sm font-display font-semibold text-white">{f.title}</h4>
                  <p className="text-xs text-silver-400 leading-relaxed">{f.description}</p>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {f.element_id && (
                    <button
                      onClick={() => onJumpToElement(f.element_id)}
                      className="sqi-btn-ghost text-xs py-1.5 text-techblue-300 hover:text-techblue-200"
                    >
                      <Eye className="h-3.5 w-3.5" /> Ver na Prancha
                    </button>
                  )}
                  {canResolve && f.status === 'OPEN' && resolvingId !== f.id && (
                    <button
                      onClick={() => {
                        setResolvingId(f.id);
                        setNote('');
                        setError('');
                      }}
                      className="sqi-btn-primary text-xs py-1.5"
                    >
                      Tratar Pendência
                    </button>
                  )}
                </div>
              </div>

              {f.resolution_note && (
                <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-xs text-emerald-200 flex items-start gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold">Resolução registrada:</span> {f.resolution_note}
                  </div>
                </div>
              )}

              {resolvingId === f.id && (
                <div className="pt-3 border-t border-white/[0.06] space-y-2.5">
                  <textarea
                    rows={2}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Descreva a verificação técnica realizada na prancha/projeto..."
                    className="sqi-input text-xs"
                  />
                  {error && <div className="text-xs text-rose-400">{error}</div>}
                  <div className="flex items-center justify-end gap-2">
                    <button onClick={() => setResolvingId(null)} className="sqi-btn-ghost text-xs py-1.5">
                      Cancelar
                    </button>
                    <button
                      onClick={() => handleConfirmResolve(f.id, 'ACKNOWLEDGED')}
                      className="sqi-btn-ghost text-xs py-1.5 text-white"
                    >
                      Reconhecer
                    </button>
                    <button
                      onClick={() => handleConfirmResolve(f.id, 'RESOLVED')}
                      className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-gradient-to-b from-emerald-500 to-emerald-600 hover:from-emerald-400 hover:to-emerald-500 text-xs font-semibold text-white transition-all"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Marcar Resolvida
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
