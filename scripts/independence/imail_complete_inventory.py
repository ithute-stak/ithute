"""Populate and reopen every modeled iMail SQL table in the existing queue drill.

All records are synthetic and local. This does not represent remote IMAP
message stores, historical source authority, commercial settlement or delivery.
No transport or external checkout adapter is constructed.
"""
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from ithute_imail.persistence import models as m
from ithute_imail.persistence.business import bind
from ithute_imail.persistence.repositories import MailboxRepository
from ithute_document_engine.archive import Assignment, DirectoryEntry, Save
from ithute_document_engine.accounting import Entry
from ithute_document_engine.documents import Document, Line


def services(codec):
    def prohibited(*_args, **_kwargs):
        raise AssertionError("Synthetic inventory must not render or dispatch")
    def local_fixture_totals(doc):
        # Existing worker totals integration is tested separately; this
        # explicitly simulated arithmetic adapter only seeds local SQL state.
        return {"total": sum(Decimal(line.price)*line.quantity for line in doc.items)}
    return bind(
        encrypt_secret=lambda value: codec.encrypt(value.encode()).decode(),
        decrypt_secret=lambda value: codec.decrypt(value.encode()).decode(),
        hash_token=lambda value: sha256(value.encode()).hexdigest(),
        render=prohibited, totals=local_fixture_totals, reports=None,
    )


def populate(engine, reviews, codec, stamp):
    store, accounting = services(codec)
    expected = {}
    peer_address = "peer@example.invalid"
    message_id = "<synthetic-inventory@example.invalid>"
    for lane, (tenant, review) in enumerate(reviews.items()):
        owner_ids = [owner for owner, _, _ in review.scope.mailboxes]
        assert len(owner_ids) == 2
        for index, box in enumerate(owner_ids):
            other = owner_ids[1-index]
            account = next(account for account, owner in review.scope.accounts if owner == box)
            marker = "Synthetic inventory " + box.hex[:12]
            with Session(engine) as db:
                other_address = db.scalar(select(m.Mailbox.address).where(m.Mailbox.id == other))
                creator = db.scalar(select(m.Mailbox.created_by_user_id).where(m.Mailbox.id == box))
                # Real offline archive/ledger methods preserve encrypted
                # payloads, reference counters, separate reviewer and audit.
                customer = store.save(db, box, Save(data=DirectoryEntry(
                    category="customer", name=marker)))["id"]
                invoice = Document(kind="invoice", company="Synthetic fixture", party=marker,
                    customer_id=customer, issued=date(2026,12,1), detail="2026-12-31",
                    items=[Line(description="Fixture units", quantity=2, price="12.50")])
                invoice.reference = store.next_reference(db, box, invoice)
                tracked = store.save(db, box, Save(data=invoice, track=True))["id"]
                delivery = Document(kind="delivery", company="Synthetic fixture", party=marker,
                    issued=date(2026,12,1), detail="Warehouse fixture",
                    items=[Line(description="Fixture parcel", quantity=3, price="0")])
                delivery.reference = store.next_reference(db, box, delivery)
                draft = store.save(db, box, Save(data=delivery))["id"]
                assert store.assign(db, box, draft, Assignment(reviewer=other_address, revision=1)) == {"status":"pending"}
                entry = accounting.post(db, box, Entry(kind="expense", reference="FIXTURE-EXPENSE",
                    description=marker, day=date(2026,12,1), currency="LSL", amount="12.50"))["id"]
                correction = accounting.post(db, box, Entry(kind="reverse", reference="FIXTURE-CORRECTION",
                    description=marker, day=date(2026,12,2), currency="LSL", amount="12.50", parent=entry))["id"]
                with db.begin():
                    # A dormant local checkout bookkeeping row only. There is
                    # no settlement, payment, merchant, checkout or dispatch.
                    db.execute(m.checkout_jobs.insert().values(invoice=tracked, due=None, settlement=None))
                    snooze = uuid4()
                    remote_snooze = uuid4()
                    migration = uuid4()
                    db.add_all([
                        m.MailSnooze(id=snooze, mailbox_id=box, source_key="hosted", folder="INBOX",
                            message_uid="42", message_id=message_id, wake_at=stamp+timedelta(days=5)),
                        m.MailSnooze(id=remote_snooze, mailbox_id=box, connected_account_id=account,
                            source_key=str(account), folder="INBOX", message_uid="42",
                            message_id=message_id, wake_at=stamp+timedelta(days=6)),
                        m.MailReadReceiptEvidence(mailbox_id=box, original_message_id=message_id,
                            recipient=peer_address, disposition="displayed", evidence_status="unverified_read_claim",
                            evidence_key="fixture-evidence"),
                        m.MailRelationship(tenant_id=tenant, mailbox_id=box, peer_address=peer_address,
                            state="new", messages_sent=index+2, replies_received=index),
                        m.MailMigrationJob(id=migration, tenant_id=tenant, mailbox_id=box, source_provider="custom",
                            source_host="imap.invalid", source_username=peer_address, status="failed",
                            folders_total=3, folders_done=1, messages_copied=index+2, bytes_copied=1000+index,
                            created_by_user_id=creator, error="Synthetic disconnected provider"),
                        m.MailboxRule(mailbox_id=box, connected_account_id=account,
                            name="Dormant connected rule", enabled=False, run_count=9),
                    ])
            expected[box] = dict(tenant=tenant, account=account, peer=other, marker=marker,
                customer=customer, tracked=tracked, draft=draft, accounting=entry, correction=correction,
                invoice=invoice, delivery=delivery, snooze=snooze, remote_snooze=remote_snooze,
                migration=migration, message=message_id, peer_address=peer_address, position=index, lane=lane)
    return expected


