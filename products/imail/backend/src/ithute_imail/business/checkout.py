"""Business checkout. Bind a fresh instance to the supplied infrastructure."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import SimpleNamespace
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, DateTime, ForeignKey, String, Table, Uuid, select
from sqlalchemy.exc import IntegrityError

from ..runtime import lifespan_for


def register_tables(metadata):
    return Table(
        "imail_ipay_jobs",
        metadata,
        Column(
            "invoice",
            Uuid,
            ForeignKey("imail_receivables.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        Column("due", DateTime(timezone=True), index=True),
        Column("settlement", String(64), unique=True),
    )


def bind(
    *,
    Base,
    Mailbox,
    MailboxStatus,
    SessionLocal,
    docs,
    push_lifespan,
    store,
    call_binding=None,
    call_request=None,
):
    jobs = Base.metadata.tables.get("imail_ipay_jobs")
    if jobs is None:
        jobs = register_tables(Base.metadata)
    FileKind = Literal["invoice", "receipt"]
    TERMINAL = {"paid", "failed", "expired"}
    ROOT = "/api/v1/checkout-sessions"
    logger = logging.getLogger(__name__)

    class Command(BaseModel):
        model_config = ConfigDict(extra="forbid")
        action: Literal["create", "check", "retry"]
        revision: int = Field(ge=1)

    def binding(mailbox):
        path = os.getenv("IMAIL_IPAY_MERCHANTS_FILE")
        if path:
            try:
                cfg = json.loads(Path(path).read_text())[str(mailbox)]
                if (
                    cfg["key"].startswith("ipb_live_")
                    and cfg["merchant"]
                    and cfg["application"]
                    and os.getenv("IMAIL_IPAY_ENABLED") == "1"
                ):
                    return cfg
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass
        raise HTTPException(503, "iPay is not configured for this mailbox")

    def available(mailbox):
        try:
            call_binding(mailbox)
            return True
        except HTTPException:
            return False

    def request(cfg, path, payload=None, key=None):
        method = "POST" if payload is not None else "GET"
        body = (
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
            if payload
            else b""
        )
        stamp, nonce = str(int(time.time())), uuid4().hex
        message = "\n".join(
            [stamp, nonce, method, path, hashlib.sha256(body).hexdigest()]
        )
        signature = hmac.new(
            cfg["key"].encode(), message.encode(), hashlib.sha256
        ).hexdigest()
        headers = {
            "Authorization": "Bearer " + cfg["key"],
            "X-IPB-Timestamp": stamp,
            "X-IPB-Nonce": nonce,
            "X-IPB-Signature": signature,
        }
        if key:
            headers.update({"Content-Type": "application/json", "Idempotency-Key": key})
        with httpx.Client(timeout=8, follow_redirects=False, trust_env=False) as client:
            result = client.request(
                method,
                "https://api.pay.ithute.co.ls" + path,
                content=body,
                headers=headers,
            )
            result.raise_for_status()
            return result.json()

    def matches(row, attempt):
        return (
            row["reference"] == attempt["reference"]
            and row["currency"] == "LSL"
            and Decimal(str(row["amount"])) == Decimal(attempt["amount"])
        )

    def examine(cfg, attempt):
        if (cfg["merchant"], cfg["application"]) != (
            attempt["merchant"],
            attempt["application"],
        ):
            return "review"
        if not attempt.get("session"):
            row = call_request(
                cfg,
                ROOT,
                dict(
                    amount=attempt["amount"],
                    currency="LSL",
                    reference=attempt["reference"],
                    expires_in_minutes=1440,
                ),
                attempt["reference"],
            )
            if (
                not matches(row, attempt)
                or not re.fullmatch(r"cs_[A-Za-z0-9]{12,22}", row["public_id"])
                or not re.fullmatch(
                    r"https://(portal\.)?pay\.ithute\.co\.ls/pay/chk_[A-Za-z0-9]{12,22}",
                    row["checkout_url"],
                )
            ):
                return "review"
            attempt.update(session=row["public_id"], candidate=row["checkout_url"])
        row = call_request(cfg, ROOT + "/" + attempt["session"] + "/collection")
        if (
            row["environment"] != "live"
            or row["session"] != attempt["session"]
            or row["merchant"] != attempt["merchant"]
            or row["application"] != attempt["application"]
            or not matches(row, attempt)
        ):
            return "review"
        payment = row["payment"]
        if payment is None:
            if attempt.get("intent"):
                return "review"
            deadline = datetime.fromisoformat(row["expires_at"])
            if deadline.tzinfo is None:
                return "review"
            if row["status"] == "expired" or (
                row["status"] == "open" and deadline <= datetime.now(timezone.utc)
            ):
                return "expired"
            if row["status"] != "open":
                return "review"
            attempt["expires"] = row["expires_at"]
            return "open"
        if (
            payment["provider"] != "mpesa"
            or not matches(payment, attempt)
            or not re.fullmatch(r"pi_[A-Za-z0-9]{12,22}", payment["id"])
            or payment["id"] != attempt.get("intent", payment["id"])
        ):
            return "review"
        attempt["intent"] = payment["id"]
        if payment["status"] == "succeeded":
            return "paid"
        if payment["status"] == row["status"] == "failed":
            return "failed"
        return "pending"

    def execute(db, mailbox, invoice, command):
        cfg = call_binding(mailbox)
        data = store.locked(db, mailbox, invoice, command.revision)
        current = data.get("ipay")
        if command.action == "check":
            if not current or current["status"] in TERMINAL:
                raise HTTPException(409, "Refresh invoice")
        else:
            if (command.action == "create" and current) or (
                command.action == "retry"
                and (not current or current["status"] not in {"failed", "expired"})
            ):
                raise HTTPException(
                    409, "Checkout already exists or not safe to replace"
                )
            source = store.read(db, mailbox, invoice)["data"]
            amount = store.balance(data)
            if (
                data["currency"] != "LSL"
                or not 0 < amount <= Decimal("999999999.99")
                or source.payment_url
            ):
                raise HTTPException(
                    422, "Use an unpaid LSL invoice without an existing payment link"
                )
            if current:
                data.setdefault("ipay_history", []).append(
                    {
                        k: current[k]
                        for k in ("reference", "session", "status", "intent", "amount")
                        if k in current
                    }
                )
            data["ipay"] = dict(
                reference="IM-" + uuid4().hex,
                amount=f"{amount:.2f}",
                status="creating",
                application=cfg["application"],
                merchant=cfg["merchant"],
            )
            if not current:
                db.execute(jobs.insert().values(invoice=invoice))
            db.execute(
                jobs.update()
                .where(jobs.c.invoice == invoice)
                .values(due=datetime.now(timezone.utc))
            )
            # Commit the stable request key before network I/O. A crash reuses it.
            store.persist(
                db, mailbox, invoice, command.revision, data, "Reserved iPay checkout"
            )
        return reconcile(db, mailbox, invoice, cfg)

    def reconcile(db, mailbox, invoice, cfg):
        c = store.ledger.c
        revision = db.scalar(
            select(c.revision)
            .where(c.id == invoice, c.mailbox_id == mailbox)
            .with_for_update()
        )
        if revision is None:
            raise HTTPException(404, "Invoice unavailable")
        data = store.locked(db, mailbox, invoice, revision)
        attempt = data["ipay"]
        original = dict(attempt)
        prior = attempt["status"]
        if prior in TERMINAL:
            return {"status": prior}
        try:
            status = examine(cfg, attempt)
        except (httpx.HTTPError, ValueError, InvalidOperation, KeyError, TypeError):
            status = "unavailable"
        now = datetime.now(timezone.utc)
        settlement = None
        if status == "paid":
            amount = Decimal(attempt["amount"])
            receipt = "iPay-" + attempt["intent"]
            if amount != store.balance(data) or any(
                p["receipt"].lower() == receipt.lower() for p in data["payments"]
            ):
                status = "review"
            else:
                settlement = attempt["intent"]
                data["payments"].append(
                    dict(
                        kind="payment",
                        channel="ipay",
                        amount=attempt["amount"],
                        receipt=receipt,
                        recorded=now.isoformat(),
                    )
                )
                attempt["recorded"] = now.isoformat()
        attempt["status"] = status
        delay = 600 if status in {"review", "unavailable"} else 60
        due = None if status in TERMINAL else now + timedelta(seconds=delay)
        try:
            db.execute(
                jobs.update()
                .where(jobs.c.invoice == invoice)
                .values(due=due, settlement=settlement)
            )
            if prior != status or attempt != original:
                store.persist(db, mailbox, invoice, revision, data, "iPay · " + status)
            else:
                db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Payment already recorded") from exc
        return {"status": status}

    def document(db, mailbox, invoice, kind):
        c = store.ledger.c
        revision = db.scalar(
            select(c.revision).where(c.id == invoice, c.mailbox_id == mailbox)
        )
        if not revision:
            raise HTTPException(404, "Invoice unavailable")
        data = store.locked(db, mailbox, invoice, revision)
        source = store.read(db, mailbox, invoice)["data"]
        attempt = data.get("ipay", {})
        if kind == "receipt" and attempt.get("status") == "paid":
            source = docs.Document(
                kind="receipt",
                company=source.company,
                contact=source.contact,
                logo=source.logo,
                accent=source.accent,
                layout=source.layout,
                letterhead=source.letterhead,
                primary_color=source.primary_color,
                secondary_color=source.secondary_color,
                tagline=source.tagline,
                registration=source.registration,
                vat_number=source.vat_number,
                party=source.party,
                currency="LSL",
                issued=datetime.fromisoformat(attempt["recorded"])
                .astimezone(store.LOCAL)
                .date(),
                detail="M-PESA via iPay",
                reference="MP-" + attempt["reference"][3:23],
                items=[
                    docs.Line(
                        description="Payment for invoice " + source.reference,
                        price=attempt["amount"],
                    )
                ],
                notes="iPay payment reference " + attempt["intent"],
            )
        elif (
            kind == "invoice"
            and attempt.get("status") == "open"
            and datetime.fromisoformat(attempt["expires"]) > datetime.now(timezone.utc)
        ):
            source.payment_url = attempt["candidate"]
            source.notes = (
                f"Payable via iPay: LSL {attempt['amount']}. Link expires {attempt['expires']}. "
                + source.notes
            )
        else:
            raise HTTPException(409, "Refresh the payment status first")
        address = db.scalar(select(Mailbox.address).where(Mailbox.id == mailbox))
        result = docs.render(source, address)
        return {"filename": result["filename"], "content": result["pdf_base64"]}

    def tick():
        # Claim only due jobs. The ledger lock serializes manual and background checks.
        with SessionLocal() as db:
            rows = db.execute(
                select(jobs.c.invoice, store.ledger.c.mailbox_id)
                .join(store.ledger, jobs.c.invoice == store.ledger.c.id)
                .join(Mailbox, Mailbox.id == store.ledger.c.mailbox_id)
                .where(
                    jobs.c.due <= datetime.now(timezone.utc),
                    Mailbox.status == MailboxStatus.active,
                )
                .order_by(jobs.c.due)
                .limit(20)
            ).all()
            for invoice, mailbox in rows:
                try:
                    claimed = db.execute(
                        jobs.update()
                        .where(
                            jobs.c.invoice == invoice,
                            jobs.c.due <= datetime.now(timezone.utc),
                        )
                        .values(due=datetime.now(timezone.utc) + timedelta(minutes=3))
                    )
                    db.commit()
                    if claimed.rowcount:
                        reconcile(db, mailbox, invoice, call_binding(mailbox))
                except Exception:
                    db.rollback()
                    logger.warning("iMail checkout check postponed")

    async def worker():
        while True:
            await asyncio.sleep(15)
            try:
                await asyncio.to_thread(tick)
            except Exception:
                logger.warning("iMail checkout queue unavailable")

    lifespan = lifespan_for(
        services=push_lifespan,
        checkout_worker=worker,
        checkout_enabled=lambda: os.getenv("IMAIL_IPAY_ENABLED") == "1",
    )

    if call_binding is None:
        call_binding = binding
    if call_request is None:
        call_request = request
    return SimpleNamespace(
        jobs=jobs,
        FileKind=FileKind,
        TERMINAL=TERMINAL,
        ROOT=ROOT,
        logger=logger,
        Command=Command,
        binding=binding,
        available=available,
        request=request,
        matches=matches,
        examine=examine,
        execute=execute,
        reconcile=reconcile,
        document=document,
        tick=tick,
        worker=worker,
        lifespan=lifespan,
    )
