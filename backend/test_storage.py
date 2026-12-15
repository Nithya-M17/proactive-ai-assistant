import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import storage
from backend.main import SendRequest, _is_local_http, send_email
from fastapi import HTTPException
from fastapi.testclient import TestClient


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = os.environ.get("ASSISTANT_DB_PATH")
        os.environ["ASSISTANT_DB_PATH"] = str(
            Path(self.temp_dir.name) / "assistant.sqlite3"
        )
        storage.init_storage()

    def tearDown(self):
        if self.old_path is None:
            os.environ.pop("ASSISTANT_DB_PATH", None)
        else:
            os.environ["ASSISTANT_DB_PATH"] = self.old_path
        self.temp_dir.cleanup()

    def test_conversation_history_is_persisted_in_order(self):
        storage.add_message("test-thread", "user", "What is due?")
        storage.add_message("test-thread", "assistant", "The report is due Friday.")

        self.assertEqual(
            storage.get_messages("test-thread"),
            [
                {"role": "user", "content": "What is due?"},
                {"role": "assistant", "content": "The report is due Friday."},
            ],
        )

    def test_analysis_upserts_tasks_without_resetting_completion(self):
        task = {
            "email_id": "mail-1",
            "title": "Review the proposal",
            "due_date": "2026-12-20",
            "priority": "high",
        }
        storage.save_analysis("One action item.", [task])
        task_id = storage.get_tasks()[0]["id"]
        storage.update_task_status(task_id, "done")
        storage.save_analysis("Updated summary.", [{**task, "priority": "medium"}])

        saved = storage.get_tasks()[0]
        self.assertEqual(saved["status"], "done")
        self.assertEqual(saved["priority"], "medium")
        self.assertEqual(storage.get_latest_summary(), "Updated summary.")


class EmailApprovalTests(unittest.TestCase):
    def test_only_exact_local_http_redirects_use_the_development_exception(self):
        self.assertTrue(_is_local_http("http://localhost:8000/callback"))
        self.assertTrue(_is_local_http("http://127.0.0.1:8000/callback"))
        self.assertFalse(_is_local_http("http://localhost.attacker.test/callback"))
        self.assertFalse(_is_local_http("https://example.test/callback"))

    def test_send_requires_explicit_approval_before_gmail_access(self):
        request = SendRequest(
            approved=False,
            recipient="person@example.com",
            subject="Re: Update",
            body="Thanks for the update.",
        )
        with patch("backend.main.get_gmail_service") as gmail_service:
            with self.assertRaises(HTTPException) as raised:
                send_email(request)

        self.assertEqual(raised.exception.status_code, 400)
        gmail_service.assert_not_called()

    def test_approved_send_is_explicit_and_calls_gmail(self):
        request = SendRequest(
            approved=True,
            recipient="person@example.com",
            subject="Re: Update",
            body="Thanks for the update.",
            thread_id="thread-1",
        )
        with (
            patch("backend.main._gmail_connected", return_value=True),
            patch("backend.main.get_gmail_service") as gmail_service,
        ):
            result = send_email(request)

        self.assertEqual(result, {"status": "sent"})
        gmail_service.return_value.users.return_value.messages.return_value.send.assert_called_once()

    def test_api_starts_and_rejects_unbound_oauth_state(self):
        from backend.main import app

        with TestClient(app) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            with patch("backend.main._gmail_connected", return_value=False):
                self.assertEqual(
                    client.get("/auth/gmail/status").json(),
                    {"connected": False},
                )
                self.assertEqual(client.get("/gmail/emails").status_code, 401)
            with self.assertLogs("backend.main", level="WARNING") as captured:
                callback = client.get("/auth/gmail/callback?state=unbound")

        self.assertEqual(callback.status_code, 400)
        logs = "\n".join(captured.output)
        self.assertIn("OAuthStateValidationError", logs)
        self.assertNotIn("unbound", logs)


if __name__ == "__main__":
    unittest.main()
