import { useCallback, useEffect, useState } from 'react';
import {
  Bell,
  Bot,
  CheckCheck,
  ClipboardList,
  RefreshCw,
} from 'lucide-react';
import { workspaceApi } from '../api/workspaceApi';
import { formatDepartmentName } from '../constants/org';

const TASK_STATUS_FILTER_OPTIONS = ['', 'open', 'in_progress', 'completed', 'blocked'];

export default function InboxPanel({ token, onUnreadCountChange }) {
  const [unreadOnly, setUnreadOnly] = useState(false);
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
    async (filterUnread = unreadOnly) => {
      setNotifLoading(true);
      setNotifError(null);
      try {
        const res = await workspaceApi.getNotifications(token, {
          unreadOnly: filterUnread,
          limit: 50,
        });
        setNotifications(res.notifications || []);
        onUnreadCountChange?.(res.unread_count ?? 0);
      } catch (err) {
        setNotifError(err.message);
      } finally {
        setNotifLoading(false);
      }
    },
    [token, unreadOnly, onUnreadCountChange],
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
      .getNotifications(token, { unreadOnly, limit: 50 })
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
  }, [token, unreadOnly, onUnreadCountChange]);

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
      await loadNotifications(unreadOnly);
    } catch (err) {
      setNotifError(err.message);
    } finally {
      setMarkingId(null);
    }
  }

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
              <Bell size={16} /> Notifications Inbox
            </h3>
            <p className="muted">Personal and department alerts sent by agents</p>
          </div>

          <div className="row-gap">
            <button
              type="button"
              className={`btn btn-ghost btn-sm ${unreadOnly ? 'btn-active-outline' : ''}`}
              onClick={() => setUnreadOnly((prev) => !prev)}
            >
              {unreadOnly ? 'Unread Only' : 'All'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => loadNotifications(unreadOnly)}
              disabled={notifLoading}
            >
              <RefreshCw size={14} className={notifLoading ? 'spin' : ''} />
            </button>
          </div>
        </div>

        {notifError ? <div className="alert alert-error">{notifError}</div> : null}

        {notifications.length === 0 ? (
          <div className="empty-state compact-empty">
            <Bell size={22} className="muted" />
            <strong>No notifications</strong>
            <p className="muted">
              Agent alerts (e.g. leave requests, approvals, and escalations) will appear here.
            </p>
          </div>
        ) : (
          <div className="inbox-list">
            {notifications.map((n) => (
              <div
                key={n.id}
                className={`inbox-card ${n.is_read ? '' : 'inbox-unread'}`}
              >
                <div className="inbox-top">
                  <div className="row-gap">
                    {!n.is_read ? <span className="dot dot-ok" /> : null}
                    <strong>{n.title}</strong>
                  </div>
                  <span className="agent-pill">
                    <Bot size={12} /> {n.sender_agent}
                  </span>
                </div>

                <p className="inbox-msg">{n.message}</p>

                <div className="inbox-foot">
                  <span className="muted">
                    {n.recipient_department
                      ? `Dept: ${formatDepartmentName(n.recipient_department)}`
                      : `User: ${n.recipient_user_id}`}
                    {n.ref_id ? ` · Ref: ${n.ref_id}` : ''}
                  </span>

                  {n.is_read ? (
                    <span className="tier-pill">Read</span>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={markingId === n.id}
                      onClick={() => handleMarkRead(n.id)}
                    >
                      <CheckCheck size={13} />
                      Mark Read
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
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
