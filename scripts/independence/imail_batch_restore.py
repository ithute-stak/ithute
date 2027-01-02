"""Disposable iMail full-store restore and atomic approved-queue reconciliation.

No application URL, provider, real recipient, worker or dispatcher can be
supplied. The newer frozen store represents independently reviewed *synthetic*
acceptance evidence; no mail is sent by this exercise.
"""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import json
from secrets import token_hex
from threading import Barrier
from time import perf_counter
from uuid import uuid4

from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ithute_imail.persistence import models as m
from ithute_imail.persistence.database import engine_for
from ithute_imail.persistence.migrations import migrate
from ithute_imail.persistence.repositories import MailboxRepository
from ithute_imail.persistence.transfer import copy_snapshot
from ithute_imail.workers.content import measure_content
from ithute_imail.workers.delivery import Authority
from ithute_imail.workers.inventory import MailScopeV1
from ithute_imail.workers.recovery import (
    AcceptanceV1, DeliveryReviewV1, JobReviewV1, QueueReviewV1, RelayV1, SenderV1,
    reconcile_approved_deliveries, verify_queue_reviews,
)
from .fixture_runtime import disposable
from .imail_queue_delta import exact_queue_delta
from .imail_complete_inventory import populate, restricted_reader, verify
from .workload_archive import validate_partial_snapshot
from .reviewed_workload import metrics, process_peak_rss_mib, PROCESS_RSS_LIMIT_MIB

JOBS_PER_OWNER = 24
APPROVED_PER_OWNER = 12
STAMP = datetime(2027, 1, 1, tzinfo=UTC)
SENT = STAMP + timedelta(minutes=5)
CAPTURE = STAMP + timedelta(minutes=10)


def url(engine):
    return engine.url.render_as_string(hide_password=False)


def snapshot(engine):
    """All modeled product rows; synthetic bytes remain inside the test."""
    result = {}
    with engine.connect() as db, db.begin():
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        for table in m.metadata.sorted_tables:
            order = ", ".join(f'"{c.name}"' for c in table.primary_key.columns)
            result[table.name] = tuple(db.scalars(text(
                f'SELECT to_jsonb(r)::text FROM public."{table.name}" r ORDER BY {order}'
            )))
        result["imail_schema_version"] = tuple(db.scalars(text(
            "SELECT version_num FROM public.imail_schema_version"
        )))
    return result


def fixture(prior, authority):
    reviews, receipts, contents = {}, {}, {}
    for lane in range(2):
        tenant = uuid4()
        owner_links, account_links, job_links, entries, approved = [], [], [], [], []
        for position in range(2):
            box, domain, creator, account = uuid4(), uuid4(), uuid4(), uuid4()
            address = f"fixture-{lane}-{position}@example.invalid"
            owner_links.append((box, domain, creator))
            sender = SenderV1(domain, creator, address, STAMP, STAMP, STAMP, None)
            external = f"remote-{lane}-{position}@example.invalid"
            relay = RelayV1(external, "custom", STAMP, "password", "smtp.invalid", 587, "starttls")
            account_links.append((account, box))
            with Session(prior) as db, db.begin():
                owner = m.Mailbox(
                    id=box, tenant_id=tenant, domain_id=domain,
                    address=address, local_part=address.split("@")[0],
                    created_by_user_id=creator, password_hash="synthetic-disabled",
                    created_at=STAMP, password_changed_at=STAMP,
                )
                db.add(owner)
                db.flush()
                db.add(m.ConnectedMailAccount(
                    id=account, tenant_id=tenant, mailbox_id=box, address=external,
                    imap_host="imap.invalid", smtp_host=relay.smtp_host, provider=relay.provider,
                    auth_type=relay.auth_type, smtp_port=relay.smtp_port, smtp_security=relay.smtp_security,
                    created_at=STAMP, sync_enabled=False,
                ))
                db.add(m.MailboxRule(mailbox_id=box, name="Retained offline rule",
                                     enabled=False, run_count=lane+position+7))
                db.execute(m.series.insert().values(mailbox_id=box, series="TEST", number=23+lane+position))
                db.flush()
                for index in range(JOBS_PER_OWNER):
                    job = uuid4()
                    # Same filenames and lengths across owners, differing
                    # exact content, including canonical padding boundaries.
                    size = (49151, 49152, 49153)[index % 3]
                    payload = (bytes([lane, position, index]) + bytes(range(256)) * 193)[:size]
                    linked = account if index % 4 >= 2 else None
                    approved_sender = replace(sender, relay=relay) if linked else sender
                    attachments = [
                        dict(filename="fixture.bin", content_type="application/octet-stream",
                             content_b64=b64encode(payload).decode()),
                        dict(filename="tiny.txt", content_type="text/plain",
                             content_b64=b64encode(bytes([lane, position, index])).decode()),
                    ]
                    fields = dict(
                        id=job, mailbox_id=box, connected_account_id=linked,
                        scheduled_at=STAMP, to_json=["recipient@example.invalid"],
                        cc_json=[], bcc_json=[], subject=f"Fixture {lane}/{position}/{index}",
                        body_text=f"Private text {lane}/{position}/{index}",
                        body_html=f"<b>Private text {lane}/{position}/{index}</b>",
                        attachments_json=attachments, request_read_receipt=False,
                    )
                    evidence = measure_content(tenant, fields)
                    state = "queued" if index % 2 == 0 else "sending"
                    row = m.ScheduledMail(
                        **fields, source_key=str(linked) if linked else "hosted", created_at=STAMP, status=state
                    )
                    authority.seal(row, owner, token_hex(24))
                    db.add(row)
                    contents[job] = fields
                    job_links.append((job, box, linked))
                    entries.append(JobReviewV1(evidence, approved_sender, state))
                    if index < APPROVED_PER_OWNER:
                        approved.append(DeliveryReviewV1(
                            AcceptanceV1(tenant, box, linked, job, SENT), approved_sender, evidence
                        ))
        scope = MailScopeV1(tenant, tuple(owner_links), tuple(account_links), tuple(job_links))
        reviews[tenant] = QueueReviewV1(scope, STAMP, tuple(entries))
        receipts[tenant] = tuple(approved)
    return reviews, receipts, contents


