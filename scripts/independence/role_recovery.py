"""Read-only role and decision reconciliation on two frozen product stores."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from sqlalchemy import select, text

from ithute_shared.login.storage import accounts, deployment
from ithute_shared.product_access import ProductSession
from ithute_shared.security.storage import events, members, requests
from .source_contract import freeze_source


@dataclass(frozen=True, repr=False)
class RoleReviewV1:
    product: str
    accounts: int
    requests: int
    decisions: int
    digest: str


def _visible(db, product):
    db.execute(text("""
        LOCK TABLE ONLY product_login.deployment, ONLY product_login.accounts,
          ONLY product_login.security_members, ONLY product_login.security_requests,
          ONLY product_login.security_events IN ACCESS SHARE MODE NOWAIT
    """))
    if db.scalar(text("""
        SELECT count(*) FROM pg_catalog.pg_class c
        WHERE c.relnamespace='product_login'::regnamespace
          AND c.relname IN ('deployment','accounts','security_members','security_requests','security_events')
          AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity AND NOT c.relhasrules
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
          AND EXISTS (
              SELECT FROM pg_catalog.pg_index i
              JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=i.indkey[0]
              WHERE i.indrelid=c.oid AND i.indisprimary AND i.indisvalid AND i.indisready
                AND i.indimmediate AND i.indnkeyatts=1
                AND a.attname=CASE c.relname
                    WHEN 'deployment' THEN 'product'
                    WHEN 'security_members' THEN 'account'
                    ELSE 'id' END)
    """)) != 5 or db.scalars(select(deployment.c.product)).all() != [product]:
        raise ValueError("Incorrect or incomplete local role store")
    if not db.scalar(text("""
        SELECT EXISTS (SELECT FROM pg_catalog.pg_trigger
        WHERE tgrelid='product_login.security_events'::regclass AND tgname='protect_events'
          AND tgenabled IN ('O','A') AND NOT tgisinternal AND tgtype=58
          AND tgfoid='product_login.protect_events()'::regprocedure
          AND tgqual IS NULL AND tgattr=''::int2vector)
    """)):
        raise ValueError("Missing append-only history guard")


def _check_role(product, role, rights):
    if (
        type(role) is not str
        or type(rights) is not list
        or bool(rights) != bool(role)
        or (role and not re.fullmatch("[a-z][a-z0-9_-]{0,63}", role))
        or any(
            type(p) is not str
            or not p.startswith(product + ".")
            or p.endswith(".step_up")
            for p in rights
        )
        or rights != sorted(set(rights))
    ):
        raise ValueError("Invalid local role scope")
    ProductSession(product, "role", "local", frozenset(rights), 0)


def _capture(engine, product, *, catalog=None):
    if type(product) is not str or not re.fullmatch("[a-z][a-z0-9_]*", product):
        raise ValueError("Expected a product identifier")
    digest = sha256(b"ithute.role-review.v1\0")

    def include(group, row):
        digest.update(json.dumps([group, *row], separators=(",", ":")).encode() + b"\n")

    include("product", (product,))
    with engine.begin() as db:
        if db.get_execution_options().get("schema_translate_map"):
            raise ValueError("Original login schema required")
        freeze_source(db)
        _visible(db, product)
        name = db.scalar(text("SELECT current_database()"))
        owners = {}
        for a in db.execute(
            select(
                accounts.c.id,
                accounts.c.tenant,
                accounts.c.subject,
                accounts.c.active,
                accounts.c.permissions,
            ).order_by(accounts.c.id)
        ):
            key = (a.tenant, a.subject)
            if key in owners or not all(key) or not a.id:
                raise ValueError("Ambiguous account")
            if (
                type(a.permissions) is not list
                or not all(type(p) is str for p in a.permissions)
                or a.permissions != sorted(set(a.permissions))
                or type(a.active) is not bool
            ):
                raise ValueError("Invalid direct grant")
            ProductSession(product, a.subject, a.tenant, frozenset(a.permissions), 0)
            owners[key] = a.id
            include("account", a)
        if not owners or len(set(owners.values())) != len(owners):
            raise ValueError("Missing or duplicate owners")
        proposals = {}
        for row in db.execute(select(requests).order_by(requests.c.id)):
            _check_role(product, row.role, row.permissions)
            if (
                catalog is not None
                and row.role
                and catalog.get(row.role) != row.permissions
            ):
                raise ValueError("Policy does not cover the complete role history")
            if (
                row.id in proposals
                or not re.fullmatch("[0-9a-f]{32}", row.id)
                or row.requester == row.target
                or row.version < 0
                or (row.tenant, row.target) not in owners
                or (row.tenant, row.requester) not in owners
                or row.status not in ("pending", "cancelled", "approved", "rejected")
            ):
                raise ValueError("Ambiguous role request")
            proposals[row.id] = row
            include("request", row)
        history = defaultdict(list)
        for event in db.execute(
            select(events).where(events.c.action.like("role.%")).order_by(events.c.id)
        ):
            request = proposals.get(event.reference)
            if not request or (event.tenant, event.target) != (
                request.tenant,
                request.target,
            ):
                raise ValueError("Role event outside request scope")
            history[event.reference].append(event)
            include("event", event)
        latest = {}
        decisions = 0
        for ref, ev in history.items():
            request = proposals[ref]
            decided = request.status in ("approved", "rejected")
            if (
                len(ev) != 1 + int(decided)
                or ev[0].action != "role.requested"
                or ev[0].actor != request.requester
                or ev[0].at >= request.expires
            ):
                raise ValueError("Incomplete role request history")
            if decided:
                last = ev[-1]
                if (
                    last.action != "role." + request.status
                    or last.actor in (request.target, request.requester)
                    or (request.tenant, last.actor) not in owners
                    or not ev[0].at <= last.at < request.expires
                ):
                    raise ValueError("Missing independent decision")
                decisions += 1
        if set(history) != set(proposals):
            raise ValueError("Missing request audit")
        approvals = sorted(
            (r for r in proposals.values() if r.status == "approved"),
            key=lambda r: history[r.id][-1].id,
        )
        for row in approvals:
            account = owners[(row.tenant, row.target)]
            if row.version != latest.get(account, (0, None, None))[0]:
                raise ValueError("Broken role version chain")
            latest[account] = (row.version + 1, row.role, row.permissions)
        for member in db.execute(select(members).order_by(members.c.account)):
            _check_role(product, member.role, member.permissions)
            if latest.pop(member.account, None) != (
                member.version,
                member.role,
                member.permissions,
            ):
                raise ValueError("Membership differs from approved decision")
            include("member", member)
        if latest:
            raise ValueError("Missing approved membership")
        return name, RoleReviewV1(
            product, len(owners), len(proposals), decisions, digest.hexdigest()
        )


def review(engine, product):
    """Return private evidence for separate review. Never read login secrets."""
    return _capture(engine, product)[1]


def _validate_history(approved):
    if (
        type(approved) is not RoleReviewV1
        or any(
            type(value) is not int or value < 0
            for value in (approved.accounts, approved.requests, approved.decisions)
        )
        or not approved.accounts
        or approved.decisions > approved.requests
        or type(approved.digest) is not str
        or not re.fullmatch(r"[0-9a-f]{64}", approved.digest)
    ):
        raise ValueError("Independent reviewed role stores required")


def reconcile(newer, restored, approved):
    """Require the latest approved decisions on both sides. Never replay a grant."""
    _validate_history(approved)
    if newer is restored:
        raise ValueError("Independent reviewed role stores required")
    origin, current = _capture(newer, approved.product)
    copy, recovered = _capture(restored, approved.product)
    if origin == copy or current != approved or recovered != approved:
        raise ValueError("Isolate and reconcile role history before reopening")
    return dict(
        accounts=current.accounts,
        requests=current.requests,
        decisions=current.decisions,
    )


@dataclass(frozen=True, repr=False)
class PolicyReviewV2:
    """Private evidence for one product under a single reviewed policy revision."""

    history: RoleReviewV1
    revision: str
    catalog_digest: str


def _policy_snapshot(policy, revision):
    from ithute_shared.security import ProductSecurity

    if (
        type(policy) is not ProductSecurity
        or type(revision) is not str
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", revision)
        or type(policy.roles) is not dict
    ):
        raise ValueError("Expected a frozen product policy and reviewed revision")
    catalog = {}
    for name, rights in policy.roles.items():
        _check_role(policy.product, name, rights)
        if not name:
            raise ValueError("Empty role is reserved for withdrawal")
        catalog[name] = list(rights)
    return catalog


def _with_policy(policy, revision):
    catalog = _policy_snapshot(policy, revision)
    product = policy.product
    engine = policy.engine
    origin, history = _capture(engine, product, catalog=catalog)
    if (
        policy.engine is not engine
        or policy.product != product
        or _policy_snapshot(policy, revision) != catalog
    ):
        raise ValueError("Policy changed during review")
    material = json.dumps(
        ["ithute.role-policy.v2", product, revision, history.digest, catalog],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("ascii")
    return origin, PolicyReviewV2(history, revision, sha256(material).hexdigest())


def review_policy(policy, revision):
    """Review the complete configured catalog, including roles never requested."""
    return _with_policy(policy, revision)[1]


def reconcile_policy(source, restored, approved, *, source_revision, restored_revision):
    """Check two independent frozen policies and stores. No grant is written."""
    if type(approved) is not PolicyReviewV2 or source is restored:
        raise ValueError("Independent policy review required")
    _validate_history(approved.history)
    if (
        type(approved.revision) is not str
        or type(approved.catalog_digest) is not str
        or not re.fullmatch("[0-9a-f]{64}", approved.catalog_digest)
    ):
        raise ValueError("Invalid policy review")
    origin, current = _with_policy(source, source_revision)
    copy, recovered = _with_policy(restored, restored_revision)
    if origin == copy or current != approved or recovered != approved:
        raise ValueError("Policy or decision history differs from the approved review")
    return dict(
        accounts=current.history.accounts,
        requests=current.history.requests,
        decisions=current.history.decisions,
    )
