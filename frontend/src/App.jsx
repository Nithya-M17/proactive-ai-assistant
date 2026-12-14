
import { useState } from "react";
import {
  Bot, Send, Mail, CheckSquare, Clock,
  Bell, Plus, Menu, Settings, Sparkles,
  MessageSquare, CalendarDays
} from "lucide-react";
import "./App.css";

function App() {
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Hello! I'm your personal AI assistant. I can help you manage emails, track deadlines and stay on top of important tasks. How can I help you today?"
    }
  ]);

  const [tasks] = useState([
    { title: "Review project assignment", date: "Today", done: false },
    { title: "Reply to pending emails", date: "Tomorrow", done: false },
    { title: "Prepare meeting notes", date: "Dec 16", done: true }
  ]);

  const sendMessage = async () => {
    if (!message.trim()) return;

    const userMessage = message;
    setMessages(prev => [...prev, { role: "user", text: userMessage }]);
    setMessage("");

    try {
      const response = await fetch("http://127.0.0.1:8000/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: userMessage })
      });

      const data = await response.json();

      setMessages(prev => [
        ...prev,
        { role: "assistant", text: data.reply || "I couldn't process that request." }
      ]);
    } catch {
      setMessages(prev => [
        ...prev,
        { role: "assistant", text: "Unable to connect to the backend. Please try again." }
      ]);
    }
  };

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon"><Bot size={25}/></div>
          <div>
            <h2>Proactive AI</h2>
            <span>PERSONAL ASSISTANT</span>
          </div>
        </div>

        <button className="new-chat">
          <Plus size={18}/> New conversation
        </button>

        <p className="nav-label">WORKSPACE</p>

        <div className="nav-item active"><MessageSquare size={18}/> AI Assistant</div>
        <div className="nav-item"><Mail size={18}/> Emails</div>
        <div className="nav-item"><CheckSquare size={18}/> My Tasks</div>
        <div className="nav-item"><CalendarDays size={18}/> Schedule</div>

        <div className="sidebar-bottom">
          <div className="profile">
            <div className="avatar">N</div>
            <div><strong>My Workspace</strong><span>Personal account</span></div>
            <Settings size={17}/>
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <span className="breadcrumb">Workspace /</span>
            <strong> AI Assistant</strong>
          </div>
          <div className="top-actions">
            <span className="online"><i/> Assistant online</span>
            <Bell size={20}/>
          </div>
        </header>

        <section className="content">
          <div className="welcome">
            <div className="welcome-icon"><Sparkles size={26}/></div>
            <p className="eyebrow">YOUR PERSONAL WORKSPACE</p>
            <h1>Your day, <span>under control.</span></h1>
            <p>I'm here to help you stay organized, manage your emails and never miss an important deadline.</p>
          </div>

          <div className="stats">
            <div className="stat-card">
              <div className="stat-icon purple"><Mail/></div>
              <span>EMAILS MONITORED</span>
              <h2>0</h2>
              <small>Connect Gmail to begin</small>
            </div>
            <div className="stat-card">
              <div className="stat-icon blue"><CheckSquare/></div>
              <span>PENDING TASKS</span>
              <h2>{tasks.filter(t => !t.done).length}</h2>
              <small>Tasks to complete</small>
            </div>
            <div className="stat-card">
              <div className="stat-icon orange"><Clock/></div>
              <span>UPCOMING DEADLINES</span>
              <h2>2</h2>
              <small>Stay ahead of time</small>
            </div>
          </div>

          <div className="workspace">
            <section className="chat-panel">
              <div className="panel-header">
                <div><Bot size={20}/><strong>Assistant chat</strong></div>
                <span>AI POWERED</span>
              </div>

              <div className="chat-messages">
                {messages.map((msg, index) => (
                  <div key={index} className={`message ${msg.role}`}>
                    <div className="message-avatar">
                      {msg.role === "assistant" ? <Bot size={17}/> : "N"}
                    </div>
                    <div className="message-content">
                      <strong>{msg.role === "assistant" ? "Assistant" : "You"}</strong>
                      <p>{msg.text}</p>
                    </div>
                  </div>
                ))}
              </div>

              <div className="chat-input">
                <input
                  value={message}
                  onChange={e => setMessage(e.target.value)}
                  onKeyDown={e => e.key === "Enter" && sendMessage()}
                  placeholder="Ask me about your emails, tasks or deadlines..."
                />
                <button onClick={sendMessage}><Send size={18}/></button>
              </div>
              <small className="input-note">Your personal AI workspace · Always in control</small>
            </section>

            <aside className="tasks-panel">
              <div className="tasks-heading">
                <div><CheckSquare size={19}/><strong>My tasks</strong></div>
                <button>View all</button>
              </div>

              {tasks.map((task, index) => (
                <div className="task" key={index}>
                  <div className={`task-check ${task.done ? "completed" : ""}`}>
                    {task.done && "✓"}
                  </div>
                  <div><strong className={task.done ? "done" : ""}>{task.title}</strong>
                    <span>{task.date}</span>
                  </div>
                </div>
              ))}

              <div className="reminder">
                <Bell size={19}/>
                <div><strong>Stay on top of things</strong>
                  <p>Your assistant will notify you about important deadlines.</p>
                </div>
              </div>
            </aside>
          </div>
        </section>
      </main>
    </div>
  );
}

export default App;
