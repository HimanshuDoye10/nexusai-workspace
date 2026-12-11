import { useEffect, useState } from 'react';
import { ArrowUpRight, Bell, CalendarDays, ShieldCheck, Ticket, Wallet } from 'lucide-react';
import { agentApi } from '../api/agentApi';
import { opsApi } from '../api/opsApi';
import { ROLE_LABELS, formatDepartmentName } from '../constants/org';

const ALLOWANCE = { casual: 12, sick: 8, earned: 15 };
const LIST_LIMIT = 200;

const ACTIVITY_TABS = [
  { id: 'tickets', label: 'Tickets' },
  { id: 'leaves', label: 'Leave' },
  { id: 'expenses', label: 'Expenses' },
];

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
    },
    {
      area: 'tickets',
      icon: Ticket,
      label: 'Active tickets',
      value: countWhere(activity?.tickets, isActive),
    },
    {
      area: 'expenses',
      icon: Wallet,
      label: 'Pending expenses',
      value: countWhere(activity?.expenses, isPending),
    },
    {
      area: 'inbox',
      icon: Bell,
      label: 'Unread alerts',
      value: unreadCount,
    },
    ...(isAdmin
      ? [
          {
            area: 'approvals',
            icon: ShieldCheck,
            label: 'Access requests',
            value: pendingCount,
          },
        ]
      : []),
  ];

  const list = activity?.[tab];
  const rows = (list || []).slice(0, 5).map((item) => toRow(tab, item));

  return (
    <div className="overview">
      <header className="overview-head">
        <div>
          <h2>
            {getGreeting(now.getHours())}, {user.full_name?.split(' ')[0] || user.username}
          </h2>
          <p className="muted">
            {now.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })}
            {' · '}
            {ROLE_LABELS[user.role] || user.role} · {formatDepartmentName(user.department)}
          </p>
        </div>
        <div className="hero-actions">
          <button type="button" className="btn btn-primary btn-sm" onClick={() => onNavigate('chat')}>
            Ask an agent <ArrowUpRight size={14} />
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('leaves')}>
            Request leave
          </button>
        </div>
      </header>

      <section className="stat-grid">
        {tiles.map(({ area, icon: Icon, label, value }) => (
          <button
            key={area}
            type="button"
            className="stat-tile"
            data-area={area}
            onClick={() => onNavigate(area)}
          >
            <span className="stat-icon">
              <Icon size={16} />
            </span>
            <span className="stat-text">
              <span className="stat-value">{activity === undefined ? '…' : value}</span>
              <span className="stat-label">{label}</span>
            </span>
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
        </section>
      </div>
    </div>
  );
}
