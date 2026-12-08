import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Link2,
  Plus,
  RefreshCw,
  Ticket,
  UserCheck,
} from 'lucide-react';
import { opsApi } from '../api/opsApi';
import { formatDepartmentName } from '../constants/org';

const TICKET_DEPTS = ['technology', 'support', 'operations', 'hr'];
const TICKET_TYPES = [
  { value: 'it', label: 'IT Helpdesk' },
  { value: 'access', label: 'System / Software Access' },
  { value: 'incident', label: 'Production Incident' },
  { value: 'customer_support', label: 'Customer Support' },
  { value: 'grievance', label: 'HR / Workplace Grievance' },
];
const PRIORITIES = ['P0', 'P1', 'P2', 'P3'];
const STATUSES = ['open', 'in_progress', 'resolved', 'closed'];

export default function TicketsPanel({ token, user, isAdmin, onTicketsMutated }) {
  const [department, setDepartment] = useState('technology');
  const [ticketType, setTicketType] = useState('it');
  const [priority, setPriority] = useState('P2');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [linkedTicketId, setLinkedTicketId] = useState('');
  const [creating, setCreating] = useState(false);
  const [createNotice, setCreateNotice] = useState(null);

  const [deptFilter, setDeptFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [tickets, setTickets] = useState([]);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState(null);

  const [notes, setNotes] = useState({});
  const [assignees, setAssignees] = useState({});
  const [busyCode, setBusyCode] = useState(null);

  const loadTickets = useCallback(
    async (dept = deptFilter, status = statusFilter) => {
      setLoading(true);
      setListError(null);
      try {
        const res = await opsApi.getTickets(token, { department: dept, status, limit: 50 });
        setTickets(res.tickets || []);
      } catch (err) {
        setListError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [token, deptFilter, statusFilter],
  );

  useEffect(() => {
    let cancelled = false;
    opsApi
      .getTickets(token, { department: deptFilter, status: statusFilter, limit: 50 })
      .then((res) => {
        if (!cancelled) {
          setTickets(res.tickets || []);
          setListError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setListError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token, deptFilter, statusFilter]);

  async function handleCreateTicket(e) {
    e.preventDefault();
    setCreating(true);
    setCreateNotice(null);
    try {
      const created = await opsApi.createTicket(token, {
        department,
        ticket_type: ticketType,
        priority,
        title: title.trim(),
        description: description.trim(),
        linked_ticket_id: linkedTicketId.trim() || undefined,
      });
      setTitle('');
      setDescription('');
      setLinkedTicketId('');
      setCreateNotice({
        type: 'success',
        text: `Created ${created.ticket_code} [${created.priority}] in ${formatDepartmentName(created.department)}.`,
      });
      await loadTickets(deptFilter, statusFilter);
      onTicketsMutated?.();
    } catch (err) {
      setCreateNotice({ type: 'error', text: err.message });
    } finally {
      setCreating(false);
    }
  }

  async function handleUpdateTicket(ticketCode, payload) {
    setBusyCode(ticketCode);
    setListError(null);
    try {
      const cleanPayload = { ...payload };
      const noteText = (notes[ticketCode] || '').trim();
      if (noteText && !cleanPayload.resolution_note) {
        cleanPayload.resolution_note = noteText;
      }
      await opsApi.updateTicket(token, ticketCode, cleanPayload);
      setNotes((prev) => ({ ...prev, [ticketCode]: '' }));
      await loadTickets(deptFilter, statusFilter);
      onTicketsMutated?.();
    } catch (err) {
      setListError(err.message);
    } finally {
      setBusyCode(null);
    }
  }

  return (
    <div className="inbox-grid">
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <Plus size={16} /> Open Ticket or Incident
            </h3>
            <p className="muted">
              Route IT helpdesk, system access, P0–P3 incidents, or support tickets
            </p>
          </div>
          {priority === 'P0' ? (
            <span className="tier-pill prio-P0">
              <AlertTriangle size={11} /> Alerts Exec + Tech
            </span>
          ) : null}
        </div>

        {createNotice ? (
          <div className={`alert alert-${createNotice.type}`}>{createNotice.text}</div>
        ) : null}

        <form className="form-stack" onSubmit={handleCreateTicket}>
          <div className="two-col">
            <label className="field">
              <span>Target Department</span>
              <select value={department} onChange={(e) => setDepartment(e.target.value)}>
                {TICKET_DEPTS.map((dept) => (
                  <option key={dept} value={dept}>
                    {formatDepartmentName(dept)}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Priority</span>
              <select value={priority} onChange={(e) => setPriority(e.target.value)}>
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p} {p === 'P0' ? '(Critical)' : p === 'P1' ? '(High)' : p === 'P2' ? '(Normal)' : '(Low)'}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="two-col">
            <label className="field">
              <span>Ticket Type</span>
              <select value={ticketType} onChange={(e) => setTicketType(e.target.value)}>
                {TICKET_TYPES.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Linked Ticket Code (Optional)</span>
              <input
                type="text"
                value={linkedTicketId}
                onChange={(e) => setLinkedTicketId(e.target.value)}
                placeholder="e.g. TKT-0001"
              />
            </label>
          </div>

          <label className="field">
            <span>Title *</span>
            <input
              type="text"
              required
              minLength={3}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Brief summary of the issue or access request..."
            />
          </label>

          <label className="field">
            <span>Description *</span>
            <textarea
              rows={3}
              required
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Impact, reproduction steps, or system details..."
            />
          </label>

          <button type="submit" className="btn btn-primary" disabled={creating}>
            <Ticket size={15} />
            {creating ? 'Creating Ticket...' : 'Create Ticket'}
          </button>
        </form>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <Ticket size={16} /> Ticket Queue
            </h3>
            <p className="muted">
              {isAdmin
                ? 'Company-wide tickets'
                : user.role === 'manager' && TICKET_DEPTS.includes(user.department)
                  ? `All ${formatDepartmentName(user.department)} tickets + your tickets`
                  : 'Tickets created by or assigned to you'}
            </p>
          </div>

          <div className="row-gap">
            <select
              className="status-filter-select"
              value={deptFilter}
              onChange={(e) => setDeptFilter(e.target.value)}
              aria-label="Filter tickets by department"
            >
              <option value="">All Depts</option>
              {TICKET_DEPTS.map((dept) => (
                <option key={dept} value={dept}>
                  {formatDepartmentName(dept)}
                </option>
              ))}
            </select>
            <select
              className="status-filter-select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter tickets by status"
            >
              <option value="">All Statuses</option>
              {STATUSES.map((st) => (
                <option key={st} value={st}>
                  {st.replace('_', ' ')}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => loadTickets(deptFilter, statusFilter)}
              disabled={loading}
              title="Refresh tickets"
            >
              <RefreshCw size={14} className={loading ? 'spin' : ''} />
            </button>
          </div>
        </div>

        {listError ? <div className="alert alert-error">{listError}</div> : null}

        {tickets.length === 0 ? (
          <div className="empty-state compact-empty">
            <Ticket size={22} className="muted" />
            <strong>No tickets visible</strong>
            <p className="muted">
              Create a ticket on the left or report an IT/support issue in Agent Chat.
            </p>
          </div>
        ) : (
          <div className="inbox-list">
            {tickets.map((t) => {
              const isManagerForDept =
                user.role === 'manager' && user.department === t.department;
              const isStaffManager = isAdmin || isManagerForDept;
              const isAssignee = Boolean(t.assignee) && t.assignee === user.username;
              const canStaffUpdate = isStaffManager || isAssignee;
              const canCreatorClose =
                !canStaffUpdate &&
                t.created_by === user.username &&
                t.ticket_type !== 'incident';
              const isOpenLike = t.status !== 'closed';
              const isBusy = busyCode === t.ticket_code;

              return (
                <div key={t.id || t.ticket_code} className="inbox-card">
                  <div className="inbox-top">
                    <div className="row-gap">
                      <code className="task-code">{t.ticket_code}</code>
                      <span className={`tier-pill prio-${t.priority}`}>{t.priority}</span>
                      <strong>{t.title}</strong>
                    </div>
                    <span className={`task-status-badge ticket-status-${t.status}`}>
                      {t.status.replace('_', ' ')}
                    </span>
                  </div>

                  <div className="doc-meta">
                    <span>{formatDepartmentName(t.department)}</span>
                    <span>·</span>
                    <span>{t.ticket_type.replace('_', ' ')}</span>
                    <span>·</span>
                    <span>By: {t.created_by}</span>
                    {t.assignee ? (
                      <>
                        <span>·</span>
                        <span>Assignee: {t.assignee}</span>
                      </>
                    ) : null}
                    {t.linked_ticket_id ? (
                      <span className="tier-pill">
                        <Link2 size={10} /> {t.linked_ticket_id}
                      </span>
                    ) : null}
                    {t.task_code ? <code className="task-code">{t.task_code}</code> : null}
                  </div>

                  <p className="inbox-msg">{t.description}</p>

                  {t.resolution_note ? (
                    <div className="inbox-foot">
                      <span className="muted">
                        <strong>Note:</strong> {t.resolution_note}
                      </span>
                    </div>
                  ) : null}

                  {isOpenLike && (canStaffUpdate || canCreatorClose) ? (
                    <div className="task-actions">
                      <input
                        type="text"
                        className="task-note-input"
                        value={notes[t.ticket_code] || ''}
                        onChange={(e) =>
                          setNotes((prev) => ({
                            ...prev,
                            [t.ticket_code]: e.target.value,
                          }))
                        }
                        placeholder="Resolution note or comment..."
                      />

                      {isStaffManager ? (
                        <div className="row-gap">
                          <input
                            type="text"
                            className="task-note-input"
                            style={{ flex: 1 }}
                            value={assignees[t.ticket_code] || ''}
                            onChange={(e) =>
                              setAssignees((prev) => ({
                                ...prev,
                                [t.ticket_code]: e.target.value,
                              }))
                            }
                            placeholder="Assign username (e.g. bob)..."
                          />
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={isBusy || !(assignees[t.ticket_code] || '').trim()}
                            onClick={() =>
                              handleUpdateTicket(t.ticket_code, {
                                assignee: assignees[t.ticket_code].trim(),
                              })
                            }
                          >
                            <UserCheck size={13} /> Assign
                          </button>
                        </div>
                      ) : null}

                      <div className="row-gap">
                        {canStaffUpdate && t.status !== 'in_progress' ? (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            disabled={isBusy}
                            onClick={() =>
                              handleUpdateTicket(t.ticket_code, { status: 'in_progress' })
                            }
                          >
                            In Progress
                          </button>
                        ) : null}
                        {canStaffUpdate && t.status !== 'resolved' ? (
                          <button
                            type="button"
                            className="btn btn-success btn-sm"
                            disabled={isBusy}
                            onClick={() =>
                              handleUpdateTicket(t.ticket_code, { status: 'resolved' })
                            }
                          >
                            Resolve
                          </button>
                        ) : null}
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          disabled={isBusy}
                          onClick={() =>
                            handleUpdateTicket(t.ticket_code, { status: 'closed' })
                          }
                        >
                          Close Ticket
                        </button>
                      </div>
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