def restricted_reader(engine, secret):
    """Independent read-only inventory role, not the existing queue writer."""
    with engine.begin() as db:
        db.exec_driver_sql("GRANT USAGE ON SCHEMA public TO imail_inventory_fixture")
        db.exec_driver_sql("GRANT SELECT ON ALL TABLES IN SCHEMA public TO imail_inventory_fixture")
        # Repository validates the active owner/account with SELECT FOR SHARE.
        db.exec_driver_sql("GRANT UPDATE (updated_at) ON mailboxes, connected_mail_accounts TO imail_inventory_fixture")
    reader = create_engine(engine.url.set(username="imail_inventory_fixture", password=secret),
                           hide_parameters=True)
    with reader.connect() as db:
        assert db.scalar(text("SELECT current_user")) == "imail_inventory_fixture"
        assert not db.scalar(text("SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname=current_user"))
        for table in ("scheduled_mail", "imail_archive", "imail_receivables", "imail_accounting", "imail_ipay_jobs"):
            for operation in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not db.scalar(text("SELECT has_table_privilege(current_user,:t,:op)"), {"t": table, "op": operation})
        for name in ("imail_prior_tmp", "imail_newer_tmp", "imail_partial_tmp"):
            assert not db.scalar(text("SELECT has_database_privilege(current_user,:n,'CONNECT')"), {"n": name})
    return reader


