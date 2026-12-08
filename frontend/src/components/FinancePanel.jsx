import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Crown,
  DollarSign,
  Plus,
  RefreshCw,
  Wallet,
  XCircle,
} from 'lucide-react';
import { opsApi } from '../api/opsApi';
import { ALL_DEPARTMENTS, formatDepartmentName } from '../constants/org';

const CATEGORIES = [
  { value: 'travel', label: 'Travel' },
  { value: 'equipment', label: 'Equipment' },
  { value: 'software', label: 'Software' },
  { value: 'meals', label: 'Meals' },
  { value: 'conference', label: 'Conference' },
  { value: 'refund', label: 'Customer Refund' },
  { value: 'other', label: 'Other' },
];
const STATUSES = ['', 'pending', 'approved', 'rejected'];
const ADMIN_THRESHOLD = 2500;

function formatUsd(value) {
  return `$${Number(value || 0).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export default function FinancePanel({ token, user, isAdmin, onFinanceMutated }) {
  const isFinManager = user.role === 'manager' && user.department === 'finance';
  const isFinanceStaff = isAdmin || isFinManager;
  const canViewBudget = isFinanceStaff || user.role === 'manager';

  const [amount, setAmount] = useState('');
  const [currency, setCurrency] = useState('USD');
  const [category, setCategory] = useState('travel');
  const [ticketRef, setTicketRef] = useState('');
  const [claimDept, setClaimDept] = useState(user.department || 'general');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitNotice, setSubmitNotice] = useState(null);

  const [statusFilter, setStatusFilter] = useState('');
  const [deptFilter, setDeptFilter] = useState('');
  const [expenses, setExpenses] = useState([]);
  const [loading, setLoading] = useState(false);
  const [listError, setListError] = useState(null);

  const [comments, setComments] = useState({});
  const [decidingCode, setDecidingCode] = useState(null);

  const [budgetDept, setBudgetDept] = useState(
    isFinanceStaff ? 'sales' : user.department || 'general',
  );
  const [budget, setBudget] = useState(null);
  const [budgetError, setBudgetError] = useState(null);

  const loadExpenses = useCallback(
    async (status = statusFilter, dept = deptFilter) => {
      setLoading(true);
      setListError(null);
      try {
        const res = await opsApi.getExpenses(token, { status, department: dept, limit: 50 });
        setExpenses(res.expenses || []);
      } catch (err) {
        setListError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [token, statusFilter, deptFilter],
  );

  const loadBudget = useCallback(
    async (dept = budgetDept) => {
      if (!canViewBudget) return;
      setBudgetError(null);
      try {
        const res = await opsApi.getDepartmentBudget(token, isFinanceStaff ? dept : '');
        setBudget(res);
      } catch (err) {
        setBudgetError(err.message);
      }
    },
    [token, canViewBudget, isFinanceStaff, budgetDept],
  );

  useEffect(() => {
    let cancelled = false;
    opsApi
      .getExpenses(token, { status: statusFilter, department: deptFilter, limit: 50 })
      .then((res) => {
        if (!cancelled) {
          setExpenses(res.expenses || []);
          setListError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setListError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token, statusFilter, deptFilter]);

  useEffect(() => {
    if (!canViewBudget) return undefined;
    let cancelled = false;
    opsApi
      .getDepartmentBudget(token, isFinanceStaff ? budgetDept : '')
      .then((res) => {
        if (!cancelled) {
          setBudget(res);
          setBudgetError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) setBudgetError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [token, canViewBudget, isFinanceStaff, budgetDept]);

  async function handleSubmitExpense(e) {
    e.preventDefault();
    setSubmitting(true);
    setSubmitNotice(null);
    try {
      const payload = {
        amount: Number(amount),
        currency: currency.trim().toUpperCase() || 'USD',
        category,
        description: description.trim(),
        ticket_ref: ticketRef.trim() || undefined,
        ...(isFinanceStaff && claimDept ? { department: claimDept } : {}),
      };
      const created = await opsApi.submitExpense(token, payload);
      setAmount('');
      setDescription('');
      setTicketRef('');
      setSubmitNotice({
        type: 'success',
        text: `Submitted ${created.claim_code} (${created.amount.toFixed(2)} ${created.currency})${
          created.requires_executive_approval ? ' — requires CEO/CTO approval.' : '.'
        }`,
      });
      await Promise.all([loadExpenses(statusFilter, deptFilter), loadBudget(budgetDept)]);
      onFinanceMutated?.();
    } catch (err) {
      setSubmitNotice({ type: 'error', text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDecision(claimCode, decision) {
    setDecidingCode(claimCode);
    setListError(null);
    try {
      await opsApi.decideExpense(token, claimCode, {
        decision,
        comment: (comments[claimCode] || '').trim(),
      });
      await Promise.all([loadExpenses(statusFilter, deptFilter), loadBudget(budgetDept)]);
      onFinanceMutated?.();
    } catch (err) {
      setListError(err.message);
    } finally {
      setDecidingCode(null);
    }
  }

  const parsedAmount = Number(amount);
  const needsExecHint = Number.isFinite(parsedAmount) && parsedAmount > ADMIN_THRESHOLD;
  const budgetPct =
    budget && budget.allocated_budget > 0
      ? Math.min(100, Math.round((budget.approved_spend / budget.allocated_budget) * 100))
      : 0;

  return (
    <div className="stack-lg">
      {canViewBudget ? (
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                <Wallet size={16} /> Department Budget Snapshot
              </h3>
              <p className="muted">
                {isFinanceStaff
                  ? 'Inspect allocated caps, approved spend, and pending exposure across departments'
                  : `Live spend tracking for ${formatDepartmentName(user.department)}`}
              </p>
            </div>
            <div className="row-gap">
              {isFinanceStaff ? (
                <select
                  className="status-filter-select"
                  value={budgetDept}
                  onChange={(e) => setBudgetDept(e.target.value)}
                  aria-label="Select department budget"
                >
                  {ALL_DEPARTMENTS.map((d) => (
                    <option key={d} value={d}>
                      {formatDepartmentName(d)}
                    </option>
                  ))}
                </select>
              ) : null}
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => loadBudget(budgetDept)}
              >
                <RefreshCw size={14} />
              </button>
            </div>
          </div>

          {budgetError ? <div className="alert alert-error">{budgetError}</div> : null}

          {budget ? (
            <div className="stack-md">
              <div className="kpi-grid budget-kpi-grid">
                <div className="kpi-card">
                  <div className="kpi-icon kpi-blue">
                    <Wallet size={17} />
                  </div>
                  <div>
                    <div className="kpi-label">Allocated Cap</div>
                    <div className="kpi-value">{formatUsd(budget.allocated_budget)}</div>
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-icon kpi-emerald">
                    <DollarSign size={17} />
                  </div>
                  <div>
                    <div className="kpi-label">Approved ({budget.approved_claims_count})</div>
                    <div className="kpi-value">{formatUsd(budget.approved_spend)}</div>
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-icon kpi-amber">
                    <DollarSign size={17} />
                  </div>
                  <div>
                    <div className="kpi-label">Pending ({budget.pending_claims_count})</div>
                    <div className="kpi-value">{formatUsd(budget.pending_exposure)}</div>
                  </div>
                </div>
                <div className="kpi-card">
                  <div className="kpi-icon kpi-purple">
                    <Wallet size={17} />
                  </div>
                  <div>
                    <div className="kpi-label">Remaining</div>
                    <div className="kpi-value">{formatUsd(budget.remaining_budget)}</div>
                  </div>
                </div>
              </div>

              <div>
                <div className="leave-bar-top" style={{ marginBottom: 6 }}>
                  <span className="muted">
                    {formatDepartmentName(budget.department)} utilization
                  </span>
                  <strong>{budgetPct}% used</strong>
                </div>
                <div className="progress-track">
                  <div className="progress-fill" style={{ width: `${budgetPct}%` }} />
                </div>
              </div>
            </div>
          ) : null}
        </section>
      ) : null}

      <div className="inbox-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                <Plus size={16} /> Submit Expense Claim
              </h3>
              <p className="muted">
                Claims over $2,500 escalate automatically to CEO/CTO approval
              </p>
            </div>
            {needsExecHint ? (
              <span className="tier-pill tier-executive">
                <Crown size={11} /> CEO/CTO Gate
              </span>
            ) : null}
          </div>

          {submitNotice ? (
            <div className={`alert alert-${submitNotice.type}`}>{submitNotice.text}</div>
          ) : null}

          <form className="form-stack" onSubmit={handleSubmitExpense}>
            <div className="two-col">
              <label className="field">
                <span>Amount *</span>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="e.g. 245.50"
                />
              </label>

              <label className="field">
                <span>Currency</span>
                <input
                  type="text"
                  minLength={3}
                  maxLength={8}
                  required
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  placeholder="USD"
                />
              </label>
            </div>

            <div className="two-col">
              <label className="field">
                <span>Category</span>
                <select value={category} onChange={(e) => setCategory(e.target.value)}>
                  {CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field">
                <span>Ticket Ref (Optional)</span>
                <input
                  type="text"
                  value={ticketRef}
                  onChange={(e) => setTicketRef(e.target.value)}
                  placeholder="e.g. TKT-0001"
                />
              </label>
            </div>

            {isFinanceStaff ? (
              <label className="field">
                <span>Cost Center Department</span>
                <select value={claimDept} onChange={(e) => setClaimDept(e.target.value)}>
                  {ALL_DEPARTMENTS.map((d) => (
                    <option key={d} value={d}>
                      {formatDepartmentName(d)}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}

            <label className="field">
              <span>Description &amp; Receipt Note *</span>
              <textarea
                rows={3}
                required
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Merchant, purpose, and itemized breakdown..."
              />
            </label>

            <button type="submit" className="btn btn-primary" disabled={submitting}>
              <DollarSign size={15} />
              {submitting ? 'Submitting Claim...' : 'Submit Expense Claim'}
            </button>
          </form>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h3 className="section-title">
                <DollarSign size={16} /> Expense Claims &amp; Approvals
              </h3>
              <p className="muted">
                {isFinanceStaff
                  ? 'All company claims'
                  : user.role === 'manager'
                    ? `${formatDepartmentName(user.department)} & personal claims`
                    : 'Your submitted expense claims'}
              </p>
            </div>

            <div className="row-gap">
              {isFinanceStaff ? (
                <select
                  className="status-filter-select"
                  value={deptFilter}
                  onChange={(e) => setDeptFilter(e.target.value)}
                  aria-label="Filter expenses by department"
                >
                  <option value="">All Depts</option>
                  {ALL_DEPARTMENTS.map((d) => (
                    <option key={d} value={d}>
                      {formatDepartmentName(d)}
                    </option>
                  ))}
                </select>
              ) : null}
              <select
                className="status-filter-select"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter expenses by status"
              >
                {STATUSES.map((st) => (
                  <option key={st || 'all'} value={st}>
                    {st ? st.charAt(0).toUpperCase() + st.slice(1) : 'All Statuses'}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => loadExpenses(statusFilter, deptFilter)}
                disabled={loading}
                title="Refresh expense claims"
              >
                <RefreshCw size={14} className={loading ? 'spin' : ''} />
              </button>
            </div>
          </div>

          {listError ? <div className="alert alert-error">{listError}</div> : null}

          {expenses.length === 0 ? (
            <div className="empty-state compact-empty">
              <DollarSign size={22} className="muted" />
              <strong>No expense claims found</strong>
              <p className="muted">Submit a claim on the left or via FinanceAgent in Agent Chat.</p>
            </div>
          ) : (
            <div className="inbox-list">
              {expenses.map((claim) => {
                const isOwn = claim.username === user.username;
                const isPending = claim.status === 'pending';
                const canDecide =
                  isPending &&
                  !isOwn &&
                  (isAdmin || (isFinManager && !claim.requires_executive_approval));
                const blockedByThreshold =
                  isPending && !isOwn && isFinManager && claim.requires_executive_approval;
                const isBusy = decidingCode === claim.claim_code;

                return (
                  <div key={claim.id || claim.claim_code} className="inbox-card">
                    <div className="inbox-top">
                      <div className="row-gap">
                        <code className="task-code">{claim.claim_code}</code>
                        <strong>
                          {claim.username} · {claim.amount.toFixed(2)} {claim.currency} (
                          {claim.category})
                        </strong>
                      </div>
                      <span className={`task-status-badge leave-status-${claim.status}`}>
                        {claim.status}
                      </span>
                    </div>

                    <div className="doc-meta">
                      <span>{formatDepartmentName(claim.department)}</span>
                      {claim.ticket_ref ? (
                        <>
                          <span>·</span>
                          <code className="task-code">{claim.ticket_ref}</code>
                        </>
                      ) : null}
                      {claim.requires_executive_approval ? (
                        <span className="tier-pill tier-executive">
                          <Crown size={10} /> CEO/CTO (&gt;$2,500)
                        </span>
                      ) : null}
                    </div>

                    <p className="inbox-msg">{claim.description}</p>

                    {claim.reviewed_by ? (
                      <div className="inbox-foot">
                        <span className="muted">
                          Reviewed by <strong>{claim.reviewed_by}</strong>
                          {claim.review_comment ? ` — "${claim.review_comment}"` : ''}
                        </span>
                      </div>
                    ) : null}

                    {blockedByThreshold ? (
                      <div className="inbox-foot">
                        <span className="tier-pill tier-executive">
                          Requires CEO/CTO approval (&gt;$2,500)
                        </span>
                      </div>
                    ) : null}

                    {canDecide ? (
                      <div className="task-actions">
                        <input
                          type="text"
                          className="task-note-input"
                          value={comments[claim.claim_code] || ''}
                          onChange={(e) =>
                            setComments((prev) => ({
                              ...prev,
                              [claim.claim_code]: e.target.value,
                            }))
                          }
                          placeholder="Optional finance approval or rejection note..."
                        />
                        <div className="row-gap">
                          <button
                            type="button"
                            className="btn btn-success btn-sm"
                            disabled={isBusy}
                            onClick={() => handleDecision(claim.claim_code, 'approve')}
                          >
                            <CheckCircle2 size={14} /> Approve
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            disabled={isBusy}
                            onClick={() => handleDecision(claim.claim_code, 'reject')}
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
