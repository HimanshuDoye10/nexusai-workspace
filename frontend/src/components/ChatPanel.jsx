import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUp,
  Bell,
  BookOpen,
  Bot,
  Check,
  ChevronDown,
  Copy,
  Crown,
  Lock,
  Network,
  Shield,
  SquarePen,
  Wallet,
  LifeBuoy,
  Zap,
} from 'lucide-react';
import { agentApi } from '../api/agentApi';
import { formatDepartmentName } from '../constants/org';
import MarkdownMessage from './MarkdownMessage';

function addDaysIso(offsetDays) {
  const dt = new Date();
  dt.setDate(dt.getDate() + offsetDays);
  const year = dt.getFullYear();
  const month = String(dt.getMonth() + 1).padStart(2, '0');
  const day = String(dt.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function buildQuickPrompts(user, isAdmin) {
  const tomorrow = addDaysIso(1);
  const endDay = addDaysIso(3);
  const prompts = [
    {
      agent: 'hr',
      label: 'Check leave policy & balance',
      text: 'What is our casual and sick leave policy, and how many leave days do I have available?',
    },
    {
      agent: 'hr',
      label: 'Request 3 days leave',
      text: `I need 3 days casual leave from ${tomorrow} to ${endDay} for personal travel.`,
    },
    {
      agent: 'tech',
      label: 'Open IT ticket',
      text: 'Please create a P2 IT ticket for VPN client certificate renewal on my laptop.',
    },
    {
      agent: 'finance',
      label: 'Submit expense claim',
      text: 'Submit a $245.50 travel expense claim in USD for client onsite flight.',
    },
    {
      agent: 'support',
      label: 'Report support bug + refund',
      text: 'Create a P1 customer support ticket for Globex 502 PDF crash and escalate the bug to TechAgent and $499 duplicate charge refund to FinanceAgent.',
    },
  ];

  if (isAdmin || user.role === 'manager') {
    prompts.push({
      agent: 'finance',
      label: 'Check department budget',
      text: `Check the remaining budget for the ${user.department || 'sales'} department.`,
    });
  }

  if (isAdmin) {
    prompts.push({
      agent: 'exec',
      label: 'Company KPIs & onboarding',
      text: 'Give me a company KPI summary across tickets, expenses, and pending onboarding approvals.',
    });
  }

  return prompts;
}

function buildAgents(user, isAdmin) {
  const manages = (dept) => user.role === 'manager' && user.department === dept;
  const isManager = user.role === 'manager';
  return [
    { id: 'all', name: 'Supervisor', icon: Network, scope: 'Routes to any agent' },
    {
      id: 'hr',
      name: 'HR',
      icon: Shield,
      scope: isAdmin || manages('hr') ? 'Full HR' : isManager ? 'Self + team approvals' : 'Self-service',
    },
    {
      id: 'tech',
      name: 'Tech',
      icon: Bot,
      scope: isAdmin || manages('technology') ? 'Full IT / onboarding' : 'IT & incidents',
    },
    {
      id: 'finance',
      name: 'Finance',
      icon: Wallet,
      scope: isAdmin
        ? 'All + over $2,500'
        : manages('finance')
          ? 'Approvals up to $2,500'
          : isManager
            ? 'Claims + budget'
            : 'Expense claims',
    },
    {
      id: 'support',
      name: 'Support',
      icon: LifeBuoy,
      scope: isAdmin || manages('support') ? 'Full support queue' : 'Tickets & escalations',
    },
    {
      id: 'exec',
      name: 'Executive',
      icon: isAdmin ? Crown : Lock,
      scope: isAdmin ? 'Active' : 'CEO / CTO only',
      locked: !isAdmin,
    },
  ];
}

function AgentPicker({ agents, value, onChange }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);
  const current = agents.find((a) => a.id === value) || agents[0];

  useEffect(() => {
    if (!open) return undefined;
    function onPointer(e) {
      if (!rootRef.current?.contains(e.target)) setOpen(false);
    }
    function onKey(e) {
      if (e.key === 'Escape') setOpen(false);
    }
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div className="agent-picker" ref={rootRef}>
      <button
        type="button"
        className="agent-picker-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span>{current.name}</span>
        <ChevronDown size={16} className="agent-picker-chevron" />
      </button>
      {open ? (
        <div className="agent-menu" role="menu" aria-label="Agents">
          {agents.map(({ id, name, icon: Icon, scope, locked }) => (
            <button
              key={id}
              type="button"
              role="menuitemradio"
              aria-checked={value === id}
              className="agent-menu-item"
              disabled={locked}
              onClick={() => {
                onChange(id);
                setOpen(false);
              }}
            >
              <Icon size={16} className="agent-menu-icon" />
              <span className="agent-menu-text">
                <strong>{name}</strong>
                <small>{scope}</small>
              </span>
              {value === id ? <Check size={15} className="agent-menu-check" /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return;
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <button
      type="button"
      className="msg-action"
      onClick={copy}
      aria-label="Copy reply"
      title={copied ? 'Copied' : 'Copy'}
    >
      {copied ? <Check size={15} /> : <Copy size={15} />}
    </button>
  );
}

export default function ChatPanel({
  token,
  user,
  isAdmin,
  onAgentSideEffect,
}) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const [agentId, setAgentId] = useState('all');
  const inputRef = useRef(null);
  const threadRef = useRef(null);

  const quickPrompts = useMemo(() => buildQuickPrompts(user, isAdmin), [user, isAdmin]);
  const agents = buildAgents(user, isAdmin);
  const visiblePrompts =
    agentId === 'all' ? quickPrompts : quickPrompts.filter((p) => p.agent === agentId);
  const iconFor = (id) => agents.find((a) => a.id === id)?.icon || Bot;
  const isEmpty = messages.length === 0 && !sending;
  const firstName = user.full_name?.split(' ')[0] || user.username;

  useEffect(() => {
    const thread = threadRef.current;
    if (thread && (messages.length || sending)) thread.scrollTo({ top: thread.scrollHeight, behavior: 'smooth' });
  }, [messages, sending]);

  // Grow the composer with its content, including text filled in from a prompt.
  useEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    box.style.height = 'auto';
    box.style.height = `${Math.min(box.scrollHeight, 200)}px`;
  }, [input]);

  function handleSelectPrompt(promptText) {
    setInput(promptText);
    inputRef.current?.focus();
  }

  async function handleSend(e) {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || sending) return;

    const priorHistory = messages.slice(-20).map((m) => ({
      role: m.role,
      content: m.content,
    }));

    const userMsg = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: trimmed,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setSending(true);
    setError(null);

    try {
      const res = await agentApi.query(token, {
        message: trimmed,
        history: priorHistory,
      });

      const assistantMsg = {
        id: `a-${Date.now()}`,
        role: 'assistant',
        content: res.reply,
        agentsInvolved: res.agents_involved || [],
        actionsExecuted: res.actions_executed || [],
        notificationsCreated: res.notifications_created || [],
        sources: res.sources || [],
      };

      setMessages((prev) => [...prev, assistantMsg]);

      if (
        assistantMsg.actionsExecuted.length > 0 ||
        assistantMsg.notificationsCreated.length > 0
      ) {
        onAgentSideEffect?.();
      }
    } catch (err) {
      setError(err.message);
      setInput(trimmed);
      setMessages((prev) => prev.filter((m) => m.id !== userMsg.id));
    } finally {
      setSending(false);
    }
  }

  function handleNewChat() {
    setMessages([]);
    setError(null);
    setInput('');
    inputRef.current?.focus();
  }

  return (
    <div className={`chat-page ${isEmpty ? 'is-empty' : ''}`}>
      <header className="chat-topbar">
        <AgentPicker agents={agents} value={agentId} onChange={setAgentId} />
        <div className="chat-topbar-actions">
          {messages.length > 0 ? (
            <button
              type="button"
              className="chat-icon-btn"
              onClick={handleNewChat}
              disabled={sending}
              aria-label="New chat"
              title="New chat"
            >
              <SquarePen size={17} />
            </button>
          ) : null}
        </div>
      </header>

      <div className="chat-thread" ref={threadRef} aria-live="polite">
        {isEmpty ? (
          <h2 className="chat-greeting">How can I help, {firstName}?</h2>
        ) : (
          <div className="chat-column">
            {messages.map((msg) =>
              msg.role === 'user' ? (
                <div key={msg.id} className="msg msg-user">
                  <p className="msg-user-text">{msg.content}</p>
                </div>
              ) : (
                <div key={msg.id} className="msg msg-bot">
                  <span className="msg-avatar" aria-hidden="true">
                    <Network size={14} />
                  </span>
                  <div className="msg-body">
                    {msg.agentsInvolved?.length ? (
                      <div className="msg-agents">
                        {msg.agentsInvolved.map((agentName) => (
                          <span key={agentName} className="msg-agent">
                            {agentName}
                          </span>
                        ))}
                      </div>
                    ) : null}

                    <MarkdownMessage content={msg.content} />

                    {msg.actionsExecuted?.length ? (
                      <div className="msg-trace">
                        <span className="msg-trace-label">
                          <Zap size={13} /> Actions
                        </span>
                        {msg.actionsExecuted.map((act, idx) => (
                          <span key={`${act.ref_id}-${idx}`} className="msg-chip">
                            <code>{act.ref_id}</code>
                            <span>
                              {act.agent} · {act.summary}
                            </span>
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {msg.notificationsCreated?.length ? (
                      <div className="msg-trace">
                        <span className="msg-trace-label">
                          <Bell size={13} /> Notified
                        </span>
                        {msg.notificationsCreated.map((n, idx) => (
                          <span key={n.id || idx} className="msg-chip">
                            <span>
                              {n.title} →{' '}
                              {n.recipient_department
                                ? formatDepartmentName(n.recipient_department)
                                : `User ${n.recipient_user_id}`}
                            </span>
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {msg.sources?.length ? (
                      <div className="msg-trace">
                        <span className="msg-trace-label">
                          <BookOpen size={13} /> Sources
                        </span>
                        {msg.sources.map((src, idx) => (
                          <span key={`${src.source}-${idx}`} className="msg-chip">
                            <span>
                              {src.source} · {src.department}
                              {typeof src.score === 'number'
                                ? ` (${Math.round(src.score * 100)}%)`
                                : ''}
                            </span>
                          </span>
                        ))}
                      </div>
                    ) : null}

                    <div className="msg-actions">
                      <CopyButton text={msg.content} />
                    </div>
                  </div>
                </div>
              ),
            )}
            {sending ? (
              <div className="msg msg-bot">
                <span className="msg-avatar thinking" aria-hidden="true">
                  <Network size={14} />
                </span>
                <div className="msg-thinking">
                  <span className="typing-dots" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                  <span>Supervisor is working on it…</span>
                </div>
              </div>
            ) : null}
          </div>
        )}
      </div>

      <div className="chat-bottom">
        {error ? <div className="alert alert-error chat-error">{error}</div> : null}

        <form className="chat-composer" onSubmit={handleSend}>
          <textarea
            ref={inputRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSend(e);
              }
            }}
            placeholder="Message NexusAI…"
            aria-label="Message"
            disabled={sending}
          />
          <button
            type="submit"
            className="send-btn"
            disabled={sending || !input.trim()}
            aria-label="Send message"
          >
            <ArrowUp size={18} />
          </button>
        </form>

        {isEmpty && visiblePrompts.length ? (
          <div className="prompt-chips">
            {visiblePrompts.map((p) => {
              const Icon = iconFor(p.agent);
              return (
                <button
                  key={p.label}
                  type="button"
                  className="prompt-chip"
                  title={p.text}
                  onClick={() => handleSelectPrompt(p.text)}
                >
                  <Icon size={15} />
                  {p.label}
                </button>
              );
            })}
          </div>
        ) : null}

        <p className="chat-hint">To approve or change a record, name its ID (e.g. LR-0001).</p>
      </div>
    </div>
  );
}
