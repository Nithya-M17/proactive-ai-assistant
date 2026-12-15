import json
import os
import tempfile
import unittest
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

from fastapi.testclient import TestClient

from backend import main


@asynccontextmanager
async def fake_mcp_session(session=None):
    yield session or object()


class FakeMcpSession:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return self.results.pop(0)

    async def list_tools(self):
        return SimpleNamespace(
            tools=[
                SimpleNamespace(
                    name="list_recent_emails",
                    description="List recent Gmail messages",
                    inputSchema={"type": "object", "properties": {"limit": {"type": "integer"}}},
                ),
                SimpleNamespace(
                    name="read_email",
                    description="Read a Gmail message",
                    inputSchema={"type": "object", "properties": {"email_id": {"type": "string"}}},
                ),
            ]
        )


def mcp_text_result(*payloads):
    return SimpleNamespace(
        isError=False,
        content=[
            SimpleNamespace(text=json.dumps(payload))
            for payload in payloads
        ],
    )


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


def fake_chat_response(content=None, tool_calls=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls)
            )
        ]
    )


def fake_tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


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
        first_email = {
            "id": "mail-1",
            "from": "Ada <ada@example.com>",
            "subject": "Proposal",
            "body": "Please review the proposal by 2026-12-20.",
        }
        second_email = {
            "id": "mail-2",
            "from": "Lee <lee@example.com>",
            "subject": "Schedule",
            "body": "The meeting is next Tuesday.",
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
        mcp_session = FakeMcpSession(
            mcp_text_result({"id": "mail-1"}, {"id": "mail-2"}),
            mcp_text_result(first_email),
            mcp_text_result(second_email),
        )
        with (
            patch("backend.main._require_gmail_connection"),
            patch("backend.main._groq_client", return_value=fake_groq_client(json.dumps(analysis))),
            patch(
                "backend.main.gmail_mcp_session",
                return_value=fake_mcp_session(mcp_session),
            ),
        ):
            response = self.client.post("/gmail/analyze", json={"limit": 2})

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["summary"], analysis["summary"])
        self.assertEqual(payload["emails_analyzed"], 2)
        self.assertEqual(payload["tasks"][0]["title"], "Review the proposal")
        self.assertEqual(payload["tasks"][0]["due_date"], "2026-12-20")
        self.assertEqual(payload["tasks"][0]["priority"], "high")
        self.assertEqual(self.client.get("/tasks").json()["tasks"], payload["tasks"])
        self.assertEqual(
            self.client.get("/gmail/summary").json()["summary"], analysis["summary"]
        )

    def test_email_list_endpoint_decodes_multiple_mcp_content_blocks(self):
        emails = [
            {"id": "mail-1", "subject": "First"},
            {"id": "mail-2", "subject": "Second"},
            {"id": "mail-3", "subject": "Third"},
        ]
        session = FakeMcpSession(mcp_text_result(*emails))
        with (
            patch("backend.main._require_gmail_connection"),
            patch(
                "backend.main.gmail_mcp_session",
                return_value=fake_mcp_session(session),
            ),
        ):
            response = self.client.get("/gmail/emails")

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["count"], 3)
        self.assertEqual(payload["emails"], emails)
        self.assertTrue(all(isinstance(email, dict) for email in payload["emails"]))
        self.assertEqual(session.calls[0][0], "list_recent_emails")

    def test_email_list_endpoint_handles_single_array_or_empty_mcp_result(self):
        email = {"id": "mail-1"}
        test_cases = [
            (mcp_text_result([email]), [email]),
            (mcp_text_result([json.dumps(email)]), [email]),
            (mcp_text_result(email), [email]),
            (SimpleNamespace(isError=False, content=[]), []),
        ]
        for result, expected in test_cases:
            with self.subTest(expected=expected):
                with (
                    patch("backend.main._require_gmail_connection"),
                    patch(
                        "backend.main.gmail_mcp_session",
                        return_value=fake_mcp_session(FakeMcpSession(result)),
                    ),
                ):
                    response = self.client.get("/gmail/emails")

                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json(), {
                    "count": len(expected),
                    "emails": expected,
                })

    def test_email_detail_endpoint_returns_a_dictionary(self):
        email = {"id": "mail-1", "subject": "Proposal", "body": "Review by Friday."}
        session = FakeMcpSession(mcp_text_result(email))
        with (
            patch("backend.main._require_gmail_connection"),
            patch(
                "backend.main.gmail_mcp_session",
                return_value=fake_mcp_session(session),
            ),
        ):
            response = self.client.get("/gmail/emails/mail-1")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), email)
        self.assertIsInstance(response.json(), dict)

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

    def test_simple_chat_does_not_check_or_call_gmail_tools(self):
        client = fake_groq_client("2 + 2 = 4.")
        with (
            patch("backend.main._gmail_connected") as gmail_connected,
            patch("backend.main._groq_client", return_value=client),
            patch("backend.main.gmail_mcp_session") as mcp_session,
            patch("backend.main.get_tasks") as saved_tasks,
            patch("backend.main.get_latest_summary") as saved_summary,
        ):
            response = self.client.post(
                "/chat",
                json={"message": "What is 2 + 2?", "conversation_id": "simple"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["reply"], "2 + 2 = 4.")
        gmail_connected.assert_not_called()
        mcp_session.assert_not_called()
        saved_tasks.assert_not_called()
        saved_summary.assert_not_called()
        self.assertNotIn("tools", client.chat.completions.create.call_args.kwargs)

    def test_chat_uses_saved_tasks_and_gmail_summary_for_today_priorities(self):
        summary = "A client needs the signed agreement; a roadmap review is also pending."
        tasks = [
            {
                "email_id": "mail-contract",
                "title": "Send the signed agreement",
                "due_date": "2026-12-16",
                "priority": "high",
            },
            {
                "email_id": "mail-roadmap",
                "title": "Review the product roadmap",
                "due_date": None,
                "priority": "medium",
            },
        ]
        main.save_analysis(summary, tasks)
        client = fake_groq_client(
            'The top task is "Send the signed agreement" '
            "(high priority, due 2026-12-16)."
        )
        with (
            patch("backend.main._gmail_connected") as gmail_connected,
            patch("backend.main._groq_client", return_value=client),
            patch("backend.main.gmail_mcp_session") as mcp_session,
        ):
            response = self.client.post(
                "/chat",
                json={
                    "message": "What are the most important things I need to do today?",
                    "conversation_id": "today-priorities",
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Send the signed agreement", response.json()["reply"])
        self.assertIn("2026-12-16", response.json()["reply"])
        messages = client.chat.completions.create.call_args.kwargs["messages"]
        system_prompt = messages[0]["content"]
        context_message = messages[1]["content"]
        context = json.loads(
            context_message.split("Saved personal data for reference only ", 1)[1]
            .split(": ", 1)[1]
        )
        self.assertEqual(context["latest_gmail_summary"], summary)
        self.assertEqual(
            context["saved_tasks"],
            [
                {
                    "title": "Send the signed agreement",
                    "priority": "high",
                    "due_date": "2026-12-16",
                    "status": "pending",
                },
                {
                    "title": "Review the product roadmap",
                    "priority": "medium",
                    "due_date": None,
                    "status": "pending",
                },
            ],
        )
        self.assertEqual(context["today"], date.today().isoformat())
        self.assertIn("Never invent a task or deadline", system_prompt)
        self.assertEqual(messages[1]["role"], "user")
        self.assertEqual(
            messages[2]["content"],
            "What are the most important things I need to do today?",
        )
        gmail_connected.assert_not_called()
        mcp_session.assert_not_called()

    def test_chat_reuses_repeated_tool_result_and_finishes(self):
        client = Mock()
        tool_call = fake_tool_call(
            "call-1", "list_recent_emails", {"limit": 1}
        )
        client.chat.completions.create.side_effect = [
            fake_chat_response(tool_calls=[tool_call]),
            fake_chat_response(tool_calls=[fake_tool_call(
                "call-2", "list_recent_emails", {"limit": 1}
            )]),
            fake_chat_response(content="You have one recent email."),
        ]
        session = FakeMcpSession(
            mcp_text_result({"id": "mail-1", "subject": "Update"})
        )
        with (
            patch("backend.main._gmail_connected", return_value=True),
            patch("backend.main._groq_client", return_value=client),
            patch(
                "backend.main.gmail_mcp_session",
                return_value=fake_mcp_session(session),
            ),
        ):
            response = self.client.post(
                "/chat",
                json={
                    "message": "Show my latest emails",
                    "conversation_id": "repeat-tool",
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["reply"], "You have one recent email.")
        self.assertEqual(len(session.calls), 1)
        self.assertNotIn(
            "tools", client.chat.completions.create.call_args_list[-1].kwargs
        )

    def test_chat_tool_limit_returns_a_final_answer_without_failing(self):
        client = Mock()
        client.chat.completions.create.side_effect = [
            fake_chat_response(
                tool_calls=[
                    fake_tool_call("call-1", "list_recent_emails", {"limit": 2})
                ]
            ),
            fake_chat_response(
                tool_calls=[
                    fake_tool_call("call-2", "read_email", {"email_id": "mail-1"})
                ]
            ),
            fake_chat_response(
                tool_calls=[
                    fake_tool_call("call-3", "read_email", {"email_id": "mail-2"})
                ]
            ),
            fake_chat_response(content="I found two recent messages."),
        ]
        session = FakeMcpSession(
            mcp_text_result({"id": "mail-1"}, {"id": "mail-2"}),
            mcp_text_result({"id": "mail-1", "subject": "First"}),
            mcp_text_result({"id": "mail-2", "subject": "Second"}),
        )
        with (
            patch("backend.main._gmail_connected", return_value=True),
            patch("backend.main._groq_client", return_value=client),
            patch(
                "backend.main.gmail_mcp_session",
                return_value=fake_mcp_session(session),
            ),
        ):
            response = self.client.post(
                "/chat",
                json={
                    "message": "Show my latest emails and read both messages",
                    "conversation_id": "limited-tools",
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["reply"], "I found two recent messages.")
        self.assertEqual(len(session.calls), main.GMAIL_CHAT_TOOL_LIMIT)
        self.assertEqual(client.chat.completions.create.call_count, 4)
        self.assertNotIn(
            "tools", client.chat.completions.create.call_args_list[-1].kwargs
        )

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

    def test_oauth_callback_uses_configured_redirect_and_matching_state(self):
        login_flow = Mock()
        login_flow.code_verifier = "test-code-verifier"
        login_flow.authorization_url.return_value = (
            "https://accounts.google.test/oauth?state=test-state",
            "test-state",
        )
        callback_flow = Mock()
        callback_flow.credentials.to_json.return_value = '{"test_token":"placeholder"}'
        token_path = Path(self.temp_dir.name) / "token.json"
        with (
            patch("backend.main.REDIRECT_URI", "http://testserver/auth/gmail/callback"),
            patch("backend.main.TOKEN_FILE", token_path),
            patch(
                "backend.main.create_gmail_flow",
                side_effect=[login_flow, callback_flow],
            ) as create_flow,
        ):
            login_response = self.client.get(
                "/auth/gmail/login", follow_redirects=False
            )
            self.assertEqual(login_response.status_code, 307)
            self.assertEqual(
                self.client.cookies.get("gmail_oauth_code_verifier"),
                "test-code-verifier",
            )
            response = self.client.get(
                "/auth/gmail/callback?state=test-state&code=test-code",
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 307)
        login_flow.authorization_url.assert_called_once_with(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
        )
        create_flow.assert_has_calls(
            [call(), call(state="test-state", code_verifier="test-code-verifier")]
        )
        callback_flow.fetch_token.assert_called_once_with(
            authorization_response=(
                "http://testserver/auth/gmail/callback?"
                "state=test-state&code=test-code"
            )
        )
        set_cookies = "\n".join(response.headers.get_list("set-cookie"))
        self.assertIn("gmail_oauth_code_verifier", set_cookies)
        self.assertTrue(token_path.is_file())

    def test_oauth_failure_logs_type_without_sensitive_exception_text(self):
        class InvalidGrantError(Exception):
            error = "invalid_grant"
            description = (
                "Invalid code_verifier=unit-test-verifier; "
                "client_secret=unit-test-secret"
            )

        flow = Mock()
        flow.fetch_token.side_effect = InvalidGrantError(
            "authorization_code=not-for-logs"
        )
        with (
            patch("backend.main.REDIRECT_URI", "http://testserver/auth/gmail/callback"),
            patch("backend.main.create_gmail_flow", return_value=flow),
            self.assertLogs("backend.main", level="ERROR") as captured,
        ):
            self.client.cookies.set("gmail_oauth_state", "test-state")
            self.client.cookies.set(
                "gmail_oauth_code_verifier", "test-code-verifier"
            )
            response = self.client.get(
                "/auth/gmail/callback?state=test-state&code=test-code",
            )

        self.assertEqual(response.status_code, 400)
        logs = "\n".join(captured.output)
        self.assertIn("InvalidGrantError", logs)
        self.assertIn("Google rejected the authorization code", logs)
        self.assertIn("code_verifier=[REDACTED]", logs)
        self.assertIn("client_secret=[REDACTED]", logs)
        self.assertNotIn("not-for-logs", logs)
        self.assertNotIn("unit-test-verifier", logs)
        self.assertNotIn("unit-test-secret", logs)


if __name__ == "__main__":
    unittest.main()
