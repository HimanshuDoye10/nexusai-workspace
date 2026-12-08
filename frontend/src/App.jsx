import { useCallback, useEffect, useState } from 'react';
import { authApi } from './api/authApi';
import { setApiTraceListener } from './api/client';
import { workspaceApi } from './api/workspaceApi';
import AdminPanel from './components/AdminPanel';
import AgentsPreview from './components/AgentsPreview';
import ApiTraceDrawer from './components/ApiTraceDrawer';
import AuthGate from './components/AuthGate';
import ChatPanel from './components/ChatPanel';
import DashboardOverview from './components/DashboardOverview';
import FinancePanel from './components/FinancePanel';
import InboxPanel from './components/InboxPanel';
import KnowledgePanel from './components/KnowledgePanel';
import LeavePanel from './components/LeavePanel';
import ProfilePanel from './components/ProfilePanel';
import Sidebar from './components/Sidebar';
import TicketsPanel from './components/TicketsPanel';
import TopBar from './components/TopBar';
import { ADMIN_ROLES } from './constants/org';

const TOKEN_STORAGE_KEY = 'rag_access_token';

export default function App() {
  const [health, setHealth] = useState(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [healthError, setHealthError] = useState(null);

  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_STORAGE_KEY) || '');
  const [user, setUser] = useState(null);
  const [sessionLoading, setSessionLoading] = useState(Boolean(token));

  const [activeView, setActiveView] = useState('overview');
  const [pendingCount, setPendingCount] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [traces, setTraces] = useState([]);

  useEffect(() => {
    setApiTraceListener((entry) => {
      setTraces((prev) => [entry, ...prev].slice(0, 20));
    });
    return () => setApiTraceListener(null);
  }, []);

  const refreshHealth = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const data = await authApi.getHealth();
      setHealth(data);
    } catch (err) {
      setHealthError(err.message);
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    authApi
      .getHealth()
      .then((data) => {
        if (!cancelled) {
          setHealth(data);
          setHealthError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setHealthError(err.message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!token) {
      return;
    }

    let cancelled = false;
    authApi
      .getMe(token)
      .then((profile) => {
        if (!cancelled) {
          setUser(profile);
        }
      })
      .catch(() => {
        if (!cancelled) {
          localStorage.removeItem(TOKEN_STORAGE_KEY);
          setToken('');
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setSessionLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [token]);

  const isAdmin = Boolean(user && ADMIN_ROLES.has(user.role));

  const refreshWorkspaceState = useCallback(async () => {
    if (!token) return;
    try {
      const [profile, notifRes] = await Promise.all([
        authApi.getMe(token),
        workspaceApi.getNotifications(token, { unreadOnly: true, limit: 1 }),
      ]);
      setUser(profile);
      setUnreadCount(notifRes.unread_count ?? 0);
      if (ADMIN_ROLES.has(profile.role)) {
        const pendingRes = await authApi.getPendingUsers(token);
        setPendingCount((pendingRes.users || []).length);
      }
    } catch {
      // Non-blocking background sync after agent or leave actions
    }
  }, [token]);

  useEffect(() => {
    if (!token || !user) {
      return;
    }
    let cancelled = false;
    workspaceApi
      .getNotifications(token, { unreadOnly: true, limit: 1 })
      .then((res) => {
        if (!cancelled) {
          setUnreadCount(res.unread_count ?? 0);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [token, user]);

  useEffect(() => {
    if (!token || !isAdmin) {
      return;
    }
    let cancelled = false;
    authApi
      .getPendingUsers(token)
      .then((res) => {
        if (!cancelled) {
          setPendingCount((res.users || []).length);
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [token, isAdmin]);

  function handleLoginSuccess(newToken, loggedInUser) {
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    setToken(newToken);
    setUser(loggedInUser);
    setSessionLoading(false);
    setActiveView('overview');
  }

  function handleLogout() {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken('');
    setUser(null);
    setPendingCount(0);
    setUnreadCount(0);
    setSessionLoading(false);
    setActiveView('overview');
  }

  if (sessionLoading) {
    return (
      <div className="splash-screen">
        <div className="splash-card">Loading your workspace...</div>
      </div>
    );
  }

  if (!user) {
    return (
      <AuthGate
        onLoginSuccess={handleLoginSuccess}
        health={health}
        healthError={healthError}
        healthLoading={healthLoading}
        onRefreshHealth={refreshHealth}
      />
    );
  }

  return (
    <div className="portal-shell">
      <Sidebar
        user={user}
        isAdmin={isAdmin}
        activeView={activeView}
        onNavigate={setActiveView}
        pendingCount={pendingCount}
        unreadCount={unreadCount}
        onLogout={handleLogout}
      />

      <div className="portal-main">
        <TopBar
          activeView={activeView}
          health={health}
          healthLoading={healthLoading}
          onRefreshHealth={refreshHealth}
          inspectorOpen={inspectorOpen}
          traceCount={traces.length}
          onToggleInspector={() => setInspectorOpen((prev) => !prev)}
        />

        <main className="portal-content">
          {activeView === 'overview' && (
            <DashboardOverview
              user={user}
              isAdmin={isAdmin}
              pendingCount={pendingCount}
              onNavigate={setActiveView}
            />
          )}
          {activeView === 'chat' && (
            <ChatPanel
              token={token}
              user={user}
              isAdmin={isAdmin}
              onAgentSideEffect={refreshWorkspaceState}
            />
          )}
          {activeView === 'leaves' && (
            <LeavePanel
              token={token}
              user={user}
              isAdmin={isAdmin}
              onLeaveMutated={refreshWorkspaceState}
            />
          )}
          {activeView === 'tickets' && (
            <TicketsPanel
              token={token}
              user={user}
              isAdmin={isAdmin}
              onTicketsMutated={refreshWorkspaceState}
            />
          )}
          {activeView === 'expenses' && (
            <FinancePanel
              token={token}
              user={user}
              isAdmin={isAdmin}
              onFinanceMutated={refreshWorkspaceState}
            />
          )}
          {activeView === 'knowledge' && (
            <KnowledgePanel token={token} user={user} isAdmin={isAdmin} />
          )}
          {activeView === 'inbox' && (
            <InboxPanel token={token} onUnreadCountChange={setUnreadCount} />
          )}
          {activeView === 'profile' && (
            <ProfilePanel
              key={user.id}
              token={token}
              user={user}
              onUserUpdated={setUser}
              onOpenLeaves={() => setActiveView('leaves')}
            />
          )}
          {activeView === 'approvals' && isAdmin && (
            <AdminPanel token={token} onPendingCountChange={setPendingCount} />
          )}
          {activeView === 'agents' && (
            <AgentsPreview user={user} isAdmin={isAdmin} onNavigate={setActiveView} />
          )}
        </main>
      </div>

      <ApiTraceDrawer
        open={inspectorOpen}
        traces={traces}
        onClear={() => setTraces([])}
        onClose={() => setInspectorOpen(false)}
      />
    </div>
  );
}
