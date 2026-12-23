from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import pytest

from app.services import webmail, scheduled_mail as worker
from app.services.webmail_draft_identity import DraftVersion, retire_verified_draft


@pytest.mark.parametrize("mode", ["success", "cancelled", "failed", "unconfirmed", "cleanup_error", "ordinary"])
def test_scheduled_cleanup_is_after_confirmed_delivery(monkeypatch, mode):
    job_id = uuid4()
    row = SimpleNamespace(
        status="cancelled" if mode == "cancelled" else "sending",
        source_key="hosted" if mode == "ordinary" else "hosted:draft:91:12",
        mailbox_id=uuid4(), connected_account_id=None, attachments_json=[],
        to_json=["self@example.org"], cc_json=[], bcc_json=[], subject="test",
        body_text="test", body_html="", auth_secret_encrypted="fixture", request_read_receipt=False,
    )
    mailbox = SimpleNamespace(id=row.mailbox_id, address="self@example.org", status=worker.MailboxStatus.active)
    db = MagicMock()
    db.get.side_effect = [row, mailbox]
    db.__enter__.return_value = db
    monkeypatch.setattr(worker, "SessionLocal", lambda: db)
    monkeypatch.setattr(worker, "decrypt_secret", lambda _: "test")
    monkeypatch.setattr("app.services.imail_archive.stage_invoices", lambda *args: [])
    send = Mock(return_value={"sent": mode != "unconfirmed"})
    if mode == "failed":
        send.side_effect = RuntimeError("rejected")
    cleanup = Mock(return_value=True)
    if mode == "cleanup_error":
        cleanup.side_effect = OSError("offline")
    monkeypatch.setattr(worker, "send_rich_message", send)
    monkeypatch.setattr(worker, "retire_sent_draft", cleanup)
    worker._deliver(str(job_id))
    if mode == "cancelled":
        send.assert_not_called()
    else:
        send.assert_called_once()
    if mode in ("success", "cleanup_error"):
        cleanup.assert_called_once_with(mailbox.address, "test", 91, 12)
    else:
        cleanup.assert_not_called()
    expected = {"cancelled": "cancelled", "failed": "failed", "unconfirmed": "failed"}
    assert row.status == expected.get(mode, "sent")


def test_changed_draft_generation_is_never_deleted():
    client = Mock(capabilities=("UIDPLUS",))
    client.response.return_value = ("UIDVALIDITY", [b"92"])
    with pytest.raises(ValueError):
        retire_verified_draft(client, DraftVersion(91, 12))
    client.uid.assert_not_called()


def test_sent_cleanup_is_scoped_to_the_verified_draft():
    client = MagicMock()
    client.capabilities = (b"UIDPLUS",)
    client.response.return_value = ("UIDVALIDITY", [b"71"])
    client.uid.side_effect = [
        ("OK", [b"1 (UID 42 FLAGS (\\Draft))"]),
        ("OK", []),
        ("OK", []),
    ]
    with patch.object(webmail, "publish_mailbox_change"), patch.object(webmail, "_redis"), patch.object(webmail, "_imap", return_value=client), \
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

