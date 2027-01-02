"""Offline v1 and v2 mapping for disabled Developer clients, without access grants."""

from dataclasses import astuple, dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import tomllib
from uuid import UUID, uuid5

from sqlalchemy import func, select, text

from ithute_developer import storage as m
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts

from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import require_history_store, require_owner_store


@dataclass(frozen=True, repr=False)
class DisabledClientV1:
    key: UUID
    tenant: UUID
    company: str
    owner: UUID
    membership: UUID
    client_id: str
    name: str
    product: str
    scopes: tuple[str, ...]
    created: datetime

    def validate(self):
        catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
        if (
            any(
                type(i) is not UUID or not i.int
                for i in (self.key, self.tenant, self.owner, self.membership)
            )
            or type(self.created) is not datetime
            or self.created.utcoffset() is None
            or type(self.product) is not str
            or self.product not in tomllib.loads(catalog.read_text())["products"]
            or type(self.client_id) is not str
            or not re.fullmatch("[a-z0-9][a-z0-9_.-]{1,159}", self.client_id)
            or any(
                type(s) is not str or s.strip() != s or not s.isprintable()
                for s in (self.name, self.company)
            )
            or not 2 <= len(self.name) <= 100
            or not 1 <= len(self.company) <= 256
            or type(self.scopes) is not tuple
            or not 1 <= len(self.scopes) <= 50
            or any(
                type(s) is not str
                or not re.fullmatch("[a-z][a-z0-9_.:-]{0,99}", s)
                or not s.startswith(self.product + ".")
                or len(s) <= len(self.product) + 1
                for s in self.scopes
            )
            or tuple(sorted(set(self.scopes))) != self.scopes
        ):
            raise ValueError("Invalid reviewed Developer client")


def snapshot(source, approved):
    """Check an explicit tenant decision. Never derive one from owner_ref alone."""
    if type(approved) is not DisabledClientV1:
        raise ValueError("Independent client review required")
    approved.validate()
    with source.begin() as db:
        _prepare_source(db)
        return _read_client(db, approved)


def _owner(rows):
    """One ordered and independently reviewed set of disabled v1 records."""
    if type(rows) is not tuple or len(rows) < 2:
        raise ValueError("Use the single-client rehearsal for one record")
    for row in rows:
        if type(row) is not DisabledClientV1:
            raise ValueError("Expected a disabled client review")
        row.validate()
    if (
        len({(r.tenant, r.company, r.owner, r.membership) for r in rows}) != 1
        or len({r.client_id for r in rows}) != len(rows)
        or [r.key for r in rows] != sorted({r.key for r in rows})
    ):
        raise ValueError("Mixed owner, duplicate or unordered client review")
    return rows[0].owner


def snapshot_owner(source, approved):
    """Freeze the entire owner scope before filtering by status or product."""
    owner = _owner(approved)
    with source.begin() as db:
        _prepare_source(db)
        # A free-form reference could be an alias of this owner. Require a
        # canonical user mapping for every client in this bounded extract.
        if db.scalar(text("""
            SELECT EXISTS (
                SELECT FROM public.ithute_developer_clients c
                LEFT JOIN public.users u ON u.id::text=c.owner_ref
                WHERE u.id IS NULL
            )
        """)):
            raise ValueError("Unresolved client ownership in source")
        keys = db.scalars(
            text("""
            SELECT id FROM public.ithute_developer_clients
            WHERE owner_ref=:owner ORDER BY id
        """),
            {"owner": str(owner)},
        ).all()
        if keys != [row.key for row in approved]:
            raise ValueError("Incomplete client inventory")
        return tuple(_read_client(db, row) for row in approved)


