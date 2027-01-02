"""Opt-in Office owner directory for a dedicated product-login database.

The existing injected host owner resolver is unchanged. This directory is
one-to-one: it cannot infer an owner from an email, a token or legacy records,
and does not support delegation. Only explicitly reviewed bindings may be
inserted by an offline provisioner; runtime needs SELECT only in this schema.
"""
from dataclasses import dataclass
import re

SCHEMA = "office_ownership"
VERSION = 1


def _plain(value, limit):
    return (
        type(value) is str
        and 0 < len(value) <= limit
        and value == value.strip()
        and value.isprintable()
        and not any(ord(char) < 32 or ord(char) == 127 for char in value)
    )


@dataclass(frozen=True, repr=False)
class OwnerBindingV1:
    tenant: str
    subject: str
    account_id: str
    address: str
    scope: str

    def validate(self):
        if (
            not _plain(self.tenant, 256)
            or not _plain(self.subject, 256)
            or not _plain(self.account_id, 256)
            or not _plain(self.address, 320)
            or self.address.count("@") != 1
            or not all(self.address.split("@"))
            or any(char.isspace() for char in self.address)
            or type(self.scope) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", self.scope)
        ):
            raise ValueError("Invalid reviewed Office owner binding")


def reviewed_batch(records):
    """Fail before any database work on duplicates or ambiguous ownership."""
    if type(records) is not tuple or not records or len(records) > 1000:
        raise ValueError("Expected a bounded tuple of reviewed Office bindings")
    identities, scopes, accounts = set(), set(), set()
    for record in records:
        if type(record) is not OwnerBindingV1:
            raise ValueError("Expected a version 1 Office owner binding")
        record.validate()
        identity = (record.tenant, record.subject)
        if identity in identities or record.scope in scopes or record.account_id in accounts:
            raise ValueError("Duplicate or ambiguous Office owner binding")
        identities.add(identity)
        scopes.add(record.scope)
        accounts.add(record.account_id)
    return tuple(sorted(records, key=lambda record: (record.tenant, record.subject)))


def _engine(engine):
    if engine.dialect.name != "postgresql" or not engine.hide_parameters:
        raise ValueError("Expected a private PostgreSQL Office directory")


def _office_login(db):
    from sqlalchemy import text

    if db.scalars(text("SELECT product FROM product_login.deployment")).all() != ["office"]:
        raise ValueError("Office product-login database required")


def _version(db):
    from sqlalchemy import text

    if db.scalars(text("SELECT version FROM office_ownership.schema_version")).all() != [VERSION]:
        raise ValueError("Unsupported Office owner directory version")


def initialize_owner_directory(engine):
    """Explicit, versioned provisioning. Never called by create_app/startup."""
    from sqlalchemy import text

    _engine(engine)
    with engine.begin() as db:
        _office_login(db)
        # No IF NOT EXISTS, implicit upgrade or replacement of existing rows.
        db.execute(text("CREATE SCHEMA office_ownership"))
        # A composite key makes the independently reviewed account/identity
        # relationship a database invariant, including direct fixture restores.
        db.execute(text("""
            ALTER TABLE product_login.accounts
            ADD CONSTRAINT office_ownership_account_identity UNIQUE (id, tenant, subject)
        """))
        db.execute(text("""
            CREATE TABLE office_ownership.schema_version (
                version integer PRIMARY KEY CHECK (version = 1)
            )
        """))
        db.execute(text("""
            CREATE TABLE office_ownership.bindings (
                tenant varchar(256) NOT NULL,
                subject varchar(256) NOT NULL,
                account_id varchar(256) NOT NULL UNIQUE,
                address varchar(320) NOT NULL,
                scope varchar(64) NOT NULL UNIQUE,
                PRIMARY KEY (tenant, subject),
                FOREIGN KEY (account_id, tenant, subject)
                    REFERENCES product_login.accounts(id, tenant, subject)
                    ON DELETE RESTRICT,
                CHECK (scope ~ '^[0-9a-f]{64}$'),
                CHECK (length(tenant) > 0 AND length(subject) > 0
                       AND length(address) > 0)
            )
        """))
        db.execute(text("INSERT INTO office_ownership.schema_version VALUES (1)"))


