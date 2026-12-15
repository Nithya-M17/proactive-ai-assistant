import base64
import os
from email.utils import parseaddr
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

CREDENTIALS_FILE = Path(
    os.getenv("GOOGLE_CREDENTIALS_FILE", str(BASE_DIR / "credentials.json"))
)
TOKEN_FILE = Path(os.getenv("GOOGLE_TOKEN_FILE", str(BASE_DIR / "token.json")))
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]
REDIRECT_URI = os.getenv(
    "GMAIL_REDIRECT_URI", "http://localhost:8000/auth/gmail/callback"
)


def create_gmail_flow(
    state: str | None = None, code_verifier: str | None = None
) -> Flow:
    if not CREDENTIALS_FILE.is_file():
        raise FileNotFoundError(
            "Google OAuth credentials are missing. Add backend/credentials.json."
        )
    flow = Flow.from_client_secrets_file(
        str(CREDENTIALS_FILE),
        scopes=SCOPES,
        state=state,
        code_verifier=code_verifier,
        autogenerate_code_verifier=True,
    )
    flow.redirect_uri = REDIRECT_URI
    return flow


def _load_credentials() -> Credentials | None:
    if not TOKEN_FILE.is_file():
        return None
    credentials = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
    return credentials


def is_gmail_connected() -> bool:
    credentials = _load_credentials()
    return bool(
        credentials
        and credentials.valid
        and credentials.has_scopes(SCOPES)
    )


def get_gmail_service():
    credentials = _load_credentials()
    if not credentials or not credentials.valid or not credentials.has_scopes(SCOPES):
        raise HTTPException(
            status_code=401,
            detail="Gmail is not connected or needs renewed permissions. Visit /auth/gmail/login.",
        )
    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def _header_map(headers: list[dict]) -> dict[str, str]:
    return {header["name"].lower(): header["value"] for header in headers}


def _plain_text(payload: dict) -> str:
    chunks: list[str] = []
    stack = [payload]
    while stack:
        part = stack.pop()
        if part.get("mimeType") == "text/plain":
            data = part.get("body", {}).get("data")
            if data:
                try:
                    chunks.append(
                        base64.urlsafe_b64decode(data + "===").decode(
                            "utf-8", errors="replace"
                        )
                    )
                except (ValueError, UnicodeError):
                    continue
        stack.extend(reversed(part.get("parts", [])))
    return "\n".join(chunks).strip()[:20000]


def get_recent_emails(limit: int = 10) -> list[dict]:
    if not 1 <= limit <= 25:
        raise ValueError("Email limit must be between 1 and 25.")
    service = get_gmail_service()
    response = (
        service.users()
        .messages()
        .list(userId="me", maxResults=limit, q="in:inbox")
        .execute()
    )
    emails = []
    for item in response.get("messages", []):
        details = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=item["id"],
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            )
            .execute()
        )
        headers = _header_map(details.get("payload", {}).get("headers", []))
        sender_name, sender_email = parseaddr(headers.get("from", ""))
        emails.append(
            {
                "id": item["id"],
                "from": headers.get("from", ""),
                "from_email": sender_email,
                "subject": headers.get("subject", "(No subject)"),
                "date": headers.get("date", ""),
                "snippet": details.get("snippet", ""),
            }
        )
    return emails


def read_email(email_id: str) -> dict:
    service = get_gmail_service()
    details = (
        service.users()
        .messages()
        .get(userId="me", id=email_id, format="full")
        .execute()
    )
    payload = details.get("payload", {})
    headers = _header_map(payload.get("headers", []))
    _, sender_email = parseaddr(headers.get("from", ""))
    _, reply_to = parseaddr(headers.get("reply-to", headers.get("from", "")))
    return {
        "id": details["id"],
        "thread_id": details.get("threadId"),
        "message_id": headers.get("message-id"),
        "from": headers.get("from", ""),
        "from_email": sender_email,
        "reply_to": reply_to,
        "subject": headers.get("subject", "(No subject)"),
        "date": headers.get("date", ""),
        "snippet": details.get("snippet", ""),
        "body": _plain_text(payload),
    }