def _prepare_source(db):
    freeze_source(db)
    db.execute(text("""
        LOCK TABLE ONLY public.ithute_developer_clients,
            ONLY public.ithute_webhook_subscriptions, ONLY public.tenants,
            ONLY public.users, ONLY public.tenant_memberships IN ACCESS SHARE MODE NOWAIT
    """))
    require_keys(
        db,
        {
            "ithute_developer_clients",
            "ithute_webhook_subscriptions",
            "tenants",
            "users",
            "tenant_memberships",
        },
        {
            ("ithute_developer_clients", ("client_id",)),
            ("tenant_memberships", ("tenant_id", "user_id")),
        },
        {
            ("tenant_memberships", "tenant_id", "tenants"),
            ("tenant_memberships", "user_id", "users"),
        },
    )
    # Only the known, validated cascading webhook dependency is supported.
    if db.execute(text("""
        SELECT f.conrelid='public.ithute_webhook_subscriptions'::regclass,
               f.convalidated, f.confdeltype, cardinality(f.conkey), a.attname, b.attname
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_attribute a ON a.attrelid=f.conrelid AND a.attnum=f.conkey[1]
        JOIN pg_catalog.pg_attribute b ON b.attrelid=f.confrelid AND b.attnum=f.confkey[1]
        WHERE f.contype='f' AND f.confrelid='public.ithute_developer_clients'::regclass
    """)).all() != [(True, True, "c", 1, "developer_client_id", "id")]:
        raise ValueError("Unexpected Developer client dependencies")


def _read_client(db, approved):
    rows = db.execute(
        text("""
        SELECT c.id,t.id,t.name,u.id,m.id,c.client_id,c.name,
               c.allowed_products_json,c.scopes_json,c.created_at
        FROM public.ithute_developer_clients c
        JOIN public.users u ON c.owner_ref=u.id::text
        JOIN public.tenant_memberships m ON m.user_id=u.id
        JOIN public.tenants t ON t.id=m.tenant_id
        WHERE c.id=:key AND c.is_active IS FALSE
          AND c.metadata_json::jsonb='{}'::jsonb
          AND t.status::text='active' AND t.approved_at<=c.created_at
          AND t.rejected_at IS NULL AND t.rejection_reason IS NULL
          AND u.is_active AND u.created_at<=c.created_at
          AND m.status::text='active' AND m.created_at<=c.created_at
          AND NOT EXISTS (SELECT FROM public.tenant_memberships also
                          WHERE also.user_id=u.id AND also.id<>m.id)
          AND NOT EXISTS (SELECT FROM public.ithute_webhook_subscriptions w
                          WHERE w.developer_client_id=c.id)
          AND NOT EXISTS (SELECT FROM public.ithute_developer_clients other
                          WHERE other.id<>c.id AND lower(btrim(other.client_id,:pad))=c.client_id)
        LIMIT 2
    """),
        {"key": approved.key, "pad": " \t\r\n\f\v"},
    ).all()
    if (
        len(rows) != 1
        or rows[0].allowed_products_json != [approved.product]
        or rows[0].scopes_json != list(approved.scopes)
    ):
        raise ValueError("Missing, ambiguous or linked Developer client")
    row = rows[0]
    result = DisabledClientV1(
        *row[:7], approved.product, tuple(row.scopes_json), row.created_at
    )
    if result != approved:
        raise ValueError("Developer client differs from review")
    return result


def stage(db, batch, approved, *, apply=False, operator=None):
    """Caller owns the outer transaction. No API keys, active clients or webhooks."""
    _check_target(db, batch, approved, apply, operator)
    with db.begin_nested():
        require_history_store(db, *m.Base.metadata.tables.values(), apply=apply)
        return _reconcile(db, batch, apply, operator)


def stage_owner(db, batch, approved, *, apply=False, operator=None):
    """Stage one complete owner inventory, or reconcile its exact replay."""
    owner = _owner(batch)
    if _owner(approved) != owner or batch != approved:
        raise ValueError("Client inventory differs from review")
    _check_target(db, batch[0], approved[0], apply, operator)
    with db.begin_nested():
        require_history_store(db, *m.Base.metadata.tables.values(), apply=apply)
        expected = {row.key for row in batch}
        keys = _owner_inventory(db, owner)
        if keys and keys != expected:
            raise ValueError("Partial or conflicting target client inventory")
        results = [_reconcile(db, row, apply, operator) for row in batch]
        matched = sum(r["matched"] for r in results)
        inserted = sum(r["inserted"] for r in results)
        if matched != len(keys) or (apply and matched + inserted != len(expected)):
            raise ValueError("Owner inventory changed during reconciliation")
        if apply or matched:
            actors = db.scalars(
                select(m.AuditLog.actor_user_id).where(
                    m.AuditLog.resource_id.in_([str(key) for key in expected])
                )
            ).all()
            if (
                len(actors) != len(expected)
                or len(set(actors)) != 1
                or (apply and actors[0] != operator)
                or _owner_inventory(db, owner) != expected
            ):
                raise ValueError(
                    "Incomplete inventory or inconsistent operator history"
                )
            if inserted:
                for row in batch:
                    if not _reconcile(db, row, False, operator)["matched"]:
                        raise ValueError("Incomplete staged inventory")
        return dict(source=len(batch), matched=matched, inserted=inserted)


