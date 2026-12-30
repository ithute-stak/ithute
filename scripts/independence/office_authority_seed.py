"""Optional private Office rehearsal with an independent host relationship projection."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import inspect, text

from ithute_office.cloud.recovery import frozen_library
from .office_hosted_seed import HostedOwnerV1, _review, stage_hosted
from .source_contract import require_keys


@dataclass(frozen=True, repr=False)
class AuthorityV1:
    """The same tenant administrator created the domain and internal mailbox."""

    owner: HostedOwnerV1
    membership: UUID
    approved: datetime
    user_created: datetime
    joined: datetime
    domain_created: datetime
    verified: datetime
    mailbox_created: datetime

    def validate(self, captured):
        if (
            type(self.owner) is not HostedOwnerV1
            or type(self.membership) is not UUID
            or not self.membership.int
        ):
            raise ValueError("Missing Office authority")
        self.owner.scope()
        if any(
            type(value) is not datetime or value.utcoffset() is None
            for value in (
                self.approved,
                self.user_created,
                self.joined,
                self.domain_created,
                self.verified,
                self.mailbox_created,
                captured,
            )
        ) or not (
            max(self.approved, self.user_created)
            <= self.joined
            <= self.domain_created
            <= self.verified
            <= self.mailbox_created
            <= captured
        ):
            raise ValueError("Unverified Office ownership chronology")


# Exact, purpose-limited columns. Do not accept a full host or a credentials store.
_FIELDS = {
    "users": "id is_active created_at",
    "tenants": "id status approved_at rejected_at",
    "tenant_memberships": "id tenant_id user_id role status created_at",
    "domains": "id tenant_id created_by_user_id ascii_name status mail_enabled created_at ownership_verified_at",
    "mailboxes": "id tenant_id domain_id created_by_user_id address created_at",
}
_LINKS = {
    ("tenant_memberships", "tenant_id", "tenants"),
    ("tenant_memberships", "user_id", "users"),
    ("domains", "tenant_id", "tenants"),
    ("domains", "created_by_user_id", "users"),
    ("mailboxes", "domain_id", "domains"),
    ("mailboxes", "tenant_id", "tenants"),
    ("mailboxes", "created_by_user_id", "users"),
}


def _expected(records):
    tables = {name: {} for name in _FIELDS}

    def add(table, key, *fields):
        if tables[table].setdefault(key, fields) != fields:
            raise ValueError("Contradictory Office parent evidence")

    for record in records:
        o = record.owner
        add("users", o.creator, True, record.user_created)
        add("tenants", o.tenant, "active", record.approved, None)
        add(
            "tenant_memberships",
            record.membership,
            o.tenant,
            o.creator,
            "tenant_admin",
            "active",
            record.joined,
        )
        add(
            "domains",
            o.domain,
            o.tenant,
            o.creator,
            o.address.split("@")[1],
            "verified",
            True,
            record.domain_created,
            record.verified,
        )
        add(
            "mailboxes",
            o.mailbox,
            o.tenant,
            o.domain,
            o.creator,
            o.address,
            record.mailbox_created,
        )
    return tables


def _verify_projection(db, records):
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    db.execute(text("SET LOCAL search_path = pg_catalog"))
    if not db.scalar(text("""
        SELECT current_setting('transaction_read_only')='on'
        AND current_setting('transaction_isolation')='repeatable read'
    """)):
        raise ValueError("Frozen authority projection required")
    db.execute(text("""LOCK TABLE ONLY public.tenants, ONLY public.users,
        ONLY public.tenant_memberships, ONLY public.domains, ONLY public.mailboxes
        IN ACCESS SHARE MODE NOWAIT"""))
    schema = inspect(db)
    if set(schema.get_table_names(schema="public")) != set(_FIELDS):
        raise ValueError("Dedicated authority projection required")
    require_keys(
        db,
        set(_FIELDS),
        {
            ("tenant_memberships", ("tenant_id", "user_id")),
            ("domains", ("ascii_name",)),
            ("mailboxes", ("address",)),
        },
        _LINKS,
    )
    expected = _expected(records)
    for name, fields in _FIELDS.items():
        columns = schema.get_columns(name, schema="public")
        if {c["name"] for c in columns} != set(fields.split()) or any(
            c.get("computed") or c.get("identity") for c in columns
        ):
            raise ValueError("Unexpected Office authority columns")
        # Both table names and select lists come from the fixed projection above.
        statement = text(f"SELECT {','.join(fields.split())} FROM public.{name}")
        pending = expected[name]
        with db.execute(statement.execution_options(yield_per=128)) as rows:
            for row in rows:
                wanted = pending.pop(row[0], None)
                if wanted is None or any(
                    type(a) is not type(b) or a != b
                    for a, b in zip(row[1:], wanted, strict=True)
                ):
                    raise ValueError("Unreviewed Office relationship")
        if pending:
            raise ValueError("Missing Office authority")


def stage_authorized(
    db,
    source,
    seal,
    records,
    before,
    after,
    decrypt,
    *,
    authority,
    captured,
    apply=False,
):
    """Verify all dependencies before decoding any title or payload. Never commit."""
    if (
        type(records) is not tuple
        or not records
        or type(apply) is not bool
        or not db.in_transaction()
        or not db.engine.hide_parameters
        or db.dialect.name != "postgresql"
        or not source.hide_parameters
        or authority.dialect.name != "postgresql"
        or not authority.hide_parameters
    ):
        raise ValueError("Expected private Office approval inputs")
    for record in records:
        if type(record) is not AuthorityV1:
            raise ValueError("Expected Office authority v1")
        record.validate(captured)
    approved = tuple(record.owner for record in records)
    _review(seal, approved)
    starts = {record.owner.scope(): record.mailbox_created for record in records}
    with authority.connect() as proof, proof.begin():
        _verify_projection(proof, records)
        # Both passes verify the same independently retained seal. A replacement
        # of even one version between passes must fail before decryption.
        with frozen_library(source, seal=seal) as (_, rows):
            previous = {}
            for row in rows:
                key = row.owner, row.document
                if not previous.get(key, starts[row.owner]) <= row.created <= captured:
                    raise ValueError("Office version outside approved lifetime")
                previous[key] = row.created
        return stage_hosted(
            db, source, seal, approved, before, after, decrypt, apply=apply
        )
