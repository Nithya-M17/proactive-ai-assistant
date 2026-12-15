import json
import os
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient

from backend import main


@asynccontextmanager
async def fake_mcp_session():
    yield object()


def fake_groq_client(content):
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=None)
            )
        ]
    )
    return client


class AssistantApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_db_path = os.environ.get("ASSISTANT_DB_PATH")
        os.environ["ASSISTANT_DB_PATH"] = str(
            Path(self.temp_dir.name) / "assistant.sqlite3"
        )
        self.client = TestClient(main.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        if self.old_db_path is None:
            os.environ.pop("ASSISTANT_DB_PATH", None)
        else:
            os.environ["ASSISTANT_DB_PATH"] = self.old_db_path
        self.temp_dir.cleanup()

    def test_analysis_endpoint_persists_summary_and_extracted_tasks(self):
        email = {
            "id": "mail-1",
            "from": "Ada <ada@example.com>",
            "subject": "Proposal",
            "body": "Please review the proposal by 2026-12-20.",
        }
        analysis = {
            "summary": "Ada needs a proposal review.",
            "tasks": [
                {
                    "email_id": "mail-1",
                    "title": "Review the proposal",
                    "due_date": "2026-12-20",
                    "priority": "high",
                }
            ],
        }
        with (
            patch("backend.main._require_gmail_connection"),
            patch("backend.main._groq_client", return_value=fake_groq_client(json.dumps(analysis))),
            patch("backend.main.gmail_mcp_session", return_value=fake_mcp_session()),
            patch(
                "backend.main._call_mcp_tool",
                new=AsyncMock(side_effect=[[{"id": "mail-1"}], email]),
            ),
        ):
            response = self.client.post("/gmail/analyze", json={"limit": 1})

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["summary"], analysis["summary"])
        self.assertEqual(payload["emails_analyzed"], 1)
        self.assertEqual(payload["tasks"][0]["title"], "Review the proposal")
        self.assertEqual(payload["tasks"][0]["due_date"], "2026-12-20")
        self.assertEqual(payload["tasks"][0]["priority"], "high")
        self.assertEqual(self.client.get("/tasks").json()["tasks"], payload["tasks"])
        self.assertEqual(
            self.client.get("/gmail/summary").json()["summary"], analysis["summary"]
        )

    def test_chat_route_keeps_user_and_assistant_history(self):
        with (
            patch("backend.main._gmail_connected", return_value=False),
            patch(
                "backend.main._groq_client",
                return_value=fake_groq_client("Your next step is the proposal review."),
            ),
        ):
            response = self.client.post(
                "/chat",
                json={"message": "What should I do next?", "conversation_id": "demo"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        history = self.client.get("/conversation?conversation_id=demo").json()["messages"]
        self.assertEqual([item["role"] for item in history], ["user", "assistant"])
        self.assertEqual(history[1]["content"], "Your next step is the proposal review.")

    def test_draft_endpoint_returns_an_unsent_reply(self):
        email = {
            "id": "mail-2",
            "from_email": "ada@example.com",
            "reply_to": "team@example.com",
            "subject": "Updated plan",
            "body": "Can you review this plan?",
            "thread_id": "thread-2",
            "message_id": "<mail-2@example.com>",
        }
        with (
            patch("backend.main._require_gmail_connection"),
            patch(
                "backend.main._groq_client",
                return_value=fake_groq_client("Thanks, I will review it."),
            ),
            patch("backend.main.gmail_mcp_session", return_value=fake_mcp_session()),
            patch("backend.main._call_mcp_tool", new=AsyncMock(return_value=email)),
            patch("backend.main.get_gmail_service") as gmail_service,
        ):
            response = self.client.post("/gmail/drafts", json={"email_id": "mail-2"})

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["draft"], "Thanks, I will review it.")
        self.assertEqual(response.json()["recipient"], "team@example.com")
        gmail_service.assert_not_called()

    def test_send_endpoint_rejects_unapproved_request(self):
        with patch("backend.main.get_gmail_service") as gmail_service:
            response = self.client.post(
                "/gmail/send",
                json={
                    "approved": False,
                    "recipient": "ada@example.com",
                    "subject": "Re: Plan",
                    "body": "I will review it.",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Explicit user approval", response.json()["detail"])
        gmail_service.assert_not_called()


if __name__ == "__main__":
    unittest.main()
