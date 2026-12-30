"""Offline, read-only inventory of one tenant's scheduled mail in two frozen stores.

Only counts leave the comparison. No credential fields are loaded. This cannot
validate authority, establish delivery or authorize a restart.
"""

from dataclasses import dataclass
from collections import Counter
from contextlib import closing
import json
from uuid import UUID

from sqlalchemy import select, text

from ..persistence import models as m
from .content import ContentV1, measure_content, require_content


def _require_transaction(connection, *, snapshot):
    """SQLAlchemy's logical transaction alone does not exclude DBAPI autocommit."""
    if (
        connection.dialect.name != "postgresql"
        or not connection.in_transaction()
        or getattr(connection.connection.driver_connection, "autocommit", None)
        is not False
    ):
        raise ValueError("Explicit mail recovery transaction required")
    if snapshot:
        connection.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
    mode = connection.execute(
        text(
            "SELECT current_setting('transaction_isolation'), current_setting('transaction_read_only')"
        )
    ).one()
    expected = ("repeatable read", "on") if snapshot else ("read committed", "off")
    if tuple(mode) != expected:
        raise ValueError("Explicit mail recovery transaction required")


def _require_queue_schema(db):
    """An empty inventory is meaningful only with visible rows and intact links."""
    db.execute(text("""
        LOCK TABLE ONLY public.mailboxes, ONLY public.connected_mail_accounts,
                   ONLY public.scheduled_mail IN ACCESS SHARE MODE NOWAIT
    """))
    tables = {
        m.Mailbox.__table__,
        m.ConnectedMailAccount.__table__,
        m.ScheduledMail.__table__,
    }
    names = {table.name for table in tables}
    params = {"names": sorted(names)}
    actual = db.scalars(
        text("""
        SELECT c.relname FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_index i ON i.indrelid=c.oid
        JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=i.indkey[0]
        WHERE c.relnamespace='public'::regnamespace
          AND c.relname=ANY(CAST(:names AS text[]))
          AND c.relkind='r' AND NOT c.relispartition AND NOT c.relrowsecurity
          AND NOT c.relhasrules AND pg_catalog.pg_table_is_visible(c.oid)
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_trigger t
                          WHERE t.tgrelid=c.oid AND NOT t.tgisinternal
                          AND NOT (
                              t.tgname='imail_owner_guard' AND t.tgtype=19
                              AND t.tgenabled='O' AND t.tgnargs=0
                              AND t.tgfoid IN (SELECT oid FROM pg_catalog.pg_proc
                                  WHERE pronamespace='public'::regnamespace AND proname='imail_owner_guard')
                              AND cardinality(t.tgattr)=1 AND t.tgattr[0] IN (
                                  SELECT attnum FROM pg_catalog.pg_attribute
                                  WHERE attrelid=c.oid AND NOT attisdropped
                                  AND attname=CASE WHEN c.relname='mailboxes' THEN 'tenant_id'
                                                   ELSE 'mailbox_id' END)
                          ))
          AND i.indisprimary AND i.indisvalid AND i.indisready AND i.indimmediate
          AND i.indnkeyatts=1 AND a.attname='id'
          AND NOT EXISTS (SELECT FROM pg_catalog.pg_inherits
                          WHERE inhparent=c.oid OR inhrelid=c.oid)
    """),
        params,
    )
    if set(actual) != names:
        raise ValueError("Filtered or unexpected queue schema")
    links = db.execute(
        text("""
        SELECT child.relname, parent.relname,
               ARRAY(SELECT a.attname::text FROM unnest(f.conkey) WITH ORDINALITY k(num,pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=child.oid AND a.attnum=k.num
                     ORDER BY k.pos),
               ARRAY(SELECT a.attname::text FROM unnest(f.confkey) WITH ORDINALITY k(num,pos)
                     JOIN pg_catalog.pg_attribute a ON a.attrelid=parent.oid AND a.attnum=k.num
                     ORDER BY k.pos)
        FROM pg_catalog.pg_constraint f
        JOIN pg_catalog.pg_class child ON child.oid=f.conrelid
        JOIN pg_catalog.pg_class parent ON parent.oid=f.confrelid
        WHERE f.contype='f' AND f.convalidated AND NOT f.condeferrable
          AND child.relnamespace='public'::regnamespace
          AND parent.relnamespace=child.relnamespace
          AND child.relname=ANY(CAST(:names AS text[]))
    """),
        params,
    )
    expected = {
        (
            table.name,
            fk.referred_table.name,
            tuple(fk.columns.keys()),
            tuple(element.column.name for element in fk.elements),
        )
        for table in tables
        for fk in table.foreign_key_constraints
    }
    if not expected <= {
        (child, parent, tuple(keys), tuple(refs)) for child, parent, keys, refs in links
    }:
        raise ValueError("Missing queue ownership constraints")


