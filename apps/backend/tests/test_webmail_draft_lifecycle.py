"""Disposable IMAP mailbox, real Redis lock and captured SMTP envelope."""
import imaplib
import os
import shlex
import smtplib
from unittest.mock import MagicMock, Mock

import pytest
import redis


@pytest.mark.skipif(os.getenv("IMAIL_DOVECOT_TEST") != "1", reason="requires a disposable Dovecot setup")
def test_draft_lifecycle(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.v1 import webmail as routes
    from app.services import webmail, webmail_polish

    account = "author@example.com"
    client_redis = redis.Redis.from_url(os.environ["DRAFT_TEST_REDIS_URL"])
    # The same stdio protocol can run without Docker on a disposable test host.
    native = os.environ.get("DOVECOT_IMAP_BIN")
    if native:
        command = shlex.join([
            "env", "USER=mailtest", f"HOME={tmp_path}", native, "-O",
            "-o", f"mail_location=maildir:{tmp_path}/Maildir",
        ])
    else:
        command = shlex.join([
            "docker", "run", "--rm", "--network=none", "-i",
            "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{tmp_path}:/mail", "imail-test-dovecot",
        ])

    def connect(address, password):
        assert address == account
        return imaplib.IMAP4_stream(command)

    def uids(folder):
        with connect(account, "") as mailbox:
            assert mailbox.select(folder, readonly=True)[0] == "OK"
            status, rows = mailbox.uid("SEARCH", None, "ALL")
            assert status == "OK"
            return [int(value) for value in rows[0].split()]

    for service in (webmail, webmail_polish):
        monkeypatch.setattr(service, "_imap", connect)
        monkeypatch.setattr(service, "sender_header", lambda address: address)
    monkeypatch.setattr(webmail, "_redis", lambda: client_redis)
    monkeypatch.setattr(webmail, "publish_mailbox_change", Mock())
    monkeypatch.setattr(webmail_polish, "learn_contacts_from_headers", Mock())
    monkeypatch.setattr(webmail_polish, "signature", lambda address: "")
    smtp = Mock()
    transport = MagicMock()
    transport.return_value.__enter__.return_value = smtp
    monkeypatch.setattr(smtplib, "SMTP", transport)
    monkeypatch.setattr(routes, "_scoped_credentials", lambda request, token: (account, "unused"))
    contact = Mock()
    contact.public_dict.return_value = {}
    monkeypatch.setattr(routes, "prepare_first_contact", Mock(return_value=(None, contact)))
    monkeypatch.setattr(routes, "record_successful_send", Mock())
    for name in ("decorate_first_contact_text", "decorate_first_contact_html"):
        monkeypatch.setattr(routes, name, lambda value, contact: value)
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_db] = lambda: None
    api = TestClient(app)

    def post(path, data, status):
        response = api.post("/webmail/" + path, json=data)
        assert response.status_code == status, response.text
        return response.json()

    def version(row):
        return {"uid": row["uid"], "uidvalidity": row["uidvalidity"]}

    def restore(row):
        return post("drafts/restore", {"uid": row["uid"], "message_id": row["message_id"]}, 200)

    other = post("drafts", {"subject": "Unrelated"}, 201)
    payload = {
        "subject": "Plan", "to": ["to@example.com"], "cc": ["cc@example.com"],
        "bcc": ["private@example.com"], "body_text": "Maseru",
        "body_html": "<strong>Maseru</strong>",
        "attachments": [{"filename": "note.bin", "content_b64": "AAEC"}],
    }
    first = post("drafts", payload, 201)
    assert restore(first) == {**payload, **version(first)}
    payload["subject"] = "Revised plan"
    edited = post("drafts", {**payload, "previous_version": version(first)}, 201)
    assert edited["previous_retired"] is True
    assert restore(edited) == {**payload, **version(edited)}
    post("drafts", {**payload, "previous_version": version(first)}, 409)
    assert uids("Drafts") == [other["uid"], edited["uid"]]

    send = {**payload, "draft_version": version(edited)}
    smtp.send_message.side_effect = smtplib.SMTPException("simulated refusal")
    assert api.post("/webmail/send-rich", json=send).status_code >= 400
    assert restore(edited)["subject"] == "Revised plan"
    smtp.send_message.side_effect = None
    smtp.send_message.return_value = {}
    sent = post("send-rich", send, 202)
    assert sent["sent"] and sent["draft_retired"]
    assert uids("Drafts") == [other["uid"]]
    assert len(uids("Sent")) == 1
    message = smtp.send_message.call_args.args[0]
    assert "Bcc" not in message
    assert smtp.send_message.call_args.kwargs["to_addrs"] == payload["to"] + payload["cc"] + payload["bcc"]
    assert next(message.iter_attachments()).get_payload(decode=True) == bytes([0, 1, 2])


    # Same UID in different folders, with the original outside the first page.
    from email.message import EmailMessage
    with connect(account, "") as mailbox:
        def append(folder, mid, parent=None):
            mail = EmailMessage()
            mail["From"] = "other@example.com"
            mail["Subject"] = "Identical subject"
            mail["Message-ID"] = f"<{mid}@example.com>"
            if parent:
                mail["In-Reply-To"] = f"<{parent}@example.com>"
            mail.set_content("Body should not be returned by header lookup")
            assert mailbox.append(folder, None, None, mail.as_bytes())[0] == "OK"

        append("INBOX", "original")
        for n in range(51):
            append("INBOX", f"unrelated{n}")
        append("Sent", "reply", "original")
        append("INBOX", "last", "reply")
    first, *_, latest = uids("INBOX")
    reply = uids("Sent")[-1]
    result = api.get(f"/webmail/messages/{latest}/conversation?folder=INBOX")
    assert result.status_code == 200, result.text
    assert result.headers["cache-control"] == "no-store"
    assert {(r["folder"], int(r["uid"])) for r in result.json()["items"]} == {("Sent", reply), ("INBOX", first)}
    result = api.get(f"/webmail/messages/{reply}/conversation?folder=Sent")
    assert {int(r["uid"]) for r in result.json()["items"]} == {first, latest}
    assert "Body should not" not in result.text
    with connect(account, "") as mailbox:
        mailbox.select("INBOX", readonly=True)
        assert mailbox.uid("search", None, "SEEN")[1] == [b""]
