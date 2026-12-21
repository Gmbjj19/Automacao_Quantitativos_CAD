import React from 'react';
import {
  Building2,
  ChevronRight,
  Cpu,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { base44Adapter } from '../../adapters/base44Adapter';

const ROUTE_TITLES = {
  dashboard: { section: 'Visão Executiva', title: 'Dashboard de Engenharia' },
  projects: { section: 'Portfólio Estrutural', title: 'Obras & Projetos' },
  workspace: { section: 'Ambiente Técnico', title: 'Interpretação & Quantitativos' },
  governance: { section: 'Administração SaaS', title: 'Critérios, RBAC & Auditoria' },
};

function getInitials(name) {
  return (name || 'SQ')
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('');
}

export function AppShell({ activeRoute, onNavigate, children }) {
  const { user, activeCompany, switchCompany, logout } = useAuth();
  const integration = base44Adapter.getIntegrationInfo();
  const routeInfo = ROUTE_TITLES[activeRoute] || ROUTE_TITLES.dashboard;

  const navItems = [
    { id: 'dashboard', label: 'Dashboard', desc: 'Resumo real da organização', icon: LayoutDashboard },
    { id: 'projects', label: 'Obras & Projetos', desc: 'Pranchas, CAD e quantitativos', icon: FolderKanban },
    { id: 'governance', label: 'Critérios & Governança', desc: 'Regras ABNT, equipe e logs', icon: SlidersHorizontal },
  ];

  return (
    <div className="min-h-screen flex bg-graphite-950 text-silver-100">
      {/* Precision Dark Sidebar */}
      <aside className="w-[268px] shrink-0 border-r border-white/[0.06] bg-graphite-900/95 backdrop-blur-xl flex flex-col sticky top-0 h-screen">
        {/* Brand Lockup */}
        <div className="px-5 pt-5 pb-4 border-b border-white/[0.06]">
          <div className="flex items-center gap-3">
            <div className="relative h-10 w-10 rounded-xl bg-gradient-to-br from-techblue-500/25 to-techblue-600/10 border border-techblue-400/35 flex items-center justify-center text-techblue-400 shadow-glow">
              <Cpu className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="text-[10px] font-bold tracking-[0.16em] text-techblue-400 uppercase">
                SQI Enterprise
              </div>
              <div className="text-sm font-display font-bold text-white leading-tight truncate">
                Structural Intelligence
              </div>
            </div>
          </div>

          <div className="mt-3.5 flex items-center justify-between text-[11px] bg-graphite-950/80 border border-white/[0.07] rounded-lg px-2.5 py-1.5">
            <span className="flex items-center gap-1.5 text-emerald-400 font-medium">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              Motor v2.5
            </span>
            <span className="font-mono text-[10px] text-silver-400">
              {integration.mode === 'base44_hybrid' ? 'Base44 Cloud' : 'DXF • IFC • PDF'}
            </span>
          </div>
        </div>

        {/* Multi-Tenant Organization Selector */}
        <div className="px-4 py-3.5 border-b border-white/[0.06]">
          <label className="text-[10px] uppercase tracking-[0.12em] text-silver-500 font-semibold flex items-center gap-1.5 mb-2">
            <Building2 className="h-3.5 w-3.5 text-silver-400" /> Organização Ativa
          </label>
          <select
            value={activeCompany?.id || ''}
            onChange={(e) => switchCompany(e.target.value)}
            className="w-full bg-graphite-950/90 border border-white/[0.09] hover:border-white/[0.16] rounded-xl px-3 py-2 text-xs font-medium text-white focus:outline-none focus:border-techblue-400/70 transition-colors"
          >
            {(user?.companies || []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <div className="mt-2 flex items-center justify-between text-[11px] px-0.5">
            <span className="text-silver-500">Função RBAC</span>
            <span className="font-mono text-[10px] px-2 py-0.5 rounded-md bg-techblue-500/15 border border-techblue-400/25 text-techblue-300 inline-flex items-center gap-1">
              <ShieldCheck className="h-3 w-3" /> {user?.active_role}
            </span>
          </div>
        </div>

        {/* Navigation */}
        <nav className="p-3 space-y-1 flex-1 overflow-y-auto">
          <div className="px-2.5 pb-1.5 text-[10px] uppercase tracking-[0.14em] text-silver-500 font-semibold">
            Navegação
          </div>
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive =
              activeRoute === item.id ||
              (item.id === 'projects' && activeRoute === 'workspace');
            return (
              <button
                key={item.id}
                onClick={() => onNavigate(item.id)}
                className={`group relative w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-all duration-150 ${
                  isActive
                    ? 'bg-gradient-to-r from-techblue-500/20 to-techblue-500/5 text-white border border-techblue-400/30 shadow-card'
                    : 'text-silver-400 hover:text-silver-100 hover:bg-white/[0.03] border border-transparent'
                }`}
              >
                {isActive && (
                  <span className="absolute left-0 top-2.5 bottom-2.5 w-[3px] rounded-r-full bg-techblue-400 shadow-[0_0_10px_#38BDF8]" />
                )}
                <div
                  className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 transition-colors ${
                    isActive
                      ? 'bg-techblue-500/20 text-techblue-300'
                      : 'bg-white/[0.03] text-silver-500 group-hover:text-silver-300'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-xs font-semibold leading-tight">{item.label}</div>
                  <div className="text-[10px] text-silver-500 truncate mt-0.5">{item.desc}</div>
                </div>
              </button>
            );
          })}
        </nav>

        {/* User Profile Footer */}
        <div className="p-4 border-t border-white/[0.06] bg-graphite-950/40">
          <div className="flex items-center gap-2.5 mb-3">
            <div className="h-9 w-9 rounded-full bg-gradient-to-br from-slate-700 to-slate-800 border border-white/15 flex items-center justify-center text-xs font-semibold text-white shrink-0">
              {getInitials(user?.full_name)}
            </div>
            <div className="min-w-0">
              <div className="text-xs font-semibold text-white truncate">{user?.full_name}</div>
              <div className="text-[11px] text-silver-500 truncate">{user?.email}</div>
            </div>
          </div>
          <button
            onClick={logout}
            className="w-full sqi-btn-ghost text-xs py-2 text-silver-300 hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" /> Encerrar Sessão
          </button>
        </div>
      </aside>

      {/* Main Viewport */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Sleek Top Glass Header Bar */}
        <header className="sticky top-0 z-20 h-14 px-6 border-b border-white/[0.06] bg-graphite-950/75 backdrop-blur-xl flex items-center justify-between gap-4">
          <div className="flex items-center gap-2 text-xs min-w-0">
            <span className="text-silver-500 hidden sm:inline">{activeCompany?.name}</span>
            <ChevronRight className="h-3.5 w-3.5 text-silver-600 hidden sm:inline" />
            <span className="text-silver-400">{routeInfo.section}</span>
            <ChevronRight className="h-3.5 w-3.5 text-silver-600" />
            <span className="font-semibold text-white truncate">{routeInfo.title}</span>
          </div>
          <div className="flex items-center gap-2.5 text-[11px] font-mono text-silver-400 shrink-0">
            <span className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-white/[0.03] border border-white/[0.07]">
              <span className="h-1.5 w-1.5 rounded-full bg-techblue-400" />
              Motor Determinístico ABNT
            </span>
          </div>
        </header>

        <main className="flex-1 p-6 lg:p-8 max-w-[1640px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
