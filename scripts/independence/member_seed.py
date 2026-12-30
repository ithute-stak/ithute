"""Offline only. Map one reviewed host roster into an empty, paused login store."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import tomllib
from uuid import UUID

from sqlalchemy import select, text

from ithute_shared.login.lifecycle import tickets
from ithute_shared.login.organisations import organisations
from ithute_shared.login.storage import accounts, flows, sessions
from ithute_shared.security import record
from ithute_shared.security.storage import devices, events, factors, members, requests

from .role_recovery import _visible
from .source_contract import freeze_source, require_current_target, require_keys
from .target_contract import require_product_store


@dataclass(frozen=True, repr=False)
class MemberV1:
    membership: UUID
    user: UUID
    role: str
    created: datetime
    joined: datetime


@dataclass(frozen=True, repr=False)
class RosterV1:
    product: str
    tenant: UUID
    name: str
    approved: datetime
    captured: datetime
    operator: UUID
    rows: tuple[MemberV1, ...]


def _aware(value):
    return type(value) is datetime and value.utcoffset() is not None


def _validate(review):
    catalog = Path(__file__).resolve().parents[2] / "products/catalog.toml"
    if (
        type(review) is not RosterV1
        or type(review.product) is not str
        or review.product not in tomllib.loads(catalog.read_text())["products"]
        or type(review.name) is not str
        or not 1 <= len(review.name) <= 150
        or not review.name.isprintable()
        or review.name.strip() != review.name
        or not _aware(review.approved)
        or not _aware(review.captured)
        or type(review.rows) is not tuple
        or not review.rows
    ):
        raise ValueError("Expected independently reviewed v1 roster")
    keys = [review.tenant, review.operator]
    for row in review.rows:
        if (
            type(row) is not MemberV1
            or type(row.role) is not str
            or row.role
            not in ("tenant_admin", "dns_admin", "mail_admin", "auditor", "member")
            or not _aware(row.created)
            or not _aware(row.joined)
            or not review.approved <= row.joined <= review.captured
            or row.created > row.joined
        ):
            raise ValueError("Invalid member history")
        keys.extend((row.membership, row.user))
    if any(type(k) is not UUID or not k.int for k in keys) or len(set(keys)) != len(
        keys
    ):
        raise ValueError("Invalid or overlapping roster identifiers")
    ids = [r.membership for r in review.rows]
    if ids != sorted(ids):
        raise ValueError("Order by original membership ID")


def _verify_source(db, review):
    # No usernames, contact information, central identifiers or authenticators.
    db.execute(text("""LOCK TABLE ONLY public.tenants, ONLY public.users,
                 ONLY public.tenant_memberships IN ACCESS SHARE MODE NOWAIT"""))
    require_keys(
        db,
        ("tenants", "users", "tenant_memberships"),
        {("tenant_memberships", ("tenant_id", "user_id"))},
        {
            ("tenant_memberships", "tenant_id", "tenants"),
            ("tenant_memberships", "user_id", "users"),
        },
    )
    scope = {"tenant": review.tenant}
    tenant = db.execute(
        text("""SELECT name, approved_at FROM public.tenants
        WHERE id=:tenant AND status::text='active' AND rejected_at IS NULL"""),
        scope,
    ).all()
    # Never filter out a missing, suspended or privileged user from the inventory.
    rows = db.execute(
        text("""SELECT m.id, m.user_id, m.role::text, u.created_at,
               m.created_at, m.status::text, u.is_active, u.is_platform_owner
        FROM public.tenant_memberships m LEFT JOIN public.users u ON u.id=m.user_id
        WHERE m.tenant_id=:tenant ORDER BY m.id"""),
        scope,
    ).all()
    if tenant != [(review.name, review.approved)] or rows != [
        (r.membership, r.user, r.role, r.created, r.joined, "active", True, False)
        for r in review.rows
    ]:
        raise ValueError("Source roster differs or contains unsupported members")


def _receipt(review):
    # Bind each receipt to the whole approval. A changed role, operator or cutoff
    # needs new review even when the resulting inactive accounts would be identical.
    def stamp(value):
        return value.astimezone(timezone.utc).isoformat()

    payload = [
        "roster.v1",
        review.product,
        str(review.tenant),
        review.name,
        stamp(review.approved),
        stamp(review.captured),
        str(review.operator),
        [
            [str(r.membership), str(r.user), r.role, stamp(r.created), stamp(r.joined)]
            for r in review.rows
        ],
    ]
    return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def stage(db, source, review, *, apply=False, operator=None):
    """Recheck both sides on every call. Only the caller may commit."""
    require_current_target(db)
    _validate(review)
    if (
        type(apply) is not bool
        or (apply and operator != review.operator)
        or (not apply and operator is not None)
    ):
        raise ValueError("Expected explicit apply by reviewed operator")
    with source.connect() as frozen, frozen.begin():
        freeze_source(frozen)
        _verify_source(frozen, review)
    return _target(db, review, apply=apply, require_existing=False)


def _target(db, review, *, apply, require_existing):
    if db.get_execution_options().get("schema_translate_map"):
        raise ValueError("Expected original login namespace")
    empty = (sessions, flows, tickets, factors, members, requests, devices)
    require_product_store(
        db, review.product, organisations, accounts, *empty, apply=apply
    )
    if apply:
        db.execute(
            text(
                "LOCK TABLE ONLY product_login.security_events IN SHARE ROW EXCLUSIVE MODE NOWAIT"
            )
        )
    _visible(db, review.product)
    if (
        db.scalar(
            text("""SELECT count(*) FROM pg_catalog.pg_trigger
        WHERE tgrelid='product_login.security_events'::regclass AND NOT tgisinternal""")
        )
        != 1
    ):
        raise ValueError("Unexpected event trigger")
    tenant = str(review.tenant)
    actor = str(review.operator)
    seal = _receipt(review)
    action = "member.staged.v1"
    expected = [
        (r.membership.hex, tenant, str(r.user), "staged-" + r.membership.hex)
        for r in review.rows
    ]

    def reconcile():
        if db.execute(select(organisations)).all() != [(tenant, review.name, False)]:
            raise ValueError("Expected one inactive organisation")
        if any(db.scalar(select(table.select().exists())) for table in empty):
            raise ValueError("Existing access or pending authority")
        a = accounts.c
        actual = db.execute(
            select(
                a.id,
                a.tenant,
                a.subject,
                a.username,
                a.active,
                a.permissions,
                a.failures,
                a.retry,
                a.salt.is_(None),
                a.digest.is_(None),
                a.issuer.is_(None),
                a.external_id.is_(None),
            ).order_by(a.id)
        ).all()
        if actual and actual != [
            (*row, False, [], 0, 0, True, True, True, True) for row in expected
        ]:
            raise ValueError("Partial or conflicting account inventory")
        e = events.c
        history = db.execute(
            select(e.tenant, e.action, e.actor, e.target, e.reference).order_by(e.id)
        ).all()
        receipts = [(tenant, "organisation.seeded", "", "", "v1")]
        if actual:
            receipts.extend((tenant, action, actor, row[2], seal) for row in expected)
        if history != receipts:
            raise ValueError("Missing or conflicting seed receipts")
        return len(actual)

    matching = reconcile()
    missing = len(expected) - matching
    if require_existing and missing:
        raise ValueError("Missing reviewed roster")
    if apply and missing:
        with db.begin_nested():
            for key, company, subject, alias in expected:
                db.execute(
                    accounts.insert().values(
                        id=key,
                        tenant=company,
                        subject=subject,
                        username=alias,
                        active=False,
                        permissions=[],
                    )
                )
                record(db, tenant, action, actor=actor, target=subject, reference=seal)
            if reconcile() != len(expected):
                raise ValueError("Incomplete roster")
    return dict(
        source=len(expected),
        matching=matching,
        missing=missing,
        inserted=missing if apply else 0,
    )