def stage_reviewed_bindings(db, records, *, apply=False):
    """Preview or insert-only replay of explicit, reviewed local owner IDs.

    The caller is responsible for independent historical authority and the
    outer transaction. A conflict anywhere rolls back this entire savepoint
    even if the caller catches the error and commits unrelated work. Preview
    is advisory; the same checks run again at insertion. No passwords, tokens
    or encrypted document contents are accepted.
    """
    from sqlalchemy import text

    ordered = reviewed_batch(records)
    _engine(db.engine)
    if (
        type(apply) is not bool
        or not db.in_transaction()
        or getattr(db.connection.driver_connection, "autocommit", None) is not False
    ):
        raise ValueError("Explicit Office directory transaction required")

    def existing(values):
        rows = db.execute(text("""
            SELECT tenant, subject, account_id, address, scope
            FROM office_ownership.bindings
            WHERE (tenant = :tenant AND subject = :subject)
               OR scope = :scope OR account_id = :account_id
        """), values).mappings().all()
        if not rows:
            return False
        if len(rows) != 1 or dict(rows[0]) != values:
            raise ValueError("Conflicting reviewed Office owner binding")
        return True

    with db.begin_nested():
        _office_login(db)
        _version(db)
        matched = inserted = would_insert = 0
        for record in ordered:
            account = db.execute(text("""
                SELECT id, permissions
                FROM product_login.accounts
                WHERE tenant = :tenant AND subject = :subject
            """), {"tenant": record.tenant, "subject": record.subject}).mappings().one_or_none()
            if account is None or account["id"] != record.account_id or type(account["permissions"]) is not list or (
                "office.documents" not in account["permissions"]
            ):
                raise ValueError("Reviewed Office account unavailable")
            fields = dict(tenant=record.tenant, subject=record.subject,
                          account_id=record.account_id, address=record.address, scope=record.scope)
            if existing(fields):
                matched += 1
                continue
            if not apply:
                would_insert += 1
                continue
            result = db.execute(text("""
                INSERT INTO office_ownership.bindings (tenant, subject, account_id, address, scope)
                VALUES (:tenant, :subject, :account_id, :address, :scope)
                ON CONFLICT DO NOTHING RETURNING account_id
            """), fields).scalar_one_or_none()
            if result is not None:
                inserted += 1
            elif existing(fields):
                # A concurrent exact import won; replay is safe.
                matched += 1
            else:
                raise ValueError("Office owner binding could not be reconciled")
        return dict(matched=matched, inserted=inserted, would_insert=would_insert)


class OwnerDirectoryUnavailable(RuntimeError):
    """The local binding directory could not be verified or read."""


class OwnerDirectory:
    """Product-local read-only owner resolver, for already-authenticated grants."""

    def __init__(self, engine):
        _engine(engine)
        self.engine = engine

    def ready(self):
        from sqlalchemy import text

        with self.engine.connect() as db:
            _version(db)
            db.execute(text("SELECT tenant, subject, address, scope FROM office_ownership.bindings LIMIT 0"))

    def resolve(self, tenant, subject):
        from sqlalchemy import text
        from sqlalchemy.exc import SQLAlchemyError

        if not _plain(tenant, 256) or not _plain(subject, 256):
            return None
        try:
            with self.engine.connect() as db:
                _version(db)
                row = db.execute(text("""
                    SELECT address, scope FROM office_ownership.bindings
                    WHERE tenant = :tenant AND subject = :subject
                """), {"tenant": tenant, "subject": subject}).one_or_none()
                return tuple(row) if row is not None else None
        except (SQLAlchemyError, ValueError):
            # Do not expose the binding query, connection details or owner ID
            # to the client, and never fall back to an email-derived owner.
            raise OwnerDirectoryUnavailable("Office owner directory unavailable") from None
