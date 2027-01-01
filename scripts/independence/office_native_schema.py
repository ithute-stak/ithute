"""Explicit native Office migration within the disposable composite acceptance.

No URL argument, startup migration, key export or external connection. The
existing Office app continues to depend only on the injected runtime.
"""
from ithute_office.cloud.database import initialize
from ithute_office.cloud.schema_versions import (
    SCHEMA, HISTORY_SCHEMA, V2_INDEXES, checked_baseline,
)
from ithute_shared.schema_migrations import IndexSpec, MigrationPlan
from . import native_schema_cycle
from .native_schema_cycle import runtime_history_denied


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


def exercise(source, reference_db, runtime, reopen):
    plan = native_plan()
    return native_schema_cycle.exercise(plan, lambda engine: prepare_reference(engine,plan),
                                        source, reference_db, runtime, reopen)
