export const MANDATORY_DEPARTMENTS = [
  'technology',
  'hr',
  'sales',
  'marketing',
  'finance',
  'operations',
  'product',
  'support',
  'business',
  'legal',
];

export const ALL_DEPARTMENTS = [
  'executive',
  ...MANDATORY_DEPARTMENTS,
  'general',
];

export const ADMIN_ROLES = new Set(['ceo', 'cto']);

export const ALL_ROLES = ['employee', 'manager', 'cto', 'ceo'];

export const ROLE_LABELS = {
  ceo: 'Chief Executive Officer',
  cto: 'Chief Technology Officer',
  manager: 'Department Manager',
  employee: 'Employee',
  user: 'Employee',
};

export const DEPARTMENT_DIRECTORY = [
  {
    id: 'technology',
    name: 'Technology & Engineering',
    agent: 'TechAgent',
    summary: 'IT access tickets, incident response, runbooks & system provisioning',
  },
  {
    id: 'hr',
    name: 'Human Resources',
    agent: 'HRAgent',
    summary: 'Leave approvals, balances, onboarding checklists & people policies',
  },
  {
    id: 'sales',
    name: 'Sales & Revenue',
    agent: 'SalesAgent',
    summary: 'CRM pipeline, enterprise deals, pricing playbooks & forecasts',
  },
  {
    id: 'marketing',
    name: 'Marketing & Brand',
    agent: 'MarketingAgent',
    summary: 'Campaigns, lead attribution, brand assets & content approvals',
  },
  {
    id: 'finance',
    name: 'Finance & Accounting',
    agent: 'FinanceAgent',
    summary: 'Expense claims, budgets, invoices, refunds & financial controls',
  },
  {
    id: 'operations',
    name: 'Operations',
    agent: 'OperationsAgent',
    summary: 'Vendor onboarding, procurement, facilities & internal SLAs',
  },
  {
    id: 'product',
    name: 'Product Management',
    agent: 'ProductAgent',
    summary: 'Roadmaps, PRDs, release notes & customer feedback synthesis',
  },
  {
    id: 'support',
    name: 'Customer Support',
    agent: 'SupportAgent',
    summary: 'Customer tickets, troubleshooting KB & engineering escalations',
  },
  {
    id: 'business',
    name: 'Business Strategy',
    agent: 'BusinessAgent',
    summary: 'Company OKRs, partnerships, KPIs & strategic initiatives',
  },
  {
    id: 'legal',
    name: 'Legal & Compliance',
    agent: 'LegalAgent',
    summary: 'NDAs, MSA contract reviews, privacy & compliance sign-offs',
  },
];

export function formatDepartmentName(dept) {
  if (!dept) return 'Unassigned';
  const match = DEPARTMENT_DIRECTORY.find((d) => d.id === dept);
  if (match) return match.name;
  if (dept === 'executive') return 'Executive Leadership';
  if (dept === 'general') return 'Company General';
  return dept.charAt(0).toUpperCase() + dept.slice(1);
}

export function getInitials(nameOrUsername) {
  const source = (nameOrUsername || 'U').trim();
  const parts = source.split(/\s+/);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}
