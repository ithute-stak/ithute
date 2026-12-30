"""Explicitly reviewed readings for one ended manual subscription.

The host usage table carries no subscription ID. Never infer the relationship
from dates alone. The reviewer must supply both IDs as one private approval.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from . import canceled_subscription_seed as subscriptions
from . import usage_history_seed as usage
from .source_contract import freeze_source, require_current_target


@dataclass(frozen=True, repr=False)
class ClosedUsageV2:
    subscription: subscriptions.ClosedV1
    history: usage.HistoryV1

    def records(self):
        sub, batch = self.subscription, self.history
        if (
            type(sub) is not subscriptions.ClosedV1
            or type(batch) is not usage.HistoryV1
        ):
            raise ValueError("Reviewed closed subscription and usage required")
        expected = sub.values()
        rows = batch.rows()
        if (
            batch.tenant != sub.tenant
            or batch.name != sub.organisation
            or batch.cutoff != sub.captured
            or sub.updated < sub.end
            or len(batch.periods) != 1
            or batch.periods[0].start != sub.start
            or batch.periods[0].end != sub.end
        ):
            raise ValueError("Expected the approved final subscription period")
        return expected, rows


@dataclass(frozen=True, repr=False)
class ClosedUsageV3:
    """Complete unbilled periods under one unchanged, independently reviewed plan."""

    subscription: subscriptions.ClosedV1
    history: usage.HistoryV1
    # Each external association pins the subscription, reading and plan UUIDs.
    links: tuple[tuple[UUID, UUID, UUID], ...]

    def records(self):
        sub, batch = self.subscription, self.history
        if (
            type(sub) is not subscriptions.ClosedV1
            or type(batch) is not usage.HistoryV1
        ):
            raise ValueError("Expected reviewed history")
        expected = sub.values()
        rows = batch.rows()
        if (
            batch.tenant != sub.tenant
            or batch.name != sub.organisation
            or batch.cutoff != sub.captured
            or sub.updated < sub.end
            or len(batch.periods) < 2
            or batch.periods[0].start != sub.created
            or batch.periods[-1].start != sub.start
            or batch.periods[-1].end != sub.end
            or type(self.links) is not tuple
            or len(self.links) != len(batch.periods)
        ):
            raise ValueError("Complete subscription history required")
        for part, link in zip(batch.periods, self.links, strict=True):
            if (
                type(link) is not tuple
                or not all(type(key) is UUID for key in link)
                or link != (sub.subscription, part.id, sub.plan)
            ):
                raise ValueError("Unapproved subscription reading")
        return expected, rows


def _no_draft(db, tenant):
    # Draft history is an optional local extension. Do not combine it with
    # imported historical authority without a separate ownership review.
    if db.scalar(text("SELECT to_regclass('billing.plan_draft_history_v1')")) is None:
        return
    db.execute(
        text(
            "LOCK TABLE ONLY billing.plan_draft_history_v1 IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    if (
        not db.scalar(text("""
        SELECT relkind='r' AND NOT relispartition AND NOT relrowsecurity AND NOT relhasrules
        AND NOT EXISTS(SELECT FROM pg_catalog.pg_inherits WHERE inhparent=c.oid OR inhrelid=c.oid)
        FROM pg_catalog.pg_class c WHERE oid='billing.plan_draft_history_v1'::regclass
    """))
        or db.scalar(
            text("""
        SELECT EXISTS(SELECT FROM billing.plan_draft_history_v1 WHERE tenant_id=:tenant OR tenant_id IS NULL)
    """),
            {"tenant": tenant},
        )
    ):
        raise ValueError("Draft history requires separate review")


def _present(db, approval, expected, rows, *, source):
    has_subscription = subscriptions._present(db, expected, origin=source)
    has_usage = usage._match(db, approval.history, rows, source=source)
    if has_subscription != has_usage:
        raise ValueError("Partial subscription and usage history")
    return has_subscription


def stage(db, source, approval, *, apply=False):
    """Check both histories under the same snapshot and insert neither or both."""
    if (
        type(approval) not in (ClosedUsageV2, ClosedUsageV3)
        or type(apply) is not bool
        or source.dialect.name != "postgresql"
        or not source.hide_parameters
        or not db.engine.hide_parameters
    ):
        raise ValueError("Private stores and explicit paired evidence required")
    require_current_target(db)
    expected, rows = approval.records()
    with source.connect() as src, src.begin(), db.begin_nested():
        freeze_source(src)
        if src.scalar(text("SELECT current_database()")) == db.scalar(
            text("SELECT current_database()")
        ):
            raise ValueError("Distinct frozen snapshots required")
        timeout = db.scalar(text("SHOW lock_timeout"))
        db.execute(text("SET LOCAL lock_timeout='5s'"))
        for conn, origin in ((src, True), (db, False)):
            subscriptions._check_dependencies(
                conn,
                approval.subscription,
                origin=origin,
                unchanged_since_creation=type(approval) is ClosedUsageV3,
            )
            usage._check_dependencies(conn, approval.history, origin)
            if not origin:
                _no_draft(conn, approval.history.tenant)
            matched = _present(conn, approval, expected, rows, source=origin)
        if apply and not matched:
            db.execute(subscriptions.TARGET.insert().values(**expected))
            db.execute(usage.TABLE.insert(), list(rows.values()))
            if not _present(db, approval, expected, rows, source=False):
                raise ValueError("Paired history reconciliation failed")
        db.execute(
            text("SELECT set_config('lock_timeout',:old,true)"), dict(old=timeout)
        )
        count = 1 + len(rows)
        return dict(
            source=count,
            matched=count if matched else 0,
            inserted=count if apply and not matched else 0,
        )
