import {
  Bell,
  BookOpen,
  Bot,
  CalendarDays,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  ShieldCheck,
  Sparkles,
  Ticket,
  UserCircle2,
  Wallet,
} from 'lucide-react';
import { formatDepartmentName, getInitials } from '../constants/org';

export default function Sidebar({
  user,
  isAdmin,
  activeView,
  onNavigate,
  pendingCount,
  unreadCount,
  onLogout,
}) {
  const navItems = [
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
    { id: 'chat', label: 'Agent Chat', icon: MessageSquare },
    { id: 'leaves', label: 'Leave & Time Off', icon: CalendarDays },
    { id: 'tickets', label: 'Tickets & Incidents', icon: Ticket },
    { id: 'expenses', label: 'Expenses & Budget', icon: Wallet },
    { id: 'knowledge', label: 'Knowledge Base', icon: BookOpen },
    {
      id: 'inbox',
      label: 'Inbox & Tasks',
      icon: Bell,
      badge: unreadCount > 0 ? unreadCount : null,
    },
    { id: 'profile', label: 'Profile & Account', icon: UserCircle2 },
    ...(isAdmin
      ? [
          {
            id: 'approvals',
            label: 'Team & Approvals',
            icon: ShieldCheck,
            badge: pendingCount > 0 ? pendingCount : null,
          },
        ]
      : []),
    { id: 'agents', label: 'Department Agents', icon: Bot },
  ];

  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <div className="logo-mark">
          <Sparkles size={17} />
        </div>
        <div>
          <div className="logo-title">NexusAI</div>
          <div className="logo-tag">Company Portal</div>
        </div>
      </div>

      <nav className="sidebar-nav" aria-label="Primary navigation">
        <div className="nav-section-label">Workspace</div>
        {navItems.map(({ id, label, icon: Icon, badge }) => (
          <button
            key={id}
            type="button"
            className={`nav-item ${activeView === id ? 'active' : ''}`}
            onClick={() => onNavigate(id)}
          >
            <span className="nav-item-left">
              <Icon size={17} />
              <span>{label}</span>
            </span>
            {badge !== undefined && badge !== null ? (
              <span className="nav-badge">{badge}</span>
            ) : null}
          </button>
        ))}
      </nav>

      <div className="sidebar-footer">
        <div className="user-tile">
          <div className="avatar-circle">{getInitials(user.full_name || user.username)}</div>
          <div className="user-tile-info">
            <div className="user-tile-name">{user.full_name || user.username}</div>
            <div className="user-tile-meta">
              <span className="role-chip">{user.role}</span>
              <span className="dept-text">{formatDepartmentName(user.department)}</span>
            </div>
          </div>
        </div>

        <button type="button" className="btn btn-ghost btn-full" onClick={onLogout}>
          <LogOut size={15} />
          Sign Out
        </button>
      </div>
    </aside>
  );
}
