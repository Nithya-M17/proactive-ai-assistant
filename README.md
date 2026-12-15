# Proactive Personal AI Assistant

A single-user React dashboard and FastAPI service that connects to Gmail, summarizes real messages, extracts action items, keeps chat history in SQLite, and prepares replies for explicit approval.

## Features

- Google OAuth connection for Gmail read and send scopes.
- A real Gmail MCP server (`backend.gmail_mcp_server`) with `list_recent_emails` and `read_email` tools. The FastAPI service and Groq chat agent call those tools through the MCP Python SDK over stdio.
- AI-generated email summaries and extracted tasks with due dates and priority, stored in SQLite.
- Persistent conversation history and on-demand Gmail context in the assistant chat.
- Reply drafting from a selected real email. A reply is sent only after the user edits/reviews it and explicitly checks the approval control; the API also rejects requests without `approved: true`.
- In-dashboard approaching-deadline reminders based on saved task due dates.
- Honest disconnected, loading, empty, and error states; no sample email or task data is shown as real.

## Architecture

```text
React/Vite dashboard
    │ HTTP (VITE_API_URL)
    ▼
FastAPI (backend/main.py) ── SQLite (messages, summaries, tasks)
    │ MCP Python client over stdio
    ▼
Gmail MCP server (backend/gmail_mcp_server.py)
    │ Gmail API + Google OAuth token
    ▼
Gmail

FastAPI ── Groq API (chat, summaries, tasks, reply drafts)
```

The OAuth token and SQLite database are local files in `backend/` by default and are ignored by Git. Never commit the Google OAuth client JSON or a token file.

## Requirements and setup

- Python 3.10 or later
- Node.js 20.19+ or 22.12+ (required by the installed Vite release)
- A Groq API key
- A Google Cloud OAuth client configured as a **Web application**, with Gmail API enabled

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GROQ_API_KEY` in `backend/.env`, and place the downloaded OAuth client JSON at `backend/credentials.json` (or set `GOOGLE_CREDENTIALS_FILE`). Do not share or commit either file.

For **local development only**, add `http://localhost:8000/auth/gmail/callback` to the Google OAuth client's authorized redirect URIs, keep `ENVIRONMENT=development`, and use the matching `GMAIL_REDIRECT_URI`. The app enables OAuthlib's HTTP exception only for this local development URL. OAuth state and the PKCE verifier are carried in short-lived, HTTP-only browser cookies and restored on callback. Callback failures log the processing stage, exception class, and a safe diagnostic category; authorization codes, state values, tokens, credentials, and raw exception text are not logged. Production must set `ENVIRONMENT=production` and configure HTTPS for both the public callback URL and `GMAIL_REDIRECT_URI`; insecure OAuth transport is explicitly removed.

Start the backend from the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Or, after activating the virtual environment in `backend/`:

```powershell
python -m uvicorn backend.main:app --reload
```

Connect Gmail using the dashboard's **Connect Gmail** button (or visit `http://localhost:8000/auth/gmail/login`). Google OAuth consent grants read access and send permission; no messages are sent during connection.

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

The API defaults to `http://localhost:8000`. Set `VITE_API_URL` before starting Vite if the backend uses another origin. The frontend is served at `http://localhost:5173` by default.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Groq API credential |
| `GROQ_MODEL` | Groq model name |
| `ENVIRONMENT` | `development` or `production`; controls the local-only OAuth HTTP exception |
| `GMAIL_REDIRECT_URI` | OAuth callback URL (HTTPS outside local development) |
| `FRONTEND_URL` | Dashboard URL used after OAuth callback |
| `CORS_ORIGINS` | Comma-separated allowed dashboard origins |
| `ASSISTANT_DB_PATH` | SQLite path; defaults to `backend/assistant.sqlite3` |
| `GOOGLE_CREDENTIALS_FILE` | Google OAuth client JSON path |
| `GOOGLE_TOKEN_FILE` | Local OAuth token path |
| `VITE_API_URL` | Optional frontend API origin |

`backend/.env.example` contains placeholders only. Copy it to `backend/.env` and use your own credentials.

## API

| Method and path | Description |
| --- | --- |
| `GET /health` | Backend health |
| `GET /auth/gmail/status` | Gmail connection status |
| `GET /auth/gmail/login` | Start Google OAuth |
| `GET /auth/gmail/callback` | OAuth callback |
| `GET /gmail/emails?limit=10` | List recent messages through Gmail MCP |
| `GET /gmail/emails/{email_id}` | Read a message through Gmail MCP |
| `POST /gmail/analyze` | Summarize recent messages and persist extracted tasks (`{"limit": 10}`) |
| `GET /gmail/summary` | Latest saved email summary |
| `GET /tasks` | List stored tasks |
| `PATCH /tasks/{task_id}` | Mark task `pending` or `done` |
| `GET /conversation?conversation_id=default` | Read saved chat history |
| `POST /chat` | Chat with saved context; the agent can call Gmail MCP tools |
| `POST /gmail/drafts` | Create an unsent reply draft (`{"email_id": "..."}`) |
| `POST /gmail/send` | Send a reply only with `approved: true` and a user confirmation |

The send endpoint never sends automatically. The frontend's separate approval control is required, and the backend independently validates the approval flag.

## Testing

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s backend -p "test_*.py"
cd frontend
npm run lint
npm run build
```

Backend health and disconnected Gmail status can be checked without OAuth at `GET /health` and `GET /auth/gmail/status`. Actual email retrieval, AI analysis, reply generation, and sending require configured external credentials and a successful Google consent flow.

## Known limitations

- This MVP is intended for one trusted local user. It does not provide production multi-user authentication, hosted token storage, or tenant isolation; add those before exposing the API publicly.
- Deadline alerts are displayed in the dashboard when it is open; there is no background push notification service.
- Google OAuth consent-screen testing mode may limit which accounts can connect. A granted `gmail.send` scope is needed for sending. The user must reconnect after changing scopes.
- Email body extraction reads plain-text MIME parts and truncates content to 20,000 characters for analysis.
