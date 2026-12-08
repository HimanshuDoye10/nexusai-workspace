import { useMemo, useRef, useState } from 'react';
import {
  Bell,
  BookOpen,
  Bot,
  Crown,
  Lock,
  MessageSquare,
  Send,
  Shield,
  Sparkles,
  Trash2,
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
      label: 'Check leave policy & balance',
      text: 'What is our casual and sick leave policy, and how many leave days do I have available?',
    },
    {
      label: 'Request 3 days leave',
      text: `I need 3 days casual leave from ${tomorrow} to ${endDay} for personal travel.`,
    },
    {
      label: 'Open IT ticket',
      text: 'Please create a P2 IT ticket for VPN client certificate renewal on my laptop.',
    },
    {
      label: 'Submit expense claim',
      text: 'Submit a $245.50 travel expense claim in USD for client onsite flight.',
    },
    {
      label: 'Report support bug + refund',
      text: 'Create a P1 customer support ticket for Globex 502 PDF crash and escalate the bug to TechAgent and $499 duplicate charge refund to FinanceAgent.',
    },
  ];

  if (isAdmin || user.role === 'manager') {
    prompts.push({
      label: 'Check department budget',
      text: `Check the remaining budget for the ${user.department || 'sales'} department.`,
    });
  }

  if (isAdmin) {
    prompts.push({
      label: 'Company KPIs & onboarding',
      text: 'Give me a company KPI summary across tickets, expenses, and pending onboarding approvals.',
    });
  }

  return prompts;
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
  const inputRef = useRef(null);

  const quickPrompts = useMemo(() => buildQuickPrompts(user, isAdmin), [user, isAdmin]);
  const isHrManager = user.role === 'manager' && user.department === 'hr';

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
    <div className="stack-lg">
      <section className="card chat-roster-bar">
        <div className="chat-roster-head">
          <div>
            <h3 className="section-title">
              <Sparkles size={16} /> Active Agent Workflow (POST /query)
            </h3>
            <p className="muted">
              Scoped to <strong>{user.username}</strong> ({user.role} ·{' '}
              {formatDepartmentName(user.department)})
            </p>
          </div>
          {messages.length > 0 ? (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={handleClearChat}
              disabled={sending}
            >
              <Trash2 size={14} /> Clear Thread
            </button>
          ) : null}
        </div>

        <div className="agent-roster-pills">
          <span className="agent-pill">
            <Bot size={13} /> SupervisorAgent · Router
          </span>
          <span className="agent-pill">
            <Shield size={13} /> HRAgent ·{' '}
            {isAdmin || isHrManager
              ? 'Full HR'
              : user.role === 'manager'
                ? 'Self + Team Approvals'
                : 'Self-Service'}
          </span>
          <span className="agent-pill">
            <Bot size={13} /> TechAgent ·{' '}
            {isAdmin || (user.role === 'manager' && user.department === 'technology')
              ? 'Full IT / Onboarding'
              : 'IT & Incidents'}
          </span>
          <span className="agent-pill">
            <Bot size={13} /> FinanceAgent ·{' '}
            {isAdmin || (user.role === 'manager' && user.department === 'finance')
              ? isAdmin
                ? 'All + >$2,500'
                : 'Approvals ≤$2,500'
              : user.role === 'manager'
                ? 'Claims + Budget'
                : 'Expense Claims'}
          </span>
          <span className="agent-pill">
            <Bot size={13} /> SupportAgent ·{' '}
            {isAdmin || (user.role === 'manager' && user.department === 'support')
              ? 'Full Support Queue'
              : 'Tickets & Escalations'}
          </span>
          {isAdmin ? (
            <span className="agent-pill agent-pill-exec">
              <Crown size={13} /> ExecutiveAdminAgent · Active
            </span>
          ) : (
            <span className="access-tag access-limited">
              <Lock size={11} /> ExecutiveAdminAgent (CEO/CTO Only)
            </span>
          )}
        </div>
      </section>

      <section className="card chat-shell">
        <div className="chat-prompts-row">
          <span className="muted chat-prompts-label">Try a prompt:</span>
          {quickPrompts.map((p) => (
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

        <div className="chat-thread">
          {messages.length === 0 ? (
            <div className="empty-state chat-empty">
              <MessageSquare size={26} className="muted" />
              <strong>Ask the Multi-Agent Assistant</strong>
              <p className="muted">
                Request leave, inspect policy rules, check balances, or run role-authorized manager
                and executive workflows. Consequential actions require naming target IDs (e.g.
                <code> LR-0001</code>) directly in your message.
              </p>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`chat-bubble-row ${msg.role === 'user' ? 'chat-row-user' : 'chat-row-bot'}`}
              >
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
              <div className="chat-bubble chat-bot chat-thinking">
                <Bot size={15} className="spin" />
                <span>SupervisorAgent is orchestrating tool calls...</span>
              </div>
            </div>
          ) : null}
        </div>

        {error ? <div className="alert alert-error">{error}</div> : null}

        <form className="chat-composer" onSubmit={handleSend}>
          <textarea
            ref={inputRef}
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSend(e);
              }
            }}
            placeholder="Message NexusAI agents (Enter to send, Shift+Enter for new line)..."
            disabled={sending}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={sending || !input.trim()}
          >
            <Send size={15} />
            {sending ? 'Running...' : 'Send'}
          </button>
        </form>
      </section>
    </div>
  );
}
