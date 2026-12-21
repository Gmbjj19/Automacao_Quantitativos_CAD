import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Building,
  Building2,
  FolderKanban,
  Layers,
  MapPin,
  Plus,
  Ruler,
  Shield,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { StatusBadge } from '../components/common/StatusBadge';

export function ProjectsPage({ onOpenRevisionWorkspace }) {
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('projects:write');

  const [works, setWorks] = useState([]);
  const [projects, setProjects] = useState([]);
  const [selectedWorkFilter, setSelectedWorkFilter] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // New Work form
  const [showWorkForm, setShowWorkForm] = useState(false);
  const [workCode, setWorkCode] = useState('');
  const [workName, setWorkName] = useState('');
  const [workClient, setWorkClient] = useState('');
  const [workLocation, setWorkLocation] = useState('');

  // New Project form
  const [showProjForm, setShowProjForm] = useState(false);
  const [projWorkId, setProjWorkId] = useState('');
  const [projCode, setProjCode] = useState('');
  const [projName, setProjName] = useState('');
  const [projHeight, setProjHeight] = useState('3.00');
  const [projFck, setProjFck] = useState('30');

  const loadData = async () => {
    setLoading(true);
    setError('');
    try {
      const [wData, pData] = await Promise.all([api.listWorks(), api.listProjects()]);
      setWorks(wData);
      setProjects(pData);
      if (wData.length > 0 && !projWorkId) setProjWorkId(wData[0].id);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const filteredProjects = useMemo(() => {
    if (selectedWorkFilter === 'ALL') return projects;
    return projects.filter((p) => p.work_id === selectedWorkFilter);
  }, [projects, selectedWorkFilter]);

  const handleCreateWork = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const created = await api.createWork({
        code: workCode,
        name: workName,
        client_name: workClient || null,
        location: workLocation || null,
      });
      setWorkCode('');
      setWorkName('');
      setWorkClient('');
      setWorkLocation('');
      setShowWorkForm(false);
      setProjWorkId(created.id);
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateProject = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const created = await api.createProject({
        work_id: projWorkId,
        code: projCode,
        name: projName,
        default_floor_height_m: projHeight ? Number(projHeight) : null,
        default_fck_mpa: projFck ? Number(projFck) : 30,
      });
      setProjCode('');
      setProjName('');
      setShowProjForm(false);
      await loadData();
      if (created.revisions?.[0]?.id) {
        onOpenRevisionWorkspace(created.id, created.revisions[0].id);
      }
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-techblue-500/10 border border-techblue-400/20 text-[10px] font-semibold uppercase tracking-widest text-techblue-300 mb-2">
            <span className="h-1.5 w-1.5 rounded-full bg-techblue-400" />
            Gestão de Engenharia
          </div>
          <h1 className="text-2xl sm:text-3xl font-display font-bold text-white tracking-tight">
            Obras & Projetos Estruturais
          </h1>
          <p className="text-xs text-silver-400 mt-1">
            Organize empreendimentos, revisões técnicas congeladas e workspaces de leitura CAD.
          </p>
        </div>

        {canWrite && (
          <div className="flex items-center gap-2.5">
            <button
              onClick={() => {
                setShowWorkForm((v) => !v);
                setShowProjForm(false);
              }}
              className="sqi-btn-ghost text-xs"
            >
              <Building className="h-3.5 w-3.5" /> Nova Obra
            </button>
            <button
              onClick={() => {
                setShowProjForm((v) => !v);
                setShowWorkForm(false);
              }}
              disabled={works.length === 0}
              className="sqi-btn-primary text-xs"
            >
              <Plus className="h-4 w-4" /> Novo Projeto Estrutural
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-center justify-between gap-3">
          <span>{error}</span>
          <button onClick={() => setError('')} className="text-rose-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* New Work Form */}
      {showWorkForm && (
        <form onSubmit={handleCreateWork} className="sqi-card relative overflow-hidden p-5 space-y-4 text-xs">
          <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-techblue-500 via-techblue-400 to-transparent" />
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-display font-semibold text-white">Cadastrar Nova Obra</div>
              <div className="text-[11px] text-silver-400 mt-0.5">
                Agrupe torres, blocos ou disciplinas estruturais sob um mesmo empreendimento.
              </div>
            </div>
            <button
              type="button"
              onClick={() => setShowWorkForm(false)}
              className="p-1.5 rounded-lg text-silver-400 hover:text-white hover:bg-white/[0.06]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Código *</label>
              <input
                required
                value={workCode}
                onChange={(e) => setWorkCode(e.target.value)}
                placeholder="OBR-01"
                className="sqi-input font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Nome da Obra *</label>
              <input
                required
                value={workName}
                onChange={(e) => setWorkName(e.target.value)}
                placeholder="Ex.: Edifício Horizonte"
                className="sqi-input"
              />
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Cliente / Incorporadora</label>
              <input
                value={workClient}
                onChange={(e) => setWorkClient(e.target.value)}
                placeholder="Opcional"
                className="sqi-input"
              />
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Cidade / UF</label>
              <input
                value={workLocation}
                onChange={(e) => setWorkLocation(e.target.value)}
                placeholder="Ex.: São Paulo / SP"
                className="sqi-input"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={() => setShowWorkForm(false)} className="sqi-btn-ghost text-xs">
              Cancelar
            </button>
            <button type="submit" className="sqi-btn-primary text-xs">
              Salvar Obra
            </button>
          </div>
        </form>
      )}

      {/* New Project Form */}
      {showProjForm && (
        <form onSubmit={handleCreateProject} className="sqi-card relative overflow-hidden p-5 space-y-4 text-xs">
          <div className="absolute top-0 inset-x-0 h-[2px] bg-gradient-to-r from-techblue-500 via-cyan-400 to-transparent" />
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-display font-semibold text-white">Novo Projeto Estrutural</div>
              <div className="text-[11px] text-silver-400 mt-0.5">
                Cria a Revisão <span className="font-mono text-techblue-300">R00</span> com os critérios de medição vigentes congelados automaticamente.
              </div>
            </div>
            <button
              type="button"
              onClick={() => setShowProjForm(false)}
              className="p-1.5 rounded-lg text-silver-400 hover:text-white hover:bg-white/[0.06]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Obra *</label>
              <select
                required
                value={projWorkId}
                onChange={(e) => setProjWorkId(e.target.value)}
                className="sqi-input"
              >
                {works.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} — {w.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Código do Projeto *</label>
              <input
                required
                value={projCode}
                onChange={(e) => setProjCode(e.target.value)}
                placeholder="EST-TORRE-A"
                className="sqi-input font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Nome / Descrição *</label>
              <input
                required
                value={projName}
                onChange={(e) => setProjName(e.target.value)}
                placeholder="Estrutura Torre A"
                className="sqi-input"
              />
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">Pé-Direito Padrão (m)</label>
              <input
                type="number"
                step="0.01"
                value={projHeight}
                onChange={(e) => setProjHeight(e.target.value)}
                placeholder="3.00"
                className="sqi-input font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] text-silver-400 mb-1.5">fck Padrão (MPa)</label>
              <input
                type="number"
                step="1"
                value={projFck}
                onChange={(e) => setProjFck(e.target.value)}
                placeholder="30"
                className="sqi-input font-mono"
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <button type="button" onClick={() => setShowProjForm(false)} className="sqi-btn-ghost text-xs">
              Cancelar
            </button>
            <button type="submit" className="sqi-btn-primary text-xs">
              Criar Projeto e Abrir Workspace <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="space-y-4 animate-pulse">
          <div className="grid sm:grid-cols-3 gap-4">
            {Array.from({ length: 3 }).map((_, idx) => (
              <div key={idx} className="sqi-card h-28 bg-graphite-900/70" />
            ))}
          </div>
          <div className="sqi-card h-52 bg-graphite-900/70" />
        </div>
      ) : works.length === 0 ? (
        <div className="sqi-card p-12 text-center max-w-xl mx-auto">
          <div className="h-12 w-12 rounded-2xl bg-techblue-500/15 border border-techblue-400/25 text-techblue-300 flex items-center justify-center mx-auto mb-4">
            <Building2 className="h-6 w-6" />
          </div>
          <div className="text-base font-display font-semibold text-white">Nenhuma obra cadastrada</div>
          <p className="text-xs text-silver-400 mt-1.5 leading-relaxed">
            Crie sua primeira obra para organizar projetos estruturais, pavimentos, arquivos CAD e revisões auditáveis.
          </p>
          {canWrite && (
            <button onClick={() => setShowWorkForm(true)} className="sqi-btn-primary text-xs mt-5">
              <Building className="h-3.5 w-3.5" /> Cadastrar Primeira Obra
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-6">
          {/* Works Cards Strip (clickable filter) */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] uppercase tracking-widest font-semibold text-silver-400">
                Obras Cadastradas ({works.length})
              </span>
              {selectedWorkFilter !== 'ALL' && (
                <button
                  onClick={() => setSelectedWorkFilter('ALL')}
                  className="text-[11px] text-techblue-400 hover:text-techblue-300 font-medium"
                >
                  Mostrar todas as obras
                </button>
              )}
            </div>
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {works.map((w) => {
                const active = selectedWorkFilter === w.id;
                return (
                  <button
                    key={w.id}
                    type="button"
                    onClick={() => setSelectedWorkFilter(active ? 'ALL' : w.id)}
                    className={`sqi-card-interactive p-4 text-left relative overflow-hidden ${
                      active ? '!border-techblue-400/60 !bg-techblue-500/[0.08] shadow-glow' : ''
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-techblue-500/20 to-graphite-800 border border-techblue-400/25 flex items-center justify-center text-techblue-300 shrink-0">
                          <Building2 className="h-[18px] w-[18px]" />
                        </div>
                        <div className="min-w-0">
                          <span className="font-mono text-[11px] font-semibold text-techblue-300">
                            {w.code}
                          </span>
                          <div className="text-sm font-display font-semibold text-white truncate">
                            {w.name}
                          </div>
                        </div>
                      </div>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-white/[0.04] border border-white/[0.08] text-silver-300 shrink-0">
                        {w.projects_count} proj.
                      </span>
                    </div>
                    <div className="mt-3 pt-3 border-t border-white/[0.05] flex items-center gap-1.5 text-[11px] text-silver-400 truncate">
                      <MapPin className="h-3 w-3 text-silver-500 shrink-0" />
                      <span className="truncate">
                        {[w.client_name, w.location].filter(Boolean).join(' • ') || 'Sem detalhes adicionais'}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Projects List */}
          <div className="sqi-card overflow-hidden">
            <div className="px-5 py-4 border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-display font-semibold text-white flex items-center gap-2.5">
                <span className="h-7 w-7 rounded-lg bg-techblue-500/15 border border-techblue-400/25 flex items-center justify-center text-techblue-400">
                  <FolderKanban className="h-3.5 w-3.5" />
                </span>
                Projetos Estruturais
                <span className="font-mono text-xs text-silver-400 font-normal">
                  ({filteredProjects.length})
                </span>
              </h2>
            </div>

            {filteredProjects.length === 0 ? (
              <div className="p-10 text-center text-xs text-silver-400">
                Nenhum projeto encontrado neste filtro. Clique em{' '}
                <span className="text-techblue-300 font-semibold">Novo Projeto Estrutural</span> para começar.
              </div>
            ) : (
              <div className="divide-y divide-white/[0.05]">
                {filteredProjects.map((p) => {
                  const latestRev = p.revisions?.[0];
                  return (
                    <div
                      key={p.id}
                      className="px-5 py-4 flex flex-wrap items-center justify-between gap-4 hover:bg-white/[0.025] transition-colors group"
                    >
                      <div className="space-y-2 min-w-0">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <span className="px-2 py-0.5 rounded-md bg-techblue-500/15 border border-techblue-400/25 font-mono text-[11px] text-techblue-300 font-semibold">
                            {p.code}
                          </span>
                          <span className="text-sm font-display font-semibold text-white group-hover:text-techblue-200 transition-colors">
                            {p.name}
                          </span>
                          {latestRev && <StatusBadge value={latestRev.status} />}
                        </div>
                        <div className="text-[11px] text-silver-400 flex flex-wrap items-center gap-x-4 gap-y-1">
                          <span className="inline-flex items-center gap-1">
                            <Building className="h-3 w-3 text-silver-500" />
                            {p.work_name}
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <Shield className="h-3 w-3 text-silver-500" />
                            {p.design_standard}
                          </span>
                          <span className="inline-flex items-center gap-1 font-mono">
                            <Ruler className="h-3 w-3 text-silver-500" />
                            H = {p.default_floor_height_m || '-'} m
                          </span>
                          <span className="inline-flex items-center gap-1">
                            <Layers className="h-3 w-3 text-silver-500" />
                            {p.floors?.length || 0} pav. • {p.revisions?.length || 0} rev.
                          </span>
                        </div>
                      </div>
                      {latestRev && (
                        <button
                          onClick={() => onOpenRevisionWorkspace(p.id, latestRev.id)}
                          className="sqi-btn-primary text-xs py-2"
                        >
                          Abrir Engenharia ({latestRev.revision_code})
                          <ArrowRight className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
