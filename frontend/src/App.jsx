import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle, Bell, Bot, CalendarClock, Check, CheckSquare, ChevronRight,
  Clock3, Inbox, LoaderCircle, Mail, MessageSquare, Plus, Send, Settings2,
  Sparkles, WandSparkles, X,
} from "lucide-react";
import "./App.css";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers,
    },
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(result.detail || `Request failed (${response.status})`);
  }
  return result;
}

function dueLabel(date) {
  if (!date) return "No deadline";
  const due = new Date(`${date}T12:00:00`);
  if (Number.isNaN(due.getTime())) return date;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const day = new Date(due);
  day.setHours(0, 0, 0, 0);
  const days = Math.round((day - today) / 86400000);
  if (days < 0) return `Overdue · ${Math.abs(days)}d`;
  if (days === 0) return "Due today";
  if (days === 1) return "Due tomorrow";
  return due.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function App() {
  const todayLabel = new Date().toLocaleDateString(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
  const [gmailConnected, setGmailConnected] = useState(false);
  const [emails, setEmails] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [summary, setSummary] = useState("");
  const [conversationId, setConversationId] = useState(
    () => localStorage.getItem("assistant-conversation") || "default",
  );
  const [messages, setMessages] = useState([]);
  const [message, setMessage] = useState("");
  const [selectedEmail, setSelectedEmail] = useState(null);
  const [draft, setDraft] = useState(null);
  const [approved, setApproved] = useState(false);
  const [loading, setLoading] = useState(true);
  const [emailLoading, setEmailLoading] = useState(false);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [chatLoading, setChatLoading] = useState(false);
  const [draftLoading, setDraftLoading] = useState(false);
  const [sendLoading, setSendLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let active = true;
    async function initialize() {
      setLoading(true);
      setError("");
      const results = await Promise.allSettled([
        api("/auth/gmail/status"),
        api("/tasks"),
        api("/gmail/summary"),
        api(`/conversation?conversation_id=${encodeURIComponent(conversationId)}`),
      ]);
      if (!active) return;
      const [statusResult, tasksResult, summaryResult, conversationResult] = results;
      if (statusResult.status === "fulfilled") {
        setGmailConnected(statusResult.value.connected);
        if (statusResult.value.connected) {
          try {
            const inbox = await api("/gmail/emails");
            if (active) setEmails(inbox.emails);
          } catch (requestError) {
            if (active) setError(requestError.message);
          }
        }
      } else {
        setError(statusResult.reason.message);
      }
      if (!active) return;
      if (tasksResult.status === "fulfilled") setTasks(tasksResult.value.tasks);
      else if (active) setError(tasksResult.reason.message);
      if (summaryResult.status === "fulfilled") setSummary(summaryResult.value.summary || "");
      if (conversationResult.status === "fulfilled") {
        setMessages(conversationResult.value.messages);
      } else if (active) setError(conversationResult.reason.message);
      if (active) setLoading(false);
    }
    initialize();
    return () => { active = false; };
  }, [conversationId]);

  const pendingTasks = useMemo(
    () => tasks.filter((task) => task.status === "pending"),
    [tasks],
  );
  const dueSoon = useMemo(() => {
    const now = new Date();
    now.setHours(0, 0, 0, 0);
    const cutoff = new Date(now);
    cutoff.setDate(cutoff.getDate() + 3);
    return pendingTasks.filter((task) => {
      if (!task.due_date) return false;
      const due = new Date(`${task.due_date}T12:00:00`);
      return !Number.isNaN(due.getTime()) && due <= cutoff;
    });
  }, [pendingTasks]);

  async function refreshEmails() {
    setEmailLoading(true);
    setError("");
    try {
      const result = await api("/gmail/emails");
      setEmails(result.emails);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setEmailLoading(false);
    }
  }

  async function analyzeEmails() {
    setAnalysisLoading(true);
    setError("");
    try {
      const result = await api("/gmail/analyze", {
        method: "POST",
        body: JSON.stringify({ limit: 10 }),
      });
      setSummary(result.summary);
      setTasks(result.tasks);
      setNotice(`Analyzed ${result.emails_analyzed} real email${result.emails_analyzed === 1 ? "" : "s"}.`);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setAnalysisLoading(false);
    }
  }

  async function sendMessage(event) {
    event.preventDefault();
    const text = message.trim();
    if (!text || chatLoading) return;
    setMessage("");
    setError("");
    setMessages((current) => [...current, { role: "user", content: text }]);
    setChatLoading(true);
    try {
      const result = await api("/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, conversation_id: conversationId }),
      });
      setMessages((current) => [
        ...current,
        { role: "assistant", content: result.reply },
      ]);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setChatLoading(false);
    }
  }

  function startNewConversation() {
    const nextId = crypto.randomUUID();
    localStorage.setItem("assistant-conversation", nextId);
    setMessages([]);
    setConversationId(nextId);
    setError("");
  }

  async function toggleTask(task) {
    try {
      const result = await api(`/tasks/${task.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: task.status === "done" ? "pending" : "done" }),
      });
      setTasks((current) => current.map((item) => item.id === task.id ? result.task : item));
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function createDraft(email) {
    setDraftLoading(true);
    setError("");
    try {
      const result = await api("/gmail/drafts", {
        method: "POST",
        body: JSON.stringify({ email_id: email.id }),
      });
      setSelectedEmail(result.email);
      setDraft(result);
      setApproved(false);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setDraftLoading(false);
    }
  }

  async function sendApprovedReply() {
    if (!draft || !approved || sendLoading) return;
    setSendLoading(true);
    setError("");
    try {
      await api("/gmail/send", {
        method: "POST",
        body: JSON.stringify({
          approved: true,
          recipient: draft.recipient,
          subject: draft.subject,
          body: draft.draft,
          thread_id: draft.thread_id,
          in_reply_to: draft.in_reply_to,
        }),
      });
      setDraft(null);
      setApproved(false);
      setNotice("Your approved reply was sent.");
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setSendLoading(false);
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" aria-label="Proactive AI home">
          <span className="brand-mark"><Sparkles size={20} /></span>
          <span><strong>daylight</strong><small>PERSONAL AI</small></span>
        </a>
        <div className="workspace-label">YOUR WORKSPACE</div>
        <nav className="side-nav" aria-label="Workspace">
          <a className="nav-link active" href="#assistant"><MessageSquare size={17} /> Assistant</a>
          <a className="nav-link" href="#inbox"><Inbox size={17} /> Inbox <span>{emails.length}</span></a>
          <a className="nav-link" href="#tasks"><CheckSquare size={17} /> My tasks <span>{pendingTasks.length}</span></a>
        </nav>
        <div className="sidebar-note">
          <div className="note-icon"><Bell size={16} /></div>
          <strong>A little more focus.</strong>
          <p>Important follow-ups and deadlines, all in one calm place.</p>
        </div>
        <div className="sidebar-profile">
          <div className="profile-avatar">N</div>
          <div><strong>My workspace</strong><span>Private and personal</span></div>
          <Settings2 size={16} />
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="crumb">Workspace <ChevronRight size={14} /> <strong>Overview</strong></div>
          <div className="topbar-right">
            <span className={`connection ${gmailConnected ? "connected" : ""}`}>
              <i /> {gmailConnected ? "Gmail connected" : "Gmail not connected"}
            </span>
            {!gmailConnected && (
              <a className="button button-primary connect-button" href={`${API_BASE}/auth/gmail/login`}>
                <Mail size={15} /> Connect Gmail
              </a>
            )}
          </div>
        </header>

        <div className="page">
          <section className="welcome-row">
            <div>
              <p className="eyebrow">YOUR DAY, IN FOCUS · {todayLabel}</p>
              <h1>A clearer day starts here<span>.</span></h1>
              <p className="welcome-copy">A thoughtful overview of what needs your attention.</p>
            </div>
            <div className="welcome-decoration"><CalendarClock size={23} /><span>Make room<br />for what matters</span></div>
          </section>

          {(error || notice) && (
            <div className={`feedback ${error ? "feedback-error" : "feedback-success"}`} role="status">
              {error ? <AlertCircle size={17} /> : <Check size={17} />}
              <span>{error || notice}</span>
              <button onClick={() => { setError(""); setNotice(""); }} aria-label="Dismiss message"><X size={15} /></button>
            </div>
          )}

          <section className="stats-grid" aria-label="Workspace summary">
            <article className="stat-card">
              <div className="stat-top"><span className="stat-icon lavender"><Mail size={17} /></span><span className="stat-label">IN YOUR INBOX</span></div>
              <strong className="stat-number">{gmailConnected ? emails.length : "—"}</strong>
              <span className="stat-caption">{gmailConnected ? "recent messages" : "Connect Gmail to get started"}</span>
            </article>
            <article className="stat-card">
              <div className="stat-top"><span className="stat-icon mint"><CheckSquare size={17} /></span><span className="stat-label">OPEN TASKS</span></div>
              <strong className="stat-number">{tasks.length ? pendingTasks.length : "0"}</strong>
              <span className="stat-caption">{pendingTasks.length === 1 ? "one thing at a time" : "on your list"}</span>
            </article>
            <article className="stat-card">
              <div className="stat-top"><span className="stat-icon peach"><Clock3 size={17} /></span><span className="stat-label">COMING UP</span></div>
              <strong className="stat-number">{dueSoon.length}</strong>
              <span className="stat-caption">due in the next 3 days</span>
            </article>
          </section>

          {dueSoon.length > 0 && (
            <div className="deadline-banner">
              <Bell size={17} />
              <span><strong>A gentle heads-up:</strong> {dueSoon.length} task{dueSoon.length === 1 ? "" : "s"} {dueSoon.length === 1 ? "is" : "are"} due soon — {dueSoon[0].title}.</span>
            </div>
          )}

          <div className="dashboard-grid">
            <section className="panel chat-panel" id="assistant">
              <div className="panel-heading">
                <div className="panel-title"><span className="title-icon lavender"><Bot size={17} /></span><div><h2>Your assistant</h2><p>Ask about your inbox or what's next</p></div></div>
                <button className="icon-button" onClick={startNewConversation} title="Start a new conversation" aria-label="Start a new conversation"><Plus size={17} /></button>
              </div>
              {summary && <div className="summary-box"><Sparkles size={16} /><div><strong>Inbox at a glance</strong><p>{summary}</p></div></div>}
              <div className="chat-log" aria-live="polite">
                {loading ? <div className="empty-state"><LoaderCircle className="spin" size={18} /> Loading your workspace…</div>
                  : messages.length === 0 ? <div className="empty-state"><div className="empty-symbol"><WandSparkles size={20} /></div><strong>What would you like to take care of?</strong><span>Ask about an email, a deadline, or your next step.</span></div>
                    : messages.map((item, index) => (
                      <div className={`chat-message ${item.role}`} key={`${index}-${item.role}`}>
                        <div className="chat-avatar">{item.role === "assistant" ? <Bot size={15} /> : "N"}</div>
                        <div><span className="speaker">{item.role === "assistant" ? "Daylight" : "You"}</span><p>{item.content}</p></div>
                      </div>
                    ))}
                {chatLoading && <div className="typing"><LoaderCircle className="spin" size={15} /> Thinking…</div>}
              </div>
              <form className="chat-form" onSubmit={sendMessage}>
                <input value={message} onChange={(event) => setMessage(event.target.value)} placeholder="Ask anything about your day…" aria-label="Message your assistant" disabled={chatLoading} />
                <button className="send-button" type="submit" disabled={!message.trim() || chatLoading} aria-label="Send message"><Send size={17} /></button>
              </form>
              <p className="privacy-note">Your inbox stays yours. Replies are never sent without your approval.</p>
            </section>

            <section className="panel tasks-panel" id="tasks">
              <div className="panel-heading">
                <div className="panel-title"><span className="title-icon mint"><CheckSquare size={17} /></span><div><h2>Your tasks</h2><p>Small steps, steady progress</p></div></div>
                {gmailConnected && <button className="text-button" onClick={analyzeEmails} disabled={analysisLoading}>{analysisLoading ? <LoaderCircle className="spin" size={14} /> : <Sparkles size={14} />} {analysisLoading ? "Reviewing" : "Find tasks"}</button>}
              </div>
              <div className="task-list">
                {loading ? <div className="empty-state compact"><LoaderCircle className="spin" size={17} /> Loading tasks…</div>
                  : tasks.length === 0 ? <div className="empty-state compact"><CheckSquare size={20} /><strong>No tasks yet</strong><span>{gmailConnected ? "Review your inbox to find action items." : "Connect Gmail and review messages to find action items."}</span></div>
                    : tasks.map((task) => (
                      <button className={`task-row ${task.status === "done" ? "task-done" : ""}`} key={task.id} onClick={() => toggleTask(task)}>
                        <span className={`task-check ${task.status === "done" ? "checked" : ""}`}>{task.status === "done" && <Check size={13} />}</span>
                        <span className="task-copy"><strong>{task.title}</strong><span><span className={`priority-dot ${task.priority}`} />{task.priority} priority <i>·</i> {dueLabel(task.due_date)}</span></span>
                        <ChevronRight className="task-chevron" size={15} />
                      </button>
                    ))}
              </div>
            </section>

            <section className="panel inbox-panel" id="inbox">
              <div className="panel-heading">
                <div className="panel-title"><span className="title-icon peach"><Inbox size={17} /></span><div><h2>Recent emails</h2><p>{gmailConnected ? "From your connected Gmail inbox" : "Connect to see your real messages"}</p></div></div>
                {gmailConnected && <button className="icon-button" onClick={refreshEmails} disabled={emailLoading} title="Refresh inbox" aria-label="Refresh inbox">{emailLoading ? <LoaderCircle className="spin" size={16} /> : <Inbox size={16} />}</button>}
              </div>
              {!gmailConnected ? <div className="empty-state inbox-empty"><Mail size={21} /><strong>Your inbox, in one place</strong><span>Connect Gmail to load real messages and get a helpful summary.</span><a className="button button-light" href={`${API_BASE}/auth/gmail/login`}>Connect Gmail</a></div>
                : emails.length === 0 ? <div className="empty-state inbox-empty"><Inbox size={21} /><strong>Your inbox is quiet</strong><span>No recent messages were returned by Gmail.</span></div>
                  : <div className="email-list">{emails.slice(0, 5).map((email) => (
                    <article className="email-row" key={email.id}>
                      <button className="email-open" onClick={() => setSelectedEmail(email)}>
                        <span className="email-avatar">{(email.from || "?").trim().charAt(0).toUpperCase()}</span>
                        <span className="email-copy"><strong>{email.from || "Unknown sender"}</strong><span>{email.subject}</span><small>{email.snippet}</small></span>
                      </button>
                      <button className="reply-button" onClick={() => createDraft(email)} disabled={draftLoading} title="Draft a reply" aria-label={`Draft a reply to ${email.subject}`}><WandSparkles size={15} /></button>
                    </article>
                  ))}</div>}
            </section>
          </div>
          <footer className="footer-note"><span>Made for a more considered day.</span><span>Connected to your data only with your permission.</span></footer>
        </div>
      </main>

      {(selectedEmail || draft) && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) { setSelectedEmail(null); setDraft(null); } }}>
          <section className="email-modal" role="dialog" aria-modal="true" aria-labelledby="email-modal-title">
            <header><div><span className="title-icon lavender"><Mail size={17} /></span><h2 id="email-modal-title">{draft ? "Review your reply" : "Email details"}</h2></div><button className="icon-button" onClick={() => { setSelectedEmail(null); setDraft(null); }} aria-label="Close"><X size={18} /></button></header>
            {draft ? <>
              <label>To<input value={draft.recipient} onChange={(event) => setDraft({ ...draft, recipient: event.target.value })} /></label>
              <label>Subject<input value={draft.subject} onChange={(event) => setDraft({ ...draft, subject: event.target.value })} /></label>
              <label>Reply<textarea rows={8} value={draft.draft} onChange={(event) => setDraft({ ...draft, draft: event.target.value })} /></label>
              <label className="approval"><input type="checkbox" checked={approved} onChange={(event) => setApproved(event.target.checked)} /><span><strong>I have reviewed this email and approve sending it.</strong><small>Nothing is sent until you check this box and press Send reply.</small></span></label>
              <div className="modal-actions"><button className="button button-light" onClick={() => { setDraft(null); setApproved(false); }}>Discard draft</button><button className="button button-primary" disabled={!approved || sendLoading} onClick={sendApprovedReply}>{sendLoading ? <LoaderCircle className="spin" size={15} /> : <Send size={15} />} {sendLoading ? "Sending…" : "Send reply"}</button></div>
            </> : selectedEmail && <>
              <div className="email-detail-meta"><strong>{selectedEmail.subject}</strong><span>{selectedEmail.from}</span><span>{selectedEmail.date}</span></div>
              <p className="email-body">{selectedEmail.body || selectedEmail.snippet || "No readable plain-text content was found."}</p>
              {!selectedEmail.body && <button className="button button-light" onClick={async () => { try { setSelectedEmail(await api(`/gmail/emails/${encodeURIComponent(selectedEmail.id)}`)); } catch (requestError) { setError(requestError.message); } }}>Load full message</button>}
              <div className="modal-actions"><button className="button button-primary" disabled={draftLoading} onClick={() => createDraft(selectedEmail)}>{draftLoading ? <LoaderCircle className="spin" size={15} /> : <WandSparkles size={15} />} Draft a reply</button></div>
            </>}
          </section>
        </div>
      )}
    </div>
  );
}

export default App;
