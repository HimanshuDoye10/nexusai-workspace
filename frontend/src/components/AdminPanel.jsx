import { useCallback, useEffect, useState } from 'react';
import {
  Check,
  Plus,
  RefreshCw,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import { authApi } from '../api/authApi';
import {
  ALL_DEPARTMENTS,
  ALL_ROLES,
  formatDepartmentName,
  getInitials,
} from '../constants/org';

function PendingUserCard({ pendingUser, onDecide, busyId }) {
  const [role, setRole] = useState('employee');
  const [department, setDepartment] = useState(
    pendingUser.requested_department || 'general',
  );
  const [managerId, setManagerId] = useState('');
  const [rejectionReason, setRejectionReason] = useState('');

  const isBusy = busyId === pendingUser.id;

  return (
    <div className="pending-card">
      <div className="pending-top">
        <div className="pending-user-info">
          <div className="avatar-circle">
            {getInitials(pendingUser.full_name || pendingUser.username)}
          </div>
          <div>
            <div className="pending-name">
              <strong>{pendingUser.full_name || pendingUser.username}</strong>
              <span className="muted">@{pendingUser.username}</span>
            </div>
            <div className="pending-meta">
              <span>{pendingUser.email || 'No email provided'}</span>
              <span>·</span>
              <span>
                Requested: <strong>{formatDepartmentName(pendingUser.requested_department)}</strong>
              </span>
            </div>
          </div>
        </div>
        <span className="badge badge-pending">Awaiting Approval</span>
      </div>

      <div className="verify-controls">
        <label className="field">
          <span>Assign Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            {ALL_ROLES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Assign Department</span>
          <select value={department} onChange={(e) => setDepartment(e.target.value)}>
            {ALL_DEPARTMENTS.map((d) => (
              <option key={d} value={d}>
                {formatDepartmentName(d)}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Reporting Manager</span>
          <input
            type="text"
            value={managerId}
            onChange={(e) => setManagerId(e.target.value)}
            placeholder="e.g. sales_mgr"
          />
        </label>
      </div>

      <div className="verify-actions">
        <button
          type="button"
          className="btn btn-success btn-sm"
          disabled={isBusy}
          onClick={() =>
            onDecide(pendingUser.id, {
              decision: 'approve',
              role,
              department,
              manager_id: managerId || null,
            })
          }
        >
          <Check size={14} /> Approve &amp; Activate
        </button>

        <input
          type="text"
          className="reject-input"
          value={rejectionReason}
          onChange={(e) => setRejectionReason(e.target.value)}
          placeholder="Optional decline reason..."
        />

        <button
          type="button"
          className="btn btn-danger btn-sm"
          disabled={isBusy}
          onClick={() =>
            onDecide(pendingUser.id, {
              decision: 'reject',
              rejection_reason: rejectionReason || 'Access request declined by Admin.',
            })
          }
        >
          <X size={14} /> Decline
        </button>
      </div>
    </div>
  );
}

export default function AdminPanel({ token, onPendingCountChange }) {
  const [pendingUsers, setPendingUsers] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState(null);
  const [showInviteForm, setShowInviteForm] = useState(false);

  const [createForm, setCreateForm] = useState({
    username: '',
    password: '',
    role: 'manager',
    department: 'sales',
    full_name: '',
    email: '',
    manager_id: '',
  });
  const [creating, setCreating] = useState(false);

  const loadPending = useCallback(async () => {
    setLoading(true);
    try {
      const res = await authApi.getPendingUsers(token);
      const list = res.users || [];
      setPendingUsers(list);
      onPendingCountChange?.(list.length);
    } catch (err) {
      setNotice({ type: 'error', text: err.message });
    } finally {
      setLoading(false);
    }
  }, [token, onPendingCountChange]);

  useEffect(() => {
    let cancelled = false;
    authApi
      .getPendingUsers(token)
      .then((res) => {
        if (!cancelled) {
          const list = res.users || [];
          setPendingUsers(list);
          onPendingCountChange?.(list.length);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setNotice({ type: 'error', text: err.message });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token, onPendingCountChange]);

  async function handleVerifyDecision(userId, payload) {
    setBusyId(userId);
    setNotice(null);
    try {
      const updated = await authApi.verifyUser(token, userId, payload);
      setNotice({
        type: 'success',
        text: `${updated.full_name || updated.username} is now '${updated.status}'.`,
      });
      await loadPending();
    } catch (err) {
      setNotice({ type: 'error', text: err.message });
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreateUser(e) {
    e.preventDefault();
    setCreating(true);
    setNotice(null);
    try {
      const created = await authApi.createUserByAdmin(token, {
        ...createForm,
        manager_id: createForm.manager_id || null,
      });
      setNotice({
        type: 'success',
        text: `Provisioned ${created.full_name || created.username} (${created.role} in ${formatDepartmentName(created.department)}).`,
      });
      setCreateForm({
        username: '',
        password: '',
        role: 'manager',
        department: 'sales',
        full_name: '',
        email: '',
        manager_id: '',
      });
      setShowInviteForm(false);
    } catch (err) {
      setNotice({ type: 'error', text: err.message });
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="stack-lg">
      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <UserCheck size={16} /> Onboarding Approval Queue ({pendingUsers.length})
            </h3>
            <p className="muted">
              Review new employee requests and assign department permissions before they can sign in
            </p>
          </div>
          <div className="row-gap">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={loadPending}
              disabled={loading}
            >
              <RefreshCw size={14} className={loading ? 'spin' : ''} />
              Refresh
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setShowInviteForm((prev) => !prev)}
            >
              <Plus size={14} />
              {showInviteForm ? 'Close Form' : 'Provision Member'}
            </button>
          </div>
        </div>

        {notice ? (
          <div className={`alert alert-${notice.type}`}>{notice.text}</div>
        ) : null}

        {showInviteForm ? (
          <form className="provision-box form-stack" onSubmit={handleCreateUser}>
            <div className="provision-head">
              <UserPlus size={15} />
              <strong>Direct Active Account Provisioning</strong>
            </div>

            <div className="two-col">
              <label className="field">
                <span>Full Name</span>
                <input
                  type="text"
                  value={createForm.full_name}
                  onChange={(e) =>
                    setCreateForm({ ...createForm, full_name: e.target.value })
                  }
                  placeholder="Jordan Lee"
                />
              </label>
              <label className="field">
                <span>Work Email</span>
                <input
                  type="email"
                  value={createForm.email}
                  onChange={(e) => setCreateForm({ ...createForm, email: e.target.value })}
                  placeholder="jordan@company.com"
                />
              </label>
            </div>

            <div className="two-col">
              <label className="field">
                <span>Username *</span>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={createForm.username}
                  onChange={(e) => setCreateForm({ ...createForm, username: e.target.value })}
                  placeholder="sales_mgr"
                />
              </label>
              <label className="field">
                <span>Temporary Password *</span>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={createForm.password}
                  onChange={(e) => setCreateForm({ ...createForm, password: e.target.value })}
                  placeholder="Minimum 6 characters"
                />
              </label>
            </div>

            <div className="three-col">
              <label className="field">
                <span>Role *</span>
                <select
                  value={createForm.role}
                  onChange={(e) => setCreateForm({ ...createForm, role: e.target.value })}
                >
                  {ALL_ROLES.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Department *</span>
                <select
                  value={createForm.department}
                  onChange={(e) =>
                    setCreateForm({ ...createForm, department: e.target.value })
                  }
                >
                  {ALL_DEPARTMENTS.map((d) => (
                    <option key={d} value={d}>
                      {formatDepartmentName(d)}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Reporting Manager</span>
                <input
                  type="text"
                  value={createForm.manager_id}
                  onChange={(e) =>
                    setCreateForm({ ...createForm, manager_id: e.target.value })
                  }
                  placeholder="ceo"
                />
              </label>
            </div>

            <div>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                {creating ? 'Creating Account...' : 'Create & Activate User'}
              </button>
            </div>
          </form>
        ) : null}

        {pendingUsers.length === 0 ? (
          <div className="empty-state">
            <UserCheck size={24} className="muted" />
            <strong>All caught up</strong>
            <p className="muted">
              There are no pending onboarding requests right now. New requests submitted
              from the Request Access tab will appear here for approval.
            </p>
          </div>
        ) : (
          <div className="pending-list">
            {pendingUsers.map((u) => (
              <PendingUserCard
                key={u.id}
                pendingUser={u}
                onDecide={handleVerifyDecision}
                busyId={busyId}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
