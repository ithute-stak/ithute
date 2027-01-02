"""One complete Customer Operations ticket and its messages per approved v1 unit."""

from dataclasses import dataclass, field, fields
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, text
from .source_contract import freeze_source, require_current_target
from ithute_customer_operations import storage as m
from ithute_shared.login.organisations import organisations
from .target_contract import require_history_store, require_owner_store

from .customer_history import require_events, require_inactive
from .customer_source import THREAD, require_source


@dataclass(frozen=True, repr=False)
class ScopeV1:
    tenant: UUID
    ticket: UUID
    actors: tuple[UUID, ...]
    messages: tuple[UUID, ...]
    internal: tuple[UUID, ...]

    def validate(self):
        if not all(isinstance(k, UUID) and k.int for k in (self.tenant, self.ticket)):
            raise ValueError("Expected tenant and ticket UUIDs")
        for values in (self.actors, self.messages, self.internal):
            if (
                not isinstance(values, tuple)
                or not all(isinstance(key, UUID) and key.int for key in values)
                or len(values) != len(set(values))
            ):
                raise ValueError("Duplicate or invalid dependency")
        if not self.actors:
            raise ValueError("Missing approved actors")


@dataclass(frozen=True, repr=False)
class Ticket:
    id: UUID
    ticket_number: str
    tenant_id: UUID
    created_by_user_id: UUID
    assigned_to_user_id: UUID | None
    subject: str
    category: str
    description: str
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


@dataclass(frozen=True, repr=False)
class Message:
    id: UUID
    ticket_id: UUID
    author_user_id: UUID | None
    author_role: str
    body: str
    is_internal: bool
    created_at: datetime


@dataclass(frozen=True)
class ThreadV1:
    ticket: Ticket = field(repr=False)
    messages: tuple[Message, ...] = field(repr=False)


@dataclass(frozen=True, repr=False)
class AssignedScopeV2(ScopeV1):
    """One member, one assignee and an explicit staff author for each staff reply."""

    creator: UUID
    assignee: UUID
    membership: UUID
    staff_messages: tuple[tuple[UUID, UUID], ...]

    def validate(self):
        super().validate()
        if (
            not all(
                isinstance(x, UUID) and x.int
                for x in (self.creator, self.assignee, self.membership)
            )
            or self.creator == self.assignee
            or not isinstance(self.staff_messages, tuple)
            or not all(
                isinstance(pair, tuple)
                and len(pair) == 2
                and all(isinstance(x, UUID) and x.int for x in pair)
                for pair in self.staff_messages
            )
        ):
            raise ValueError("Ambiguous support actor approval")
        authors = dict(self.staff_messages)
        if (
            len(authors) != len(self.staff_messages)
            or self.creator in authors.values()
            or set(self.actors) != {self.creator, self.assignee, *authors.values()}
            or not set(self.internal) <= authors.keys() <= set(self.messages)
        ):
            raise ValueError("Missing or conflicting staff assignment")


@dataclass(frozen=True, repr=False)
class AssignedThreadV2(ThreadV1):
    membership: UUID


def require_authority(db, scope):
    from .source_contract import require_keys

    db.execute(text("""
        LOCK TABLE ONLY public.tenants, ONLY public.tenant_memberships, ONLY public.users
        IN ACCESS SHARE MODE
    """))
    require_keys(
        db,
        (*THREAD, "tenants", "tenant_memberships", "users"),
        {("tenant_memberships", ("tenant_id", "user_id"))},
        {
            ("support_tickets", "tenant_id", "tenants"),
            ("support_tickets", "created_by_user_id", "users"),
            ("support_tickets", "assigned_to_user_id", "users"),
            ("support_ticket_messages", "author_user_id", "users"),
            ("tenant_memberships", "user_id", "users"),
            ("tenant_memberships", "tenant_id", "tenants"),
        },
    )
    membership = db.scalar(
        text("""
        SELECT m.id FROM public.tenant_memberships m
        JOIN public.users u ON u.id=m.user_id
        JOIN public.users staff ON staff.id=:staff
        JOIN public.tenants t ON t.id=m.tenant_id
        WHERE m.tenant_id=:tenant AND m.user_id=:creator AND m.id=:membership
          AND m.status::text='active' AND u.is_active IS TRUE
          AND u.is_platform_owner IS FALSE AND staff.is_active IS TRUE
          AND staff.is_platform_owner IS TRUE
    """),
        dict(
            tenant=scope.tenant,
            creator=scope.creator,
            staff=scope.assignee,
            membership=scope.membership,
        ),
    )
    if membership != scope.membership:
        raise ValueError("Unverified customer membership or support authority")
    staff = set(scope.actors) - {scope.creator}
    verified = db.scalars(
        text("""
        SELECT id FROM public.users
        WHERE id=ANY(CAST(:staff AS uuid[])) AND is_active IS TRUE AND is_platform_owner IS TRUE
    """),
        {"staff": list(staff)},
    )
    if set(verified) != staff:
        raise ValueError("Unverified staff author")
    return membership


