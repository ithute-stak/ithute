from unittest import TestCase
from unittest.mock import Mock

from ithute_imail.drafts import DraftService, identity, mime


class DraftTests(TestCase):
    def test_stale_folder_and_multiple_ids_are_rejected(self):
        version = identity.DraftVersion.from_appenduid(b"12 3")
        with self.assertRaises(ValueError):
            version.require_uidvalidity(13)
        with self.assertRaises(ValueError):
            identity.DraftVersion.from_appenduid(b"12 3:5")

    def test_save_and_reopen_preserves_private_fields(self):
        client = Mock()
        client.append.return_value = ("OK", [])
        client.response.return_value = ("APPENDUID", [b"12 3"])
        service = DraftService(
            error=RuntimeError,
            imap=Mock(return_value=client),
            select=Mock(),
            ensure_folder=Mock(),
            fetch_raw=Mock(),
            close_imap=Mock(),
            redis=Mock(),
            draft_replacement_lock=Mock(),
            sanitize_html=str,
            sender_header=str,
            publish_mailbox_change=Mock(),
        )
        result = service.save_draft(
            "me@example.org",
            "",
            [],
            [],
            "Draft",
            "text\n",
            bcc=["hidden@example.org"],
            attachments=[
                {"filename": "file", "content_b64": "YQ==", "invoice_ticket": "abc"}
            ],
        )
        self.assertEqual((result["uidvalidity"], result["uid"]), (12, 3))
        raw = client.append.call_args.args[-1]
        data = mime._editable_draft(raw, result["message_id"])
        self.assertEqual(data["bcc"], ["hidden@example.org"])
        self.assertEqual(data["body_text"], "text\n")
        self.assertEqual(data["attachments"][0]["invoice_ticket"], "abc")
        with self.assertRaises(ValueError):
            mime._editable_draft(raw, "<changed@example.org>")