@dataclass(frozen=True, repr=False)
class MembershipV2:
    owner: UUID
    membership: UUID
    role: str
    user_created: datetime
    joined: datetime


@dataclass(frozen=True, repr=False)
class InventoryV2:
    """One independently reviewed, single-tenant extract of disabled clients."""

    clients: tuple[DisabledClientV1, ...]
    memberships: tuple[MembershipV2, ...]
    operator: UUID
    tenant_created: datetime
    tenant_approved: datetime
    captured: datetime

    def validate(self):
        def instant(value):
            return type(value) is datetime and value.utcoffset() is not None

        if (
            type(self.clients) is not tuple
            or not self.clients
            or type(self.memberships) is not tuple
            or not self.memberships
            or type(self.operator) is not UUID
            or not self.operator.int
            or not all(
                map(instant, (self.tenant_created, self.tenant_approved, self.captured))
            )
            or not self.tenant_created <= self.tenant_approved <= self.captured
        ):
            raise ValueError("Invalid inventory review")
        for row in self.clients:
            if type(row) is not DisabledClientV1:
                raise ValueError("Expected disabled client record")
            row.validate()
        for entry in self.memberships:
            if (
                type(entry) is not MembershipV2
                or type(entry.owner) is not UUID
                or not entry.owner.int
                or type(entry.membership) is not UUID
                or not entry.membership.int
                or type(entry.role) is not str
                or entry.role
                not in {"tenant_admin", "dns_admin", "mail_admin", "auditor", "member"}
                or not instant(entry.joined)
                or not instant(entry.user_created)
                or max(entry.user_created, self.tenant_created) > entry.joined
                or entry.owner == self.operator
            ):
                raise ValueError("Invalid owner evidence")
        owners = {e.owner: e for e in self.memberships}
        if (
            [e.owner for e in self.memberships]
            != sorted({c.owner for c in self.clients})
            or len({e.membership for e in self.memberships}) != len(self.memberships)
            or len({(c.tenant, c.company) for c in self.clients}) != 1
            or [c.key for c in self.clients] != sorted({c.key for c in self.clients})
            or len({c.client_id for c in self.clients}) != len(self.clients)
            or any(
                owners[c.owner].membership != c.membership
                or not max(self.tenant_approved, owners[c.owner].joined)
                <= c.created
                <= self.captured
                for c in self.clients
            )
        ):
            raise ValueError("Incomplete, conflicting or unordered owner history")

    def receipt(self):
        # Pin every audit row to the same complete manifest, including the
        # reviewed operator and chronology. A digest does not establish trust.
        def encode(value):
            if isinstance(value, datetime):
                return value.astimezone(timezone.utc).isoformat()
            if isinstance(value, UUID):
                return str(value)
            raise ValueError("Invalid receipt value")

        body = json.dumps(astuple(self), default=encode, separators=(",", ":"))
        return sha256(body.encode()).hexdigest()