def validate(scope, batch):
    scope.validate()
    if (
        not isinstance(batch, ThreadV1)
        or not isinstance(batch.ticket, Ticket)
        or not isinstance(batch.messages, tuple)
        or not all(isinstance(row, Message) for row in batch.messages)
    ):
        raise ValueError("Expected a complete v1 thread")
    if isinstance(scope, AssignedScopeV2) != isinstance(batch, AssignedThreadV2):
        raise ValueError("Wrong support authority version")
    ticket = batch.ticket
    if isinstance(scope, AssignedScopeV2):
        if (
            ticket.created_by_user_id,
            ticket.assigned_to_user_id,
            batch.membership,
        ) != (scope.creator, scope.assignee, scope.membership):
            raise ValueError("Support roles changed")
        staff_messages = dict(scope.staff_messages)
        for row in batch.messages:
            expected = (
                (staff_messages[row.id], "platform")
                if row.id in staff_messages
                else (scope.creator, "customer")
            )
            if (row.author_user_id, row.author_role) != expected:
                raise ValueError("Unexpected message author or role")
    if (ticket.tenant_id, ticket.id) != (scope.tenant, scope.ticket):
        raise ValueError("Unexpected ticket owner")
    if (
        not isinstance(ticket.created_by_user_id, UUID)
        or len(batch.messages) != len(scope.messages)
        or {row.id for row in batch.messages} != set(scope.messages)
    ):
        raise ValueError("Incomplete thread")
    if {row.id for row in batch.messages if row.is_internal} != set(scope.internal):
        raise ValueError("Unexpected internal message visibility")
    actors = {ticket.created_by_user_id, ticket.assigned_to_user_id}
    for row in batch.messages:
        if row.ticket_id != ticket.id or type(row.is_internal) is not bool:
            raise ValueError("Wrong message parent or visibility")
        if row.is_internal and (
            row.author_role != "platform" or row.author_user_id is None
        ):
            raise ValueError("Unverified internal note")
        actors.add(row.author_user_id)
    if actors - {None} != set(scope.actors):
        raise ValueError("Unexpected thread actors")
    for entry in (ticket, *batch.messages):
        table = m.SupportTicket if isinstance(entry, Ticket) else m.SupportTicketMessage
        for f in fields(entry):
            column = table.__table__.c[f.name]
            value = getattr(entry, f.name)
            if value is None and column.nullable:
                continue
            if f.name in ("priority", "status"):
                if value not in column.type.enums:
                    raise ValueError("Unsupported ticket state")
            elif not isinstance(value, column.type.python_type):
                raise ValueError("Wrong thread field type")
            if isinstance(value, str) and (
                "\x00" in value
                or (column.type.length and len(value) > column.type.length)
            ):
                raise ValueError("Invalid text field")
            if isinstance(value, datetime) and value.utcoffset() is None:
                raise ValueError("Missing timestamp timezone")
    if (
        not ticket.ticket_number.strip()
        or ticket.updated_at < ticket.created_at
        or (ticket.closed_at and ticket.closed_at < ticket.created_at)
        or any(row.created_at < ticket.created_at for row in batch.messages)
    ):
        raise ValueError("Invalid ticket history")