@dataclass(frozen=True, repr=False)
class MailScopeV1:
    """Independently approved UUID relationships for one frozen tenant."""

    tenant: UUID
    # mailbox, domain, creator
    mailboxes: tuple[tuple[UUID, UUID, UUID], ...]
    # account, mailbox
    accounts: tuple[tuple[UUID, UUID], ...]
    # scheduled item, mailbox, optional account
    jobs: tuple[tuple[UUID, UUID, UUID | None], ...]

    def validate(self, tenant):
        if type(self.tenant) is not UUID or self.tenant != tenant or not self.mailboxes:
            raise ValueError("Missing or mismatched mailbox scope")
        for rows, width, optional in (
            (self.mailboxes, 3, False),
            (self.accounts, 2, False),
            (self.jobs, 3, True),
        ):
            if type(rows) is not tuple:
                raise ValueError("Immutable scope required")
            seen = set()
            for row in rows:
                if type(row) is not tuple or len(row) != width:
                    raise ValueError("Malformed scope relationship")
                for i, value in enumerate(row):
                    if optional and i == 2 and value is None:
                        continue
                    if type(value) is not UUID or not value.int:
                        raise ValueError("Invalid scope identifier")
                if row[0] in seen:
                    raise ValueError("Duplicate scope identifier")
                seen.add(row[0])
        boxes = {row[0] for row in self.mailboxes}
        linked = dict(self.accounts)
        if not set(linked.values()) <= boxes or any(
            box not in boxes or (account is not None and linked.get(account) != box)
            for _, box, account in self.jobs
        ):
            raise ValueError("Incomplete scope relationships")

    def verify(self, db):
        _require_queue_schema(db)
        box, account, job = m.Mailbox, m.ConnectedMailAccount, m.ScheduledMail

        def compare(statement, expected):
            pending = set(expected)
            with db.execute(statement.execution_options(yield_per=256)) as records:
                for record in records:
                    key = tuple(record)
                    if key not in pending:
                        raise ValueError("Unexpected scope relationship")
                    pending.remove(key)
            if pending:
                raise ValueError("Missing scope relationship")

        compare(
            select(box.id, box.domain_id, box.created_by_user_id).where(
                box.tenant_id == self.tenant
            ),
            self.mailboxes,
        )
        # A foreign tenant account must never silently disappear in an inner join.
        if (
            db.scalar(
                select(account.id)
                .join(box, box.id == account.mailbox_id)
                .where(
                    (account.tenant_id == self.tenant) != (box.tenant_id == self.tenant)
                )
                .limit(1)
            )
            is not None
        ):
            raise ValueError("Inconsistent account ownership")
        compare(
            select(account.id, account.mailbox_id).where(
                account.tenant_id == self.tenant
            ),
            self.accounts,
        )
        compare(
            select(job.id, job.mailbox_id, job.connected_account_id)
            .join(box, box.id == job.mailbox_id)
            .where(box.tenant_id == self.tenant),
            self.jobs,
        )


def _jobs(db, tenant, scope, evidence, check=None):
    job, box, account = m.ScheduledMail, m.Mailbox, m.ConnectedMailAccount
    if scope is not None:
        scope.verify(db)
    if db.scalar(select(box.id).where(box.tenant_id == tenant).limit(1)) is None:
        raise ValueError("Tenant mailbox scope missing")
    statement = (
        select(
            job.id,
            job.mailbox_id,
            box.address,
            box.domain_id,
            box.created_by_user_id,
            box.created_at.label("mailbox_created"),
            box.password_changed_at,
            box.status.label("mailbox_status"),
            box.storage_type,
            job.connected_account_id,
            job.source_key,
            account.id.label("linked"),
            account.address.label("external_address"),
            account.provider,
            account.created_at.label("account_created"),
            account.auth_type,
            account.smtp_host,
            account.smtp_port,
            account.smtp_security,
            account.status.label("account_status"),
            job.created_at,
            job.scheduled_at,
            job.to_json,
            job.cc_json,
            job.bcc_json,
            job.subject,
            job.body_text,
            job.body_html,
            job.attachments_json,
            job.request_read_receipt,
            job.status,
            job.sent_at,
            job.error.is_not(None).label("has_error"),
            job.auth_secret_encrypted.is_not(None).label("has_secret"),
        )
        .select_from(job)
        .join(box, job.mailbox_id == box.id)
        .outerjoin(
            account,
            (account.id == job.connected_account_id)
            & (account.tenant_id == tenant)
            & (account.mailbox_id == box.id),
        )
        .where(box.tenant_id == tenant)
        .order_by(job.id)
        .execution_options(yield_per=1)
    )
    with db.execute(statement) as result:
        for record in result.mappings():
            if evidence is not None:
                if measure_content(tenant, record) != evidence.get(record.id):
                    raise ValueError("Unverified scheduled message content")
            elif scope is not None:
                require_content(record)
            if check is not None:
                check(record, _state(record))
            yield record


