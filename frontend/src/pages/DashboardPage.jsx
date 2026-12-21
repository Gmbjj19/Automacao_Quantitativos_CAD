import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Boxes,
  CheckCircle2,
  Cuboid,
  FileCode2,
  FolderPlus,
  Layers,
  RefreshCw,
  Ruler,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/common/StatusBadge';

export function DashboardPage({ onOpenProjects }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const load = async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError('');
    try {
      const data = await api.getDashboardSummary();
      setSummary(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    load(false);
  }, []);

  if (loading) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="flex items-center justify-between">
          <div className="space-y-2">
            <div className="h-3 w-40 rounded bg-white/[0.06]" />
            <div className="h-7 w-64 rounded-lg bg-white/[0.08]" />
          </div>
          <div className="flex gap-2">
            <div className="h-9 w-28 rounded-xl bg-white/[0.06]" />
            <div className="h-9 w-40 rounded-xl bg-techblue-500/20" />
          </div>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div key={idx} className="sqi-card p-4 h-28 bg-graphite-900/70" />
          ))}
        </div>
        <div className="grid lg:grid-cols-2 gap-6">
          <div className="sqi-card h-72 bg-graphite-900/70" />
          <div className="sqi-card h-72 bg-graphite-900/70" />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="sqi-card p-5 border-rose-500/30 bg-rose-500/10 flex flex-wrap items-center justify-between gap-4">
        <div className="text-sm text-rose-200">Erro ao carregar dashboard: {error}</div>
        <button onClick={() => load(true)} className="sqi-btn-ghost text-xs">
          <RefreshCw className="h-3.5 w-3.5" /> Tentar novamente
        </button>
      </div>
    );
  }

  const k = summary.kpis;
  const validationPct =
    k.elements_identified > 0
      ? Math.min(100, Math.round((k.elements_validated / k.elements_identified) * 100))
      : 0;

  return (
    <div className="space-y-6">
      {/* Executive Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-techblue-500/10 border border-techblue-400/20 text-[10px] font-semibold uppercase tracking-widest text-techblue-300 mb-2">
            <span className="h-1.5 w-1.5 rounded-full bg-techblue-400" />
            Painel Executivo de Engenharia
          </div>
          <h1 className="text-2xl sm:text-3xl font-display font-bold text-white tracking-tight">
            {summary.company_name}
          </h1>
          <p className="text-xs text-silver-400 mt-1">
            Consolidado determinístico em tempo real de obras, pranchas processadas e auditoria estrutural.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            onClick={() => load(true)}
            disabled={refreshing}
            className="sqi-btn-ghost text-xs"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Atualizar
          </button>
          <button onClick={onOpenProjects} className="sqi-btn-primary text-xs">
            <FolderPlus className="h-4 w-4" /> Obras & Projetos
          </button>
        </div>
      </div>

      {/* Intelligent Empty State when tenant has no projects/files yet — zero fake KPIs */}
      {summary.is_empty_workspace ? (
        <div className="sqi-card overflow-hidden max-w-3xl mx-auto">
          <div className="blueprint-ambient p-8 sm:p-10 text-center border-b border-white/[0.06]">
            <div className="h-14 w-14 rounded-2xl bg-gradient-to-br from-techblue-500/25 to-techblue-600/10 border border-techblue-400/35 text-techblue-300 flex items-center justify-center mx-auto mb-5 shadow-glow">
              <FileCode2 className="h-7 w-7" />
            </div>
            <h2 className="text-xl font-display font-bold text-white">
              Nenhum projeto estrutural importado ainda
            </h2>
            <p className="text-sm text-silver-400 mt-2.5 max-w-xl mx-auto leading-relaxed">
              Esta organização está isolada e pronta para operação. Nenhum indicador fictício é exibido.
              Cadastre uma Obra, crie um Projeto Estrutural e importe sua planta{' '}
              <span className="font-mono text-techblue-300">.DXF</span> ou{' '}
              <span className="font-mono text-techblue-300">.DWG</span> para iniciar o levantamento determinístico.
            </p>
            <button onClick={onOpenProjects} className="sqi-btn-primary mt-6 text-sm px-6">
              Iniciar Primeiro Projeto Estrutural <ArrowUpRight className="h-4 w-4" />
            </button>
          </div>

          <div className="p-6 grid sm:grid-cols-3 gap-4 bg-graphite-950/60">
            {[
              ['01', 'Cadastre Obra e Projeto', 'Defina norma ABNT, pavimentos e pé-direito oficial'],
              ['02', 'Importe Planta CAD', 'Pré-voo automático de unidades, escala, cotas e layers'],
              ['03', 'Audite e Exporte Excel', 'Inspecione cada elemento na prancha com memória de cálculo'],
            ].map(([step, title, desc]) => (
              <div
                key={step}
                className="p-4 rounded-xl bg-white/[0.02] border border-white/[0.06]"
              >
                <span className="font-mono text-[11px] font-semibold text-techblue-400">{step}</span>
                <div className="text-xs font-semibold text-white mt-1.5">{title}</div>
                <div className="text-[11px] text-silver-400 mt-1 leading-relaxed">{desc}</div>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <>
          {/* Real KPIs Grid */}
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
            <KpiCard
              label="Projetos Ativos"
              value={k.active_projects}
              sub={`${k.active_works} obra(s) cadastrada(s)`}
              icon={Layers}
              tone="blue"
            />
            <KpiCard
              label="Pranchas CAD"
              value={k.files_processed}
              sub={`de ${k.files_total} arquivo(s)`}
              icon={FileCode2}
              tone="sky"
            />
            <KpiCard
              label="Elementos Ativos"
              value={k.elements_identified}
              sub={`${k.elements_validated} validado(s)`}
              icon={Boxes}
              tone="indigo"
            />
            <KpiCard
              label="Concreto Total"
              value={`${k.total_concrete_m3.toFixed(3)} m³`}
              sub="Volume determinístico"
              icon={Cuboid}
              tone="tech"
              mono
            />
            <KpiCard
              label="Fôrmas Totais"
              value={`${k.total_formwork_m2.toFixed(2)} m²`}
              sub="Critérios congelados"
              icon={Ruler}
              tone="emerald"
              mono
            />
            <KpiCard
              label="Pendências"
              value={k.open_pendencies_total}
              sub={`${k.open_pendencies_critical} crítica(s) aberta(s)`}
              icon={AlertTriangle}
              tone={k.open_pendencies_critical > 0 ? 'rose' : 'emerald'}
            />
          </div>

          {/* Real Validation & Engineering Readiness Strip */}
          {k.elements_identified > 0 && (
            <div className="sqi-card p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-5">
              <div className="flex-1 min-w-0 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-white">
                    <ShieldCheck className="h-4 w-4 text-techblue-400" />
                    Índice de Validação Técnica da Organização
                  </div>
                  <div className="flex items-center gap-3 text-xs font-mono tabular-nums">
                    <span className="text-silver-400">
                      {k.elements_validated} / {k.elements_identified} elementos validados
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-techblue-500/15 border border-techblue-400/30 text-techblue-300 font-semibold">
                      {validationPct}%
                    </span>
                  </div>
                </div>
                <div className="h-2 w-full rounded-full bg-graphite-950 border border-white/[0.06] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-techblue-500 via-techblue-400 to-emerald-400 transition-all duration-500"
                    style={{ width: `${validationPct}%` }}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-3 shrink-0">
                {k.open_pendencies_critical > 0 ? (
                  <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    <span className="font-mono font-semibold">{k.open_pendencies_critical}</span> bloqueio(s) crítico(s)
                  </div>
                ) : (
                  <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Zero bloqueios críticos
                  </div>
                )}
                <button onClick={onOpenProjects} className="sqi-btn-ghost text-xs">
                  Inspecionar Projetos <ArrowUpRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}

          {/* Bottom Split: Processing Jobs & Immutable Audit Trail */}
          <div className="grid lg:grid-cols-2 gap-6">
            {/* Processing Jobs History */}
            <div className="sqi-card overflow-hidden flex flex-col">
              <div className="px-5 py-4 border-b border-white/[0.06] flex items-center justify-between">
                <h2 className="text-sm font-display font-semibold text-white flex items-center gap-2">
                  <span className="h-7 w-7 rounded-lg bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-400">
                    <Activity className="h-3.5 w-3.5" />
                  </span>
                  Histórico de Processamento
                </h2>
                <span className="text-[11px] font-mono text-silver-500 px-2 py-0.5 rounded-md bg-white/[0.03] border border-white/[0.06]">
                  {summary.recent_jobs.length} job(s)
                </span>
              </div>

              {summary.recent_jobs.length === 0 ? (
                <div className="p-8 text-center text-xs text-silver-500">
                  Nenhum job executado até o momento.
                </div>
              ) : (
                <div className="divide-y divide-white/[0.05] max-h-[340px] overflow-y-auto">
                  {summary.recent_jobs.map((job) => {
                    const rs = job.result_summary || {};
                    const activeCount = rs.elements_active ?? rs.pillars_active;
                    return (
                      <div
                        key={job.id}
                        className="px-5 py-3.5 flex items-center justify-between gap-3 hover:bg-white/[0.02] transition-colors"
                      >
                        <div className="min-w-0 flex items-start gap-3">
                          <div className="mt-0.5 h-8 w-8 rounded-lg bg-graphite-950 border border-white/[0.07] flex items-center justify-center text-techblue-400 shrink-0">
                            <FileCode2 className="h-4 w-4" />
                          </div>
                          <div className="min-w-0">
                            <div className="text-xs font-medium text-silver-100 truncate font-mono">
                              {job.filename}
                            </div>
                            <div className="text-[11px] text-silver-400 mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5">
                              <span className="font-mono text-silver-300 bg-white/[0.04] px-1.5 py-0.5 rounded">
                                {job.current_stage}
                              </span>
                              {activeCount !== undefined && (
                                <span className="tabular-nums">
                                  {activeCount} elem. • {Number(rs.concrete_volume_m3 || 0).toFixed(3)} m³
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                        <StatusBadge value={job.status} />
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Audited Activities */}
            <div className="sqi-card overflow-hidden flex flex-col">
              <div className="px-5 py-4 border-b border-white/[0.06] flex items-center justify-between">
                <h2 className="text-sm font-display font-semibold text-white flex items-center gap-2">
                  <span className="h-7 w-7 rounded-lg bg-indigo-500/15 border border-indigo-400/25 flex items-center justify-center text-indigo-300">
                    <ShieldCheck className="h-3.5 w-3.5" />
                  </span>
                  Últimas Atividades Auditadas
                </h2>
                <span className="text-[11px] font-mono text-silver-500 px-2 py-0.5 rounded-md bg-white/[0.03] border border-white/[0.06]">
                  Trilha Imutável
                </span>
              </div>
              {summary.recent_activities.length === 0 ? (
                <div className="p-8 text-center text-xs text-silver-500">
                  Nenhuma operação registrada ainda.
                </div>
              ) : (
                <div className="divide-y divide-white/[0.05] max-h-[340px] overflow-y-auto">
                  {summary.recent_activities.map((act) => (
                    <div
                      key={act.id}
                      className="px-5 py-3 flex items-center justify-between gap-3 text-xs hover:bg-white/[0.02] transition-colors"
                    >
                      <div className="min-w-0 flex items-center gap-2.5">
                        <span className="h-1.5 w-1.5 rounded-full bg-techblue-400 shrink-0" />
                        <span className="font-mono text-[11px] px-2 py-0.5 rounded-md bg-techblue-500/10 border border-techblue-400/20 text-techblue-300 truncate">
                          {act.action}
                        </span>
                        <span className="text-silver-400 text-[11px] truncate">{act.resource_type}</span>
                      </div>
                      <span className="text-[11px] font-mono text-silver-500 shrink-0 tabular-nums">
                        {new Date(act.created_at).toLocaleString('pt-BR')}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

const KPI_TONES = {
  blue: {
    bar: 'from-techblue-500 via-techblue-400 to-transparent',
    icon: 'bg-techblue-500/15 text-techblue-300 border-techblue-400/25',
    val: 'text-white',
  },
  sky: {
    bar: 'from-sky-400 via-sky-300 to-transparent',
    icon: 'bg-sky-500/15 text-sky-300 border-sky-400/25',
    val: 'text-white',
  },
  indigo: {
    bar: 'from-indigo-400 via-indigo-300 to-transparent',
    icon: 'bg-indigo-500/15 text-indigo-300 border-indigo-400/25',
    val: 'text-white',
  },
  tech: {
    bar: 'from-techblue-400 via-cyan-400 to-transparent',
    icon: 'bg-techblue-500/15 text-techblue-300 border-techblue-400/30',
    val: 'text-techblue-300',
  },
  emerald: {
    bar: 'from-emerald-400 via-teal-400 to-transparent',
    icon: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/25',
    val: 'text-emerald-300',
  },
  rose: {
    bar: 'from-rose-500 via-rose-400 to-transparent',
    icon: 'bg-rose-500/15 text-rose-300 border-rose-400/30',
    val: 'text-rose-400',
  },
};

function KpiCard({ label, value, sub, icon: Icon, mono = false, tone = 'blue' }) {
  const t = KPI_TONES[tone] || KPI_TONES.blue;
  return (
    <div className="sqi-card relative overflow-hidden p-4 flex flex-col justify-between group hover:border-white/[0.12] transition-colors">
      <div className={`absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r ${t.bar} opacity-80`} />
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-wider text-silver-400 font-semibold leading-tight">
          {label}
        </span>
        {Icon && (
          <span className={`h-7 w-7 rounded-lg border flex items-center justify-center shrink-0 ${t.icon}`}>
            <Icon className="h-3.5 w-3.5" />
          </span>
        )}
      </div>
      <div
        className={`mt-3 text-xl xl:text-[22px] font-bold tracking-tight tabular-nums leading-none ${
          mono ? 'font-mono' : 'font-display'
        } ${t.val}`}
      >
        {value}
      </div>
      <div className="mt-2 text-[11px] text-silver-500 truncate">{sub}</div>
    </div>
  );
}
