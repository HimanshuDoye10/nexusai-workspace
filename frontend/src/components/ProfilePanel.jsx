import { useState } from 'react';
import { CalendarDays, CheckCircle2, Mail, Save, Shield, User } from 'lucide-react';
import { authApi } from '../api/authApi';
import { ROLE_LABELS, formatDepartmentName, getInitials } from '../constants/org';

const DEFAULT_ALLOWANCE = {
  casual: 12,
  sick: 8,
  earned: 15,
};

export default function ProfilePanel({ token, user, onUserUpdated, onOpenLeaves }) {
  const [fullName, setFullName] = useState(user.full_name || '');
  const [email, setEmail] = useState(user.email || '');
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setNotice(null);
    try {
      const updated = await authApi.updateProfile(token, {
        full_name: fullName,
        email,
      });
      onUserUpdated(updated);
      setNotice({ type: 'success', text: 'Your profile changes have been saved.' });
    } catch (err) {
      setNotice({ type: 'error', text: err.message });
    } finally {
      setSaving(false);
    }
  }

  const leaveEntries = Object.entries(user.leave_balance || DEFAULT_ALLOWANCE);

  return (
    <div className="profile-grid">
      <section className="card">
        <div className="profile-hero">
          <div className="avatar-lg">{getInitials(user.full_name || user.username)}</div>
          <div>
            <h2>{user.full_name || user.username}</h2>
            <p className="muted">
              {ROLE_LABELS[user.role] || user.role} · {formatDepartmentName(user.department)}
            </p>
          </div>
          <span className="badge badge-active">
            <CheckCircle2 size={12} /> {user.status}
          </span>
        </div>

        <div className="meta-grid">
          <div className="meta-item">
            <span className="meta-label">
              <User size={12} /> Username
            </span>
            <strong title={user.username}>{user.username}</strong>
          </div>
          <div className="meta-item">
            <span className="meta-label">
              <Mail size={12} /> Work Email
            </span>
            <strong title={user.email || 'Not set'}>{user.email || 'Not set'}</strong>
          </div>
          <div className="meta-item">
            <span className="meta-label">
              <Shield size={12} /> Reporting Manager
            </span>
            <strong title={user.manager_id || 'Direct to Executive'}>
              {user.manager_id || 'Direct to Executive'}
            </strong>
          </div>
          <div className="meta-item">
            <span className="meta-label">Verified By</span>
            <strong title={user.verified_by || 'System'}>
              {user.verified_by || 'System'}
            </strong>
          </div>
        </div>

        <form className="form-stack border-top-section" onSubmit={handleSave}>
          <h3 className="section-title">Personal Information</h3>
          {notice ? (
            <div className={`alert alert-${notice.type}`}>{notice.text}</div>
          ) : null}
          <div className="two-col">
            <label className="field">
              <span>Full Name</span>
              <input
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Enter your full name"
              />
            </label>
            <label className="field">
              <span>Work Email</span>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
              />
            </label>
          </div>
          <div>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              <Save size={15} />
              {saving ? 'Saving Changes...' : 'Save Profile'}
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <div className="card-header">
          <div>
            <h3 className="section-title">
              <CalendarDays size={16} /> Annual Time Off Balance
            </h3>
            <p className="muted">Tracked by HR and updated automatically upon leave approval</p>
          </div>
          {onOpenLeaves ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onOpenLeaves}
            >
              Manage Leave
            </button>
          ) : null}
        </div>

        <div className="leave-stack">
          {leaveEntries.map(([leaveType, days]) => {
            const maxDays = DEFAULT_ALLOWANCE[leaveType] || Math.max(days, 15);
            const pct = Math.min(100, Math.round((days / maxDays) * 100));
            return (
              <div key={leaveType} className="leave-bar-card">
                <div className="leave-bar-top">
                  <span className="capitalize">
                    <strong>{leaveType} Leave</strong>
                  </span>
                  <span className="leave-days">
                    {days} <span className="muted">/ {maxDays} days</span>
                  </span>
                </div>
                <div className="progress-track">
                  <div className="progress-fill" style={{ width: `${pct}%` }} />
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
