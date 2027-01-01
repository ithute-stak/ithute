"""Explicit versioned indexes for product-owned Identity/Security stores.

This is an owner-operated migration API, never a startup hook. Every reference
must be prepared in a separately provisioned empty database, and the reviewed
product, optional mode and extension profile must match the target. No account,
grant, session, factor, organisation or event is created or changed by a move.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ..schema_migrations import (
    IndexSpec, MigrationConflict, MigrationPlan, Reference, digest, text,
)

# The reference schema derives only from these versioned repository definitions.
# Include optional extensions even when not selected, so a deliberate new
# reference revision is required if the trusted V1 definitions change.
V1_FILES = (
    "login/storage.py", "login/organisations.py", "login/lifecycle.py",
    "login/upgrades.py", "login/notices.py", "login/logout_events.py",
    "login/withdrawal.py", "security/storage.py",
)
V1_SOURCE = "7f492915b783e2b9ed57df51be8d4f5e0b1e5b298074b3d7bcfc423bbfaec24b"
PRODUCTS = ("identity", "security")
EXTRAS = ("notices", "logout_receipts", "withdrawal")
SCHEMA = "product_login"
JOURNAL_SCHEMA = "product_login_schema_history"


def checked_source():
    root = Path(__file__).resolve().parents[1]
    actual = sha256(b"".join(
        name.encode() + b"\0" + sha256((root / name).read_bytes()).digest()
        for name in V1_FILES
    )).hexdigest()
    if actual != V1_SOURCE:
        raise MigrationConflict("Pinned authority V1 definitions changed")
    return actual


@dataclass(frozen=True)
class AuthorityReference(Reference):
    """In addition to table shape, pin the routine and sequence definitions."""
    auxiliary: str


def auxiliary_catalog(db):
    # Generic native migration shapes cover tables, constraints, indexes,
    # policies and trigger bindings. For authority schemas also bind the actual
    # trigger *routine* definition and sequence structure/ownership dependency.
    # Sequence value and ACLs are data/runtime evidence, not reference shape.
    routines = db.execute(text("""
        SELECT p.proname, pg_get_function_identity_arguments(p.oid),
            pg_get_functiondef(p.oid), l.lanname, p.prosecdef,
            p.provolatile::text, p.proconfig
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        JOIN pg_language l ON l.oid=p.prolang
        WHERE n.nspname=:schema AND p.prokind IN ('f','p')
        ORDER BY p.proname,pg_get_function_identity_arguments(p.oid)
    """), {"schema": SCHEMA}).all()
    sequences = db.execute(text("""
        SELECT c.relname,s.seqtypid::regtype::text,s.seqstart,
            s.seqincrement,s.seqmax,s.seqmin,s.seqcache,s.seqcycle
        FROM pg_sequence s JOIN pg_class c ON c.oid=s.seqrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema ORDER BY c.relname
    """), {"schema": SCHEMA}).all()
    dependencies = db.execute(text("""
        SELECT c.relname, d.deptype::text, target_ns.nspname,
               target.relname, a.attname
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_depend d ON d.classid='pg_class'::regclass AND d.objid=c.oid
        JOIN pg_class target ON d.refclassid='pg_class'::regclass AND target.oid=d.refobjid
        JOIN pg_namespace target_ns ON target_ns.oid=target.relnamespace
        LEFT JOIN pg_attribute a ON a.attrelid=target.oid AND a.attnum=d.refobjsubid
        WHERE n.nspname=:schema AND c.relkind='S'
        ORDER BY c.relname,d.deptype,target_ns.nspname,target.relname,a.attname
    """), {"schema": SCHEMA}).all()
    return digest([[list(row) for row in group] for group in
                   (routines, sequences, dependencies)])


@dataclass(frozen=True)
class AuthorityMigration:
    product: str
    secured: bool
    extras: tuple[str, ...] = ()

    def __post_init__(self):
        if (self.product not in PRODUCTS or type(self.secured) is not bool
                or not isinstance(self.extras, tuple)
                or any(item not in EXTRAS for item in self.extras)
                or self.extras != tuple(name for name in EXTRAS if name in self.extras)
                or ("withdrawal" in self.extras and self.product != "identity")):
            raise ValueError("Explicit supported authority migration profile required")

    @property
    def native(self):
        indexes = [
            IndexSpec("ix_native_v2_session_owner_expiry", "sessions",
                      ("account", "pending_until", "expires")),
            IndexSpec("ix_native_v2_account_tenant_active", "accounts",
                      ("tenant", "active", "subject")),
        ]
        if self.product == "identity":
            indexes.append(IndexSpec("ix_native_v2_ticket_scope_expiry", "account_tickets",
                                     ("tenant", "purpose", "expires")))
        if self.secured:
            indexes += [
                IndexSpec("ix_native_v2_event_tenant_page", "security_events", ("tenant", "id")),
                IndexSpec("ix_native_v2_event_receipt", "security_events",
                          ("tenant", "reference", "id")),
                IndexSpec("ix_native_v2_pending_review", "security_requests",
                          ("tenant", "status", "expires")),
            ]
        if "notices" in self.extras:
            indexes.append(IndexSpec("ix_native_v2_local_notice_page", "notices",
                                     ("account", "visible", "created", "id")))
        return MigrationPlan(SCHEMA, digest([checked_source(), self.product,
                    self.secured, self.extras]), tuple(indexes), journal_schema=JOURNAL_SCHEMA)

    @property
    def schema(self):
        return SCHEMA

    @property
    def journal_schema(self):
        return JOURNAL_SCHEMA

    @property
    def journal(self):
        return self.native.journal

    @property
    def identity(self):
        return self.native.identity

    @property
    def indexes(self):
        return self.native.indexes

    def _check_product(self, db):
        if (not db.scalar(text("SELECT to_regclass('product_login.deployment') IS NOT NULL"))
                or db.scalars(text("SELECT product FROM product_login.deployment")).all()
                   != [self.product]):
            raise MigrationConflict("Authority database belongs to another product")

    def prepare_reference(self, engine):
        """Prepare only a fresh independent fixture with the selected V1 profile."""
        native = self.native
        native.require_fresh_reference(engine)
        from .storage import initialize
        from .organisations import initialize as organisations
        from .lifecycle import initialize as lifecycle
        from ..security.storage import initialize as security
        from .upgrades import apply as apply_extensions
        from .withdrawal import initialize as withdrawal

        initialize(engine, self.product)
        organisations(engine, self.product)
        if self.product == "identity":
            lifecycle(engine, self.product)
        if self.secured:
            security(engine, self.product)
        requested = []
        if "notices" in self.extras:
            requested += ["notice_preferences", "notices"]
        if "logout_receipts" in self.extras:
            requested.append("logout_receipts")
        if requested:
            with engine.begin() as db:
                apply_extensions(db, self.product, requested)
        if "withdrawal" in self.extras:
            withdrawal(engine)
        with engine.begin() as db:
            self._check_product(db)
            reference = native.prepare_reference(db)
            auxiliary = auxiliary_catalog(db)
            return AuthorityReference(reference.plan, reference.v1, reference.v2,
                                      reference.journal, auxiliary)

    def transition(self, db, reference, target_version):
        """Owner transaction, atomic on structural, product or history conflict."""
        native = self.native
        if type(reference) is not AuthorityReference or reference.plan != native.identity:
            raise MigrationConflict("Reference belongs to a different authority profile")
        if type(target_version) is not int or target_version not in (1, 2):
            raise ValueError("Only V1 and V2 are supported")
        native._transaction(db)
        with db.begin_nested():
            # Same standard native advisory/table locks protect the deployment
            # marker and trigger binding while checking their exact reference.
            # The inner native transition reuses the transaction-owned locks.
            native._lock(db)
            self._check_product(db)
            if auxiliary_catalog(db) != reference.auxiliary:
                raise MigrationConflict("Authority routine or sequence drift")
            changed = native.transition(db, reference, target_version)
            if auxiliary_catalog(db) != reference.auxiliary:
                raise MigrationConflict("Authority routine or sequence changed")
            return changed
