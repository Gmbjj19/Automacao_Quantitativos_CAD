import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Boxes,
  FileCode2,
  FolderPlus,
  Layers,
  RefreshCw,
} from 'lucide-react';
import { api } from '../api/client';
import { StatusBadge } from '../components/common/StatusBadge';

export function DashboardPage({ onOpenProjects }) {
  const [summary, setSummary] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await api.getDashboardSummary();
      setSummary(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  if (loading) {
    return (
      <div className="py-20 text-center text-sm text-silver-400">
        Carregando indicadores reais da organização...
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-4 rounded-lg bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
        Erro ao carregar dashboard: {error}
      </div>
    );
  }

  const k = summary.kpis;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-wider text-techblue-400 font-semibold">
            Painel Executivo de Engenharia
          </p>
          <h1 className="text-2xl font-semibold text-white mt-0.5">{summary.company_name}</h1>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={load}
            className="px-3 py-2 rounded-lg text-xs font-medium bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-silver-200 flex items-center gap-1.5"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Atualizar
          </button>
          <button
            onClick={onOpenProjects}
            className="px-4 py-2 rounded-lg text-xs font-semibold bg-techblue-500 hover:bg-techblue-600 text-white flex items-center gap-1.5"
          >
            <FolderPlus className="h-4 w-4" /> Obras & Projetos
          </button>
        </div>
      </div>

      {/* Intelligent Empty State when tenant has no projects/files yet — zero fake KPIs */}
      {summary.is_empty_workspace ? (
        <div className="rounded-2xl border border-graphite-700/80 bg-graphite-900 p-10 text-center max-w-2xl mx-auto">
          <div className="h-12 w-12 rounded-xl bg-techblue-500/15 border border-techblue-500/30 text-techblue-400 flex items-center justify-center mx-auto mb-4">
            <FileCode2 className="h-6 w-6" />
          </div>
          <h2 className="text-lg font-semibold text-white">Nenhum projeto estrutural importado ainda</h2>
          <p className="text-sm text-silver-400 mt-2 leading-relaxed">
            Esta organização está isolada e pronta para operação. Nenhum indicador fictício é exibido.
            Para iniciar o primeiro levantamento determinístico, cadastre uma Obra, crie um Projeto Estrutural
            e importe uma planta <span className="font-mono text-techblue-400">.DXF</span>.
          </p>
          <div className="mt-6 grid sm:grid-cols-3 gap-3 text-left">
            {[
              ['1. Cadastre Obra e Projeto', 'Defina norma, pavimentos e pé-direito oficial'],
              ['2. Importe Planta DXF', 'Pré-voo automático de unidades, escala e camadas'],
              ['3. Audite e Exporte Excel', 'Inspecione cada pilar no desenho e baixe a memória'],
            ].map(([title, desc]) => (
              <div key={title} className="p-3.5 rounded-lg bg-graphite-950 border border-graphite-700/70">
                <div className="text-xs font-semibold text-silver-100">{title}</div>
                <div className="text-[11px] text-silver-400 mt-1">{desc}</div>
              </div>
            ))}
          </div>
          <button
            onClick={onOpenProjects}
            className="mt-6 px-5 py-2.5 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white text-sm font-semibold"
          >
            Iniciar Primeiro Projeto Estrutural
          </button>
        </div>
      ) : (
        <>
          {/* Real KPIs */}
          <div className="grid grid-cols-2 lg:grid-cols-6 gap-4">
            <KpiCard label="Projetos Ativos" value={k.active_projects} sub={`${k.active_works} obra(s)`} icon={Layers} />
            <KpiCard label="Arquivos Processados" value={k.files_processed} sub={`de ${k.files_total} importado(s)`} icon={FileCode2} />
            <KpiCard
              label="Elementos Ativos"
              value={k.elements_identified}
              sub={`${k.elements_validated} validado(s)`}
              icon={Boxes}
            />
            <KpiCard
              label="Concreto Total"
              value={`${k.total_concrete_m3.toFixed(3)} m³`}
              sub="Cálculo determinístico"
              mono
            />
            <KpiCard
              label="Fôrmas Totais"
              value={`${k.total_formwork_m2.toFixed(2)} m²`}
              sub="Critérios da revisão"
              mono
            />
            <KpiCard
              label="Pendências Abertas"
              value={k.open_pendencies_total}
              sub={`${k.open_pendencies_critical} crítica(s)`}
              accent={k.open_pendencies_critical > 0 ? 'danger' : 'ok'}
              icon={AlertTriangle}
            />
          </div>

          <div className="grid lg:grid-cols-2 gap-6">
            {/* Processing Jobs History */}
            <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
              <div className="px-5 py-3.5 border-b border-graphite-700/70 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <Activity className="h-4 w-4 text-techblue-400" /> Histórico de Processamento
                </h2>
                <span className="text-[11px] font-mono text-silver-500">Últimos {summary.recent_jobs.length} jobs</span>
              </div>
              {summary.recent_jobs.length === 0 ? (
                <div className="p-6 text-xs text-silver-500">Nenhum job executado até o momento.</div>
              ) : (
                <div className="divide-y divide-graphite-700/50">
                  {summary.recent_jobs.map((job) => (
                    <div key={job.id} className="px-5 py-3 flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-silver-100 truncate font-mono">
                          {job.filename}
                        </div>
                        <div className="text-[11px] text-silver-400 mt-0.5">
                          Etapa: <span className="font-mono text-silver-300">{job.current_stage}</span>
                          {job.result_summary?.pillars_active !== undefined && (
                            <> • {job.result_summary.pillars_active} pilares • {Number(job.result_summary.concrete_volume_m3 || 0).toFixed(3)} m³</>
                          )}
                        </div>
                      </div>
                      <StatusBadge value={job.status} />
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Audited Activities */}
            <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
              <div className="px-5 py-3.5 border-b border-graphite-700/70 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Últimas Atividades Auditadas</h2>
                <span className="text-[11px] font-mono text-silver-500">Trilha Imutável</span>
              </div>
              <div className="divide-y divide-graphite-700/50 max-h-80 overflow-y-auto">
                {summary.recent_activities.map((act) => (
                  <div key={act.id} className="px-5 py-2.5 flex items-center justify-between gap-3 text-xs">
                    <div className="min-w-0">
                      <span className="font-mono text-techblue-400">{act.action}</span>
                      <span className="text-silver-500 ml-2">({act.resource_type})</span>
                    </div>
                    <span className="text-[11px] font-mono text-silver-500 shrink-0">
                      {new Date(act.created_at).toLocaleString('pt-BR')}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function KpiCard({ label, value, sub, icon: Icon, mono = false, accent = 'default' }) {
  const valueColor =
    accent === 'danger' ? 'text-rose-400' : accent === 'ok' ? 'text-emerald-400' : 'text-white';
  return (
    <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-4">
      <div className="flex items-center justify-between text-[11px] uppercase tracking-wider text-silver-400 font-medium">
        <span>{label}</span>
        {Icon && <Icon className="h-3.5 w-3.5 text-silver-500" />}
      </div>
      <div className={`mt-2 text-xl font-semibold tabular-nums ${mono ? 'font-mono' : ''} ${valueColor}`}>
        {value}
      </div>
      <div className="mt-1 text-[11px] text-silver-500">{sub}</div>
    </div>
  );
}