def snapshot_inventory(source, approved):
    """Account for every client in the supplied bounded source, before filtering."""
    if type(approved) is not InventoryV2:
        raise ValueError("Expected full client inventory")
    approved.validate()
    with source.begin() as db:
        _prepare_source(db)
        if db.scalars(
            text(
                "SELECT id FROM public.ithute_developer_clients ORDER BY id LIMIT :stop"
            ),
            {"stop": len(approved.clients) + 1},
        ).all() != [c.key for c in approved.clients]:
            raise ValueError("Unexpected or missing client in extract")
        clients = tuple(_read_client(db, row) for row in approved.clients)
        rows = db.execute(
            text("""
            SELECT u.id, m.id, m.role::text, u.created_at, m.created_at,
                   t.created_at, t.approved_at
            FROM public.tenant_memberships m
            JOIN public.users u ON u.id=m.user_id
            JOIN public.tenants t ON t.id=m.tenant_id
            WHERE t.id=:tenant AND EXISTS (
                SELECT FROM public.ithute_developer_clients c WHERE c.owner_ref=u.id::text
            )
            ORDER BY u.id
        """),
            {"tenant": clients[0].tenant},
        ).all()
        if tuple(MembershipV2(*r[:5]) for r in rows) != approved.memberships or any(
            tuple(r[5:]) != (approved.tenant_created, approved.tenant_approved)
            for r in rows
        ):
            raise ValueError("Membership or approval evidence changed")
        return replace(approved, clients=clients)


def stage_inventory(db, batch, approved, *, apply=False, operator=None):
    """Rehearse all reviewed owners together, with no partial repair or activation."""
    if type(batch) is not InventoryV2 or type(approved) is not InventoryV2:
        raise ValueError("Missing inventory evidence")
    approved.validate()
    batch.validate()
    if (
        batch != approved
        or type(apply) is not bool
        or (
            (apply or operator is not None)
            and (type(operator) is not UUID or operator != approved.operator)
        )
    ):
        raise ValueError("Inventory or operator differs from review")
    require_current_target(db)
    rows = approved.clients
    tenant = rows[0].tenant
    keys = {c.key for c in rows}
    receipt = approved.receipt()
    by_owner = {}
    for row in rows:
        by_owner.setdefault(row.owner, set()).add(row.key)

    def check_inventory():
        for model in (m.Request, m.ApiKey, m.Subscription):
            if (
                db.scalar(select(model.id).where(model.tenant_id == tenant).limit(1))
                is not None
            ):
                raise ValueError("Access history in disabled inventory")
        existing = set(
            db.scalars(select(m.Client.id).where(m.Client.tenant_id == tenant))
        )
        expected = {str(k) for k in existing}
        audit = db.execute(
            select(m.AuditLog.resource_id, m.AuditLog.actor_user_id).where(
                m.AuditLog.tenant_id == tenant
            )
        ).all()
        if (
            (existing and existing != keys)
            or len(audit) != len(existing)
            or set(audit) != {(key, approved.operator) for key in expected}
        ):
            raise ValueError("Partial, additional or conflicting Developer history")
        for owner, owned in by_owner.items():
            if _owner_inventory(db, owner) != owned.intersection(existing):
                raise ValueError("Unreviewed client ownership")
        return len(existing)

    with db.begin_nested():
        _check_target(db, rows[0], rows[0], apply, operator)
        for owner in by_owner:
            if owner != rows[0].owner:
                _require_inactive_owner(db, str(tenant), owner)
        require_history_store(db, *m.Base.metadata.tables.values(), apply=apply)
        before = check_inventory()
        results = [_reconcile(db, c, apply, operator, receipt=receipt) for c in rows]
        inserted = sum(r["inserted"] for r in results)
        matched = sum(r["matched"] for r in results)
        if (
            matched != before
            or check_inventory() != matched + inserted
            or (apply and matched + inserted != len(rows))
        ):
            raise ValueError("Incomplete inventory replay")
        return dict(
            source=len(rows), owners=len(by_owner), matched=matched, inserted=inserted
        )


def _owner_inventory(db, owner):
    for model in (m.Request, m.ApiKey, m.Subscription):
        if (
            db.scalar(select(model.id).where(model.owner_user_id == owner).limit(1))
            is not None
        ):
            raise ValueError("Owner access or webhook history requires review")
    return set(db.scalars(select(m.Client.id).where(m.Client.owner_user_id == owner)))


