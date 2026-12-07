import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CalendarDays,
  CheckCircle2,
  Clock,
  Plus,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import { agentApi } from '../api/agentApi';
import { formatDepartmentName } from '../constants/org';

const STATUS_FILTER_OPTIONS = ['', 'pending', 'approved', 'rejected'];
const DEFAULT_ALLOWANCE = { casual: 12, sick: 8, earned: 15 };

function addDaysIso(offsetDays) {
  const dt = new Date();
  dt.setDate(dt.getDate() + offsetDays);
  const year = dt.getFullYear();
  const month = String(dt.getMonth() + 1).padStart(2, '0');
  const day = String(dt.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function calcInclusiveDays(startIso, endIso) {
  if (!startIso || !endIso) return null;
  const start = new Date(`${startIso}T00:00:00`);
  const end = new Date(`${endIso}T00:00:00`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return null;
  const diff = Math.round((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24)) + 1;
  return diff;
}

export default function LeavePanel({ token, user, isAdmin, onLeaveMutated }) {
  const [leaveType, setLeaveType] = useState('casual');
  const [startDate, setStartDate] = useState(() => addDaysIso(1));
  const [endDate, setEndDate] = useState(() => addDaysIso(3));
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitNotice, setSubmitNotice] = useState(null);

  const [statusFilter, setStatusFilter] = useState('');
  const [requests, setRequests] = useState([]);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState(null);

  const [comments, setComments] = useState({});
  const [decidingCode, setDecidingCode] = useState(null);

  const isHrStaff = isAdmin || (user.role === 'manager' && user.department === 'hr');

  const loadLeaves = useCallback(
    async (filterStatus = statusFilter) => {
      setLoading(true);
      setListError(null);
      try {
        const res = await agentApi.getLeaves(token, { status: filterStatus, limit: 50 });
        setRequests(res.requests || []);
      } catch (err) {
        setListError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [token, statusFilter],
  );

  useEffect(() => {
    let cancelled = false;
    agentApi
      .getLeaves(token, { status: statusFilter, limit: 50 })
      .then((res) => {
        if (!cancelled) {
          setRequests(res.requests || []);
          setListError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setListError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token, statusFilter]);

  const ownPendingDays = useMemo(() => {
    const totals = { casual: 0, sick: 0, earned: 0 };
    for (const r of requests) {
      if (r.username === user.username && r.status === 'pending' && totals[r.leave_type] !== undefined) {
        totals[r.leave_type] += Number(r.days || 0);
      }
    }
    return totals;
  }, [requests, user.username]);

  const requestedDays = calcInclusiveDays(startDate, endDate);

  async function handleSubmitLeave(e) {
    e.preventDefault();
    setSubmitting(true);
    setSubmitNotice(null);
    try {
      const created = await agentApi.submitLeave(token, {
        leave_type: leaveType,
        start_date: startDate,
        end_date: endDate,
        reason: reason.trim(),
      });
      setReason('');
      setSubmitNotice({
        type: 'success',
        text: `Submitted ${created.request_code} (${created.days} day(s) of ${created.leave_type} leave, status: ${created.status}).`,
      });
      await loadLeaves(statusFilter);
      onLeaveMutated?.();
    } catch (err) {
      setSubmitNotice({ type: 'error', text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDecision(requestCode, decision) {
    setDecidingCode(requestCode);
    setListError(null);
    try {
      await agentApi.decideLeave(token, requestCode, {
        decision,
        comment: (comments[requestCode] || '').trim(),
      });
      await loadLeaves(statusFilter);
      onLeaveMutated?.();
    } catch (err) {
      setListError(err.message);
    } finally {
      setDecidingCode(null);
    }
  }

  const leaveBalance = user.leave_balance || DEFAULT_ALLOWANCE;

  return (
    <div className="stack-lg">
      <section className="leave-balance-strip">
        {['casual', 'sick', 'earned'].map((kind) => {
          const total = Number(leaveBalance[kind] ?? DEFAULT_ALLOWANCE[kind]);
          const reserved = ownPendingDays[kind] || 0;
          const available = Math.max(0, total - reserved);
          return (
            <div key={kind} className="kpi-card">
              <div className="kpi-icon kpi-emerald">
                <CalendarDays size={18} />
              </div>
              <div>
                <div className="kpi-label capitalize">{kind} Leave</div>
                <div className="kpi-value">
                  {available} Available
                </div>
                <div className="muted" style={{ fontSize: '0.78rem', marginTop: 2 }}>
                  Balance: {total}d · Pending reserved: {reserved}d
                </div>
              </div>
            </div>
          );
        })}
      </section>

      <div className="inbox-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                <Plus size={16} /> Submit Leave Request
              </h3>
              <p className="muted">
                Backed by HRService (same rules &amp; notifications as HRAgent)
              </p>
            </div>
            {requestedDays !== null && requestedDays > 0 ? (
              <span className="access-tag access-open">{requestedDays} calendar day(s)</span>
            ) : null}
          </div>

          {submitNotice ? (
            <div className={`alert alert-${submitNotice.type}`}>{submitNotice.text}</div>
          ) : null}

          <form className="form-stack" onSubmit={handleSubmitLeave}>
            <label className="field">
              <span>Leave Type</span>
              <select value={leaveType} onChange={(e) => setLeaveType(e.target.value)}>
                <option value="casual">Casual Leave (1+ day advance notice)</option>
                <option value="earned">Earned Leave (1+ day advance notice)</option>
                <option value="sick">Sick Leave (allows up to 7 days backdated)</option>
              </select>
            </label>

            <div className="two-col">
              <label className="field">
                <span>Start Date</span>
                <input
                  type="date"
                  required
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                />
              </label>

              <label className="field">
                <span>End Date</span>
                <input
                  type="date"
                  required
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                />
              </label>
            </div>

            <label className="field">
              <span>Reason *</span>
              <textarea
                rows={3}
                required
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Briefly describe the reason for leave..."
              />
            </label>

            <p className="muted" style={{ fontSize: '0.8rem', margin: 0 }}>
              Requests over 5 days require HR Manager or CEO/CTO sign-off. Notifications are sent
              automatically to HR and your reporting manager.
            </p>

            <button type="submit" className="btn btn-primary" disabled={submitting}>
              <CalendarDays size={15} />
              {submitting ? 'Submitting Request...' : 'Submit Leave Request'}
            </button>
          </form>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                <Clock size={16} /> Leave Requests &amp; Approvals
              </h3>
              <p className="muted">
                {isHrStaff
                  ? 'Company-wide HR/Admin queue'
                  : user.role === 'manager'
                    ? 'Your requests and direct reports awaiting sign-off'
                    : 'Your submitted leave requests'}
              </p>
            </div>

            <div className="row-gap">
              <select
                className="status-filter-select"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter leave requests by status"
              >
                {STATUS_FILTER_OPTIONS.map((st) => (
                  <option key={st || 'all'} value={st}>
                    {st ? st.charAt(0).toUpperCase() + st.slice(1) : 'All Statuses'}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => loadLeaves(statusFilter)}
                disabled={loading}
                title="Refresh leave requests"
              >
                <RefreshCw size={14} className={loading ? 'spin' : ''} />
              </button>
            </div>
          </div>

          {listError ? <div className="alert alert-error">{listError}</div> : null}

          {requests.length === 0 ? (
            <div className="empty-state compact-empty">
              <CalendarDays size={22} className="muted" />
              <strong>No leave requests found</strong>
              <p className="muted">
                Submit a request on the left or ask HRAgent in Agent Chat.
              </p>
            </div>
          ) : (
            <div className="inbox-list">
              {requests.map((req) => {
                const isOwn = req.username === user.username;
                const isPending = req.status === 'pending';
                const canManagerDecide =
                  !isOwn && req.manager_id === user.username && Number(req.days) <= 5;
                const needsHrEscalation =
                  isPending &&
                  !isOwn &&
                  !isHrStaff &&
                  req.manager_id === user.username &&
                  Number(req.days) > 5;
                const canDecide = isPending && !isOwn && (isHrStaff || canManagerDecide);
                const isBusy = decidingCode === req.request_code;

                return (
                  <div key={req.id || req.request_code} className="inbox-card">
                    <div className="inbox-top">
                      <div className="row-gap">
                        <code className="task-code">{req.request_code}</code>
                        <strong>
                          {req.username} · {req.leave_type} ({req.days}d)
                        </strong>
                      </div>
                      <span className={`task-status-badge leave-status-${req.status}`}>
                        {req.status}
                      </span>
                    </div>

                    <div className="doc-meta">
                      <span>
                        {req.start_date} → {req.end_date}
                      </span>
                      <span>·</span>
                      <span>{formatDepartmentName(req.department)}</span>
                      {req.manager_id ? (
                        <>
                          <span>·</span>
                          <span>Mgr: {req.manager_id}</span>
                        </>
                      ) : null}
                    </div>

                    <p className="inbox-msg">{req.reason}</p>

                    {req.reviewed_by ? (
                      <div className="inbox-foot">
                        <span className="muted">
                          Reviewed by <strong>{req.reviewed_by}</strong>
                          {req.review_comment ? ` — "${req.review_comment}"` : ''}
                        </span>
                      </div>
                    ) : null}

                    {needsHrEscalation ? (
                      <div className="inbox-foot">
                        <span className="tier-pill">Needs HR Manager or Admin (&gt;5 days)</span>
                      </div>
                    ) : null}

                    {canDecide ? (
                      <div className="task-actions">
                        <input
                          type="text"
                          className="task-note-input"
                          value={comments[req.request_code] || ''}
                          onChange={(e) =>
                            setComments((prev) => ({
                              ...prev,
                              [req.request_code]: e.target.value,
                            }))
                          }
                          placeholder="Optional approval or rejection comment..."
                        />
                        <div className="row-gap">
                          <button
                            type="button"
                            className="btn btn-success btn-sm"
                            disabled={isBusy}
                            onClick={() => handleDecision(req.request_code, 'approve')}
                          >
                            <CheckCircle2 size={14} /> Approve
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={isBusy}
                            onClick={() => handleDecision(req.request_code, 'reject')}
                          >
                            <XCircle size={14} /> Reject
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
    </div>
  );
}
