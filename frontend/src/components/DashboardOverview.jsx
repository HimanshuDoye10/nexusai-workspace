import { useEffect, useState } from 'react';
import {
  ArrowUpRight,
  Bell,
  Bot,
  CalendarDays,
  Lock,
  ShieldCheck,
  Ticket,
  Wallet,
} from 'lucide-react';
import { agentApi } from '../api/agentApi';
import { opsApi } from '../api/opsApi';
import {
  DEPARTMENT_DIRECTORY,
  ROLE_LABELS,
  formatDepartmentName,
} from '../constants/org';

const ALLOWANCE = { casual: 12, sick: 8, earned: 15 };
const LIVE_DEPARTMENTS = new Set(['hr', 'technology', 'finance', 'support']);
const LIST_LIMIT = 200;

const ACTIVITY_TABS = [
  { id: 'tickets', label: 'Tickets' },
  { id: 'leaves', label: 'Leave' },
  { id: 'expenses', label: 'Expenses' },
];

const DEPT_FILTERS = [
  { id: 'all', label: 'All' },
  { id: 'mine', label: 'My access' },
  { id: 'live', label: 'Live agents' },
];

function getScopeLabel(user, isAdmin) {
  if (isAdmin) return 'Full organization';
  if (user.role === 'manager') {
    return `${formatDepartmentName(user.department)} + directory`;
  }
  return 'Personal & public';
}

function hasDepartmentAccess(deptId, user, isAdmin) {
  if (isAdmin) return true;
  return user.role === 'manager' && user.department === deptId;
}

function getGreeting(hour) {
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

function toRow(area, item) {
  if (area === 'tickets') {
    return {
      key: item.ticket_code,
      code: item.ticket_code,
      title: item.title,
      status: item.status,
      statusClass: `ticket-status-${item.status}`,
    };
  }
  if (area === 'leaves') {
    return {
      key: item.request_code,
      code: item.request_code,
      title: `${item.username} · ${item.leave_type} (${item.days}d)`,
      status: item.status,
      statusClass: `leave-status-${item.status}`,
    };
  }
  return {
    key: item.claim_code,
    code: item.claim_code,
    title: `${item.username} · ${item.amount.toFixed(2)} ${item.currency} (${item.category})`,
    status: item.status,
    statusClass: `leave-status-${item.status}`,
  };
}

// null means the list could not be loaded, which is different from an empty list.
function useActivity(token) {
  const [data, setData] = useState(undefined);

  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([
      opsApi.getTickets(token, { limit: LIST_LIMIT }),
      agentApi.getLeaves(token, { limit: LIST_LIMIT }),
      opsApi.getExpenses(token, { limit: LIST_LIMIT }),
    ]).then(([tickets, leaves, expenses]) => {
      if (cancelled) return;
      const pick = (result, key) =>
        result.status === 'fulfilled' ? result.value[key] || [] : null;
      setData({
        tickets: pick(tickets, 'tickets'),
        leaves: pick(leaves, 'requests'),
        expenses: pick(expenses, 'expenses'),
      });
    });
    return () => {
      cancelled = true;
    };
  }, [token]);

  return data;
}

function countWhere(list, predicate) {
  if (!list) return '–';
  const count = list.filter(predicate).length;
  return list.length === LIST_LIMIT ? `${count}+` : count;
}

