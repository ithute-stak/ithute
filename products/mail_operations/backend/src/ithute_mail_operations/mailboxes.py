from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from fastapi import HTTPException
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from .addresses import normalize_local_part, mailbox_address, utcnow


@dataclass(frozen=True)
class Mailboxes:
    models: object
    node: type
    stale_seconds: int
    domain: Callable
    mailbox: Callable
    entitlement: Callable
    hash_password: Callable
    sync: Callable
    audit: Callable
    serialize: Callable

    def create_mailbox(self, db, tenant_id, current, payload):
        domain = self.domain(db, tenant_id, payload.domain_id)
        try:
            self.entitlement(
                db, tenant_id, "mailbox", requested_storage_bytes=payload.quota_bytes
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        try:
            local = normalize_local_part(payload.local_part)
            address = mailbox_address(local, domain.ascii_name)
            password_hash = self.hash_password(payload.password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if db.scalar(
            select(self.models.Mailbox).where(self.models.Mailbox.address == address)
        ) or db.scalar(
            select(self.models.DistributionGroup).where(
                self.models.DistributionGroup.address == address
            )
        ):
            raise HTTPException(status_code=409, detail="Address is already in use")
        mail_node_id = None
        if payload.storage_type == self.models.MailboxStorageType.external:
            if payload.mail_node_id is None:
                raise HTTPException(
                    status_code=422, detail="External storage requires a mail node"
                )
            node = db.scalar(
                select(self.node).where(
                    self.node.id == payload.mail_node_id,
                    self.node.status == "active",
                    self.node.role.in_(("imap", "combined")),
                    or_(
                        self.node.tenant_id.is_(None), self.node.tenant_id == tenant_id
                    ),
                    self.node.smtp_ready.is_(True),
                    self.node.imap_ready.is_(True),
                    self.node.tls_ready.is_(True),
                    self.node.backup_ready.is_(True),
                )
            )
            fresh = bool(
                node
                and node.last_heartbeat_at
                and (
                    datetime.now(timezone.utc) - node.last_heartbeat_at
                ).total_seconds()
                <= self.stale_seconds
            )
            if node is None or not fresh:
                raise HTTPException(
                    status_code=409,
                    detail="Selected mail node is unavailable or not production-ready",
                )
            mail_node_id = node.id

        item = self.models.Mailbox(
            tenant_id=tenant_id,
            domain_id=domain.id,
            local_part=local,
            address=address,
            display_name=payload.display_name,
            password_hash=password_hash,
            quota_bytes=payload.quota_bytes,
            storage_type=payload.storage_type,
            mail_node_id=mail_node_id,
            created_by_user_id=current.id,
        )
        db.add(item)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=409, detail="Mailbox address already exists"
            ) from exc
        self.sync(db, item)
        self.audit(
            db,
            tenant_id,
            current,
            "mailbox.create",
            "mailbox",
            str(item.id),
            {
                "address": address,
                "storage_type": item.storage_type.value,
                "mail_node_id": str(item.mail_node_id) if item.mail_node_id else None,
            },
        )
        db.commit()
        db.refresh(item)
        return self.serialize(item)

    def update_mailbox(self, db, tenant_id, current, mailbox_id, payload):
        item = self.mailbox(db, tenant_id, mailbox_id)
        if item.status == self.models.MailboxStatus.archived:
            raise HTTPException(status_code=409, detail="Archived mailbox is read-only")
        if payload.display_name is not None:
            item.display_name = payload.display_name
        if payload.quota_bytes is not None:
            delta = max(0, payload.quota_bytes - item.quota_bytes)
            if delta:
                try:
                    self.entitlement(
                        db, tenant_id, "storage", requested_storage_bytes=delta
                    )
                except ValueError as exc:
                    raise HTTPException(status_code=409, detail=str(exc)) from exc
            item.quota_bytes = payload.quota_bytes
        self.sync(db, item)
        self.audit(db, tenant_id, current, "mailbox.update", "mailbox", str(item.id))
        db.commit()
        db.refresh(item)
        return self.serialize(item)

    def change_mailbox_password(self, db, tenant_id, current, mailbox_id, payload):
        item = self.mailbox(db, tenant_id, mailbox_id)
        if item.status == self.models.MailboxStatus.archived:
            raise HTTPException(status_code=409, detail="Archived mailbox is read-only")
        try:
            item.password_hash = self.hash_password(payload.password)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        item.password_changed_at = utcnow()
        self.sync(db, item)
        self.audit(
            db, tenant_id, current, "mailbox.password_change", "mailbox", str(item.id)
        )
        db.commit()
        return {"id": str(item.id), "password_changed_at": item.password_changed_at}

    def suspend_mailbox(self, db, tenant_id, current, mailbox_id):
        item = self.mailbox(db, tenant_id, mailbox_id)
        if item.status == self.models.MailboxStatus.archived:
            raise HTTPException(
                status_code=409, detail="Archived mailbox cannot be suspended"
            )
        item.status = self.models.MailboxStatus.suspended
        self.sync(db, item)
        self.audit(db, tenant_id, current, "mailbox.suspend", "mailbox", str(item.id))
        db.commit()
        db.refresh(item)
        return self.serialize(item)

    def restore_mailbox(self, db, tenant_id, current, mailbox_id):
        item = self.mailbox(db, tenant_id, mailbox_id)
        if item.status == self.models.MailboxStatus.archived:
            raise HTTPException(
                status_code=409, detail="Archived mailbox cannot be restored"
            )
        item.status = self.models.MailboxStatus.active
        self.sync(db, item)
        self.audit(db, tenant_id, current, "mailbox.restore", "mailbox", str(item.id))
        db.commit()
        db.refresh(item)
        return self.serialize(item)

    def archive_mailbox(self, db, tenant_id, current, mailbox_id):
        item = self.mailbox(db, tenant_id, mailbox_id)
        item.status = self.models.MailboxStatus.archived
        self.sync(db, item)
        self.audit(db, tenant_id, current, "mailbox.archive", "mailbox", str(item.id))
        db.commit()
        db.refresh(item)
        return self.serialize(item)
