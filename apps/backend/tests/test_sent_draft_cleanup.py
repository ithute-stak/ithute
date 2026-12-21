from unittest.mock import MagicMock, patch

from app.services import webmail


def test_sent_cleanup_is_scoped_to_the_verified_draft():
    client = MagicMock()
    client.capabilities = (b"UIDPLUS",)
    client.response.return_value = ("UIDVALIDITY", [b"71"])
    client.uid.side_effect = [
        ("OK", [b"1 (UID 42 FLAGS (\\Draft))"]),
        ("OK", []),
        ("OK", []),
    ]
    with patch.object(webmail, "_redis"), patch.object(webmail, "_imap", return_value=client), \
            patch.object(webmail, "_select") as select, \
            patch("app.services.webmail_draft_lock.draft_replacement_lock"):
        assert webmail.retire_sent_draft("me@example.org", "test", 71, 42)
        select.assert_called_once_with(client, "Drafts")
        assert [call.args for call in client.uid.call_args_list] == [
            ("fetch", "42", "(UID FLAGS)"),
            ("store", "42", "+FLAGS.SILENT", r"(\Deleted)"),
            ("expunge", "42"),
        ]
        client.expunge.assert_not_called()
        client.logout.assert_called_once()


def test_changed_mailbox_preserves_draft():
    client = MagicMock()
    client.capabilities = (b"UIDPLUS",)
    client.response.return_value = ("UIDVALIDITY", [b"72"])
    with patch.object(webmail, "_redis"), patch.object(webmail, "_imap", return_value=client), \
            patch.object(webmail, "_select"), \
            patch("app.services.webmail_draft_lock.draft_replacement_lock"):
        assert not webmail.retire_sent_draft("me@example.org", "test", 71, 42)
        client.uid.assert_not_called()
        client.logout.assert_called_once()
