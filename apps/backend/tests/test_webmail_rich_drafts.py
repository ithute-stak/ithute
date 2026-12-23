import base64
from email import policy
from email.parser import BytesParser

import pytest

from app.services import webmail


class FakeImap:
    def __init__(self):
        self.messages = []

    def append(self, folder, flags, date, raw):
        self.messages.append((folder, flags, raw))
        return "OK", [b"APPEND completed"]


@pytest.fixture
def mailbox(monkeypatch):
    client = FakeImap()
    monkeypatch.setattr(webmail, "_imap", lambda *args: client)
    monkeypatch.setattr(webmail, "_ensure_folder", lambda *args: None)
    monkeypatch.setattr(webmail, "_close_imap", lambda *args: None)
    monkeypatch.setattr(webmail, "sender_header", lambda address: address)
    monkeypatch.setattr(webmail, "publish_mailbox_change", lambda *args: None)
    return client


def test_rich_draft_preserves_mime(mailbox):
    result = webmail.save_draft(
        "owner@example.com", "test-password", ["to@example.com"],
        ["cc@example.com"], "Draft subject", "Plain text",
        bcc=["hidden@example.com"], body_html="<p>Rich text</p>",
        attachments=[{"filename": "note.txt", "content_b64": base64.b64encode(b"note").decode()}],
    )
    assert result["saved"] is True
    folder, flags, raw = mailbox.messages[0]
    assert folder == "Drafts"
    assert flags == r"\Draft"
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    assert str(msg["Bcc"]) == "hidden@example.com"
    assert str(msg["To"]) == "to@example.com"
    assert str(msg["Cc"]) == "cc@example.com"
    assert msg.get_body(preferencelist=("plain",)).get_content().strip() == "Plain text"
    assert msg.get_body(preferencelist=("html",)).get_content().strip() == "<p>Rich text</p>"
    part = next(msg.iter_attachments())
    assert part.get_filename() == "note.txt"
    assert part.get_payload(decode=True) == b"note"


def test_legacy_plain_draft(mailbox):
    webmail.save_draft("owner@example.com", "test-password", [], [], "", "Unfinished")
    msg = BytesParser(policy=policy.default).parsebytes(mailbox.messages[0][2])
    assert msg.get_content().strip() == "Unfinished"
    assert msg["Bcc"] is None


def test_invalid_attachment_never_appended(mailbox):
    with pytest.raises(webmail.WebmailError, match="Attachment data is invalid"):
        webmail.save_draft("owner@example.com", "test-password", [], [], "", "",
                           attachments=[{"filename": "bad.txt", "content_b64": "!!!"}])
    assert mailbox.messages == []


def test_attachment_total_limit(mailbox):
    payload = base64.b64encode(b"x" * (8 * 1024 * 1024)).decode()
    with pytest.raises(webmail.WebmailError, match="15 MB"):
        webmail.save_draft("owner@example.com", "test-password", [], [], "", "",
                           attachments=[{"filename": "large.bin", "content_b64": payload}] * 2)
    assert mailbox.messages == []


@pytest.mark.parametrize("response, expected", [
    ([b"42 17"], {"uid": 17, "uidvalidity": 42}),
    ([b"42 17:19"], {}),
    ([None], {}),
])
def test_saved_draft_version(mailbox, response, expected):
    mailbox.response = lambda name: (name, response)
    result = webmail.save_draft("owner@example.com", "test-password", [], [], "", "Draft")
    assert result["saved"] is True
    assert {key: result[key] for key in ("uid", "uidvalidity") if key in result} == expected


@pytest.mark.parametrize("append_status, identity, retired", [
    ("OK", b"42 18", True),
    ("OK", None, False),
    ("NO", None, False),
])
def test_replacement_preserves_previous_until_append(mailbox, monkeypatch, append_status, identity, retired):
    from contextlib import nullcontext
    from app.services import webmail_draft_lock
    monkeypatch.setattr(webmail, "_redis", lambda: None)
    monkeypatch.setattr(webmail_draft_lock, "draft_replacement_lock", lambda *args: nullcontext())
    events = []
    mailbox.capabilities = ("UIDPLUS",)
    mailbox.select = lambda *args, **kwargs: ("OK", [b"1"])
    mailbox.response = lambda name: (name, [b"42" if name == "UIDVALIDITY" else identity])

    def uid(command, identifier, *args):
        events.append(command)
        if command == "fetch":
            return "OK", [b"1 (UID 17 FLAGS (\\Draft))"]
        assert identifier == "17"
        return "OK", [None]

    def append(*args):
        events.append("append")
        return append_status, [None]

    mailbox.uid = uid
    mailbox.append = append
    if append_status != "OK":
        with pytest.raises(webmail.WebmailError):
            webmail.save_draft("owner@example.com", "password", [], [], "", "Updated",
                               previous_version=(42, 17))
    else:
        result = webmail.save_draft("owner@example.com", "password", [], [], "", "Updated",
                                    previous_version=(42, 17))
        assert result["previous_retired"] is retired
    assert events == (["fetch", "append", "fetch", "store", "expunge"] if retired
                      else ["fetch", "append"])


