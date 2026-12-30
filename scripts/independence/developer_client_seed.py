"""Offline v1 mapping for one disabled Developer client, without access grants."""

from dataclasses import dataclass
from datetime import datetime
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
        or db.execute(
            select(accounts.c.active, accounts.c.permissions).where(
                accounts.c.tenant == tenant, accounts.c.subject == str(batch.owner)
            )
        ).all()
        != [(False, [])]
    ):
        raise ValueError("Inactive mapped organisation and owner required")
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
    action = "seed.developer.disabled.v1"

    # The local client has no membership column. Bind the original membership
    # to the audit ID so replay cannot silently substitute a different mapping.
    event_id = uuid5(
        batch.key, f"{action}/{batch.tenant}/{batch.owner}/{batch.membership}"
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

    with db.begin_nested():
        require_history_store(db, *m.Base.metadata.tables.values(), apply=apply)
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
        return dict(
            source=1, matched=int(existing), inserted=int(apply and not existing)
        )
