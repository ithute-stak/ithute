from dataclasses import dataclass
from typing import Callable
from uuid import UUID
from sqlalchemy import select, func, or_
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException
from . import storage as m
from .addresses import validate_mailbox_password, utcnow
from .mailboxes import Mailboxes
from .routing import route_tables, MailRoutingSyncError
from .monitoring import node_ready, overall_status


@dataclass(frozen=True)
class Domain:
    tenant_id: UUID
    id: UUID
    ascii_name: str
    status: str
    mail_enabled: bool


@dataclass(frozen=True)
class Package:
    tenant_id: UUID
    active: bool
    mailboxes: int
    bytes_limit: int


@dataclass(frozen=True)
class QueueSnapshot:
    tenant_id: UUID
    id: UUID
    deferred: tuple[str, ...]


@dataclass(frozen=True)
class SigningKey:
    tenant_id: UUID
    domain_id: UUID
    selector: str
    public_key_b64: str


def mailbox(db, tenant, key):
    row = db.scalar(
        select(m.Mailbox).where(m.Mailbox.tenant_id == tenant, m.Mailbox.id == key)
    )
    if not row:
        raise HTTPException(404, "Unknown mailbox")
    return row


def serialize(row):
    return dict(
        id=row.id,
        tenant_id=row.tenant_id,
        domain_id=row.domain_id,
        address=row.address,
        display_name=row.display_name,
        status=row.status,
        quota_bytes=row.quota_bytes,
        storage_type=row.storage_type,
        mail_node_id=row.mail_node_id,
        sync="pending",
    )


def audit(db, tenant, actor, action, kind, key, metadata=None):
    db.add(m.Audit(tenant_id=tenant, actor=actor.id, action=action, resource=key))


def sync(db, row):
    pending = db.get(m.PendingSync, row.id)
    if not pending:
        pending = m.PendingSync(mailbox_id=row.id, revision=0)
        db.add(pending)
    pending.revision += 1
    pending.status = row.status.value


@dataclass(frozen=True)
class Operations:
    sessions: sessionmaker
    lookup: Callable[[UUID, UUID], Domain | None] | None
    package: Callable[[UUID], Package | None] | None
    hasher: Callable[[str], str]
    gateway: str
    mail_hostname: str
    stale_seconds: int = 300
    queue: Callable[[UUID], QueueSnapshot | None] | None = None
    signing_key: Callable[[UUID, UUID], SigningKey | None] | None = None

    def domain(self, db, tenant, key):
        # An omitted adapter and an unreachable adapter both deny operations
        # requiring fresh proof. A trusted adapter returning no row is still 404.
        try:
            if self.lookup is None:
                raise OSError("Domain adapter not configured")
            row = self.lookup(tenant, key)
        except OSError:
            raise HTTPException(503, "Domain verification unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if not row or (row.tenant_id, row.id) != (tenant, key):
            raise HTTPException(404, "Unknown domain")
        if row.status != "verified" or row.mail_enabled is not True:
            raise HTTPException(409, "Verified mail domain required")
        return row

    def entitlement(self, db, tenant, resource, *, requested_storage_bytes):
        try:
            if self.package is None:
                raise OSError("Package adapter not configured")
            plan = self.package(tenant)
        except OSError:
            raise HTTPException(503, "Mail package unavailable",
                                headers={"Cache-Control": "private, no-store"}) from None
        if not plan or plan.tenant_id != tenant or plan.active is not True:
            raise ValueError("Inactive mail package")
        count, used = db.execute(
            select(func.count(), func.sum(m.Mailbox.quota_bytes)).where(
                m.Mailbox.tenant_id == tenant,
                m.Mailbox.status != m.MailboxStatus.archived,
            )
        ).one()
        if (
            count + int(resource == "mailbox") > plan.mailboxes
            or (used or 0) + requested_storage_bytes > plan.bytes_limit
        ):
            raise ValueError("Mail package limit reached")

    def hash_password(self, password):
        validate_mailbox_password(password)
        digest = self.hasher(password)
        if not digest or digest == password:
            raise HTTPException(503, "Password adapter unavailable")
        return digest

    def workflows(self):
        return Mailboxes(
            m,
            m.MailNode,
            self.stale_seconds,
            self.domain,
            mailbox,
            self.entitlement,
            self.hash_password,
            sync,
            audit,
            serialize,
        )

    def nodes(self, db, tenant):
        return db.scalars(
            select(m.MailNode).where(
                or_(m.MailNode.tenant_id == tenant, m.MailNode.tenant_id.is_(None))
            )
        ).all()

    def health(self, db, tenant):
        nodes = self.nodes(db, tenant)
        active = [n for n in nodes if n.status == "active"]

        def fresh(n):
            return (
                n.last_heartbeat_at
                and 0
                <= (utcnow() - n.last_heartbeat_at).total_seconds()
                <= self.stale_seconds
            )

        ready = [n for n in active if node_ready(n, fresh)]
        return dict(
            active=len(active),
            ready=len(ready),
            status=overall_status(active, ready, {}, []) if active else "unknown",
        )

    def routes(self, db, tenant, key):
        domain = self.domain(db, tenant, key)

        def rows(model, condition):
            return db.scalars(
                select(model).where(
                    model.tenant_id == tenant, model.domain_id == key, condition
                )
            ).all()

        try:
            return route_tables(
                [domain],
                self.nodes(db, tenant),
                rows(m.Mailbox, m.Mailbox.status == m.MailboxStatus.active),
                lambda: rows(m.MailAlias, m.MailAlias.active),
                lambda: rows(m.DistributionGroup, m.DistributionGroup.active),
                self.stale_seconds,
                self.gateway,
            )
        except MailRoutingSyncError as exc:
            raise HTTPException(409, "Routing target unavailable") from exc


@dataclass(frozen=True)
class MailboxIdentity:
    tenant_id: UUID
    domain_id: UUID
    mailbox_id: UUID
    address: str


def active_identity(service, tenant, key):
    """Resolve an already authorized iMail binding, never a fallback account or credentials."""
    with service.sessions() as db:
        row = db.scalar(
            select(m.Mailbox).where(
                m.Mailbox.tenant_id == tenant,
                m.Mailbox.id == key,
                m.Mailbox.status == m.MailboxStatus.active,
            )
        )
        if row is None:
            return None
        # This optional binding cannot attest an active mailbox without
        # fresh domain evidence. Do not turn transport failure into a binding.
        if service.lookup is None:
            return None
        domain = service.lookup(tenant, row.domain_id)
        if (
            not domain
            or (domain.tenant_id, domain.id) != (tenant, row.domain_id)
            or domain.status != "verified"
            or domain.mail_enabled is not True
        ):
            return None
        if row.address != f"{row.local_part}@{domain.ascii_name.lower().rstrip('.')}":
            return None
        return MailboxIdentity(tenant, row.domain_id, row.id, row.address)