def role_engine(engine, secret, *, target):
    """Use a separate non-superuser login confined to the three queue tables."""
    with engine.begin() as db:
        db.exec_driver_sql("GRANT SELECT ON mailboxes, connected_mail_accounts, scheduled_mail TO queue_fixture_operator")
        if target:
            # Existing recovery locks the owner/account rows as well as the
            # scheduled-mail row; no permission to change owner identities.
            db.exec_driver_sql("GRANT UPDATE (updated_at) ON mailboxes, connected_mail_accounts TO queue_fixture_operator")
            db.exec_driver_sql("GRANT UPDATE ON scheduled_mail TO queue_fixture_operator")
    actor = engine_for(engine.url.set(username="queue_fixture_operator", password=secret)
                       .render_as_string(hide_password=False))
    with actor.connect() as db:
        assert db.scalar(text("SELECT current_user")) == "queue_fixture_operator"
        assert db.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")) is False
        assert db.scalar(text("SELECT has_table_privilege(current_user,'scheduled_mail','DELETE')")) is False
        assert db.scalar(text("SELECT has_column_privilege(current_user,'mailboxes','tenant_id','UPDATE')")) is False
        assert db.scalar(text("SELECT has_table_privilege(current_user,'scheduled_mail','UPDATE')")) is target
    with actor.connect() as db, db.begin():
        for sql in ("DELETE FROM scheduled_mail WHERE false", "UPDATE mailboxes SET tenant_id=tenant_id WHERE false",
                    "SELECT * FROM imail_archive WHERE false"):
            def forbidden():
                with db.begin_nested():
                    db.execute(text(sql))
            try:
                forbidden()
            except DBAPIError as exc:
                assert exc.orig.sqlstate == "42501"
            else:
                raise AssertionError("Recovery role has an unexpected privilege")
    return actor


def reviewed_after(reviews, receipts):
    result = {}
    for tenant, old in reviews.items():
        accepted = {r.receipt.job for r in receipts[tenant]}
        result[tenant] = replace(old, captured=CAPTURE, jobs=tuple(
            replace(item, state="sent", sent_at=SENT) if item.content.job in accepted
            else item for item in old.jobs
        ))
    return result


def rejected(callback, expected=ValueError):
    try:
        callback()
    except expected:
        return
    raise AssertionError("Unapproved recovery operation was accepted")


