"""Offline mailbox provenance for iMail and Office. No product service required."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import inspect, text

from .source_contract import freeze_source, require_keys


@dataclass(frozen=True, repr=False)
class HostedOwnerV1:
    """Reviewed separately from the version history and both mailbox extracts."""

    mailbox: UUID
    tenant: UUID
    domain: UUID
    creator: UUID
    address: str

    def validate(self):
        if any(
            type(key) is not UUID or not key.int
            for key in (self.mailbox, self.tenant, self.domain, self.creator)
        ):
            raise ValueError("Missing hosted mailbox identity")
        value = self.address
        if (
            type(value) is not str
            or not value.isascii()
            or not value.isprintable()
            or value != value.lower()
            or " " in value
            or len(value) > 320
            or value.count("@") != 1
        ):
            raise ValueError("Expected a canonical hosted address")
        local, domain = value.split("@")
        if not 1 <= len(local) <= 64 or not domain:
            raise ValueError("Invalid hosted address")

    def scope(self):
        self.validate()
        # Matches MailboxRepository.office_owner with standalone.runtime.digest.
        return sha256(("office:hosted:" + str(self.mailbox)).encode()).hexdigest()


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
            raise ValueError("Missing mailbox authority")
        self.owner.validate()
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
            raise ValueError("Unverified mailbox ownership chronology")


@dataclass(frozen=True, repr=False)
class CreatorV2:
    user: UUID
    membership: UUID
    role: str
    created: datetime
    joined: datetime

    def validate(self, approved, action_time, permission):
        # The legacy policy is a rehearsal dependency only. No role is granted.
        from ithute_identity.policy import has_permission

        if (
            any(
                type(key) is not UUID or not key.int
                for key in (self.user, self.membership)
            )
            or type(self.role) is not str
            or not has_permission(self.role, permission)
            or any(
                type(value) is not datetime or value.utcoffset() is None
                for value in (self.created, self.joined)
            )
            or not max(approved, self.created) <= self.joined <= action_time
        ):
            raise ValueError("Unverified mailbox creator membership")


@dataclass(frozen=True, repr=False)
class SplitAuthorityV2:
    owner: HostedOwnerV1
    domain_admin: CreatorV2
    mailbox_admin: CreatorV2
    approved: datetime
    domain_created: datetime
    verified: datetime
    mailbox_created: datetime

    def validate(self, captured):
        if (
            type(self.owner) is not HostedOwnerV1
            or type(self.domain_admin) is not CreatorV2
            or type(self.mailbox_admin) is not CreatorV2
            or self.mailbox_admin.user != self.owner.creator
            or self.domain_admin.user == self.mailbox_admin.user
            or self.domain_admin.membership == self.mailbox_admin.membership
            or any(
                type(value) is not datetime or value.utcoffset() is None
                for value in (
                    self.approved,
                    self.domain_created,
                    self.verified,
                    self.mailbox_created,
                    captured,
                )
            )
            or not self.approved
            <= self.domain_created
            <= self.verified
            <= self.mailbox_created
            <= captured
        ):
            raise ValueError("Invalid mailbox split authority")
        self.owner.validate()
        self.domain_admin.validate(self.approved, self.domain_created, "dns.manage")
        self.mailbox_admin.validate(self.approved, self.mailbox_created, "mail.manage")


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
            raise ValueError("Contradictory mailbox parent evidence")

    for record in records:
        o = record.owner
        add("tenants", o.tenant, "active", record.approved, None)
        if type(record) is SplitAuthorityV2:
            creators = (record.domain_admin, record.mailbox_admin)
        else:
            creators = (
                CreatorV2(
                    o.creator,
                    record.membership,
                    "tenant_admin",
                    record.user_created,
                    record.joined,
                ),
            )
        for actor in creators:
            add("users", actor.user, True, actor.created)
            add(
                "tenant_memberships",
                actor.membership,
                o.tenant,
                actor.user,
                actor.role,
                "active",
                actor.joined,
            )
        add(
            "domains",
            o.domain,
            o.tenant,
            creators[0].user,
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


def verify_projection(db, records):
    freeze_source(db)
    db.execute(text("SET LOCAL search_path = pg_catalog"))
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
            raise ValueError("Unexpected mailbox authority columns")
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
                    raise ValueError("Unreviewed mailbox relationship")
        if pending:
            raise ValueError("Missing mailbox authority")
