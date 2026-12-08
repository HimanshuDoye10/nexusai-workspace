import { useState } from 'react';
import { ChevronDown, RefreshCw, Terminal } from 'lucide-react';

const VIEW_TITLES = {
  overview: {
    title: 'Workspace Overview',
    subtitle: 'Your access permissions, leave balance, and department directory',
  },
  chat: {
    title: 'Multi-Agent Assistant',
    subtitle: 'Chat with Supervisor, HR, Tech, Finance, Support, and Executive agents',
  },
  leaves: {
    title: 'Leave & Time Off Workflow',
    subtitle: 'Submit leave requests, track available days, and process manager/HR approvals',
  },
  tickets: {
    title: 'Tickets & Incidents',
    subtitle: 'Manage IT helpdesk, P0–P3 production incidents, and customer support escalations',
  },
  expenses: {
    title: 'Expenses & Department Budgets',
    subtitle: 'Submit expense claims, monitor budgets, and process finance/executive approvals',
  },
  knowledge: {
    title: 'Company Knowledge Base',
    subtitle: 'Ingest 3-tier documents into MongoDB & Qdrant and test RBAC semantic search',
  },
  inbox: {
    title: 'Notifications & Agent Tasks',
    subtitle: 'Track department alerts and inter-agent task handoffs',
  },
  profile: {
    title: 'Profile & Account',
    subtitle: 'Manage personal details and monitor annual leave allowances',
  },
  approvals: {
    title: 'Team & Onboarding Approvals',
    subtitle: 'Verify employee requests, assign departments, and provision accounts',
  },
  agents: {
    title: 'Department AI Agents',
    subtitle: 'Active Day 3–4 specialist agents and upcoming Days 5–6 workflows',
  },
};

export default function TopBar({
  activeView,
  health,
  healthLoading,
  onRefreshHealth,
  inspectorOpen,
  traceCount,
  onToggleInspector,
}) {
  const [statusOpen, setStatusOpen] = useState(false);
  const meta = VIEW_TITLES[activeView] || VIEW_TITLES.overview;
  const allOk = Boolean(health && health.mongo_connected && health.qdrant_ready);

  return (
    <header className="topbar">
      <div>
        <h1 className="page-title">{meta.title}</h1>
        <p className="page-subtitle">{meta.subtitle}</p>
      </div>

      <div className="topbar-actions">
        <div className="status-dropdown-wrap">
          <button
            type="button"
            className="status-chip-btn"
            onClick={() => setStatusOpen((prev) => !prev)}
          >
            <span className={`dot ${allOk ? 'dot-ok' : 'dot-bad'}`} />
            <span>{allOk ? 'Systems Operational' : 'Check Services'}</span>
            <ChevronDown size={14} />
          </button>

          {statusOpen ? (
            <div className="status-popover">
              <div className="popover-head">
                <strong>Infrastructure Health</strong>
                <button
                  type="button"
                  className="icon-btn"
                  onClick={onRefreshHealth}
                  disabled={healthLoading}
                  title="Refresh health"
                >
                  <RefreshCw size={13} className={healthLoading ? 'spin' : ''} />
                </button>
              </div>
              {health ? (
                <div className="popover-rows">
                  <div className="popover-row">
                    <span>MongoDB Operational Store</span>
                    <span className={health.mongo_connected ? 'txt-ok' : 'txt-bad'}>
                      {health.mongo_connected ? 'Connected' : 'Offline'}
                    </span>
                  </div>
                  <div className="popover-row">
                    <span>Qdrant Vector Engine</span>
                    <span className={health.qdrant_ready ? 'txt-ok' : 'txt-bad'}>
                      {health.qdrant_ready ? `Ready (${health.qdrant_mode})` : 'Offline'}
                    </span>
                  </div>
                  <div className="popover-row">
                    <span>Gemini AI Model</span>
                    <span className="txt-muted">{health.gemini_model}</span>
                  </div>
                </div>
              ) : (
                <p className="muted">Health details unavailable.</p>
              )}
            </div>
          ) : null}
        </div>

        <button
          type="button"
          className={`btn btn-ghost btn-sm ${inspectorOpen ? 'btn-active-outline' : ''}`}
          onClick={onToggleInspector}
        >
          <Terminal size={14} />
          <span>API Logs</span>
          {traceCount > 0 ? <span className="count-pill">{traceCount}</span> : null}
        </button>
      </div>
    </header>
  );
}