def acceptance(prior, newer, target, source_actor, actor, reviews, receipts, contents,
               authority, *, reverse):
    baseline = snapshot(prior)
    assert snapshot(target) == baseline
    frozen = snapshot(newer)
    after_review = reviewed_after(reviews, receipts)

    for tenant, approvals in receipts.items():
        assert verify_queue_reviews(actor, source_actor, tenant, reviews[tenant], after_review[tenant]) == {
            "needs_receipt": 2 * APPROVED_PER_OWNER,
            "unresolved_queued": JOBS_PER_OWNER - APPROVED_PER_OWNER,
            "unresolved_sending": JOBS_PER_OWNER - APPROVED_PER_OWNER,
        }
        with Session(actor) as db:
            rejected(lambda: reconcile_approved_deliveries(
                db, source_actor, tenant, approvals, authority, apply=True
            ))
        with Session(actor.execution_options(isolation_level="AUTOCOMMIT")) as db, db.begin():
            rejected(lambda: reconcile_approved_deliveries(
                db, source_actor, tenant, approvals, authority, apply=True
            ))
        with Session(actor) as db, db.begin():
            # The recovery savepoint must not silently flush unrelated ORM work.
            row = db.get(m.ScheduledMail, approvals[0].receipt.job)
            original_subject = row.subject
            row.subject = "Unflushed caller fixture"
            rejected(lambda: reconcile_approved_deliveries(
                db, source_actor, tenant, approvals, authority, apply=True
            ))
            assert row.subject == "Unflushed caller fixture"
            db.expire(row, ["subject"])
            assert row.subject == original_subject
        with Session(actor) as db, db.begin():
            def batch(items, apply=False, origin=source_actor):
                return reconcile_approved_deliveries(
                    db, origin, tenant, items, authority, apply=apply
                )
            assert batch(approvals) == {"would_reconcile": len(approvals)}
            for malformed in ((), approvals + approvals[:1], list(approvals),
                              approvals + receipts[next(t for t in receipts if t != tenant)][:1]):
                rejected(lambda: batch(malformed, True))
            rejected(lambda: batch(approvals, True, actor))
            rejected(lambda: batch(approvals, 1))
            # An unknown ID with independently shaped evidence must fail.
            missing = uuid4()
            unknown = replace(approvals[0], receipt=replace(approvals[0].receipt, job=missing),
                              content=replace(approvals[0].content, job=missing))
            rejected(lambda: batch((unknown,), True))
            # Deliberately corrupt the last *sorted* receipt's independent
            # sender evidence, after many earlier rows have been updated.
            last = max(approvals, key=lambda item: (item.receipt.mailbox.int, item.receipt.job.int))
            bad = tuple(replace(item, sender=replace(item.sender, address="unapproved@example.invalid"))
                        if item == last else item for item in approvals)
            rejected(lambda: batch(bad, True))
            # Catching the failure then successfully committing the outer
            # transaction may not preserve any earlier writes in that batch.
        assert snapshot(target) == baseline
        assert snapshot(newer) == frozen
        with Session(actor) as db:
            transaction = db.begin()
            assert reconcile_approved_deliveries(db, source_actor, tenant, approvals,
                                                 authority, apply=True) == {"reconciled": len(approvals)}
            transaction.rollback()
        assert snapshot(target) == baseline
        # Independently damage only the last target attachment inside a
        # caller-owned rollback transaction. The batch must undo earlier
        # reconciliations while leaving the caller's test-only damage intact.
        with Session(actor) as db:
            transaction = db.begin()
            last = max(approvals, key=lambda item: (item.receipt.mailbox.int, item.receipt.job.int))
            job = db.get(m.ScheduledMail, last.receipt.job)
            job.attachments_json = []
            db.flush()
            rejected(lambda: reconcile_approved_deliveries(
                db, source_actor, tenant, approvals, authority, apply=True))
            for item in approvals:
                row = db.get(m.ScheduledMail, item.receipt.job, populate_existing=True)
                assert row.status in ("queued", "sending") and row.auth_secret_encrypted
            assert db.get(m.ScheduledMail, last.receipt.job).attachments_json == []
            transaction.rollback()
        assert snapshot(target) == baseline

    # Two writers per tenant race overlapping two-receipt groups, while
    # two independent scoped reader lanes reopen unchanged attachment bytes.
    # Every round starts together; both whole executions reverse group order.
    tenants = tuple(receipts)
    rounds = tuple(range(APPROVED_PER_OWNER))
    if reverse:
        rounds = tuple(reversed(rounds))
    gate = Barrier(6, timeout=15)

    def apply(tenant, other_order):
        try:
            results = []
            for index in rounds:
                group = receipts[tenant][2*index:2*index+2]
                if reverse ^ other_order:
                    group = tuple(reversed(group))
                assert len(group) == 2
                gate.wait()
                begun = perf_counter()
                with Session(actor) as db, db.begin():
                    db.execute(text("SET LOCAL lock_timeout = '8s'"))
                    result = reconcile_approved_deliveries(
                        db, source_actor, tenant, group, authority, apply=True
                    )
                results.append((tenant, index, result, (perf_counter()-begun)*1000))
                gate.wait()
            return results
        except BaseException:
            gate.abort()
            raise

    def read(tenant):
        try:
            accepted = {item.receipt.job for item in receipts[tenant]}
            unchanged = [item for item in reviews[tenant].jobs if item.content.job not in accepted]
            samples = []
            for index in rounds:
                gate.wait()
                for offset in range(16):
                    item = unchanged[(index*7+offset*3) % len(unchanged)]
                    job = item.content.job
                    record = contents[job]
                    begun = perf_counter()
                    with Session(actor) as db, db.begin():
                        db.execute(text("SET LOCAL lock_timeout = '8s'"))
                        repo = MailboxRepository(db, tenant, record["mailbox_id"],
                                                 record["connected_account_id"])
                        row = repo.scheduled(job)
                        assert row is not None and row.status == item.state
                        assert measure_content(tenant, {
                            key: getattr(row, key) for key in record
                        }) == item.content
                    samples.append((perf_counter()-begun)*1000)
                gate.wait()
            return samples
        except BaseException:
            gate.abort()
            raise

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(apply, tenant, order)
                   for tenant in tenants for order in (False, True)]
        readers = [pool.submit(read, tenant) for tenant in tenants]
        # Collect all errors rather than obscuring the underlying assertion
        # under another lane's broken barrier.
        from threading import BrokenBarrierError
        results, errors = [], []
        for future in futures + readers:
            try:
                results.append(future.result())
            except BaseException as exc:
                errors.append(exc)
        if errors:
            raise next((exc for exc in errors if not isinstance(exc, BrokenBarrierError)), errors[0])
        outcomes = [value for lane in results[:len(futures)] for value in lane]
        read_samples = [value for lane in results[len(futures):] for value in lane]
    committed, replayed = [], []
    for tenant, approved in receipts.items():
        for index in rounds:
            results = [(result, duration) for key, group, result, duration in outcomes
                       if key == tenant and group == index]
            assert len(results) == 2
            for result, duration in results:
                if result == {"reconciled": 2}:
                    committed.append(duration)
                elif result == {"matched": 2}:
                    replayed.append(duration)
                else:
                    raise AssertionError("Partial or unexpected race outcome")
            assert {tuple(result.items()) for result, _ in results} == {
                (("reconciled", 2),), (("matched", 2),)
            }
        assert verify_queue_reviews(actor, source_actor, tenant, after_review[tenant], after_review[tenant]) == {
            "matching_sent": 2 * APPROVED_PER_OWNER,
            "unresolved_queued": JOBS_PER_OWNER - APPROVED_PER_OWNER,
            "unresolved_sending": JOBS_PER_OWNER - APPROVED_PER_OWNER,
        }
        with Session(actor) as db, db.begin():
            for item in after_review[tenant].jobs:
                job = item.content.job
                owner = contents[job]["mailbox_id"]
                linked = contents[job]["connected_account_id"]
                repo = MailboxRepository(db, tenant, owner, linked)
                row = repo.scheduled(job)
                assert row is not None and row.status == item.state
                assert measure_content(tenant, {key: getattr(row, key) for key in contents[job]}) == item.content
                wrong_account = (None if linked else next(a for a, b in reviews[tenant].scope.accounts
                                                          if b == owner))
                assert MailboxRepository(db, tenant, owner, wrong_account).scheduled(job) is None
                foreign_account = next(a for a, b in reviews[tenant].scope.accounts if b != owner)
                rejected(lambda: MailboxRepository(db, tenant, owner, foreign_account), PermissionError)
                foreign = next(t for t in receipts if t != tenant)
                rejected(lambda: MailboxRepository(db, foreign, owner), PermissionError)
    final = snapshot(target)
    count = exact_queue_delta(baseline, final, {
        str(item.receipt.job): item.receipt.sent_at
        for group in receipts.values() for item in group
    })
    assert snapshot(prior) == baseline and snapshot(newer) == frozen
    timings = {
        "committed_batches": metrics(committed, 2 * APPROVED_PER_OWNER),
        "replayed_batches": metrics(replayed, 2 * APPROVED_PER_OWNER),
        "concurrent_reads": metrics(read_samples, 2 * APPROVED_PER_OWNER * 16),
        "python_process_peak_rss_mib": round(process_peak_rss_mib(), 2),
    }
    print(json.dumps(dict(product="imail", order="reverse" if reverse else "forward",
                          tenants=len(receipts), jobs=sum(len(r.jobs) for r in reviews.values()),
                          approved_reconciled=count, replayed=count,
                          unapproved_unchanged=sum(len(r.jobs) for r in reviews.values())-count,
                          separate_role=True, batch_rollback=True, full_store_reconciled=True,
                          dispatch_attempts=0, **timings)), flush=True)
    assert all(timings[key]["over_two_seconds"] == 0 for key in
               ("committed_batches", "replayed_batches", "concurrent_reads"))
    assert timings["python_process_peak_rss_mib"] <= PROCESS_RSS_LIMIT_MIB


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    codec = Fernet(Fernet.generate_key())
    authority = Authority(lambda v: codec.encrypt(v.encode()).decode(),
                          lambda v: codec.decrypt(v.encode()).decode())
    with disposable() as (fresh, _):
        prior, newer, forward, reverse, partial = [fresh(name) for name in (
            "imail_prior_tmp", "imail_newer_tmp", "imail_forward_tmp", "imail_reverse_tmp", "imail_partial_tmp"
        )]
        engines = [prior, newer, forward, reverse, partial]
        try:
            for engine in engines:
                migrate(url(engine))
            reviews, receipts, contents = fixture(prior, authority)
            inventory = populate(prior, reviews, codec, STAMP)
            verify(prior, inventory, codec)
            baseline = snapshot(prior)
            assert all(baseline[t.name] for t in m.metadata.sorted_tables)
            for engine in (newer, forward, reverse, partial):
                counts = copy_snapshot(url(prior), url(engine))
                assert counts["scheduled_mail"] == 4 * JOBS_PER_OWNER
                assert counts["mailboxes"] == counts["connected_mail_accounts"] == 4
                assert set(counts) == {t.name for t in m.metadata.sorted_tables}
                assert all(number > 0 for number in counts.values())
                assert counts["imail_archive"] == counts["imail_series"] == 12
                assert counts["mailbox_rules"] == counts["mail_snoozes"] == 8
                assert counts["imail_accounting"] == 8
                assert counts["imail_receivables"] == counts["imail_reviews"] == counts["imail_ipay_jobs"] == 4
                assert snapshot(engine) == baseline
            # Quarantine a new deliberately incomplete synthetic copy before
            # any runtime role can connect. The original source stays intact.
            with partial.begin() as db:
                db.execute(m.MailSnooze.__table__.delete())
                db.exec_driver_sql("REVOKE CONNECT ON DATABASE imail_partial_tmp FROM PUBLIC")
            validate_partial_snapshot(baseline, snapshot(partial), "mail_snoozes")
            assert snapshot(prior) == baseline
            with Session(newer) as db, db.begin():
                for group in receipts.values():
                    for item in group:
                        row = db.get(m.ScheduledMail, item.receipt.job)
                        row.status = "sent"
                        row.sent_at = SENT
                        row.auth_secret_encrypted = None
            # Synthetic source/outcome fixtures stay in the disposable
            # cluster and no worker or transport adapter is constructed.
            secret = token_hex(32)
            read_secret = token_hex(32)
            with prior.begin() as db:
                db.exec_driver_sql(f"CREATE ROLE queue_fixture_operator LOGIN PASSWORD '{secret}'")
                db.exec_driver_sql(f"CREATE ROLE imail_inventory_fixture LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD '{read_secret}'")
                db.exec_driver_sql("REVOKE CONNECT ON DATABASE imail_prior_tmp, imail_newer_tmp, imail_forward_tmp, imail_reverse_tmp FROM PUBLIC")
                db.exec_driver_sql("GRANT CONNECT ON DATABASE imail_newer_tmp, imail_forward_tmp, imail_reverse_tmp TO queue_fixture_operator")
                db.exec_driver_sql("GRANT CONNECT ON DATABASE imail_forward_tmp, imail_reverse_tmp TO imail_inventory_fixture")
            source_actor = role_engine(newer, secret, target=False)
            engines.append(source_actor)
            for order, store in enumerate((forward, reverse)):
                actor = role_engine(store, secret, target=True)
                engines.append(actor)
                reader = restricted_reader(store, read_secret)
                engines.append(reader)
                verify(reader, inventory, codec)
                assert snapshot(store) == baseline
                acceptance(prior, newer, store, source_actor, actor, reviews, receipts,
                           contents, authority, reverse=bool(order))
                after = snapshot(store)
                verify(reader, inventory, codec)
                assert snapshot(store) == after
                print(f"Complete modeled iMail SQL inventory and restricted owner recovery passed: tables={len(m.metadata.tables)}; mailboxes=4; order={'reverse' if order else 'forward'}; inactive checkout only; no dispatch or provider action", flush=True)
            assert snapshot(prior) == baseline
        finally:
            for engine in reversed(engines):
                engine.dispose()


if __name__ == "__main__":
    run()