export default function DashboardOverview({
  token,
  user,
  isAdmin,
  pendingCount,
  unreadCount,
  onNavigate,
}) {
  const [tab, setTab] = useState('tickets');
  const [deptFilter, setDeptFilter] = useState('all');
  const activity = useActivity(token);

  const [now] = useState(() => new Date());
  const leaveEntries = Object.entries(user.leave_balance || ALLOWANCE);
  const totalLeaveDays = leaveEntries.reduce((sum, [, n]) => sum + Number(n || 0), 0);
  const isPending = (item) => item.status === 'pending';
  const isActive = (item) => item.status === 'open' || item.status === 'in_progress';

  const tiles = [
    {
      area: 'leaves',
      icon: CalendarDays,
      label: 'Leave days left',
      value: totalLeaveDays,
      hint: `Pending requests: ${countWhere(activity?.leaves, isPending)}`,
    },
    {
      area: 'tickets',
      icon: Ticket,
      label: 'Active tickets',
      value: countWhere(activity?.tickets, isActive),
      hint: 'Open or in progress',
    },
    {
      area: 'expenses',
      icon: Wallet,
      label: 'Pending expenses',
      value: countWhere(activity?.expenses, isPending),
      hint: 'Awaiting a decision',
    },
    {
      area: 'inbox',
      icon: Bell,
      label: 'Unread alerts',
      value: unreadCount,
      hint: 'Notifications & tasks',
    },
    ...(isAdmin
      ? [
          {
            area: 'approvals',
            icon: ShieldCheck,
            label: 'Access requests',
            value: pendingCount,
            hint: 'Waiting for approval',
          },
        ]
      : []),
  ];

  const list = activity?.[tab];
  const rows = (list || []).slice(0, 5).map((item) => toRow(tab, item));

  const departments = DEPARTMENT_DIRECTORY.filter((dept) => {
    if (deptFilter === 'mine') return hasDepartmentAccess(dept.id, user, isAdmin);
    if (deptFilter === 'live') return LIVE_DEPARTMENTS.has(dept.id);
    return true;
  });

  return (
    <div className="stack-lg">
      <section className="hero-banner">
        <div>
          <span className="hero-date">
            {now.toLocaleDateString(undefined, {
              weekday: 'long',
              day: 'numeric',
              month: 'long',
            })}
          </span>
          <h2>
            {getGreeting(now.getHours())}, {user.full_name || user.username}
          </h2>
          <p className="muted">
            {ROLE_LABELS[user.role] || user.role} · {formatDepartmentName(user.department)}
          </p>
        </div>

        <div className="hero-actions">
          <button type="button" className="btn btn-primary" onClick={() => onNavigate('chat')}>
            Ask an agent <ArrowUpRight size={15} />
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => onNavigate('leaves')}>
            Request leave
          </button>
        </div>
      </section>

      <section className="stat-grid">
        {tiles.map(({ area, icon: Icon, label, value, hint }) => (
          <button
            key={area}
            type="button"
            className="stat-tile"
            data-area={area}
            onClick={() => onNavigate(area)}
          >
            <span className="stat-top">
              <span className="stat-icon">
                <Icon size={18} />
              </span>
              <ArrowUpRight size={16} className="stat-arrow" />
            </span>
            <span className="stat-value">{activity === undefined ? '…' : value}</span>
            <span className="stat-label">{label}</span>
            <span className="stat-hint">{hint}</span>
          </button>
        ))}
      </section>

      <div className="overview-grid">
        <section className="card">
          <div className="card-header">
            <h3 className="section-title">Recent activity</h3>
            <div className="pill-tabs">
              {ACTIVITY_TABS.map(({ id, label }) => (
                <button
                  key={id}
                  type="button"
                  className={`pill-tab ${tab === id ? 'active' : ''}`}
                  aria-pressed={tab === id}
                  onClick={() => setTab(id)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {activity === undefined ? (
            <p className="compact-empty">Loading activity…</p>
          ) : list === null ? (
            <p className="compact-empty">Could not load this list. Try again later.</p>
          ) : rows.length === 0 ? (
            <p className="compact-empty">Nothing here yet.</p>
          ) : (
            <div className="activity-list">
              {rows.map((row) => (
                <button
                  key={row.key}
                  type="button"
                  className="activity-row"
                  onClick={() => onNavigate(tab)}
                >
                  <code className="task-code">{row.code}</code>
                  <span className="activity-title">{row.title}</span>
                  <span className={`task-status-badge ${row.statusClass}`}>
                    {row.status.replace('_', ' ')}
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="card" data-area="leaves">
          <div className="card-header">
            <h3 className="section-title">Leave balance</h3>
          </div>
          <div className="stack-md">
            {leaveEntries.map(([type, days]) => {
              const max = ALLOWANCE[type] || Math.max(days, 15);
              return (
                <div key={type}>
                  <div className="leave-bar-top">
                    <span className="capitalize">{type}</span>
                    <span className="muted">
                      {days} / {max} days
                    </span>
                  </div>
                  <div className="progress-track">
                    <div
                      className="progress-fill"
                      style={{ width: `${Math.min(100, (days / max) * 100)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          <dl className="fact-list">
            <div>
              <dt>Access</dt>
              <dd>{getScopeLabel(user, isAdmin)}</dd>
            </div>
            <div>
              <dt>Manager</dt>
              <dd>{user.manager_id || 'Executive direct'}</dd>
            </div>
            <div>
              <dt>Verified by</dt>
              <dd>{user.verified_by || 'Admin'}</dd>
            </div>
          </dl>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">Departments</h3>
            <p className="muted">What your role can see, and which agents are live</p>
          </div>
          <div className="row-gap">
            <div className="pill-tabs">
              {DEPT_FILTERS.map(({ id, label }) => (
                <button
                  key={id}
                  type="button"
                  className={`pill-tab ${deptFilter === id ? 'active' : ''}`}
                  aria-pressed={deptFilter === id}
                  onClick={() => setDeptFilter(id)}
                >
                  {label}
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onNavigate('agents')}
            >
              View all agents
            </button>
          </div>
        </div>

        {departments.length === 0 ? (
          <p className="compact-empty">Your role has no full department access.</p>
        ) : (
          <div className="dept-grid">
            {departments.map((dept) => {
              const full = hasDepartmentAccess(dept.id, user, isAdmin);
              const live = LIVE_DEPARTMENTS.has(dept.id);
              return (
                <div key={dept.id} className="dept-card" data-dept={dept.id}>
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
                    {live ? (
                      <button type="button" className="link-btn" onClick={() => onNavigate('chat')}>
                        Chat now
                      </button>
                    ) : (
                      <span className="phase-note">Coming soon</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