def snapshot(source, scope):
    """Select an entire approved thread in one read-only source snapshot."""
    scope.validate()
    with source.connect() as db, db.begin():
        freeze_source(db)
        require_source(db, THREAD)
        ticket = db.execute(
            text("""
            SELECT id,ticket_number,tenant_id,created_by_user_id,assigned_to_user_id,
                   subject,category,description,status::text,priority::text,
                   created_at,updated_at,closed_at
            FROM public.support_tickets
            WHERE tenant_id=:tenant AND id=:ticket
        """),
            dict(tenant=scope.tenant, ticket=scope.ticket),
        ).one_or_none()
        if ticket is None:
            raise ValueError("Approved ticket unavailable")
        messages = tuple(
            Message(*row)
            for row in db.execute(
                text("""
            SELECT id,ticket_id,author_user_id,author_role,body,is_internal,created_at
            FROM public.support_ticket_messages WHERE ticket_id=:ticket ORDER BY id
        """),
                dict(ticket=scope.ticket),
            )
        )
        if isinstance(scope, AssignedScopeV2):
            batch = AssignedThreadV2(
                Ticket(*ticket), messages, require_authority(db, scope)
            )
        else:
            batch = ThreadV1(Ticket(*ticket), messages)
        validate(scope, batch)
        return batch


def stage(db, batch, scope, *, apply=False, operator=None):
    """Never fill gaps in an existing thread. Reject any partial or changed target."""
    require_current_target(db)
    if (
        not db.in_transaction()
        or type(apply) is not bool
        or (apply and (not isinstance(operator, UUID) or not operator.int))
    ):
        raise ValueError("Explicit target transaction and apply operator required")
    validate(scope, batch)
    if apply and operator in scope.actors:
        raise ValueError("Separate import operator required")

    def read(query):
        return db.execute(query.with_for_update() if apply else query)

    require_owner_store(db, "customer_operations", m.Account.__table__, apply=apply)
    require_history_store(
        db,
        m.SupportTicket.__table__,
        m.SupportTicketMessage.__table__,
        m.TicketContext.__table__,
        m.AuditLog.__table__,
        apply=apply,
    )
    if (
        read(
            select(organisations.c.active).where(
                organisations.c.tenant == str(scope.tenant)
            )
        ).scalar_one_or_none()
        is not False
    ):
        raise ValueError("Inactive organisation required")
    if not read(
        select(m.Account.tenant_id).where(m.Account.tenant_id == scope.tenant)
    ).scalar_one_or_none():
        raise ValueError("Missing local product account")
    require_inactive(db, scope.tenant, scope.actors, apply=apply)

    tickets = m.SupportTicket.__table__
    messages = m.SupportTicketMessage.__table__

    def compare():
        if read(
            select(m.TicketContext.ticket_id).where(
                m.TicketContext.ticket_id == scope.ticket
            )
        ).first():
            raise ValueError("Linked ticket requires separate review")
        stored = read(
            select(*(tickets.c[f.name] for f in fields(Ticket))).where(
                or_(
                    tickets.c.id == scope.ticket,
                    tickets.c.ticket_number == batch.ticket.ticket_number,
                )
            )
        ).all()
        children = read(
            select(*(messages.c[f.name] for f in fields(Message)))
            .where(
                or_(
                    messages.c.id.in_(scope.messages),
                    messages.c.ticket_id == scope.ticket,
                )
            )
            .order_by(messages.c.id)
        ).all()
        require_events(
            read,
            "support.thread.seed.v1",
            "support_ticket",
            {scope.tenant: scope.ticket},
            {scope.tenant} if stored else set(),
            participants=scope.actors,
            operator=operator if apply else None,
        )
        if not stored and not children:
            return False
        if (
            len(stored) != 1
            or Ticket(*stored[0]) != batch.ticket
            or tuple(Message(*row) for row in children)
            != tuple(sorted(batch.messages, key=lambda m: m.id))
        ):
            raise ValueError("Existing ticket or thread differs")
        return True

    exists = compare()
    if apply and not exists:
        with db.begin_nested():
            db.execute(
                tickets.insert().values(
                    {f.name: getattr(batch.ticket, f.name) for f in fields(Ticket)}
                )
            )
            for message in batch.messages:
                db.execute(
                    messages.insert().values(
                        {f.name: getattr(message, f.name) for f in fields(Message)}
                    )
                )
            db.execute(
                m.AuditLog.__table__.insert().values(
                    tenant_id=scope.tenant,
                    actor_user_id=operator,
                    action="support.thread.seed.v1",
                    resource_type="support_ticket",
                    resource_id=str(scope.ticket),
                )
            )
            if not compare():
                raise ValueError("Incomplete target thread")
    return dict(
        tickets=1,
        messages=len(batch.messages),
        internal=sum(m.is_internal for m in batch.messages),
        matching=exists,
        inserted=bool(apply and not exists),
    )
