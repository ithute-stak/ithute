"""Shared migration cycle for populated encrypted stores with separate owner journals."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from ithute_shared.schema_migrations import MigrationConflict, ident, JOURNAL
from .native_schema_rehearsal import (
    IntentionalRollback, apply, history, permissions, reject, require,
)
from .rehearse import snapshot


def runtime_history_denied(runtime, plan):
    with runtime.connect() as db:
        require(not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'USAGE')"),
                              {"schema": plan.journal_schema}),
                "Runtime can inspect the separate migration history")
        require(not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"),
                              {"schema": plan.journal_schema}),
                "Runtime can modify the separate migration history")
    try:
        with runtime.begin() as db:
            db.exec_driver_sql(f"SELECT step FROM {plan.journal}")
    except DBAPIError as error:
        require(getattr(error.orig, "sqlstate", None) == "42501", "Unexpected history denial")
    else:
        raise AssertionError("Runtime unexpectedly read migration history")


def exercise(plan, prepare_reference, source, reference_db, runtime, reopen):
    """Perform exact owner-scoped migration on the existing populated fixture."""
    assert plan.journal_schema is not None
    reference = prepare_reference(reference_db)
    original, acl = snapshot(source), permissions(source, plan.schema)
    expected = reopen(runtime)
    require(snapshot(source) == original, "Baseline reopen mutated product data")
    try:
        prepare_reference(source)
    except MigrationConflict:
        pass
    else:
        raise AssertionError("Populated source accepted as its own reference")
    require(snapshot(source) == original, "Source-as-reference rejection changed state")
    reject(source, plan, replace(reference, v1="0"*64), lambda db: None)
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"ALTER TABLE {ident(plan.schema)}.{ident(plan.indexes[0].table)} ADD COLUMN fixture_drift text"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"CREATE SCHEMA {plan.journal_schema}"))
    # A late wrong reference must unwind the both-schema migration savepoint
    # even when the outer operator transaction commits.
    with source.begin() as db:
        try:
            plan.transition(db, replace(reference, v2="0"*64), 2)
        except MigrationConflict:
            pass
        else:
            raise AssertionError("Wrong product V2 reference accepted")
    require(snapshot(source) == original and not history(source, plan),
            "Failed product migration left partial state")
    try:
        with source.begin() as db:
            require(plan.transition(db, reference, 2), "First product upgrade didn't apply")
            raise IntentionalRollback()
    except IntentionalRollback:
        pass
    require(snapshot(source) == original and not history(source, plan),
            "product transaction rollback left history")
    barrier = Barrier(2)
    def concurrent_apply():
        barrier.wait(timeout=10)
        return apply(source, plan, reference, 2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(concurrent_apply) for _ in range(2)]
        require(sorted(f.result(timeout=45) for f in results) == [False, True],
                "Concurrent product migration did not converge once")
    first = history(source, plan)
    require([row[2] for row in first] == ["adopt", "apply"], "Invalid first product history")
    require(not apply(source, plan, reference, 2), "product replay added migration event")
    runtime_history_denied(runtime, plan)
    require(reopen(runtime) == expected, "Migrated product reopen differs")
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"UPDATE {plan.journal} SET receipt='invalid' WHERE step=1"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"DROP INDEX {ident(plan.schema)}.{ident(plan.indexes[0].name)}"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"GRANT USAGE ON SCHEMA {plan.journal_schema} TO PUBLIC"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"GRANT SELECT ON {plan.journal} TO PUBLIC"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"GRANT SELECT (step) ON {plan.journal} TO PUBLIC"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"DROP TABLE {plan.journal}"))
    try:
        with source.begin() as db:
            require(plan.transition(db, reference, 1), "Failed product downgrade didn't execute")
            raise IntentionalRollback()
    except IntentionalRollback:
        pass
    require(history(source, plan) == first and not apply(source, plan, reference, 2),
            "Rolled-back downgrade changed product history")
    require(apply(source, plan, reference, 1), "product revert didn't apply")
    require(not apply(source, plan, reference, 1), "product revert replay changed state")
    require(reopen(runtime) == expected, "Reverted product reopen differs")
    require(apply(source, plan, reference, 2), "product reapply didn't apply")
    require(reopen(runtime) == expected, "Reapplied product reopen differs")
    journal = history(source, plan)
    require([row[2] for row in journal] == ["adopt", "apply", "revert", "apply"],
            "product migration chain incorrect")
    after = snapshot(source)
    require(set(k for k in after if k[0] == plan.journal_schema) == {(plan.journal_schema, JOURNAL)},
            "Unexpected objects in owner-only history schema")
    require({key: value for key, value in after.items() if key[0] != plan.journal_schema} == original
            and permissions(source, plan.schema) == acl,
            "product ciphertext, public schema tables or ACLs changed")
    with source.connect() as db:
        for index in plan.indexes:
            version = db.execute(text("""
                SELECT i.indisvalid,i.indisready,ARRAY(
                    SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum,ord)
                    JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum ORDER BY k.ord)
                FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname=:schema AND c.relname=:index
            """), {"schema":plan.schema,"index": index.name}).one()
            require(version[0] and version[1] and tuple(version[2]) == index.columns,
                    "product native index definition differs")
    return plan, reference, journal, acl
