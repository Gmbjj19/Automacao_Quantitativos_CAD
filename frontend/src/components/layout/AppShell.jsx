import React from 'react';
import {
  Building2,
  Cpu,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { base44Adapter } from '../../adapters/base44Adapter';

export function AppShell({ activeRoute, onNavigate, children }) {
  const { user, activeCompany, switchCompany, logout } = useAuth();
  const integration = base44Adapter.getIntegrationInfo();

  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'projects', label: 'Obras & Projetos', icon: FolderKanban },
    { id: 'governance', label: 'Critérios & Governança', icon: SlidersHorizontal },
  ];

  return (
    <div className="min-h-screen flex bg-graphite-950 text-silver-100">
      {/* Precision Sidebar */}
      <aside className="w-64 shrink-0 border-r border-graphite-700/70 bg-graphite-900 flex flex-col">
        <div className="p-5 border-b border-graphite-700/70">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-techblue-500/15 border border-techblue-500/40 flex items-center justify-center text-techblue-400">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <div className="text-xs font-semibold tracking-wider text-techblue-400 uppercase">
                SQI Enterprise
              </div>
              <div className="text-sm font-semibold text-white leading-tight">
                Structural Intelligence
              </div>
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between text-[11px] text-silver-400 bg-graphite-950/70 border border-graphite-700/70 rounded px-2.5 py-1.5">
            <span className="font-mono">MVP v1.0</span>
            <span className="text-techblue-400 font-medium">{integration.mode === 'base44_hybrid' ? 'Base44' : 'Engine API'}</span>
          </div>
        </div>

        {/* Tenant Switcher */}
        <div className="px-4 py-3 border-b border-graphite-700/60">
          <label className="text-[10px] uppercase tracking-wider text-silver-500 font-semibold flex items-center gap-1.5 mb-1.5">
            <Building2 className="h-3.5 w-3.5" /> Organização Ativa
          </label>
          <select
            value={activeCompany?.id || ''}
            onChange={(e) => switchCompany(e.target.value)}
            className="w-full bg-graphite-850 border border-graphite-700 rounded-md px-2.5 py-1.5 text-xs text-silver-100 focus:outline-none focus:border-techblue-500"
          >
            {(user?.companies || []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <div className="mt-1.5 flex items-center justify-between text-[11px]">
            <span className="text-silver-500">Perfil RBAC</span>
            <span className="font-mono text-techblue-400 flex items-center gap-1">
              <ShieldCheck className="h-3 w-3" /> {user?.active_role}
            </span>
          </div>
        </div>

        <nav className="p-3 space-y-1 flex-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive =
              activeRoute === item.id ||
              (item.id === 'projects' && activeRoute === 'workspace');
            return (
              <button
                key={item.id}
                onClick={() => onNavigate(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-techblue-500/15 text-white border border-techblue-500/40'
                    : 'text-silver-400 hover:text-silver-100 hover:bg-graphite-850 border border-transparent'
                }`}
              >
                <Icon className={`h-4 w-4 ${isActive ? 'text-techblue-400' : 'text-silver-500'}`} />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-graphite-700/70">
          <div className="text-xs font-medium text-silver-200 truncate">{user?.full_name}</div>
          <div className="text-[11px] text-silver-500 truncate mb-3">{user?.email}</div>
          <button
            onClick={logout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-md text-xs font-medium text-silver-300 bg-graphite-850 hover:bg-graphite-800 border border-graphite-700 transition-colors"
          >
            <LogOut className="h-3.5 w-3.5" /> Encerrar Sessão
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 flex flex-col">
        <div className="flex-1 p-6 max-w-[1600px] w-full mx-auto">{children}</div>
      </main>
    </div>
  );
}
