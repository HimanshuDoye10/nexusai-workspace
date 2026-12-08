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
              SupervisorAgent orchestrates HRAgent (Day 3), TechAgent, FinanceAgent, SupportAgent
              (Day 4), and ExecutiveAdminAgent (CEO/CTO); commercial specialists arrive in Days 5–6.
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
              <strong>SupervisorAgent → HR, Tech, Finance &amp; Support (Live · Days 3–4)</strong>
              <p className="muted">
                Executes leave workflows, IT/incident ticketing, expense approvals &amp; budgets,
                and linked Support-to-Tech/Finance escalations strictly under your RBAC scope.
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
                <strong>ExecutiveAdminAgent (Live · Days 3–4)</strong>
                <p className="muted">
                  Full cross-department KPIs (including live tickets &amp; expenses), announcements,
                  onboarding approvals, and audit logs enabled for {user.role.toUpperCase()}.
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
            const liveLabel =
              dept.id === 'hr'
                ? 'Live · Day 3'
                : ['technology', 'finance', 'support'].includes(dept.id)
                  ? 'Live · Day 4'
                  : null;
            return (
              <div key={dept.id} className="dept-card">
                <div className="dept-card-top">
                  <span className="agent-title">
                    <Bot size={15} className="icon-accent" />
                    <strong>{dept.agent}</strong>
                  </span>
                  <span className={`access-tag ${unlocked ? 'access-open' : 'access-limited'}`}>
                    {liveLabel || (unlocked ? (
                      'Department Scope'
                    ) : (
                      <>
                        <Lock size={11} /> Self-Service Only
                      </>
                    ))}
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
