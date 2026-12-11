import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Bell,
  CheckCheck,
  ClipboardList,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react';
import { workspaceApi } from '../api/workspaceApi';
import { formatDepartmentName } from '../constants/org';

const NOTIF_TABS = [
  { id: 'all', label: 'All' },
  { id: 'unread', label: 'Unread' },
  { id: 'read', label: 'Read' },
];
const NOTIF_LIMIT = 200;

function formatWhen(iso) {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  const sameDay = dt.toDateString() === new Date().toDateString();
  return sameDay
    ? dt.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
    : dt.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

const TASK_STATUS_FILTER_OPTIONS = ['', 'open', 'in_progress', 'completed', 'blocked'];

export default function InboxPanel({ token, onUnreadCountChange }) {
  const [readFilter, setReadFilter] = useState('all');
  const [agentFilter, setAgentFilter] = useState('all');
  const [notifQuery, setNotifQuery] = useState('');
  const [clearing, setClearing] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [notifLoading, setNotifLoading] = useState(false);
  const [notifError, setNotifError] = useState(null);
  const [markingId, setMarkingId] = useState(null);

  const [statusFilter, setStatusFilter] = useState('');
  const [tasks, setTasks] = useState([]);
  const [tasksLoading, setTasksLoading] = useState(false);
  const [tasksError, setTasksError] = useState(null);
  const [busyTaskId, setBusyTaskId] = useState(null);
  const [taskNotes, setTaskNotes] = useState({});

  const loadNotifications = useCallback(
    async () => {
      setNotifLoading(true);
      setNotifError(null);
      try {
        const res = await workspaceApi.getNotifications(token, { limit: NOTIF_LIMIT });
        setNotifications(res.notifications || []);
        onUnreadCountChange?.(res.unread_count ?? 0);
      } catch (err) {
        setNotifError(err.message);
      } finally {
        setNotifLoading(false);
      }
    },
    [token, onUnreadCountChange],
  );

  const loadTasks = useCallback(
    async (filterStatus = statusFilter) => {
      setTasksLoading(true);
      setTasksError(null);
      try {
        const res = await workspaceApi.getTasks(token, {
          status: filterStatus,
          limit: 50,
        });
        setTasks(res.tasks || []);
      } catch (err) {
        setTasksError(err.message);
      } finally {
        setTasksLoading(false);
      }
    },
    [token, statusFilter],
  );

  useEffect(() => {
    let cancelled = false;
    workspaceApi
      .getNotifications(token, { limit: NOTIF_LIMIT })
      .then((res) => {
        if (!cancelled) {
          setNotifications(res.notifications || []);
          onUnreadCountChange?.(res.unread_count ?? 0);
        }
      })
      .catch((err) => {
        if (!cancelled) setNotifError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token, onUnreadCountChange]);

  useEffect(() => {
    let cancelled = false;
    workspaceApi
      .getTasks(token, { status: statusFilter, limit: 50 })
      .then((res) => {
        if (!cancelled) setTasks(res.tasks || []);
      })
      .catch((err) => {
        if (!cancelled) setTasksError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token, statusFilter]);

  async function handleMarkRead(notificationId) {
    setMarkingId(notificationId);
    setNotifError(null);
    try {
      await workspaceApi.markNotificationRead(token, notificationId);
      await loadNotifications();
    } catch (err) {
      setNotifError(err.message);
    } finally {
      setMarkingId(null);
    }
  }

  async function handleDelete(notificationId) {
    setMarkingId(notificationId);
    setNotifError(null);
    try {
      await workspaceApi.deleteNotification(token, notificationId);
      await loadNotifications();
    } catch (err) {
      setNotifError(err.message);
    } finally {
      setMarkingId(null);
    }
  }

  async function handleClearRead() {
    if (!window.confirm('Delete all of your read notifications?')) return;
    setClearing(true);
    setNotifError(null);
    try {
      await workspaceApi.clearReadNotifications(token);
      await loadNotifications();
    } catch (err) {
      setNotifError(err.message);
    } finally {
      setClearing(false);
    }
  }

  const agentOptions = useMemo(
    () => [...new Set(notifications.map((n) => n.sender_agent).filter(Boolean))].sort(),
    [notifications],
  );
  const needle = notifQuery.trim().toLowerCase();
  const visibleNotifications = notifications.filter(
    (n) =>
      (readFilter === 'all' || (readFilter === 'unread' ? !n.is_read : n.is_read)) &&
      (agentFilter === 'all' || n.sender_agent === agentFilter) &&
      (!needle ||
        `${n.title} ${n.message} ${n.ref_id || ''}`.toLowerCase().includes(needle)),
  );
  const unreadTotal = notifications.filter((n) => !n.is_read).length;
  const hasOwnRead = notifications.some((n) => n.is_read && n.recipient_user_id);

  async function handleTaskUpdate(taskCode, nextStatus) {
    setBusyTaskId(taskCode);
    setTasksError(null);
    try {
      await workspaceApi.updateTaskStatus(token, taskCode, {
        status: nextStatus,
        result: taskNotes[taskCode] || undefined,
      });
      await loadTasks(statusFilter);
    } catch (err) {
      setTasksError(err.message);
    } finally {
      setBusyTaskId(null);
    }
  }

  return (
    <div className="inbox-grid">
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <Bell size={16} /> Notifications
            </h3>
            <p className="muted">
              {notifications.length} total · {unreadTotal} unread
            </p>
          </div>

          <div className="row-gap">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={handleClearRead}
              disabled={clearing || !hasOwnRead}
              title="Delete your read notifications"
            >
              <Trash2 size={13} /> Clear read
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => loadNotifications()}
              disabled={notifLoading}
              aria-label="Refresh notifications"
            >
              <RefreshCw size={14} className={notifLoading ? 'spin' : ''} />
            </button>
          </div>
        </div>

        <div className="doc-toolbar">
          <div className="pill-tabs">
            {NOTIF_TABS.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                className={`pill-tab ${readFilter === id ? 'active' : ''}`}
                aria-pressed={readFilter === id}
                onClick={() => setReadFilter(id)}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="doc-filter">
            <Search size={14} />
            <input
              value={notifQuery}
              onChange={(e) => setNotifQuery(e.target.value)}
              placeholder="Search title, message or ID…"
              aria-label="Search notifications"
            />
          </div>
          <select
            className="status-filter-select"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
            aria-label="Filter by agent"
          >
            <option value="all">All agents</option>
            {agentOptions.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </div>

        {notifError ? <div className="alert alert-error">{notifError}</div> : null}

        {visibleNotifications.length === 0 ? (
          <p className="compact-empty">
            {notifications.length === 0
              ? 'No notifications yet. Agent alerts will appear here.'
              : 'No notifications match these filters.'}
          </p>
        ) : (
          <ul className="notif-list">
            {visibleNotifications.map((n) => (
              <li key={n.id} className={`notif-row ${n.is_read ? '' : 'unread'}`}>
                <span className="notif-dot" aria-hidden="true" />
                <div className="notif-main">
                  <div className="notif-title">
                    <strong>{n.title}</strong>
                    <span className="notif-when">{formatWhen(n.created_at)}</span>
                  </div>
                  <p className="notif-msg">{n.message}</p>
                  <span className="notif-meta">
                    {n.sender_agent}
                    {n.recipient_department
                      ? ` · ${formatDepartmentName(n.recipient_department)}`
                      : ''}
                    {n.ref_id ? ` · ${n.ref_id}` : ''}
                  </span>
                </div>
                <div className="notif-actions">
                  {!n.is_read ? (
                    <button
                      type="button"
                      className="msg-action"
                      disabled={markingId === n.id}
                      onClick={() => handleMarkRead(n.id)}
                      aria-label="Mark as read"
                      title="Mark as read"
                    >
                      <CheckCheck size={15} />
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="msg-action"
                    disabled={markingId === n.id}
                    onClick={() => handleDelete(n.id)}
                    aria-label="Delete notification"
                    title="Delete"
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <ClipboardList size={16} /> Cross-Agent Tasks
            </h3>
            <p className="muted">Inter-department handoffs and workflow task tracker</p>
          </div>

          <div className="row-gap">
            <select
              className="status-filter-select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter tasks by status"
            >
              {TASK_STATUS_FILTER_OPTIONS.map((st) => (
                <option key={st || 'all'} value={st}>
                  {st ? st.replace('_', ' ') : 'All Statuses'}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => loadTasks(statusFilter)}
              disabled={tasksLoading}
            >
              <RefreshCw size={14} className={tasksLoading ? 'spin' : ''} />
            </button>
          </div>
        </div>

        {tasksError ? <div className="alert alert-error">{tasksError}</div> : null}

        {tasks.length === 0 ? (
          <div className="empty-state compact-empty">
            <ClipboardList size={22} className="muted" />
            <strong>No active tasks</strong>
            <p className="muted">
              Tasks delegated between agents (e.g. HRAgent to TechAgent) appear here.
            </p>
          </div>
        ) : (
          <div className="inbox-list">
            {tasks.map((task) => {
              const isCompleted = task.status === 'completed';
              const isBusy = busyTaskId === task.task_code;
              return (
                <div key={task.id} className="inbox-card">
                  <div className="inbox-top">
                    <div className="row-gap">
                      <code className="task-code">{task.task_code}</code>
                      <strong>{task.title}</strong>
                    </div>
                    <span className={`task-status-badge status-${task.status}`}>
                      {task.status.replace('_', ' ')}
                    </span>
                  </div>

                  <div className="doc-meta">
                    <span>
                      {task.from_agent} → <strong>{task.to_agent}</strong>
                    </span>
                    <span>·</span>
                    <span>{formatDepartmentName(task.department)}</span>
                    <span>·</span>
                    <span>By: {task.requested_by_user}</span>
                  </div>

                  {task.result ? (
                    <p className="inbox-msg">
                      <strong>Result:</strong> {task.result}
                    </p>
                  ) : null}

                  {!isCompleted ? (
                    <div className="task-actions">
                      <input
                        type="text"
                        className="task-note-input"
                        value={taskNotes[task.task_code] || ''}
                        onChange={(e) =>
                          setTaskNotes((prev) => ({
                            ...prev,
                            [task.task_code]: e.target.value,
                          }))
                        }
                        placeholder="Optional completion or status note..."
                      />
                      {task.status !== 'in_progress' ? (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          disabled={isBusy}
                          onClick={() => handleTaskUpdate(task.task_code, 'in_progress')}
                        >
                          Start
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className="btn btn-success btn-sm"
                        disabled={isBusy}
                        onClick={() => handleTaskUpdate(task.task_code, 'completed')}
                      >
                        Complete
                      </button>
                      {task.status !== 'blocked' ? (
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          disabled={isBusy}
                          onClick={() => handleTaskUpdate(task.task_code, 'blocked')}
                        >
                          Block
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
