"""Explicit native PostgreSQL index migrations, with independently reviewed shape.

No connection discovery, automatic startup upgrade, data copying or grant changes.
Callers own the transaction and supply a separately prepared schema reference.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
import re

def text(statement):
    # SQLAlchemy is needed only for the actual database operation. The
    # immutable plan/identifier contract can be checked independently.
    from sqlalchemy import text as sql_text
    return sql_text(statement)


class MigrationConflict(RuntimeError):
    """The target does not match the approved shape or recorded history."""


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", value):
        raise ValueError("Invalid migration identifier")
    return '"' + value + '"'


@dataclass(frozen=True)
class IndexSpec:
    name: str
    table: str
    columns: tuple[str, ...]

    def __post_init__(self):
        for value in (self.name, self.table, *self.columns):
            ident(value)
        if (not isinstance(self.columns, tuple) or not self.columns
                or len(set(self.columns)) != len(self.columns)):
            raise ValueError("Expected distinct indexed columns")

    def create(self, db, schema):
        columns = ", ".join(map(ident, self.columns))
        db.exec_driver_sql(
            f"CREATE INDEX {ident(self.name)} ON {ident(schema)}.{ident(self.table)} ({columns})"
        )


@dataclass(frozen=True)
class VarcharAnyCheck:
    """One specifically reviewed literal CHECK and its dump/restore spelling.

    PostgreSQL can represent a cast of a varchar literal array to text[] as
    individually cast text elements after reparsing pg_dump DDL. Accept only
    those two complete catalog rows for this named, validated CHECK. No SQL
    parsing, whitespace normalization, inferred aliases, or skipped fields.
    """
    table: str
    name: str
    column: str
    values: tuple[str, ...]

    def __post_init__(self):
        for identifier in (self.table, self.name, self.column):
            ident(identifier)
        if (type(self.values) is not tuple or not self.values
                or len(set(self.values)) != len(self.values)
                or any(not isinstance(value, str)
                       or not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", value)
                       for value in self.values)):
            raise ValueError("Expected distinct reviewed literal CHECK values")

    def rows(self):
        # The original catalog spelling remains the canonical representation,
        # preserving its previously recorded schema digest and journal chain.
        literals = ", ".join(f"'{value}'::character varying" for value in self.values)
        elements = ", ".join(f"('{value}'::character varying)::text" for value in self.values)
        prefix = [self.table, self.name, "c", True]
        original = f"CHECK ((({self.column})::text = ANY ((ARRAY[{literals}])::text[])))"
        restored = f"CHECK ((({self.column})::text = ANY (ARRAY[{elements}])))"
        return [*prefix, original], [*prefix, restored]

    def canonical(self, row):
        original, restored = self.rows()
        return original if row == restored else row


def _canonical_checks(catalog, reviewed):
    """Retain every catalog row; substitute only the reviewed exact alias."""
    if not reviewed:
        return catalog
    rows = []
    for actual in catalog["constraints"]:
        row = actual
        for check in reviewed:
            row = check.canonical(row)
        rows.append(row)
    return {**catalog, "constraints": rows}


@dataclass(frozen=True)
class Reference:
    plan: str
    v1: str
    v2: str
    journal: str


JOURNAL = "native_schema_history_v1"
# Catalog descriptions are stable across independent databases of the same
# PostgreSQL major version. Explicit search_path prevents visibility-dependent
# SQL deparsing. Exclude only the dedicated migration journal and its indexes.
QUERIES = {
    "relations": """
        SELECT c.relname, c.relkind::text, c.relpersistence::text,
               c.relrowsecurity, c.relforcerowsecurity, c.relreplident::text,
               c.reloptions
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema AND c.relkind IN ('r','p','v','m','S','f')
        ORDER BY c.relname""",
    "columns": """
        SELECT c.relname, a.attname, a.attnum, format_type(a.atttypid,a.atttypmod),
               a.attnotnull, a.attidentity::text, a.attgenerated::text,
               pg_get_expr(d.adbin,d.adrelid), co.collname
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
        LEFT JOIN pg_collation co ON co.oid=a.attcollation
        WHERE n.nspname=:schema AND c.relkind IN ('r','p','v','m','f')
          AND a.attnum>0 AND NOT a.attisdropped
        ORDER BY c.relname,a.attnum""",
    "constraints": """
        SELECT c.relname, con.conname, con.contype::text, con.convalidated,
               pg_get_constraintdef(con.oid)
        FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema ORDER BY c.relname,con.conname""",
    "indexes": """
        SELECT c.relname, ix.relname, i.indisvalid, i.indisready, i.indislive,
               pg_get_indexdef(i.indexrelid)
        FROM pg_index i JOIN pg_class c ON c.oid=i.indrelid
        JOIN pg_class ix ON ix.oid=i.indexrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema ORDER BY c.relname,ix.relname""",
    "triggers": """
        SELECT c.relname,t.tgname,t.tgenabled::text,pg_get_triggerdef(t.oid)
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema AND NOT t.tgisinternal
        ORDER BY c.relname,t.tgname""",
    "policies": """
        SELECT c.relname,p.polname,p.polcmd::text,p.polpermissive,
               ARRAY(SELECT CASE WHEN roleid=0 THEN 'PUBLIC' ELSE pg_get_userbyid(roleid) END
                     FROM unnest(p.polroles) AS roleid ORDER BY 1),
               pg_get_expr(p.polqual,p.polrelid),pg_get_expr(p.polwithcheck,p.polrelid)
        FROM pg_policy p JOIN pg_class c ON c.oid=p.polrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=:schema ORDER BY c.relname,p.polname""",
    "enums": """
        SELECT t.typname,e.enumlabel FROM pg_enum e
        JOIN pg_type t ON t.oid=e.enumtypid
        JOIN pg_namespace n ON n.oid=t.typnamespace
        WHERE n.nspname=:schema ORDER BY t.typname,e.enumsortorder""",
}


def _catalog(db, schema):
    return {key: [list(row) for row in db.execute(text(query), {"schema": schema})]
            for key, query in QUERIES.items()}


def _shape(db, schema, journal_schema=None, varchar_checks=()):
    catalog = _canonical_checks(_catalog(db, schema), varchar_checks)
    if journal_schema is not None:
        # Some native recovery contracts require exactly one relation in their
        # business schema. Keep the ledger in its dedicated owner-only schema;
        # do not hide unexpected objects in either fingerprint.
        return digest(catalog), digest(_catalog(db, journal_schema))
    result = {}
    journal = {}
    for key, rows in catalog.items():
        result[key] = [row for row in rows if row[0] != JOURNAL or key == "enums"]
        journal[key] = [row for row in rows if row[0] == JOURNAL and key != "enums"]
    return digest(result), digest(journal)


@dataclass(frozen=True)
class MigrationPlan:
    schema: str
    baseline_source: str
    indexes: tuple[IndexSpec, ...]
    journal_schema: str | None = None
    varchar_checks: tuple[VarcharAnyCheck, ...] = ()

    def __post_init__(self):
        ident(self.schema)
        if self.journal_schema is not None:
            ident(self.journal_schema)
            if self.journal_schema == self.schema or self.journal_schema.startswith("pg_") or self.journal_schema in {"public", "information_schema"}:
                raise ValueError("Expected a separate owner-only journal schema")
        if not re.fullmatch(r"[0-9a-f]{64}", self.baseline_source):
            raise ValueError("Expected pinned V1 source digest")
        if (not isinstance(self.indexes, tuple) or not self.indexes
                or not all(isinstance(i, IndexSpec) for i in self.indexes)
                or len({i.name for i in self.indexes}) != len(self.indexes)
                or any(i.table == JOURNAL or i.name == JOURNAL for i in self.indexes)):
            raise ValueError("Expected distinct native migration indexes")
        if (type(self.varchar_checks) is not tuple
                or not all(isinstance(check, VarcharAnyCheck) for check in self.varchar_checks)
                or any(check.table == JOURNAL for check in self.varchar_checks)
                or len({(check.table, check.name) for check in self.varchar_checks}) != len(self.varchar_checks)):
            raise ValueError("Expected distinct explicitly reviewed CHECK aliases")

    @property
    def identity(self):
        contract = [self.schema, self.baseline_source, [
            [i.name, i.table, i.columns] for i in self.indexes
        ]]
        if self.journal_schema is not None:
            contract.append(self.journal_schema)
        return digest(contract)

    @property
    def journal(self):
        return f"{ident(self.journal_schema or self.schema)}.{ident(JOURNAL)}"

    def _fingerprints(self, db):
        return _shape(db, self.schema, self.journal_schema, self.varchar_checks)

    @staticmethod
    def _transaction(db):
        if (db.dialect.name != "postgresql" or not db.in_transaction()
                or getattr(db.connection.driver_connection, "autocommit", None) is not False
                or not db.engine.hide_parameters):
            raise ValueError("Explicit private PostgreSQL transaction required")

    def require_fresh_reference(self, engine):
        """Reject preexisting product or host state before reference initialization.

        The caller must still own a separately provisioned, isolated database.
        This check is not a trust proof for any externally supplied source.
        """
        with engine.begin() as db:
            self._transaction(db)
            occupied = db.scalar(text("""
                SELECT EXISTS (SELECT 1 FROM pg_namespace
                    WHERE nspname NOT IN ('public','pg_catalog','information_schema')
                      AND nspname NOT LIKE 'pg_toast%' AND nspname NOT LIKE 'pg_temp%')
                    OR EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n
                        ON n.oid=c.relnamespace WHERE n.nspname='public')
                    OR EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n
                        ON n.oid=p.pronamespace WHERE n.nspname='public')
                    OR EXISTS (SELECT 1 FROM pg_type t JOIN pg_namespace n
                        ON n.oid=t.typnamespace WHERE n.nspname='public')
                    OR EXISTS (SELECT 1 FROM pg_extension e JOIN pg_namespace n
                        ON n.oid=e.extnamespace WHERE n.nspname='public')
            """))
            if occupied:
                raise MigrationConflict("Reference must be a freshly provisioned dedicated database")

    def _lock(self, db):
        self._transaction(db)
        db.exec_driver_sql("SET LOCAL search_path TO pg_catalog")
        db.exec_driver_sql("SET LOCAL lock_timeout TO '5s'")
        db.exec_driver_sql("SET LOCAL statement_timeout TO '30s'")
        key = int.from_bytes(sha256(("ithute-native:" + self.schema).encode()).digest()[:8],
                             "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        # Lock all existing product tables, so the reviewed shape and business
        # rows cannot change between verification, journal append and commit.
        names = db.scalars(text("""
            SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND c.relkind IN ('r','p') ORDER BY c.relname
        """), {"schema": self.schema}).all()
        if not names:
            raise MigrationConflict("Native schema is not initialized")
        for name in names:
            db.exec_driver_sql(
                f"LOCK TABLE {ident(self.schema)}.{ident(name)} IN SHARE ROW EXCLUSIVE MODE"
            )

        if self.journal_schema is not None and self._journal_exists(db):
            db.exec_driver_sql(f"LOCK TABLE {self.journal} IN SHARE ROW EXCLUSIVE MODE")

    def _journal_exists(self, db):
        return db.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n
                ON n.oid=c.relnamespace WHERE n.nspname=:schema AND c.relname=:name)
        """), {"schema": self.journal_schema or self.schema, "name": JOURNAL})

    def _create_journal(self, db):
        if self.journal_schema is not None:
            if db.scalar(text("SELECT to_regnamespace(:name) IS NOT NULL"),
                         {"name": self.journal_schema}):
                raise MigrationConflict("Unrecorded migration journal schema")
            db.exec_driver_sql(f"CREATE SCHEMA {ident(self.journal_schema)}")
            db.exec_driver_sql(f"REVOKE ALL ON SCHEMA {ident(self.journal_schema)} FROM PUBLIC")
        db.exec_driver_sql(f"""CREATE TABLE {self.journal} (
            step integer PRIMARY KEY CHECK (step > 0),
            version integer NOT NULL CHECK (version IN (1,2)),
            action text NOT NULL CHECK (action IN ('adopt','apply','revert')),
            plan text NOT NULL,
            shape text NOT NULL,
            previous text NOT NULL,
            receipt text NOT NULL
        )""")
        db.exec_driver_sql(f"REVOKE ALL ON TABLE {self.journal} FROM PUBLIC")

    def _verify_journal(self, db, expected):
        if self._fingerprints(db)[1] != expected.journal:
            raise MigrationConflict("Journal structure differs from approved reference")
        # No direct grants to runtime or PUBLIC; ownership and inherited roles
        # still require separate operational review.
        grants = db.scalar(text("""
            SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r',c.relowner))) a
            WHERE n.nspname=:schema AND c.relname=:journal AND a.grantee<>c.relowner
        """), {"schema": self.journal_schema or self.schema, "journal": JOURNAL})
        explicit_owner_only = db.scalar(text("""
            SELECT pg_get_userbyid(c.relowner)=current_user AND NOT EXISTS (
              SELECT 1 FROM pg_attribute at
              CROSS JOIN LATERAL aclexplode(at.attacl) a
              WHERE at.attrelid=c.oid AND at.attnum>0 AND NOT at.attisdropped
                AND a.grantee<>c.relowner)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname=:schema AND c.relname=:journal
        """), {"schema": self.journal_schema or self.schema, "journal": JOURNAL})
        if grants or explicit_owner_only is not True:
            raise MigrationConflict("Unexpected migration journal owner or privileges")
        if self.journal_schema is not None:
            allowed = db.scalar(text("""
                SELECT n.nspowner=c.relowner AND NOT EXISTS (
                    SELECT 1 FROM aclexplode(coalesce(n.nspacl, acldefault('n',n.nspowner))) a
                    WHERE a.grantee<>n.nspowner)
                FROM pg_namespace n JOIN pg_class c ON c.relnamespace=n.oid
                WHERE n.nspname=:schema AND c.relname=:journal
            """), {"schema": self.journal_schema, "journal": JOURNAL})
            if allowed is not True:
                raise MigrationConflict("Unexpected migration journal schema privileges")

    def prepare_reference(self, db):
        """Only for an independent, newly initialized trusted reference store.

        Leaves the reference at V2. Never call on the target as approval.
        """
        self._lock(db)
        if self._journal_exists(db):
            raise MigrationConflict("Reference must be newly initialized")
        v1 = self._fingerprints(db)[0]
        self._create_journal(db)
        for index in self.indexes:
            index.create(db, self.schema)
        v2, journal = self._fingerprints(db)
        reference = Reference(self.identity, v1, v2, journal)
        self._verify_journal(db, reference)
        return reference

    def _append(self, db, step, version, action, shape, previous):
        record = [step, version, action, self.identity, shape, previous]
        receipt = digest(record)
        db.execute(text(f"""INSERT INTO {self.journal}
            (step,version,action,plan,shape,previous,receipt)
            VALUES (:step,:version,:action,:plan,:shape,:previous,:receipt)"""),
            dict(zip(("step","version","action","plan","shape","previous","receipt"),
                     [*record, receipt])))
        return receipt

    def _history(self, db, reference):
        rows = db.execute(text(f"""SELECT step,version,action,plan,shape,previous,receipt
            FROM {self.journal} ORDER BY step""")).all()
        previous, current = "", 0
        for step, row in enumerate(rows, 1):
            sequence, version, action, plan, shape, prior, receipt = row
            transition = {(0, "adopt"): 1, (1, "apply"): 2, (2, "revert"): 1}
            if (sequence != step or transition.get((current, action)) != version
                    or plan != self.identity or prior != previous
                    or shape != (reference.v1 if version == 1 else reference.v2)
                    or receipt != digest(list(row)[:-1])):
                raise MigrationConflict("Migration history is not a valid ordered chain")
            previous, current = receipt, version
        if current == 0:
            raise MigrationConflict("Empty migration journal cannot be adopted")
        if self._fingerprints(db)[0] != (reference.v1 if current == 1 else reference.v2):
            raise MigrationConflict("Native schema differs from recorded version")
        return len(rows), current, previous

    def verify_current(self, db, reference):
        """Lock and verify the exact current native shape without adopting it.

        For explicitly staged related product-owned extensions. The caller
        owns the transaction and retains the same lock through staging.
        An unjournaled base is accepted only at exact V1; a journaled base
        must have owner-only grants and a valid recorded V1/V2 history.
        This does not create a journal, alter indexes or write data.
        """
        if not isinstance(reference, Reference) or reference.plan != self.identity:
            raise MigrationConflict("Reference belongs to a different migration plan")
        self._lock(db)
        if self._journal_exists(db):
            self._verify_journal(db, reference)
            _, version, _ = self._history(db, reference)
            return version
        if self._fingerprints(db)[0] != reference.v1:
            raise MigrationConflict("Unrecorded native schema drift")
        return 1

    def extension_fingerprint(self, db, schema):
        """Compare a separately named extension of this product's schema.

        This is a shape comparison, not an owner/grant decision. Call
        only after preparing or verifying the native reference in the
        same owner-operated transaction; do not expose the raw catalog.
        """
        ident(schema)
        if (not schema.startswith(self.schema + "_")
                or schema == self.journal_schema or schema.startswith("pg_")):
            raise ValueError("Expected a separate product-owned extension schema")
        self._transaction(db)
        return digest(_catalog(db, schema))

    def transition(self, db, reference, target_version):
        """Apply/revert only V2 indexes, with atomic, replay-safe history.

        Use an owner-operated transaction context. A nested transaction rolls
        back partial migration work on failure; the caller still owns the
        outer commit or rollback. Reference comes from an independent V1 store.
        """
        if not isinstance(reference, Reference) or reference.plan != self.identity:
            raise MigrationConflict("Reference belongs to a different migration plan")
        if type(target_version) is not int or target_version not in (1, 2):
            raise ValueError("Only V1 and V2 are supported")
        self._transaction(db)
        # A caller that catches a conflict inside its outer transaction must
        # not accidentally commit partially installed indexes or history.
        with db.begin_nested():
            return self._transition(db, reference, target_version)

    def _transition(self, db, reference, target_version):
        self._lock(db)
        if not self._journal_exists(db):
            if self._fingerprints(db)[0] != reference.v1:
                raise MigrationConflict("Unrecorded native schema drift")
            self._create_journal(db)
            self._verify_journal(db, reference)
            self._append(db, 1, 1, "adopt", reference.v1, "")
        self._verify_journal(db, reference)
        step, current, previous = self._history(db, reference)
        if current == target_version:
            return False
        if target_version == 2:
            for index in self.indexes:
                index.create(db, self.schema)
            action, shape = "apply", reference.v2
        else:
            # Full reviewed shape and journal validation above prove these are
            # precisely the indexes created by V2, not pre-existing objects.
            for index in self.indexes:
                db.exec_driver_sql(f"DROP INDEX {ident(self.schema)}.{ident(index.name)}")
            action, shape = "revert", reference.v1
        if self._fingerprints(db)[0] != shape:
            raise MigrationConflict("Post-migration shape differs from reference")
        self._append(db, step+1, target_version, action, shape, previous)
        self._history(db, reference)
        return True