@pytest.mark.parametrize("lose_before_append", [True, False])
def test_lost_replacement_lease_preserves_old_draft(mailbox, monkeypatch, lose_before_append):
    from contextlib import nullcontext
    from unittest.mock import Mock
    from redis.exceptions import LockNotOwnedError
    from app.services import webmail_draft_lock

    lock = Mock()
    lost = LockNotOwnedError("lease expired")
    lock.extend.side_effect = [lost] if lose_before_append else [True, lost]
    monkeypatch.setattr(webmail, "_redis", lambda: None)
    monkeypatch.setattr(webmail_draft_lock, "draft_replacement_lock", lambda *args: nullcontext(lock))
    mailbox.capabilities = ("UIDPLUS",)
    mailbox.select = lambda *args, **kwargs: ("OK", [b"1"])
    mailbox.response = lambda name: (name, [b"42" if name == "UIDVALIDITY" else b"42 18"])
    mailbox.uid = Mock(return_value=("OK", [b"1 (UID 17 FLAGS (\\Draft))"]))
    if lose_before_append:
        with pytest.raises(webmail.WebmailError, match="lock expired"):
            webmail.save_draft("owner@example.com", "password", [], [], "", "Updated",
                               previous_version=(42, 17))
        assert not mailbox.messages
    else:
        result = webmail.save_draft("owner@example.com", "password", [], [], "", "Updated",
                                    previous_version=(42, 17))
        assert result["saved"] and not result["previous_retired"]
        assert len(mailbox.messages) == 1
    assert all(call.args[0] == "fetch" for call in mailbox.uid.call_args_list)


def test_restore_rich_draft_uses_unseen_read_and_checks_identity(mailbox, monkeypatch):
    result = webmail.save_draft(
        "owner@example.com", "test-password", ["to@example.com"], ["cc@example.com"],
        "Draft subject", "A & B\n", bcc=["private@example.com"],
        body_html="<strong>A &amp; B</strong><br>",
        attachments=[{"filename": "note.txt", "content_b64": "AAEC"}],
    )
    raw = mailbox.messages[0][2]
    mailbox.capabilities = (b"UIDPLUS",)
    mailbox.response = lambda name: (name, [b"71"])
    mailbox.uid = lambda *args: ("OK", [b"1 (UID 42 FLAGS (\\Draft))"])
    reads = []
    monkeypatch.setattr(webmail, "_select", lambda client, folder, readonly: reads.append((folder, readonly)))
    monkeypatch.setattr(webmail, "_fetch_raw", lambda client, uid, mark_seen: (
        raw, reads.append((uid, mark_seen))
    ))
    restored = webmail.restore_draft("owner@example.com", "test-password", 42, result["message_id"])
    assert reads == [("Drafts", True), ("42", False)]
    assert restored == {
        "uid": 42, "uidvalidity": 71, "subject": "Draft subject",
        "to": ["to@example.com"], "cc": ["cc@example.com"], "bcc": ["private@example.com"],
        "body_text": "A & B\n", "body_html": "<strong>A &amp; B</strong><br>",
        "attachments": [{"filename": "note.txt", "content_b64": "AAEC"}],
    }
    with pytest.raises(ValueError):
        webmail.restore_draft("owner@example.com", "test-password", 42, "<stale@example.com>")
    mailbox.uid = lambda *args: ("OK", [b"1 (UID 42 FLAGS (\\Draft \\Deleted))"])
    with pytest.raises(ValueError):
        webmail.restore_draft("owner@example.com", "test-password", 42, result["message_id"])
    assert len(mailbox.messages) == 1