def _state(row):
    if (
        row.mailbox_status != m.MailboxStatus.active
        or row.storage_type != m.MailboxStorageType.internal
        or row.connected_account_id != row.linked
        or (row.linked is not None and row.account_status != "active")
        or row.source_key != (str(row.linked) if row.linked else "hosted")
        or row.has_error
        or not all(
            isinstance(value, list)
            for value in (row.to_json, row.cc_json, row.bcc_json, row.attachments_json)
        )
        or any(
            not isinstance(item, dict) or any(k.startswith("invoice_") for k in item)
            for item in row.attachments_json
        )
    ):
        return "unsupported"
    if row.status in ("queued", "sending") and row.has_secret and row.sent_at is None:
        return row.status
    if (
        row.status == "sent"
        and not row.has_secret
        and row.sent_at is not None
        and row.sent_at >= max(row.scheduled_at, row.created_at)
    ):
        return "sent"
    return "unsupported"


def _classify(left, right):
    if any(
        left[key] != right[key]
        for key in (
            "mailbox_id",
            "address",
            "domain_id",
            "created_by_user_id",
            "mailbox_created",
            "password_changed_at",
            "connected_account_id",
            "source_key",
            "external_address",
            "provider",
            "account_created",
            "auth_type",
            "smtp_host",
            "smtp_port",
            "smtp_security",
        )
    ):
        return "owner_changed"
    before, after = _state(left), _state(right)
    if "unsupported" in (before, after):
        return "unsupported"
    if any(
        left[key] != right[key]
        for key in (
            "created_at",
            "scheduled_at",
            "subject",
            "body_text",
            "body_html",
            "request_read_receipt",
        )
    ) or any(
        json.dumps(left[key], sort_keys=True, allow_nan=False)
        != json.dumps(right[key], sort_keys=True, allow_nan=False)
        for key in ("to_json", "cc_json", "bcc_json", "attachments_json")
    ):
        return "content_changed"
    if before in ("queued", "sending") and after == "sent":
        return "needs_receipt"
    if before != after or left.sent_at != right.sent_at:
        return "state_changed"
    return "matching_sent" if before == "sent" else "unresolved_" + before


def queue_inventory(restored, newer, tenant: UUID) -> dict[str, int]:
    """Merge two UUID-ordered streams without retaining a mailbox in memory."""
    if type(tenant) is not UUID or not tenant.int or restored is newer:
        raise ValueError("Distinct snapshots and explicit tenant required")
    return _compare(restored, newer, tenant, None, None)


def checked_queue_inventory(
    restored, newer, tenant: UUID, *, before: MailScopeV1, after: MailScopeV1
) -> dict[str, int]:
    """Require separate, complete relationships before comparing message content."""
    if type(tenant) is not UUID or not tenant.int or restored is newer:
        raise ValueError("Distinct snapshots and explicit tenant required")
    for scope in (before, after):
        if type(scope) is not MailScopeV1:
            raise ValueError("Expected a version 1 scope")
        scope.validate(tenant)
    return _compare(restored, newer, tenant, before, after)


def reviewed_queue_inventory(
    restored,
    newer,
    tenant: UUID,
    *,
    before: MailScopeV1,
    after: MailScopeV1,
    prior_content: tuple[ContentV1, ...],
    later_content: tuple[ContentV1, ...],
) -> dict[str, int]:
    """Check both independently reviewed manifests in the scope transactions."""
    if type(tenant) is not UUID or not tenant.int or restored is newer:
        raise ValueError("Distinct snapshots and explicit tenant required")

    def approved(scope, evidence):
        if type(scope) is not MailScopeV1 or type(evidence) is not tuple:
            raise ValueError("Immutable scope and content evidence required")
        scope.validate(tenant)
        indexed = {}
        for item in evidence:
            if type(item) is not ContentV1:
                raise ValueError("Duplicate or unsupported content evidence")
            item.validate()
            if item.job in indexed:
                raise ValueError("Duplicate content evidence")
            indexed[item.job] = item
        if indexed.keys() != {job for job, _, _ in scope.jobs}:
            raise ValueError("Content evidence does not cover the approved jobs")
        return indexed

    return _compare(
        restored,
        newer,
        tenant,
        before,
        after,
        approved(before, prior_content),
        approved(after, later_content),
    )


def _compare(
    restored,
    newer,
    tenant,
    before,
    after,
    prior=None,
    later=None,
    prior_check=None,
    later_check=None,
):
    counts = Counter()
    with (
        restored.connect() as a,
        newer.connect() as b,
        a.begin(),
        b.begin(),
        closing(_jobs(a, tenant, before, prior, prior_check)) as old,
        closing(_jobs(b, tenant, after, later, later_check)) as new,
    ):
        for db in (a, b):
            _require_transaction(db, snapshot=True)
        if (prior_check or later_check) and a.scalar(
            text("SELECT current_database()")
        ) == b.scalar(text("SELECT current_database()")):
            raise ValueError("Require separately named queue snapshots")
        left, right = next(old, None), next(new, None)
        while left is not None or right is not None:
            if right is None or (left is not None and left.id < right.id):
                counts["restore_only"] += 1
                left = next(old, None)
            elif left is None or right.id < left.id:
                counts["newer_only"] += 1
                right = next(new, None)
            else:
                counts[_classify(left, right)] += 1
                left, right = next(old, None), next(new, None)
    return dict(counts)
