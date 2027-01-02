"""Compare reviewed SSO binding and withdrawal evidence on two offline stores."""

from dataclasses import dataclass
import re
from urllib.parse import urlsplit

from sqlalchemy import select, text

from ithute_shared.login.storage import accounts, flows, sessions
from ithute_shared.security.storage import devices, events

from .role_recovery import _visible
from .source_contract import freeze_source, require_current_target
from .logout_recovery import LogoutReceiptsV1, missing_receipts
from ithute_shared.login.logout_events import receipts


def _required(value):
    return (
        type(value) is str
        and value.isprintable()
        and value == value.strip()
        and bool(value)
    )


@dataclass(frozen=True, repr=False)
class BindingV1:
    account: str
    tenant: str
    subject: str
    active: bool
    # A withdrawn account retains no external ID in the local product.
    state: str
    external: str | None


@dataclass(frozen=True, repr=False)
class IdentityHistoryV1:
    product: str
    issuer: str
    cutoff: int
    bindings: tuple[BindingV1, ...]
    # Ordered local security event ID, tenant, subject, action and time.
    events: tuple[tuple[int, str, str, str, int], ...]

    def validate(self):
        if (
            not _required(self.product)
            or not re.fullmatch("[a-z][a-z_]*", self.product)
            or not _required(self.issuer)
            or type(self.cutoff) is not int
            or self.cutoff <= 0
            or type(self.bindings) is not tuple
            or not self.bindings
            or type(self.events) is not tuple
        ):
            raise ValueError("Private reviewed Identity history required")
        origin = urlsplit(self.issuer)
        if (
            origin.scheme != "https"
            or not origin.hostname
            or origin.username is not None
            or origin.password is not None
            or self.issuer != "https://" + origin.netloc
            or "\\" in self.issuer
        ):
            raise ValueError("Expected a reviewed issuer")
        owners = {}
        ids = set()
        links = set()
        for row in self.bindings:
            if (
                type(row) is not BindingV1
                or not all(_required(k) for k in (row.account, row.tenant, row.subject))
                or type(row.active) is not bool
                or row.state not in ("local", "linked", "withdrawn")
                or row.account in ids
                or (row.tenant, row.subject) in owners
            ):
                raise ValueError("Ambiguous binding owner")
            if row.state == "linked":
                if not _required(row.external) or (row.tenant, row.external) in links:
                    raise ValueError("Expected unique tenant issuer binding")
                links.add((row.tenant, row.external))
            elif row.external is not None:
                raise ValueError("Unexpected external identifier")
            owners[(row.tenant, row.subject)] = row.state
            ids.add(row.account)
        removed = set()
        last = 0
        for event in self.events:
            if type(event) is not tuple or len(event) != 5:
                raise ValueError("Malformed Identity event")
            key, tenant, subject, action, at = event
            if (
                type(key) is not int
                or key <= last
                or type(at) is not int
                or not 0 < at <= self.cutoff
                or not _required(tenant)
                or not _required(subject)
                or owners.get((tenant, subject)) not in ("linked", "withdrawn")
                or (tenant, subject) in removed
                or action not in ("identity.logout", "identity.unlinked")
            ):
                raise ValueError("Ambiguous Identity event")
            if action == "identity.unlinked":
                removed.add((tenant, subject))
            last = key
        if removed != {k for k, state in owners.items() if state == "withdrawn"}:
            raise ValueError("Withdrawal evidence does not match the reviewed bindings")


def _private(engine):
    if not engine.hide_parameters or engine.get_execution_options().get(
        "schema_translate_map"
    ):
        raise ValueError("Private unmodified product snapshot required")


