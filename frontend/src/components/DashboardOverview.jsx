import {
  ArrowUpRight,
  Bot,
  CalendarDays,
  CheckCircle2,
  Lock,
  Shield,
  Users,
} from 'lucide-react';
import {
  DEPARTMENT_DIRECTORY,
  ROLE_LABELS,
  formatDepartmentName,
} from '../constants/org';

function getScopeDescription(user, isAdmin) {
  if (isAdmin) {
    return {
      label: 'Full Organization',
      detail: 'Unrestricted access across all 10 departments & executive records',
    };
  }
  if (user.role === 'manager') {
    return {
      label: `${formatDepartmentName(user.department)} + Directory`,
      detail: `Department data, company directory & public policies`,
    };
  }
  return {
    label: 'Personal & Public',
    detail: 'Your private records & company-wide public policies',
  };
}

function hasDepartmentAccess(deptId, user, isAdmin) {
  if (isAdmin) return true;
  if (user.role === 'manager') {
    return user.department === deptId;
  }
  return false;
}

export default function DashboardOverview({
  user,
  isAdmin,
  pendingCount,
  onNavigate,
}) {
  const totalLeaveDays = Object.values(user.leave_balance || {}).reduce(
    (sum, n) => sum + Number(n || 0),
    0,
  );
  const scope = getScopeDescription(user, isAdmin);

  return (
    <div className="stack-lg">
      <section className="hero-banner">
        <div>
          <span className="hero-badge">
            <CheckCircle2 size={13} /> Verified Active Account
          </span>
          <h2>
            Good day, {user.full_name || user.username}
          </h2>
          <p className="muted">
            Signed in as <strong>{ROLE_LABELS[user.role] || user.role}</strong> in{' '}
            <strong>{formatDepartmentName(user.department)}</strong>. {scope.detail}.
          </p>
        </div>

        <div className="hero-actions">
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onNavigate('chat')}
          >
            Chat with Agents <ArrowUpRight size={15} />
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onNavigate('leaves')}
          >
            Leave &amp; Time Off
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onNavigate('tickets')}
          >
            Tickets &amp; Incidents
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onNavigate('expenses')}
          >
            Expenses &amp; Budget
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onNavigate('knowledge')}
          >
            Knowledge Base
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onNavigate('inbox')}
          >
            Inbox &amp; Tasks
          </button>
          {isAdmin ? (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => onNavigate('approvals')}
            >
              Review Approvals ({pendingCount})
            </button>
          ) : null}
        </div>
      </section>

      <section className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-icon kpi-blue">
            <Shield size={18} />
          </div>
          <div>
            <div className="kpi-label">Access Scope</div>
            <div className="kpi-value">{scope.label}</div>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-icon kpi-emerald">
            <CalendarDays size={18} />
          </div>
          <div>
            <div className="kpi-label">Annual Leave Balance</div>
            <div className="kpi-value">{totalLeaveDays} Days Remaining</div>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-icon kpi-purple">
            <Users size={18} />
          </div>
          <div>
            <div className="kpi-label">Reporting Manager</div>
            <div className="kpi-value">{user.manager_id || 'Executive Direct'}</div>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-icon kpi-amber">
            <Bot size={18} />
          </div>
          <div>
            <div className="kpi-label">
              {isAdmin ? 'Pending Verifications' : 'Verified By'}
            </div>
            <div className="kpi-value">
              {isAdmin ? `${pendingCount} Request(s)` : user.verified_by || 'Admin'}
            </div>
          </div>
        </div>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">Company Department Access Matrix</h3>
            <p className="muted">
              Data visibility and AI agent permissions enforced for your role
            </p>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => onNavigate('agents')}
          >
            View All Agents
          </button>
        </div>

        <div className="dept-grid">
          {DEPARTMENT_DIRECTORY.map((dept) => {
            const full = hasDepartmentAccess(dept.id, user, isAdmin);
            return (
              <div key={dept.id} className="dept-card">
                <div className="dept-card-top">
                  <strong>{dept.name}</strong>
                  <span className={`access-tag ${full ? 'access-open' : 'access-limited'}`}>
                    {full ? (
                      'Authorized'
                    ) : (
                      <>
                        <Lock size={11} /> Restricted
                      </>
                    )}
                  </span>
                </div>
                <p className="dept-summary">{dept.summary}</p>
                <div className="dept-agent-foot">
                  <span className="agent-pill">
                    <Bot size={12} /> {dept.agent}
                  </span>
                  <span className="phase-note">
                    {dept.id === 'hr'
                      ? 'Live · Day 3'
                      : ['technology', 'finance', 'support'].includes(dept.id)
                        ? 'Live · Day 4'
                        : 'Rollout: Days 5–6'}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
