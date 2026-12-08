import ThemeToggle from './ThemeToggle';

const VIEW_TITLES = {
  overview: {
    title: 'Workspace Overview',
    subtitle: 'Your access permissions, leave balance, and department directory',
  },
  chat: {
    title: 'Multi-Agent Assistant',
    subtitle: 'Chat with Supervisor, HR, Tech, Finance, Support, and Executive agents',
  },
  leaves: {
    title: 'Leave & Time Off Workflow',
    subtitle: 'Submit leave requests, track available days, and process manager/HR approvals',
  },
  tickets: {
    title: 'Tickets & Incidents',
    subtitle: 'Manage IT helpdesk, P0–P3 production incidents, and customer support escalations',
  },
  expenses: {
    title: 'Expenses & Department Budgets',
    subtitle: 'Submit expense claims, monitor budgets, and process finance/executive approvals',
  },
  knowledge: {
    title: 'Company Knowledge Base',
    subtitle: 'Ingest 3-tier documents into MongoDB & Qdrant and test RBAC semantic search',
  },
  inbox: {
    title: 'Notifications & Agent Tasks',
    subtitle: 'Track department alerts and inter-agent task handoffs',
  },
  profile: {
    title: 'Profile & Account',
    subtitle: 'Manage personal details and monitor annual leave allowances',
  },
  approvals: {
    title: 'Team & Onboarding Approvals',
    subtitle: 'Verify employee requests, assign departments, and provision accounts',
  },
  agents: {
    title: 'Department AI Agents',
    subtitle: 'Active Day 3–4 specialist agents and upcoming Days 5–6 workflows',
  },
};

export default function TopBar({ activeView }) {
  const meta = VIEW_TITLES[activeView] || VIEW_TITLES.overview;

  return (
    <header className="topbar">
      <div>
        <h1 className="page-title">{meta.title}</h1>
        <p className="page-subtitle">{meta.subtitle}</p>
      </div>
      <ThemeToggle />
    </header>
  );
}
