import base64
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend.gmail_service import (
    REDIRECT_URI,
    SCOPES,
    create_gmail_flow,
    get_recent_emails,
    read_email,
)


class GmailServiceTests(unittest.TestCase):
    def test_oauth_flow_keeps_shared_scopes_state_and_pkce(self):
        oauth_file = Path(__file__)
        flow = Mock()
        with (
            patch("backend.gmail_service.CREDENTIALS_FILE", oauth_file),
            patch(
                "backend.gmail_service.Flow.from_client_secrets_file",
                return_value=flow,
            ) as create_flow,
        ):
            result = create_gmail_flow(
                state="state-placeholder",
                code_verifier="verifier-placeholder",
            )

        create_flow.assert_called_once_with(
            str(oauth_file),
            scopes=SCOPES,
            state="state-placeholder",
            code_verifier="verifier-placeholder",
            autogenerate_code_verifier=True,
        )
        self.assertEqual(result.redirect_uri, REDIRECT_URI)

    def test_lists_recent_inbox_messages_with_metadata(self):
        service = Mock()
        messages = service.users.return_value.messages.return_value
        messages.list.return_value.execute.return_value = {
            "messages": [{"id": "message-1"}]
        }
        messages.get.return_value.execute.return_value = {
            "id": "message-1",
            "snippet": "Please review the document.",
            "payload": {
                "headers": [
                    {"name": "From", "value": "Ada <ada@example.com>"},
                    {"name": "Subject", "value": "Review"},
                    {"name": "Date", "value": "Mon, 14 Dec 2026 10:00:00 +0000"},
                ]
            },
        }

        with patch("backend.gmail_service.get_gmail_service", return_value=service):
            emails = get_recent_emails()

        self.assertEqual(emails[0]["id"], "message-1")
        self.assertEqual(emails[0]["from_email"], "ada@example.com")
        self.assertEqual(emails[0]["subject"], "Review")
        messages.list.assert_called_once_with(
            userId="me", maxResults=10, q="in:inbox"
        )

    def test_reads_plain_text_and_reply_metadata(self):
        encoded_body = base64.urlsafe_b64encode(
            b"Please send the updated file by Friday."
        ).decode("ascii").rstrip("=")
        service = Mock()
        service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
            "id": "message-2",
            "threadId": "thread-2",
            "snippet": "Please send the updated file",
            "payload": {
                "mimeType": "multipart/alternative",
                "headers": [
                    {"name": "From", "value": "Ada <ada@example.com>"},
                    {"name": "Reply-To", "value": "team@example.com"},
                    {"name": "Subject", "value": "Updated file"},
                    {"name": "Message-ID", "value": "<message-2@example.com>"},
                ],
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {"data": encoded_body},
                    },
                    {
                        "mimeType": "text/html",
                        "body": {"data": "ignored"},
                    },
                ],
            },
        }

        with patch("backend.gmail_service.get_gmail_service", return_value=service):
            email = read_email("message-2")

        self.assertEqual(email["body"], "Please send the updated file by Friday.")
        self.assertEqual(email["reply_to"], "team@example.com")
        self.assertEqual(email["thread_id"], "thread-2")
        self.assertEqual(email["message_id"], "<message-2@example.com>")


if __name__ == "__main__":
    unittest.main()
