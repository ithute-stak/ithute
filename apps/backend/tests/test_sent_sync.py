from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services import mail_events, scheduled_mail, webmail, webmail_polish


@pytest.fixture(params=[webmail, webmail_polish])
def delivery(request, monkeypatch):
    service = request.param
    calls = MagicMock()
    monkeypatch.setattr(service.smtplib, "SMTP", lambda *a, **kw: calls.smtp)
    calls.smtp.__enter__.return_value = calls.transport
    monkeypatch.setattr(service, "_imap", lambda *a: calls.imap)
    monkeypatch.setattr(service, "_ensure_folder", lambda *a: None)
    monkeypatch.setattr(service, "sender_header", lambda address: address)
    monkeypatch.setattr(webmail, "_mail_transport", lambda _: {"smtp_host": "test", "smtp_port": 587})
    monkeypatch.setattr(webmail_polish, "signature", lambda _: "")
    monkeypatch.setattr(webmail_polish, "learn_contacts_from_headers", lambda *a: None)
    monkeypatch.setattr(mail_events, "publish_mail_event", calls.notify)
    calls.imap.append.return_value = ("OK", [b"APPENDUID 1 3"])
    args = ("qa@example.org", "test", ["recipient@example.org"], [], [], "subject", "text")
    if service is webmail:
        send = lambda: webmail.send_message(*args)
    else:
        send = lambda: webmail_polish.send_rich_message(*args, "<p>text</p>")
    return calls, send


def test_notify_only_after_sent_copy_and_before_logout(delivery):
    calls, send = delivery
    assert send()["sent"]
    calls.notify.assert_called_once_with("qa@example.org", "mailbox.changed", {"folder": "Sent"})
    assert calls.imap.append.call_args.args[:2] == ("Sent", "\\Seen")
    order = [call[0] for call in calls.mock_calls]
    assert order.index("transport.send_message") < order.index("imap.append") < order.index("notify") < order.index("imap.logout")


def test_failed_append_never_announces_a_phantom_row(delivery):
    calls, send = delivery
    calls.imap.append.return_value = ("NO", [b"quota"])
    assert send()["sent"]
    calls.notify.assert_not_called()


def test_notification_failure_cannot_trigger_redelivery(delivery):
    calls, send = delivery
    calls.notify.side_effect = RuntimeError("stream offline")
    assert send()["sent"]
    calls.transport.send_message.assert_called_once()
    calls.imap.logout.assert_called_once()


def test_smtp_failure_never_updates_sent(delivery):
    calls, send = delivery
    calls.transport.send_message.side_effect = OSError("unavailable")
    with pytest.raises(webmail.WebmailError):
        send()
    calls.imap.append.assert_not_called()
    calls.notify.assert_not_called()


@pytest.mark.parametrize("status", ["queued", "cancelled"])
def test_undo_window_and_cancelled_jobs_do_not_send_or_publish(monkeypatch, status):
    db, send, notify = MagicMock(), MagicMock(), MagicMock()
    db.__enter__.return_value.get.return_value = SimpleNamespace(status=status)
    monkeypatch.setattr(scheduled_mail, "SessionLocal", lambda: db)
    monkeypatch.setattr(scheduled_mail, "send_rich_message", send)
    monkeypatch.setattr(mail_events, "publish_mail_event", notify)
    scheduled_mail._deliver(str(uuid4()))
    send.assert_not_called()
    notify.assert_not_called()