def test_inline_picture_draft_and_delivery(mailbox, monkeypatch):
    from unittest.mock import patch
    from app.services import webmail_polish as mail

    encoded = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    markup = mail.sanitize_html(f'Before<img src="data:image/png;base64,{encoded}" width="200" alt="Picture">After')
    assert encoded in markup
    result = webmail.save_draft("owner@example.com", "test-password", ["to@example.com"], [],
                                "Picture", "Before[Picture]After", body_html=markup)
    raw = mailbox.messages[0][2]
    mailbox.capabilities = (b"UIDPLUS",)
    mailbox.response = lambda name: (name, [b"71"])
    mailbox.uid = lambda *args: ("OK", [b"1 (UID 42 FLAGS (\\Draft))"])
    reads = []
    monkeypatch.setattr(webmail, "_select", lambda client, folder, readonly: reads.append((folder, readonly)))
    monkeypatch.setattr(webmail, "_fetch_raw", lambda client, uid, mark_seen: (
        raw, reads.append((uid, mark_seen))
    ))
    restored = webmail.restore_draft("owner@example.com", "test-password", 42, result["message_id"])
    assert restored["body_html"] == markup and not restored["attachments"]
    monkeypatch.setattr(mail, "sender_header", lambda address: address)
    monkeypatch.setattr(mail, "signature", lambda address: "")
    monkeypatch.setattr(mail, "_imap", lambda *args: mailbox)
    monkeypatch.setattr(mail, "_ensure_folder", lambda *args: None)
    monkeypatch.setattr(mail, "learn_contacts_from_headers", lambda *args: None)
    with patch.object(mail.smtplib, "SMTP") as smtp:
        sent = mail.send_rich_message("owner@example.com", "test-password", ["to@example.com"], [], [],
                               "Picture", restored["body_text"], restored["body_html"])
        assert sent["attachments"] == sent["signature_images"] == 0
        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    parsed = BytesParser(policy=policy.default).parsebytes(message.as_bytes())
    html = parsed.get_body(("html",)).get_content()
    assert html.index("Before") < html.index("cid:") < html.index("After")
    assert "data:image" not in html
    image, = [part for part in parsed.walk() if part.get_content_type() == "image/png"]
    assert image.get_content_disposition() == "inline" and image.get_filename() is None
    assert image.get_payload(decode=True) == base64.b64decode(encoded)
    assert list(webmail._mail_images(parsed, webmail._html_body(parsed, rich_mobile=True)).values()) == [encoded]
    assert not mail.sanitize_html('<img src="https://example.com/tracker">')
    assert "href" not in mail.sanitize_html('<a href="data:text/html,bad">link</a>')
    with pytest.raises(webmail.WebmailError):
        mail.sanitize_html('<img src="data:image/png;base64,AAAA">')


@pytest.mark.parametrize("declared,filename,content,pdf", [
    ("application/pdf", "report.pdf", b"%PDF-1.7\n%%EOF\n", True),
    ("application/octet-stream", "REPORT.PDF", b"%PDF-1.4\n%%EOF", True),
    ("application/octet-stream", "wrong.pdf", b"not a PDF", False),
    ("application/pdf", "broken.pdf", b"%PDF-1.4\n", False),
    ("application/octet-stream", "data.bin", b"binary", False),
])
def test_draft_pdf_round_trip(mailbox, declared, filename, content, pdf):
    from app.services.webmail_polish import _attachment_payloads

    item = dict(filename=filename, content_type=declared, content_b64=base64.b64encode(content).decode())
    result = webmail.save_draft("owner@example.com", "test-password", ["to@example.com"], [],
                                "PDF", "Body", attachments=[item])
    raw = mailbox.messages[0][2]
    part, = BytesParser(policy=policy.default).parsebytes(raw).iter_attachments()
    subtype = "pdf" if pdf else "octet-stream"
    assert part.get_content_type() == "application/" + subtype
    assert part.get_content_disposition() == "attachment"
    for saved in (raw, raw.replace(b"Content-Type: application/pdf", b"Content-Type: application/octet-stream")):
        restored = webmail._editable_draft(saved, result["message_id"])
        attachment, = restored["attachments"]
        assert attachment.get("content_type", "application/octet-stream") == "application/" + subtype
        assert _attachment_payloads([attachment]) == [(content, "application", subtype, filename)]
