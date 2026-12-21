import React, { useState } from 'react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { AppShell } from './components/layout/AppShell';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { ProjectsPage } from './pages/ProjectsPage';
import { ProjectWorkspacePage } from './pages/ProjectWorkspacePage';
import { GovernancePage } from './pages/GovernancePage';

function AuthenticatedRouter() {
  const { user, loading, activeCompany } = useAuth();
  const [route, setRoute] = useState('dashboard');
  const [workspaceCtx, setWorkspaceCtx] = useState({ projectId: null, revisionId: null });

  if (loading) {
    return (
      <div className="min-h-screen bg-graphite-950 flex items-center justify-center text-sm text-silver-400 font-mono">
        Inicializando AI Structural Quantity Intelligence...
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  return (
    <AppShell
      activeRoute={route}
      onNavigate={(next) => {
        setRoute(next);
      }}
    >
      {/* Keyed by activeCompany.id so tenant switch never leaks cached UI state */}
      <div key={activeCompany?.id || 'no-tenant'}>
        {route === 'dashboard' && <DashboardPage onOpenProjects={() => setRoute('projects')} />}
        {route === 'projects' && (
          <ProjectsPage
            onOpenRevisionWorkspace={(projectId, revisionId) => {
              setWorkspaceCtx({ projectId, revisionId });
              setRoute('workspace');
            }}
          />
        )}
        {route === 'workspace' && workspaceCtx.projectId && workspaceCtx.revisionId && (
          <ProjectWorkspacePage
            projectId={workspaceCtx.projectId}
            revisionId={workspaceCtx.revisionId}
            onBack={() => setRoute('projects')}
            onChangeRevision={(nextRevId) =>
              setWorkspaceCtx((prev) => ({ ...prev, revisionId: nextRevId }))
            }
          />
        )}
        {route === 'governance' && <GovernancePage />}
      </div>
    </AppShell>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <AuthenticatedRouter />
    </AuthProvider>
  );
}
