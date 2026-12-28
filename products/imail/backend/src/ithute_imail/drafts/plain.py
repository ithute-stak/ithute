import imaplib
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid


def append_plain(
    config,
    to,
    cc,
    subject,
    body_text,
    *,
    sender,
    imap,
    folder_names,
    folder_for,
    ensure_folder,
    failure,
):
    msg = EmailMessage()
    msg["From"] = sender(config)
    if to:
        msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = make_msgid(domain=config.address.split("@", 1)[-1])
    msg.set_content(body_text)
    client = imap(config)
    try:
        names = folder_names(client)
        drafts = folder_for(names, "drafts") or "Drafts"
        ensure_folder(client, drafts)
        status, _ = client.append(
            drafts,
            "\\Draft",
            imaplib.Time2Internaldate(datetime.now().timestamp()),
            msg.as_bytes(),
        )
        if status != "OK":
            raise failure
        return {"saved": True, "message_id": msg["Message-ID"], "folder": drafts}
    finally:
        try:
            client.logout()
        except Exception:
            pass