def _inspect(db, expected):
    db.execute(text("SET LOCAL search_path = pg_catalog"))
    db.execute(text("""
        LOCK TABLE ONLY product_login.deployment, ONLY product_login.accounts,
            ONLY product_login.sessions, ONLY product_login.flows,
            ONLY product_login.security_devices, ONLY product_login.security_events IN ACCESS SHARE MODE
    """))
    _visible(db, expected.product)
    if db.scalar(text("""
        SELECT count(*) FROM pg_catalog.pg_class c
        WHERE c.relnamespace='product_login'::regnamespace AND c.relname IN ('sessions','flows','security_devices')
          AND c.relkind='r' AND NOT c.relrowsecurity AND NOT c.relhasrules
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits
                          WHERE inhparent=c.oid OR inhrelid=c.oid)
    """)) != 3:
        raise ValueError("Filtered Identity recovery data")
    # Inspect existence only. Neither material nor fingerprints are read.
    if db.scalar(select(select(1).select_from(sessions).exists())) or db.scalar(
        select(select(1).select_from(flows).exists())
    ):
        raise ValueError("Reconcile pending sign-ins and sessions separately")
    if db.scalar(select(select(1).select_from(devices).exists())):
        raise ValueError("Reconcile retained devices separately")
    remaining = {r.account: r for r in expected.bindings}
    for row in db.execute(
        select(
            accounts.c.id,
            accounts.c.tenant,
            accounts.c.subject,
            accounts.c.active,
            accounts.c.issuer,
            accounts.c.external_id,
        ).execution_options(yield_per=128)
    ):
        item = remaining.pop(row.id, None)
        if item is None or tuple(row) != (
            item.account,
            item.tenant,
            item.subject,
            item.active,
            expected.issuer if item.state == "linked" else None,
            item.external,
        ):
            raise ValueError("Unexpected local account or Identity link")
    if remaining:
        raise ValueError("Incomplete local account inventory")
    history = (
        select(
            events.c.id,
            events.c.tenant,
            events.c.target,
            events.c.action,
            events.c.at,
            events.c.actor,
            events.c.reference,
        )
        .where(events.c.action.startswith("identity."))
        .order_by(events.c.id)
    )
    with db.execute(history.execution_options(yield_per=128)) as actual:
        for event in expected.events:
            if actual.fetchone() != (*event, "", ""):
                raise ValueError("Identity history differs from independent review")
        if actual.fetchone() is not None:
            raise ValueError("Unexpected Identity event")
    return db.scalar(text("SELECT current_database()"))


def _verify(engine, expected, logout):
    _private(engine)
    with engine.begin() as db:
        freeze_source(db)
        db.execute(text("SET LOCAL lock_timeout='5s'"))
        name = _inspect(db, expected)
        missing_receipts(db, logout)
        return name


def _validate(approved, logout):
    if type(approved) is not IdentityHistoryV1:
        raise ValueError("Explicit v1 review required")
    approved.validate()
    if logout is not None:
        if type(logout) is not LogoutReceiptsV1:
            raise ValueError("Expected v1 logout inventory")
        logout.validate(approved)


def reconcile(source, restored, approved, *, logout=None):
    """Read only. A matching projection cannot establish consent or authenticate an issuer."""
    _validate(approved, logout)
    if source is restored or _verify(source, approved, logout) == _verify(
        restored, approved, logout
    ):
        raise ValueError("Distinct named snapshots required")
    counts = dict(
        accounts=len(approved.bindings),
        links=sum(r.state == "linked" for r in approved.bindings),
        withdrawals=sum(r.state == "withdrawn" for r in approved.bindings),
        events=len(approved.events),
    )
    if logout is not None:
        counts["receipts"] = len(logout.rows)
    return counts


def stage_receipts(db, source, approved, logout, *, apply=False):
    """Preview or backfill missing receipts in a caller-owned offline transaction."""
    require_current_target(db)
    _private(db.engine)
    if (
        logout is None
        or type(apply) is not bool
        or db.get_execution_options().get("schema_translate_map")
    ):
        raise ValueError("Explicit logout inventory and original schema required")
    _validate(approved, logout)
    origin = _verify(source, approved, logout)
    with db.begin_nested():
        # Keep session issuance, account changes and audit writes out until commit.
        db.execute(text("""
            LOCK TABLE ONLY product_login.deployment, ONLY product_login.accounts,
                ONLY product_login.sessions, ONLY product_login.flows,
                ONLY product_login.security_devices, ONLY product_login.security_events,
                ONLY product_login.security_members, ONLY product_login.security_requests
                IN SHARE MODE NOWAIT
        """))
        search_path = db.scalar(text("SHOW search_path"))
        if origin == _inspect(db, approved):
            raise ValueError("Distinct named snapshots required")
        pending = missing_receipts(db, logout, target=True)
        if apply and pending:
            db.execute(
                receipts.insert(),
                [
                    dict(digest=key, content=content, expires=deadline)
                    for key, content, deadline in pending
                ],
            )
            missing_receipts(db, logout)
        if _verify(source, approved, logout) != origin:
            raise ValueError("Changed logout source")
        db.execute(
            text("SELECT pg_catalog.set_config('search_path', :path, true)"),
            {"path": search_path},
        )
    return dict(
        retained=len(logout.rows),
        missing=len(pending),
        inserted=len(pending) if apply else 0,
    )
