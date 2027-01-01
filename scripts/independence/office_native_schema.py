"""Explicit native Office migration within the disposable composite acceptance.

No URL argument, startup migration, key export or external connection. The
existing Office app continues to depend only on the injected runtime.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from ithute_office.cloud.database import initialize
from ithute_office.cloud.schema_versions import (
    SCHEMA, HISTORY_SCHEMA, V2_INDEXES, checked_baseline,
)
from ithute_shared.schema_migrations import IndexSpec, MigrationConflict, MigrationPlan
from .native_schema_rehearsal import (
    IntentionalRollback, apply, history, permissions, reject, require,
)
from .rehearse import snapshot


def prepare_reference(engine, plan):
    # Separate, freshly created fixture engine only. Reject even a partially
    # initialized reference or an existing unrelated application schema.
    plan.require_fresh_reference(engine)
    initialize(engine.url.render_as_string(hide_password=False))
    with engine.begin() as db:
        return plan.prepare_reference(db)


def native_plan():
    return MigrationPlan(SCHEMA, checked_baseline(),
                         tuple(IndexSpec(*spec) for spec in V2_INDEXES),
                         journal_schema=HISTORY_SCHEMA)


def runtime_history_denied(runtime, plan):
    with runtime.connect() as db:
        require(not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'USAGE')"),
                              {"schema": HISTORY_SCHEMA}),
                "Runtime can inspect the separate migration history")
        require(not db.scalar(text("SELECT has_schema_privilege(current_user,:schema,'CREATE')"),
                              {"schema": HISTORY_SCHEMA}),
                "Runtime can modify the separate migration history")
    try:
        with runtime.begin() as db:
            db.exec_driver_sql(f"SELECT step FROM {plan.journal}")
    except DBAPIError as error:
        require(getattr(error.orig, "sqlstate", None) == "42501", "Unexpected history denial")
    else:
        raise AssertionError("Runtime unexpectedly read migration history")


def exercise(source, reference_db, runtime, reopen):
    """Migration of the actual encrypted fixture while all original reads remain valid."""
    plan = native_plan()
    reference = prepare_reference(reference_db, plan)
    original, acl = snapshot(source), permissions(source, SCHEMA)
    expected = reopen(runtime)
    require(snapshot(source) == original, "Baseline reopen mutated Office data")
    try:
        prepare_reference(source, plan)
    except MigrationConflict:
        pass
    else:
        raise AssertionError("Populated source accepted as its own reference")
    require(snapshot(source) == original, "Source-as-reference rejection changed state")
    reject(source, plan, replace(reference, v1="0"*64), lambda db: None)
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        "ALTER TABLE public.imail_office_versions ADD COLUMN fixture_drift text"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"CREATE SCHEMA {HISTORY_SCHEMA}"))
    # A late wrong reference must unwind the both-schema migration savepoint
    # even when the outer operator transaction commits.
    with source.begin() as db:
        try:
            plan.transition(db, replace(reference, v2="0"*64), 2)
        except MigrationConflict:
            pass
        else:
            raise AssertionError("Wrong Office V2 reference accepted")
    require(snapshot(source) == original and not history(source, plan),
            "Failed Office migration left partial state")
    try:
        with source.begin() as db:
            require(plan.transition(db, reference, 2), "First Office upgrade didn't apply")
            raise IntentionalRollback()
    except IntentionalRollback:
        pass
    require(snapshot(source) == original and not history(source, plan),
            "Office transaction rollback left history")
    barrier = Barrier(2)
    def concurrent_apply():
        barrier.wait(timeout=10)
        return apply(source, plan, reference, 2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(concurrent_apply) for _ in range(2)]
        require(sorted(f.result(timeout=45) for f in results) == [False, True],
                "Concurrent Office migration did not converge once")
    first = history(source, plan)
    require([row[2] for row in first] == ["adopt", "apply"], "Invalid first Office history")
    require(not apply(source, plan, reference, 2), "Office replay added migration event")
    runtime_history_denied(runtime, plan)
    require(reopen(runtime) == expected, "Migrated Office reopen differs")
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"UPDATE {plan.journal} SET receipt='invalid' WHERE step=1"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"DROP INDEX public.{plan.indexes[0].name}"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"GRANT USAGE ON SCHEMA {HISTORY_SCHEMA} TO PUBLIC"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"GRANT SELECT ON {plan.journal} TO PUBLIC"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"GRANT SELECT (step) ON {plan.journal} TO PUBLIC"))
    reject(source, plan, reference, lambda db: db.exec_driver_sql(
        f"DROP TABLE {plan.journal}"))
    try:
        with source.begin() as db:
            require(plan.transition(db, reference, 1), "Failed Office downgrade didn't execute")
            raise IntentionalRollback()
    except IntentionalRollback:
        pass
    require(history(source, plan) == first and not apply(source, plan, reference, 2),
            "Rolled-back downgrade changed Office history")
    require(apply(source, plan, reference, 1), "Office revert didn't apply")
    require(not apply(source, plan, reference, 1), "Office revert replay changed state")
    require(reopen(runtime) == expected, "Reverted Office reopen differs")
    require(apply(source, plan, reference, 2), "Office reapply didn't apply")
    require(reopen(runtime) == expected, "Reapplied Office reopen differs")
    journal = history(source, plan)
    require([row[2] for row in journal] == ["adopt", "apply", "revert", "apply"],
            "Office migration chain incorrect")
    after = snapshot(source)
    require({key: value for key, value in after.items() if key[0] != HISTORY_SCHEMA} == original
            and permissions(source, SCHEMA) == acl,
            "Office ciphertext, public schema tables or ACLs changed")
    with source.connect() as db:
        for index in plan.indexes:
            version = db.execute(text("""
                SELECT i.indisvalid,i.indisready,ARRAY(
                    SELECT a.attname::text FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum,ord)
                    JOIN pg_attribute a ON a.attrelid=i.indrelid AND a.attnum=k.attnum ORDER BY k.ord)
                FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='public' AND c.relname=:index
            """), {"index": index.name}).one()
            require(version[0] and version[1] and tuple(version[2]) == index.columns,
                    "Office native index definition differs")
    return plan, reference, journal, acl
