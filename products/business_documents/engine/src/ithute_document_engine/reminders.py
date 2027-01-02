"""Invoice reminders. Only the encrypted receivable holds notification state."""

import json
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import select, update

from .archive import LOCAL


class Preference(BaseModel):
    revision: int = Field(ge=1)
    enabled: StrictBool


def activation_date():
    value = os.getenv("IMAIL_REMINDERS_START", "")
    return date.fromisoformat(value) if value else None


def enabled(data, start):
    return data.get(
        "reminders_enabled", bool(start and date.fromisoformat(data["due"]) >= start)
    )


@dataclass(frozen=True)
class Reminders:
    store: Any
    Mailbox: Any
    MailboxStatus: Any
    encrypt_secret: Callable
    decrypt_secret: Callable
    SessionLocal: Callable
    transactional_mail: Any

    def configure(self, db, mailbox, entry_id, preference):
        data = self.store.locked(db, mailbox, entry_id, preference.revision)
        data["reminders_enabled"] = preference.enabled
        return self.store.persist(
            db,
            mailbox,
            entry_id,
            preference.revision,
            data,
            "Enabled automatic reminders"
            if preference.enabled
            else "Paused automatic reminders",
        )

    def _locked(self, db, entry_id):
        row = db.execute(
            select(self.store.ledger)
            .where(self.store.ledger.c.id == entry_id)
            .with_for_update()
        ).one_or_none()
        return (
            (row, json.loads(self.decrypt_secret(row.payload))) if row else (None, None)
        )

    def _save(self, db, row, data, event):
        # Keep financial revisions unchanged and preserve concurrent updates.
        c = self.store.ledger.c
        result = db.execute(
            update(self.store.ledger)
            .where(
                c.id == row.id,
                c.mailbox_id == row.mailbox_id,
                c.revision == row.revision,
                c.payload == row.payload,
            )
            .values(payload=self.encrypt_secret(json.dumps(data)))
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Invoice changed")
        self.store.log_event(db, row.mailbox_id, event, row.id, row.revision)
        db.commit()

    def _recipient(self, db, row, data):
        if not data.get("customer_id"):
            return None
        source = self.store.read(db, row.mailbox_id, row.id)["data"]
        return self.store.customer_email(db, row.mailbox_id, source)

    def _content(self, source, data, stage):
        due = date.fromisoformat(data["due"]).strftime("%d %B %Y")
        amount = f"{data['currency']} {self.store.balance(data):,.2f}"
        reference = data["reference"]
        if stage == "overdue":
            subject = f"Overdue invoice {reference} — {source.company}"
            line = f"Invoice {reference} was due on {due}. Our records show {amount} outstanding."
        else:
            subject = f"Invoice {reference} due on {due} — {source.company}"
            line = f"This is a reminder that the remaining balance of {amount} on invoice {reference} is due on {due}."
        body = (
            f"Dear {data['party']},\n\n{line}\n\nPlease use {reference} as your payment reference. "
            "If you have already paid, thank you. Please reply with your payment reference so we can check our records."
            f"\n\nKind regards,\n{source.company}"
        )
        return subject, body

    def _stage(self, data, now, start):
        if not data or not start or now.date() < start or not 9 <= now.hour < 18:
            return None
        if not enabled(data, start) or self.store.balance(data) <= 0:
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

    def _candidate(self, data, now, start):
        stage = self._stage(data, now, start)
        if not stage or not data.get("customer_id"):
            return None
        previous = data.get("reminders", {}).get(stage, {})
        if previous.get("status") in ("submitted", "unconfirmed", "sending"):
            return None
        return stage

    def _process(self, db, entry_id, now, start):
        row, data = self._locked(db, entry_id)
        stage = self._candidate(data, now, start)
        if not stage:
            return False
        owner = db.get(self.Mailbox, row.mailbox_id)
        if not owner or owner.status != self.MailboxStatus.active:
            return False
        states = data.setdefault("reminders", {})
        if not self._recipient(db, row, data):
            if states.get(stage, {}).get("status") != "no_email":
                states[stage] = dict(status="no_email", at=now.isoformat())
                self._save(db, row, data, f"Reminder {stage} · no valid customer email")
            return False
        # Persist the claim before any SMTP call. Never automatically replay an
        # uncertain delivery, even after process death or a lost SMTP response.
        states[stage] = dict(status="sending", at=now.isoformat())
        self._save(db, row, data, f"Reminder {stage} · sending")
        row, data = self._locked(db, entry_id)
        if not row:
            return False
        states = data["reminders"]
        owner = db.get(self.Mailbox, row.mailbox_id)
        recipient = self._recipient(db, row, data)
        if (
            self._stage(data, now, start) != stage
            or not owner
            or owner.status != self.MailboxStatus.active
            or not recipient
        ):
            states.pop(stage, None)
            self._save(db, row, data, f"Reminder {stage} · cancelled")
            return False
        source = self.store.read(db, row.mailbox_id, row.id)["data"]
        subject, body = self._content(source, data, stage)
        try:
            message = self.transactional_mail.send_message(
                db,
                tenant_id=owner.tenant_id,
                api_key_id=None,
                sender=owner.address,
                recipients=[recipient],
                subject=subject,
                text_body=body,
                html_body=None,
            )
            if message.status != "queued":
                raise RuntimeError("SMTP submission unconfirmed")
        except Exception:
            db.rollback()
            row, data = self._locked(db, entry_id)
            if row:
                data["reminders"][stage]["status"] = "unconfirmed"
                self._save(db, row, data, f"Reminder {stage} · delivery unconfirmed")
            return False
        states[stage]["status"] = "submitted"
        self._save(db, row, data, f"Reminder {stage} · submitted")
        return True

    def process_reminders(self, start, clock=lambda: datetime.now(LOCAL)):
        cursor = None
        sent = 0
        while True:
            now = clock()
            if now.date() < start or not 9 <= now.hour < 18:
                return sent
            c = self.store.ledger.c
            query = select(c.id, c.payload).order_by(c.id).limit(100)
            if cursor is not None:
                query = query.where(c.id > cursor)
            with self.SessionLocal() as db:
                batch = db.execute(query).all()
            if not batch:
                return sent
            for entry_id, payload in batch:
                cursor = entry_id
                try:
                    if self._candidate(
                        json.loads(self.decrypt_secret(payload)), now, start
                    ):
                        with self.SessionLocal() as db:
                            sent += int(self._process(db, entry_id, clock(), start))
                except Exception:
                    logging.getLogger(__name__).warning(
                        "Invoice reminder check failed for %s", entry_id
                    )

    def _loop(self, shutdown=None):
        shutdown = shutdown or threading.Event()
        while not shutdown.is_set():
            try:
                start = activation_date()
                if start:
                    self.process_reminders(start)
            except Exception:
                logging.getLogger(__name__).warning("Invoice reminder scan unavailable")
            now = datetime.now(LOCAL)
            shutdown.wait(max(1, 300 - (now.minute % 5) * 60 - now.second))

    def start_worker(
        self,
    ):
        if os.getenv("IMAIL_REMINDERS_START"):
            shutdown = threading.Event()
            thread = threading.Thread(
                target=self._loop,
                args=(shutdown,),
                name="imail-invoice-reminders",
                daemon=True,
            )
            thread.start()

            def stop():
                shutdown.set()
                thread.join()

            return stop
        return None
