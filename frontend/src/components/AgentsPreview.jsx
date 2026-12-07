import { ArrowUpRight, Bot, Crown, Lock, Sparkles } from 'lucide-react';
import { DEPARTMENT_DIRECTORY } from '../constants/org';

export default function AgentsPreview({ user, isAdmin, onNavigate }) {
  return (
    <div className="stack-lg">
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <Sparkles size={16} /> Enterprise Multi-Agent Directory
            </h3>
            <p className="muted">
              SupervisorAgent orchestrates HRAgent (all users) and ExecutiveAdminAgent (CEO/CTO)
              live in Day 3; remaining department specialists roll out across Days 4–6.
            </p>
          </div>
          {onNavigate ? (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate('chat')}
            >
              Open Agent Chat <ArrowUpRight size={14} />
            </button>
          ) : null}
        </div>

        <div className="exec-agent-banner" style={{ marginBottom: 14 }}>
          <div className="exec-left">
            <div className="kpi-icon kpi-blue">
              <Bot size={18} />
            </div>
            <div>
              <strong>SupervisorAgent → HRAgent (Live · Day 3)</strong>
              <p className="muted">
                Handles leave requests, leave balances, HR policy search, employee profile checks,
                grievances, and new-hire IT handoffs strictly under your RBAC scope.
              </p>
            </div>
          </div>
          <span className="badge badge-active">Live in Chat</span>
        </div>

        {isAdmin ? (
          <div className="exec-agent-banner">
            <div className="exec-left">
              <div className="kpi-icon kpi-amber">
                <Crown size={18} />
              </div>
              <div>
                <strong>ExecutiveAdminAgent (Live · Day 3)</strong>
                <p className="muted">
                  Full cross-department analytics, company announcements, onboarding approvals, and
                  audit logs enabled for {user.role.toUpperCase()}.
                </p>
              </div>
            </div>
            <span className="badge badge-active">Executive Access</span>
          </div>
        ) : null}

        <div className="dept-grid">
          {DEPARTMENT_DIRECTORY.map((dept) => {
            const isOwnDept = user.department === dept.id;
            const unlocked = isAdmin || (user.role === 'manager' && isOwnDept);
            const isLive = dept.id === 'hr';
            return (
              <div key={dept.id} className="dept-card">
                <div className="dept-card-top">
                  <span className="agent-title">
                    <Bot size={15} className="icon-accent" />
                    <strong>{dept.agent}</strong>
                  </span>
                  <span className={`access-tag ${unlocked ? 'access-open' : 'access-limited'}`}>
                    {isLive ? (
                      'Live · Day 3'
                    ) : unlocked ? (
                      'Department Scope'
                    ) : (
                      <>
                        <Lock size={11} /> Self-Service Only
                      </>
                    )}
                  </span>
                </div>
                <div className="dept-sub">{dept.name}</div>
                <p className="dept-summary">{dept.summary}</p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
