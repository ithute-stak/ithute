"""Invoice reminders. Only the encrypted receivable holds notification state."""
import json
import logging
import os
import threading
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select, update

from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import SessionLocal
from app.models.mail import Mailbox, MailboxStatus
from app.services import imail_archive as store, transactional_mail


class Preference(BaseModel):
    revision: int = Field(ge=1)
    enabled: StrictBool


def configure(db, mailbox, entry_id, preference):
    data = store.locked(db, mailbox, entry_id, preference.revision)
    data["reminders_enabled"] = preference.enabled
    return store.persist(db, mailbox, entry_id, preference.revision, data,
                         "Enabled automatic reminders" if preference.enabled else "Paused automatic reminders")


def _locked(db, entry_id):
    row = db.execute(select(store.ledger).where(store.ledger.c.id == entry_id)
                     .with_for_update()).one_or_none()
    return (row, json.loads(decrypt_secret(row.payload))) if row else (None, None)


def _save(db, row, data, event):
    # Keep financial revisions unchanged and preserve concurrent updates.
    c = store.ledger.c
    result = db.execute(update(store.ledger).where(
        c.id == row.id, c.mailbox_id == row.mailbox_id,
        c.revision == row.revision, c.payload == row.payload
    ).values(payload=encrypt_secret(json.dumps(data))))
    if result.rowcount != 1:
        raise HTTPException(409, "Invoice changed")
    store.log_event(db, row.mailbox_id, event, row.id, row.revision)
    db.commit()


def _recipient(db, row, data):
    if not data.get("customer_id"):
        return None
    source = store.read(db, row.mailbox_id, row.id)["data"]
    return store.customer_email(db, row.mailbox_id, source)


def _content(source, data, stage):
    due = date.fromisoformat(data["due"]).strftime("%d %B %Y")
    amount = f"{data['currency']} {store.balance(data):,.2f}"
    reference = data["reference"]
    if stage == "overdue":
        subject = f"Overdue invoice {reference} — {source.company}"
        line = f"Invoice {reference} was due on {due}. Our records show {amount} outstanding."
    else:
        subject = f"Invoice {reference} due on {due} — {source.company}"
        line = f"This is a reminder that the remaining balance of {amount} on invoice {reference} is due on {due}."
    body = (f"Dear {data['party']},\n\n{line}\n\nPlease use {reference} as your payment reference. "
            "If you have already paid, thank you. Please reply with your payment reference so we can check our records."
            f"\n\nKind regards,\n{source.company}")
    return subject, body


def activation_date():
    value = os.getenv("IMAIL_REMINDERS_START", "")
    return date.fromisoformat(value) if value else None


def enabled(data, start):
    return data.get("reminders_enabled", bool(start and date.fromisoformat(data["due"]) >= start))


def _stage(data, now, start):
    if not data or not start or now.date() < start or not 9 <= now.hour < 18:
        return None
    if not enabled(data, start) or store.balance(data) <= 0:
        return None
    if data.get("ipay", {}).get("status") in ("open", "review", "unavailable"):
        return None
    if data.get("tracked_at"):
        tracked = datetime.fromisoformat(data["tracked_at"])
        if tracked > now.replace(hour=9, minute=0, second=0, microsecond=0):
            return None
    days = (date.fromisoformat(data["due"]) - now.date()).days
    if 1 <= days <= 3:
        return "before"
    if days < 0:
        return "overdue"
    return None


def _candidate(data, now, start):
    stage = _stage(data, now, start)
    if not stage or not data.get("customer_id"):
        return None
    previous = data.get("reminders", {}).get(stage, {})
    if previous.get("status") in ("submitted", "unconfirmed", "sending"):
        return None
    return stage


def _process(db, entry_id, now, start):
    row, data = _locked(db, entry_id)
    stage = _candidate(data, now, start)
    if not stage:
        return False
    owner = db.get(Mailbox, row.mailbox_id)
    if not owner or owner.status != MailboxStatus.active:
        return False
    states = data.setdefault("reminders", {})
    if not _recipient(db, row, data):
        if states.get(stage, {}).get("status") != "no_email":
            states[stage] = dict(status="no_email", at=now.isoformat())
            _save(db, row, data, f"Reminder {stage} · no valid customer email")
        return False
    # Persist the claim before any SMTP call. Never automatically replay an
    # uncertain delivery, even after process death or a lost SMTP response.
    states[stage] = dict(status="sending", at=now.isoformat())
    _save(db, row, data, f"Reminder {stage} · sending")
    row, data = _locked(db, entry_id)
    if not row:
        return False
    states = data["reminders"]
    owner = db.get(Mailbox, row.mailbox_id)
    recipient = _recipient(db, row, data)
    if (_stage(data, now, start) != stage or not owner or owner.status != MailboxStatus.active
            or not recipient):
        states.pop(stage, None)
        _save(db, row, data, f"Reminder {stage} · cancelled")
        return False
    source = store.read(db, row.mailbox_id, row.id)["data"]
    subject, body = _content(source, data, stage)
    try:
        message = transactional_mail.send_message(
            db, tenant_id=owner.tenant_id, api_key_id=None, sender=owner.address,
            recipients=[recipient], subject=subject, text_body=body, html_body=None)
        if message.status != "queued":
            raise RuntimeError("SMTP submission unconfirmed")
    except Exception:
        db.rollback()
        row, data = _locked(db, entry_id)
        if row:
            data["reminders"][stage]["status"] = "unconfirmed"
            _save(db, row, data, f"Reminder {stage} · delivery unconfirmed")
        return False
    states[stage]["status"] = "submitted"
    _save(db, row, data, f"Reminder {stage} · submitted")
    return True


def process_reminders(start, clock=lambda: datetime.now(store.LOCAL)):
    cursor = None
    sent = 0
    while True:
        now = clock()
        if now.date() < start or not 9 <= now.hour < 18:
            return sent
        c = store.ledger.c
        query = select(c.id, c.payload).order_by(c.id).limit(100)
        if cursor is not None:
            query = query.where(c.id > cursor)
        with SessionLocal() as db:
            batch = db.execute(query).all()
        if not batch:
            return sent
        for entry_id, payload in batch:
            cursor = entry_id
            try:
                if _candidate(json.loads(decrypt_secret(payload)), now, start):
                    with SessionLocal() as db:
                        sent += int(_process(db, entry_id, clock(), start))
            except Exception:
                logging.getLogger(__name__).warning("Invoice reminder check failed for %s", entry_id)


def _loop():
    import time
    while True:
        try:
            start = activation_date()
            if start:
                process_reminders(start)
        except Exception:
            logging.getLogger(__name__).warning("Invoice reminder scan unavailable")
        now = datetime.now(store.LOCAL)
        time.sleep(max(1, 300 - (now.minute % 5) * 60 - now.second))


def start_worker():
    if os.getenv("IMAIL_REMINDERS_START"):
        threading.Thread(target=_loop, name="imail-invoice-reminders", daemon=True).start()