def verify(engine, expected, codec):
    store, accounting = services(codec)
    with Session(engine) as db, db.begin():
        for box, item in expected.items():
            peer = expected[item["peer"]]
            tenant, account = item["tenant"], item["account"]
            hosted = MailboxRepository(db, tenant, box)
            connected = MailboxRepository(db, tenant, box, account)
            assert hosted.connected_account(account).sync_enabled is False
            provider = hosted.connected_account(account)
            assert provider.credential_encrypted is None and provider.oauth_access_token_encrypted is None
            assert provider.oauth_refresh_token_encrypted is None
            assert hosted.connected_account(peer["account"]) is None
            foreign = next(owner for owner, data in expected.items() if data["tenant"] != tenant)
            for denied in (
                (tenant, foreign, None),
                (tenant, box, peer["account"]),
                (tenant, box, expected[foreign]["account"]),
            ):
                try:
                    MailboxRepository(db, *denied)
                except PermissionError:
                    pass
                else:
                    raise AssertionError("Unapproved mailbox/account scope returned")
            assert [row.id for row in hosted.snoozes()] == [item["snooze"]]
            assert [row.id for row in connected.snoozes()] == [item["remote_snooze"]]
            assert hosted.snoozes()[0].message_uid == connected.snoozes()[0].message_uid == "42"
            assert len(hosted.rules()) == len(connected.rules()) == 1
            own_rule, relay_rule = hosted.rules()[0], connected.rules()[0]
            assert not own_rule.enabled and not relay_rule.enabled
            assert own_rule.run_count == item["lane"]+item["position"]+7
            assert relay_rule.run_count == 9
            migration = hosted.migration(item["migration"])
            assert migration.status == "failed" and migration.messages_copied == item["position"]+2
            assert hosted.migration(peer["migration"]) is None
            relationship = hosted.relationship(item["peer_address"])
            assert relationship.messages_sent == item["position"]+2 and relationship.replies_received == item["position"]
            evidence = hosted.receipts(item["message"])
            assert len(evidence) == 1 and evidence[0].evidence_status == "unverified_read_claim"
            assert hosted.document(peer["customer"]) is None
            assert hosted.receivable(peer["tracked"]) is None
            assert hosted.accounting_entry(peer["accounting"]) is None
            assert store.read(db, box, item["customer"])["data"].name == item["marker"]
            invoice = store.read(db, box, item["tracked"])
            assert invoice["data"] == item["invoice"] and invoice["tracked"]
            draft = store.read(db, box, item["draft"])
            assert draft["data"] == item["delivery"] and not draft["tracked"]
            ledger = hosted.receivable(item["tracked"])
            decoded = json.loads(codec.decrypt(ledger["payload"].encode()))
            assert decoded["total"] == "25.00" and decoded["payments"] == []
            assert decoded["reference"] == item["invoice"].reference and ledger["revision"] == 1
            assert hosted.document(item["draft"])["payload"].startswith("gAAAA")
            record = hosted.accounting_entry(item["accounting"])
            correction = hosted.accounting_entry(item["correction"])
            assert record["parent_id"] is None and correction["parent_id"] == item["accounting"]
            for row, kind in ((record,"expense"),(correction,"reverse")):
                decoded = json.loads(codec.decrypt(row["payload"].encode()))
                assert decoded["kind"] == kind and decoded["amount"] == "12.50"
            # Verify the pending separate reviewer using the actual owner-
            # bound archive path, not a synthetic cross-tenant dictionary.
            assigned = store.assigned_source(db, item["peer"], item["draft"], 1)
            assert assigned.mailbox_id == box
            assert Document.model_validate_json(codec.decrypt(assigned.payload.encode())) == item["delivery"]
            try:
                store.assigned_source(db, foreign, item["draft"], 1)
            except HTTPException as exc:
                assert exc.status_code == 404
            else:
                raise AssertionError("Cross-tenant archive review returned")
            checkout = db.execute(select(m.checkout_jobs).where(m.checkout_jobs.c.invoice == item["tracked"])).mappings().one()
            assert checkout["due"] is None and checkout["settlement"] is None
            counters = dict(db.execute(select(m.series.c.series, m.series.c.number).where(m.series.c.mailbox_id == box)).all())
            assert counters == {"TEST":23+item["position"]+item["lane"],
                                "INV-2026":1,"DLV-2026":1}
            own_history = store.history(db, box, 0)["items"]
            assert {str(item["customer"]),str(item["tracked"]),str(item["draft"]),str(item["accounting"]),str(item["correction"])} <= {row["document"] for row in own_history}
            assert not any(row["document"] == str(peer["draft"]) for row in own_history)
