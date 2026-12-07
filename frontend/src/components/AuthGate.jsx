import { useState } from 'react';
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  Lock,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  UserPlus,
} from 'lucide-react';
import { authApi } from '../api/authApi';
import { ALL_DEPARTMENTS, DEPARTMENT_DIRECTORY, formatDepartmentName } from '../constants/org';

const TABS = [
  { id: 'login', label: 'Sign In', icon: Lock },
  { id: 'request', label: 'Request Access', icon: UserPlus },
  { id: 'bootstrap', label: 'Initial Setup', icon: ShieldCheck },
];

export default function AuthGate({
  onLoginSuccess,
  health,
  healthError,
  healthLoading,
  onRefreshHealth,
}) {
  const [activeTab, setActiveTab] = useState('login');
  const [busy, setBusy] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [notice, setNotice] = useState(null);

  const [loginForm, setLoginForm] = useState({ username: '', password: '' });
  const [requestForm, setRequestForm] = useState({
    username: '',
    password: '',
    full_name: '',
    email: '',
    requested_department: 'sales',
    reason: '',
  });
  const [bootstrapForm, setBootstrapForm] = useState({
    username: '',
    password: '',
    full_name: '',
    email: '',
    role: 'ceo',
  });

  function switchTab(tabId) {
    setActiveTab(tabId);
    setNotice(null);
    setShowPassword(false);
  }

  async function handleLogin(e) {
    e.preventDefault();
    setBusy(true);
    setNotice(null);
    try {
      const data = await authApi.login(loginForm.username, loginForm.password);
      onLoginSuccess(data.access_token, data.user);
    } catch (err) {
      setNotice({
        type: err.status === 403 ? 'warning' : 'error',
        title:
          err.status === 403
            ? 'Pending Executive Approval'
            : 'Unable to Sign In',
        message: err.message,
      });
    } finally {
      setBusy(false);
    }
  }

  async function handleRequestAccess(e) {
    e.preventDefault();
    setBusy(true);
    setNotice(null);
    try {
      const created = await authApi.requestAccess(requestForm);
      setNotice({
        type: 'success',
        title: 'Access Request Submitted',
        message: `Welcome ${created.full_name || created.username}! Your request for ${formatDepartmentName(created.requested_department)} is awaiting Admin verification.`,
      });
      setRequestForm({
        username: '',
        password: '',
        full_name: '',
        email: '',
        requested_department: 'sales',
        reason: '',
      });
    } catch (err) {
      setNotice({ type: 'error', title: 'Could Not Submit Request', message: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleBootstrap(e) {
    e.preventDefault();
    setBusy(true);
    setNotice(null);
    try {
      const admin = await authApi.bootstrapAdmin(bootstrapForm);
      setNotice({
        type: 'success',
        title: 'Executive Workspace Initialized',
        message: `${admin.full_name || admin.username} is now active as ${admin.role.toUpperCase()}. Switch to Sign In to enter the portal.`,
      });
      setLoginForm({ username: admin.username, password: bootstrapForm.password });
      setBootstrapForm({
        username: '',
        password: '',
        full_name: '',
        email: '',
        role: 'ceo',
      });
      setActiveTab('login');
    } catch (err) {
      setNotice({ type: 'error', title: 'Setup Unavailable', message: err.message });
    } finally {
      setBusy(false);
    }
  }

  const systemsOnline = Boolean(health && health.mongo_connected && health.qdrant_ready);

  return (
    <div className="auth-layout">
      <aside className="auth-showcase">
        <div className="showcase-top">
          <div className="portal-logo">
            <div className="logo-mark">
              <Sparkles size={18} />
            </div>
            <div>
              <span className="logo-title">NexusAI Workspace</span>
              <span className="logo-tag">Enterprise Portal</span>
            </div>
          </div>

          <div className="hero-copy">
            <span className="eyebrow-pill">
              <ShieldCheck size={13} /> Role-Verified AI Operating System
            </span>
            <h2>One intelligent workspace across every company department.</h2>
            <p>
              Collaborate with specialized departmental agents backed by strict
              role-based data isolation, executive verification, and unified knowledge search.
            </p>
          </div>

          <div className="dept-chip-cloud">
            {DEPARTMENT_DIRECTORY.slice(0, 8).map((dept) => (
              <span key={dept.id} className="dept-chip">
                <Building2 size={12} /> {dept.name}
              </span>
            ))}
          </div>
        </div>

        <div className="showcase-footer">
          <div className="security-highlights">
            <div className="highlight-row">
              <CheckCircle2 size={15} className="icon-accent" />
              <span>Admin-verified employee onboarding &amp; role assignment</span>
            </div>
            <div className="highlight-row">
              <CheckCircle2 size={15} className="icon-accent" />
              <span>Department-isolated vector search &amp; operational records</span>
            </div>
          </div>

          <div className="gateway-status">
            <div className="gateway-left">
              <span className={`dot ${systemsOnline ? 'dot-ok' : 'dot-bad'}`} />
              <span>
                {healthError
                  ? 'Backend unreachable'
                  : systemsOnline
                    ? 'All workspace services operational'
                    : 'Checking database services...'}
              </span>
            </div>
            <button
              type="button"
              className="icon-btn"
              onClick={onRefreshHealth}
              disabled={healthLoading}
              title="Refresh system status"
            >
              <RefreshCw size={13} className={healthLoading ? 'spin' : ''} />
            </button>
          </div>
        </div>
      </aside>

      <main className="auth-panel-wrap">
        <div className="auth-panel">
          <div className="auth-panel-head">
            <h1>
              {activeTab === 'login'
                ? 'Welcome back'
                : activeTab === 'request'
                  ? 'Join your workspace'
                  : 'Initialize company workspace'}
            </h1>
            <p className="muted">
              {activeTab === 'login'
                ? 'Sign in with your verified company credentials to continue.'
                : activeTab === 'request'
                  ? 'Submit your profile for executive approval before your first sign in.'
                  : 'Create the primary CEO or CTO administrator account for first-time setup.'}
            </p>
          </div>

          <div className="segmented-tabs">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                className={`seg-tab ${activeTab === id ? 'active' : ''}`}
                onClick={() => switchTab(id)}
              >
                <Icon size={14} />
                {label}
              </button>
            ))}
          </div>

          {notice ? (
            <div className={`alert alert-${notice.type}`}>
              <div className="alert-title">{notice.title}</div>
              <div>{notice.message}</div>
            </div>
          ) : null}

          {activeTab === 'login' && (
            <form className="form-stack" onSubmit={handleLogin}>
              <label className="field">
                <span>Work Username</span>
                <input
                  type="text"
                  required
                  minLength={3}
                  autoComplete="username"
                  value={loginForm.username}
                  onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })}
                  placeholder="Enter your username"
                />
              </label>

              <label className="field">
                <span>Password</span>
                <div className="input-wrap">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={6}
                    autoComplete="current-password"
                    value={loginForm.password}
                    onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                    placeholder="Enter your password"
                  />
                  <button
                    type="button"
                    className="input-eye"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                  >
                    {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
              </label>

              <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
                {busy ? 'Signing in...' : 'Sign In to Workspace'}
                <ArrowRight size={16} />
              </button>

              <p className="auth-footnote">
                New employee?{' '}
                <button
                  type="button"
                  className="link-btn"
                  onClick={() => switchTab('request')}
                >
                  Request workspace access
                </button>
              </p>
            </form>
          )}

          {activeTab === 'request' && (
            <form className="form-stack" onSubmit={handleRequestAccess}>
              <div className="two-col">
                <label className="field">
                  <span>Full Name</span>
                  <input
                    type="text"
                    value={requestForm.full_name}
                    onChange={(e) =>
                      setRequestForm({ ...requestForm, full_name: e.target.value })
                    }
                    placeholder="Alice Smith"
                  />
                </label>
                <label className="field">
                  <span>Work Email</span>
                  <input
                    type="email"
                    value={requestForm.email}
                    onChange={(e) => setRequestForm({ ...requestForm, email: e.target.value })}
                    placeholder="alice@company.com"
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
                    value={requestForm.username}
                    onChange={(e) =>
                      setRequestForm({ ...requestForm, username: e.target.value })
                    }
                    placeholder="alice"
                  />
                </label>
                <label className="field">
                  <span>Create Password *</span>
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={requestForm.password}
                    onChange={(e) =>
                      setRequestForm({ ...requestForm, password: e.target.value })
                    }
                    placeholder="Minimum 6 characters"
                  />
                </label>
              </div>

              <label className="field">
                <span>Department</span>
                <select
                  value={requestForm.requested_department}
                  onChange={(e) =>
                    setRequestForm({ ...requestForm, requested_department: e.target.value })
                  }
                >
                  {ALL_DEPARTMENTS.map((dept) => (
                    <option key={dept} value={dept}>
                      {formatDepartmentName(dept)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="field">
                <span>Role / Onboarding Note</span>
                <textarea
                  rows={2}
                  value={requestForm.reason}
                  onChange={(e) => setRequestForm({ ...requestForm, reason: e.target.value })}
                  placeholder="Briefly describe your role or team..."
                />
              </label>

              <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
                {busy ? 'Submitting Request...' : 'Submit Access Request'}
                <ArrowRight size={16} />
              </button>
            </form>
          )}

          {activeTab === 'bootstrap' && (
            <form className="form-stack" onSubmit={handleBootstrap}>
              <div className="two-col">
                <label className="field">
                  <span>Executive Name</span>
                  <input
                    type="text"
                    value={bootstrapForm.full_name}
                    onChange={(e) =>
                      setBootstrapForm({ ...bootstrapForm, full_name: e.target.value })
                    }
                    placeholder="Sundar Verma"
                  />
                </label>
                <label className="field">
                  <span>Executive Email</span>
                  <input
                    type="email"
                    value={bootstrapForm.email}
                    onChange={(e) =>
                      setBootstrapForm({ ...bootstrapForm, email: e.target.value })
                    }
                    placeholder="ceo@company.com"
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
                    value={bootstrapForm.username}
                    onChange={(e) =>
                      setBootstrapForm({ ...bootstrapForm, username: e.target.value })
                    }
                    placeholder="ceo"
                  />
                </label>
                <label className="field">
                  <span>Password *</span>
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={bootstrapForm.password}
                    onChange={(e) =>
                      setBootstrapForm({ ...bootstrapForm, password: e.target.value })
                    }
                    placeholder="Minimum 6 characters"
                  />
                </label>
              </div>

              <label className="field">
                <span>Executive Title</span>
                <select
                  value={bootstrapForm.role}
                  onChange={(e) =>
                    setBootstrapForm({ ...bootstrapForm, role: e.target.value })
                  }
                >
                  <option value="ceo">Chief Executive Officer (CEO)</option>
                  <option value="cto">Chief Technology Officer (CTO)</option>
                </select>
              </label>

              <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>
                {busy ? 'Initializing...' : 'Create Executive Account'}
                <ArrowRight size={16} />
              </button>
            </form>
          )}
        </div>
      </main>
    </div>
  );
}