def _check_target(db, batch, approved, apply, operator):
    require_current_target(db)
    if (
        type(apply) is not bool
        or type(batch) is not DisabledClientV1
        or type(approved) is not DisabledClientV1
        or batch != approved
        or db.get_execution_options().get("schema_translate_map")
        or (
            apply
            and (
                type(operator) is not UUID
                or not operator.int
                or operator == batch.owner
            )
        )
    ):
        raise ValueError("Expected reviewed client and separate operator")
    approved.validate()
    batch.validate()
    require_owner_store(db, "developer", m.Account.__table__, apply=apply)
    tenant = str(batch.tenant)
    if (
        db.execute(
            select(organisations.c.name, organisations.c.active).where(
                organisations.c.tenant == tenant
            )
        ).all()
        != [(batch.company, False)]
        or db.scalar(
            select(m.Account.tenant_id).where(m.Account.tenant_id == batch.tenant)
        )
        != batch.tenant
    ):
        raise ValueError("Inactive mapped organisation required")
    _require_inactive_owner(db, tenant, batch.owner)


def _require_inactive_owner(db, tenant, owner):
    if db.execute(
        select(accounts.c.active, accounts.c.permissions).where(
            accounts.c.tenant == tenant, accounts.c.subject == str(owner)
        )
    ).all() != [(False, [])]:
        raise ValueError("Inactive mapped organisation and owner required")


def _reconcile(db, batch, apply, operator, *, receipt=None):
    client = m.Client.__table__
    audit = m.AuditLog.__table__
    values = dict(
        id=batch.key,
        tenant_id=batch.tenant,
        owner_user_id=batch.owner,
        client_id=batch.client_id,
        name=batch.name,
        product=batch.product,
        active=False,
        scopes=list(batch.scopes),
        created_at=batch.created,
    )
    action = (
        "seed.developer.disabled.v1"
        if receipt is None
        else "seed.developer.inventory.v2"
    )

    # The local client has no membership column. Bind the original membership
    # to the audit ID so replay cannot silently substitute a different mapping.
    event_id = uuid5(
        batch.key,
        f"{action}/{batch.tenant}/{batch.owner}/{batch.membership}"
        + (f"/{receipt}" if receipt is not None else ""),
    )

    def matches():
        clients = db.execute(
            select(client)
            .where(
                (client.c.id == batch.key)
                | (
                    func.lower(func.btrim(client.c.client_id, " \t\r\n\f\v"))
                    == batch.client_id
                )
            )
            .limit(2)
        ).all()
        history = db.execute(
            select(audit)
            .where(
                (audit.c.id == event_id)
                | (
                    func.lower(func.btrim(audit.c.resource_id, " \t\r\n\f\v"))
                    == str(batch.key)
                )
            )
            .limit(2)
        ).all()
        if db.scalar(
            select(m.Subscription.id).where(m.Subscription.client == batch.key)
        ):
            raise ValueError("Unexpected linked webhook")
        for table in (m.Request, m.ApiKey):
            if db.scalar(
                select(table.id).where(
                    table.tenant_id == batch.tenant,
                    table.owner_user_id == batch.owner,
                    table.product == batch.product,
                )
            ):
                raise ValueError("Existing owner access history requires review")
        if not clients and not history:
            return False
        if (
            len(clients) != 1
            or dict(clients[0]._mapping) != values
            or len(history) != 1
            or history[0].id != event_id
            or history[0].action != action
            or history[0].resource_type != client.name
            or history[0].resource_id != str(batch.key)
            or history[0].tenant_id != batch.tenant
            or not history[0].actor_user_id.int
            or history[0].actor_user_id == batch.owner
            or (apply and history[0].actor_user_id != operator)
        ):
            raise ValueError("Developer client or audit conflict")
        return True

    existing = matches()
    if apply and not existing:
        db.execute(client.insert().values(**values))
        db.execute(
            audit.insert().values(
                tenant_id=batch.tenant,
                id=event_id,
                actor_user_id=operator,
                resource_type=client.name,
                resource_id=str(batch.key),
                action=action,
            )
        )
        if not matches():
            raise ValueError("Missing staged client")
    return dict(source=1, matched=int(existing), inserted=int(apply and not existing))
