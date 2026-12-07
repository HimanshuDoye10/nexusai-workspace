import { Bot, Crown, Lock, Sparkles } from 'lucide-react';
import { DEPARTMENT_DIRECTORY } from '../constants/org';

export default function AgentsPreview({ user, isAdmin }) {
  return (
    <div className="stack-lg">
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <Sparkles size={16} /> Enterprise Multi-Agent Directory
            </h3>
            <p className="muted">
              Each department has a dedicated specialist agent backed by Qdrant RBAC retrieval and
              MongoDB operational actions (rolling out in Days 2–6).
            </p>
          </div>
        </div>

        {isAdmin ? (
          <div className="exec-agent-banner">
            <div className="exec-left">
              <div className="kpi-icon kpi-amber">
                <Crown size={18} />
              </div>
              <div>
                <strong>ExecutiveAdminAgent</strong>
                <p className="muted">
                  Full cross-department analytics, company announcements, audit logs, and user
                  governance enabled for {user.role.toUpperCase()}.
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
            return (
              <div key={dept.id} className="dept-card">
                <div className="dept-card-top">
                  <span className="agent-title">
                    <Bot size={15} className="icon-accent" />
                    <strong>{dept.agent}</strong>
                  </span>
                  <span className={`access-tag ${unlocked ? 'access-open' : 'access-limited'}`}>
                    {unlocked ? (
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
