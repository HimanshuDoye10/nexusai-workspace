import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUp,
  ArrowUpRight,
  Bell,
  BookOpen,
  Bot,
  Check,
  Copy,
  Crown,
  Lock,
  Network,
  Shield,
  Trash2,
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
    <button type="button" className="icon-btn chat-copy" onClick={copy} aria-label="Copy reply">
      {copied ? <Check size={14} /> : <Copy size={14} />}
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

  useEffect(() => {
    const thread = threadRef.current;
    if (thread && (messages.length || sending)) thread.scrollTo({ top: thread.scrollHeight, behavior: 'smooth' });
  }, [messages, sending]);

  // Grow the composer with its content, including text filled in from a prompt.
  useEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    box.style.height = 'auto';
    box.style.height = `${Math.min(box.scrollHeight, 160)}px`;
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

  function handleClearChat() {
    setMessages([]);
    setError(null);
  }

  return (
    <div className="chat-page">
      <div className="agent-dock" aria-label="Agents">
        {agents.map(({ id, name, icon: Icon, scope, locked }) => (
          <button
            key={id}
            type="button"
            className={`agent-card ${agentId === id ? 'active' : ''}`}
            aria-pressed={agentId === id}
            disabled={locked}
            onClick={() => setAgentId(id)}
          >
            <span className="agent-orb">
              <Icon size={16} />
            </span>
            <span className="agent-card-text">
              <strong>{name}</strong>
              <small>{scope}</small>
            </span>
          </button>
        ))}
      </div>

      <section className="card chat-shell">
        <div className="chat-head">
          <span className="chat-scope">
            <span className="live-dot" />
            {user.username} · {user.role} · {formatDepartmentName(user.department)}
          </span>
          {messages.length > 0 ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={handleClearChat}
              disabled={sending}
            >
              <Trash2 size={14} /> Clear
            </button>
          ) : null}
        </div>

        <div className="chat-thread" ref={threadRef} aria-live="polite">
          {messages.length === 0 && !sending ? (
            <div className="chat-hero">
              <div className="hero-orb" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <h2>How can I help, {user.full_name?.split(' ')[0] || user.username}?</h2>
              <p className="muted">Pick a starting point or type your own request.</p>
              <div className="prompt-grid">
                {visiblePrompts.map((p) => {
                  const Icon = iconFor(p.agent);
                  return (
                    <button
                      key={p.label}
                      type="button"
                      className="prompt-card"
                      onClick={() => handleSelectPrompt(p.text)}
                    >
                      <span className="prompt-card-top">
                        <Icon size={16} />
                        <ArrowUpRight size={15} className="prompt-arrow" />
                      </span>
                      <strong>{p.label}</strong>
                      <small>{p.text}</small>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`chat-bubble-row ${msg.role === 'user' ? 'chat-row-user' : 'chat-row-bot'}`}
              >
                {msg.role === 'user' ? null : (
                  <span className="agent-orb chat-avatar" aria-hidden="true">
                    <Network size={15} />
                  </span>
                )}
                <article
                  className={`chat-bubble ${msg.role === 'user' ? 'chat-user' : 'chat-bot'}`}
                >
                  <div className="chat-bubble-meta">
                    <strong>{msg.role === 'user' ? user.username : 'NexusAI Workflow'}</strong>
                    {msg.agentsInvolved?.length ? (
                      <div className="row-gap">
                        {msg.agentsInvolved.map((agentName) => (
                          <span key={agentName} className="agent-pill">
                            <Bot size={11} /> {agentName}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {msg.role === 'user' ? null : <CopyButton text={msg.content} />}
                  </div>

                  {msg.role === 'user' ? (
                    <p className="chat-text">{msg.content}</p>
                  ) : (
                    <MarkdownMessage content={msg.content} />
                  )}

                  {msg.actionsExecuted?.length ? (
                    <div className="chat-trace-block">
                      <div className="chat-trace-title">
                        <Zap size={13} /> Executed Actions ({msg.actionsExecuted.length})
                      </div>
                      <div className="chat-trace-items">
                        {msg.actionsExecuted.map((act, idx) => (
                          <div key={`${act.ref_id}-${idx}`} className="chat-action-pill">
                            <code className="task-code">{act.ref_id}</code>
                            <span>
                              <strong>{act.agent}</strong> · {act.summary}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {msg.notificationsCreated?.length ? (
                    <div className="chat-trace-block">
                      <div className="chat-trace-title">
                        <Bell size={13} /> Notifications Sent ({msg.notificationsCreated.length})
                      </div>
                      <div className="chat-trace-items">
                        {msg.notificationsCreated.map((n, idx) => (
                          <div key={n.id || idx} className="chat-notif-item">
                            <strong>{n.title}</strong> →{' '}
                            {n.recipient_department
                              ? `Dept: ${formatDepartmentName(n.recipient_department)}`
                              : `User: ${n.recipient_user_id}`}
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {msg.sources?.length ? (
                    <div className="chat-trace-block">
                      <div className="chat-trace-title">
                        <BookOpen size={13} /> KB Sources Cited ({msg.sources.length})
                      </div>
                      <div className="chat-sources-row">
                        {msg.sources.map((src, idx) => (
                          <span key={`${src.source}-${idx}`} className="tier-pill">
                            {src.source} · {src.department}
                            {typeof src.score === 'number'
                              ? ` (${Math.round(src.score * 100)}%)`
                              : ''}
                          </span>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </article>
              </div>
            ))
          )}
          {sending ? (
            <div className="chat-bubble-row chat-row-bot">
              <span className="agent-orb chat-avatar thinking" aria-hidden="true">
                <Network size={15} />
              </span>
              <div className="chat-bubble chat-bot chat-thinking">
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

        {error ? <div className="alert alert-error">{error}</div> : null}

        {messages.length > 0 ? (
          <div className="chat-prompts-row">
            {visiblePrompts.map((p) => (
              <button
                key={p.label}
                type="button"
                className="prompt-chip"
                onClick={() => handleSelectPrompt(p.text)}
                disabled={sending}
              >
                {p.label}
              </button>
            ))}
          </div>
        ) : null}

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
        <p className="chat-hint">
          Enter to send · Shift+Enter for a new line · To approve or change a record, name its ID
          (e.g. LR-0001)
        </p>
      </section>
    </div>
  );
}
