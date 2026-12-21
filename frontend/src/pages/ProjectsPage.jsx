import React, { useEffect, useState } from 'react';
import { ArrowRight, Building, FolderKanban, Plus } from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { StatusBadge } from '../components/common/StatusBadge';

export function ProjectsPage({ onOpenRevisionWorkspace }) {
  const { hasPermission } = useAuth();
  const canWrite = hasPermission('projects:write');

  const [works, setWorks] = useState([]);
  const [projects, setProjects] = useState([]);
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
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-wider text-techblue-400 font-semibold">
            Gestão de Engenharia
          </p>
          <h1 className="text-2xl font-semibold text-white mt-0.5">Obras & Projetos Estruturais</h1>
        </div>
        {canWrite && (
          <div className="flex items-center gap-2">
            <button
              onClick={() => setShowWorkForm((v) => !v)}
              className="px-3.5 py-2 rounded-lg text-xs font-medium bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 text-silver-100 flex items-center gap-1.5"
            >
              <Building className="h-3.5 w-3.5" /> Nova Obra
            </button>
            <button
              onClick={() => setShowProjForm((v) => !v)}
              disabled={works.length === 0}
              className="px-4 py-2 rounded-lg text-xs font-semibold bg-techblue-500 hover:bg-techblue-600 disabled:opacity-50 text-white flex items-center gap-1.5"
            >
              <Plus className="h-4 w-4" /> Novo Projeto Estrutural
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {showWorkForm && (
        <form
          onSubmit={handleCreateWork}
          className="rounded-xl border border-techblue-500/40 bg-graphite-900 p-5 space-y-4 text-xs"
        >
          <div className="text-sm font-semibold text-white">Cadastrar Nova Obra</div>
          <div className="grid sm:grid-cols-4 gap-3">
            <input
              required
              value={workCode}
              onChange={(e) => setWorkCode(e.target.value)}
              placeholder="Código (ex.: OBR-01)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            />
            <input
              required
              value={workName}
              onChange={(e) => setWorkName(e.target.value)}
              placeholder="Nome da Obra (ex.: Edifício Horizonte)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
            <input
              value={workClient}
              onChange={(e) => setWorkClient(e.target.value)}
              placeholder="Cliente / Incorporadora"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
            <input
              value={workLocation}
              onChange={(e) => setWorkLocation(e.target.value)}
              placeholder="Cidade / UF"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowWorkForm(false)}
              className="px-3.5 py-2 rounded-lg bg-graphite-850 border border-graphite-700 text-silver-300"
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white font-semibold"
            >
              Salvar Obra
            </button>
          </div>
        </form>
      )}

      {showProjForm && (
        <form
          onSubmit={handleCreateProject}
          className="rounded-xl border border-techblue-500/40 bg-graphite-900 p-5 space-y-4 text-xs"
        >
          <div className="text-sm font-semibold text-white">Novo Projeto Estrutural (gera Revisão R00 automaticamente)</div>
          <div className="grid sm:grid-cols-5 gap-3">
            <select
              required
              value={projWorkId}
              onChange={(e) => setProjWorkId(e.target.value)}
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            >
              {works.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </select>
            <input
              required
              value={projCode}
              onChange={(e) => setProjCode(e.target.value)}
              placeholder="Código (ex.: EST-TORRE-A)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            />
            <input
              required
              value={projName}
              onChange={(e) => setProjName(e.target.value)}
              placeholder="Nome (ex.: Estrutura Torre A)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white"
            />
            <input
              type="number"
              step="0.01"
              value={projHeight}
              onChange={(e) => setProjHeight(e.target.value)}
              placeholder="Pé-direito padrão (m)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            />
            <input
              type="number"
              step="1"
              value={projFck}
              onChange={(e) => setProjFck(e.target.value)}
              placeholder="fck padrão (MPa)"
              className="px-3 py-2 rounded-lg bg-graphite-950 border border-graphite-700 text-white font-mono"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowProjForm(false)}
              className="px-3.5 py-2 rounded-lg bg-graphite-850 border border-graphite-700 text-silver-300"
            >
              Cancelar
            </button>
            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white font-semibold"
            >
              Criar Projeto e Abrir Workspace
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="py-12 text-center text-xs text-silver-400">Carregando obras e projetos...</div>
      ) : works.length === 0 ? (
        <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 p-10 text-center">
          <Building className="h-8 w-8 text-silver-500 mx-auto mb-3" />
          <div className="text-sm font-semibold text-white">Nenhuma obra cadastrada</div>
          <p className="text-xs text-silver-400 mt-1">
            Crie sua primeira obra para organizar projetos estruturais, pavimentos e revisões.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {/* Works summary strip */}
          <div className="grid sm:grid-cols-3 gap-3">
            {works.map((w) => (
              <div key={w.id} className="rounded-xl border border-graphite-700/70 bg-graphite-900 p-4">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-techblue-400">{w.code}</span>
                  <span className="text-[11px] text-silver-500">{w.projects_count} projeto(s)</span>
                </div>
                <div className="text-sm font-semibold text-white mt-1">{w.name}</div>
                <div className="text-[11px] text-silver-400 mt-1">
                  {[w.client_name, w.location].filter(Boolean).join(' • ') || 'Sem detalhes adicionais'}
                </div>
              </div>
            ))}
          </div>

          {/* Projects list */}
          <div className="rounded-xl border border-graphite-700/80 bg-graphite-900 overflow-hidden">
            <div className="px-5 py-3.5 border-b border-graphite-700/70 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                <FolderKanban className="h-4 w-4 text-techblue-400" /> Projetos Estruturais ({projects.length})
              </h2>
            </div>
            {projects.length === 0 ? (
              <div className="p-8 text-center text-xs text-silver-500">
                Clique em <span className="text-techblue-400 font-semibold">Novo Projeto Estrutural</span> para começar.
              </div>
            ) : (
              <div className="divide-y divide-graphite-700/60">
                {projects.map((p) => {
                  const latestRev = p.revisions?.[0];
                  return (
                    <div
                      key={p.id}
                      className="px-5 py-4 flex flex-wrap items-center justify-between gap-4 hover:bg-graphite-850/60 transition-colors"
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs text-techblue-400 font-semibold">{p.code}</span>
                          <span className="text-sm font-semibold text-white">{p.name}</span>
                          {latestRev && <StatusBadge value={latestRev.status} />}
                        </div>
                        <div className="text-xs text-silver-400 mt-1 flex flex-wrap gap-x-4">
                          <span>Obra: {p.work_name}</span>
                          <span>Norma: {p.design_standard}</span>
                          <span className="font-mono">H padrão: {p.default_floor_height_m || '-'} m</span>
                          <span>{p.floors?.length || 0} pavimento(s)</span>
                          <span>{p.revisions?.length || 0} revisão(ões)</span>
                        </div>
                      </div>
                      {latestRev && (
                        <button
                          onClick={() => onOpenRevisionWorkspace(p.id, latestRev.id)}
                          className="px-4 py-2 rounded-lg bg-techblue-500 hover:bg-techblue-600 text-white text-xs font-semibold flex items-center gap-1.5"
                        >
                          Abrir Engenharia ({latestRev.revision_code}) <ArrowRight className="h-3.5 w-3.5" />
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
