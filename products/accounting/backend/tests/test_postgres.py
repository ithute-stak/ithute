import json
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from ithute_accounting import create_app
from ithute_accounting.access.membership import Directory, Scope
from ithute_accounting.banking.statements import BankRow, Statement
from ithute_accounting.cash.models import Movement
from ithute_accounting.configuration.settings import (
    Access,
    Catalog,
    Settings,
    database,
    load,
)
from ithute_accounting.contracts.events import SourceEvent
from ithute_accounting.integrations.imail import Binding, MailDocuments
from ithute_accounting.integrations.imail_purchases import MailPurchases, SupplierLink
from ithute_accounting.inventory.models import Entry, Product, StockMove
from ithute_accounting.ledger.models import Journal, Line, Reversal, Rule
from ithute_accounting.persistence.database import MIGRATIONS, connect
from ithute_accounting.persistence.migrate import bootstrap, migrate, provision
from ithute_accounting.persistence.models import Account, Dates
from ithute_accounting.persistence.posting import PostgresPostingRepository
from ithute_accounting.persistence.repository import authorize, transaction
from ithute_accounting.purchases import models as ap
from ithute_accounting.sales.models import Allocation, Customer, Item, Sale, Settlement
from psycopg.errors import (
    CheckViolation,
    DivisionByZero,
    ExclusionViolation,
    ForeignKeyViolation,
    InsufficientPrivilege,
    LockNotAvailable,
    UniqueViolation,
)

CLUSTER = os.getenv("ACCOUNTING_TEST_CLUSTER")
YEAR = Dates(starts=date(2027, 1, 1), ends=date(2027, 12, 31))
JAN = Dates(starts=YEAR.starts, ends=date(2027, 1, 31))
CASH = Account(code="100", name="Cash", kind="asset")


def url(role, db="books_tmp"):
    return database(
        {"ACCOUNTING_DATABASE_URL": f"postgresql://{role}@127.0.0.1:55457/{db}"}
    )


@unittest.skipUnless(
    CLUSTER
    and CLUSTER.startswith("/")
    and os.path.isfile(f"{CLUSTER}/db/postmaster.pid"),
    "run tests/postgres.sh",
)
class PostgresCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.owner = url("books_owner")
        cls.api = url("books_api")
        cls.base = Settings(catalog=load({}).catalog, database_url=cls.owner)
        migrate(cls.base, "books_api")
        bootstrap(cls.base)

    def setUp(self):
        self.token = secrets.token_urlsafe()
        companies = [
            self.base.catalog.companies[0].model_copy(
                update={"id": uuid4(), "slug": uuid4().hex}
            )
            for _ in range(3)
        ]
        access = Access(
            members=[
                {
                    "subject": uuid4().hex,
                    "token_sha256": sha256(self.token.encode()).hexdigest(),
                    "grants": [
                        {"company_id": c.id, "role": role}
                        for c, role in zip(
                            companies, ("owner", "admin", "viewer"), strict=True
                        )
                    ],
                }
            ]
        )
        self.settings = Settings(
            catalog=Catalog(companies=companies), access=access, database_url=self.owner
        )
        bootstrap(self.settings)
        provision(self.settings)
        self.a, self.b, self.viewer = Directory(companies, access.members).resolve(
            self.token
        )


class DatabaseTests(PostgresCase):
    def test_close_after_failed_commit(self):
        with self.assertRaises(ForeignKeyViolation), connect(
            self.owner, maintenance=True
        ) as db:
            db.execute("CREATE TEMP TABLE parent(id integer PRIMARY KEY)")
            db.execute(
                "CREATE TEMP TABLE child(id integer REFERENCES pg_temp.parent "
                "DEFERRABLE INITIALLY DEFERRED)"
            )
            db.execute("INSERT INTO pg_temp.child VALUES (1)")
            # The write succeeds. The deferred check must fail on context exit.
            self.assertEqual(
                db.execute("SELECT count(*) AS n FROM pg_temp.child").fetchone()["n"], 1
            )
        self.assertTrue(db.closed)
        with connect(self.api, read_snapshot=True) as fresh:
            self.assertEqual(fresh.execute("SELECT * FROM accounting.companies").fetchall(), [])
        self.assertTrue(fresh.closed)

    def test_offline_chart_only_before_grants_and_postings(self):
        from ithute_accounting.persistence.chart_seed import ChartSeedV1, stage
        from ithute_accounting.persistence.models import ChartEntry

        company = self.a.company.model_copy(update={"id": uuid4(), "slug": uuid4().hex})
        bootstrap(Settings(catalog=Catalog(companies=[company]), database_url=self.owner))

        def chart(target):
            keys = sorted((uuid4(), uuid4()))
            return ChartSeedV1(target, (
                ChartEntry(id=keys[0], company_id=target.id, code="100", name="Cash", kind="asset"),
                ChartEntry(id=keys[1], company_id=target.id, code="200", name="Loans", kind="liability"),
            ))

        batch = chart(company)
        approval = batch.review()
        reference = uuid4()
        with connect(self.api) as db, self.assertRaises(PermissionError):
            stage(db, batch, approval, reference, apply=True)
        with connect(self.owner, maintenance=True) as db:
            assigned = chart(self.a.company)
            with self.assertRaises(ValueError):
                stage(db, assigned, assigned.review(), reference, apply=True)
            self.assertEqual(stage(db, batch, approval, reference),
                             dict(source=2, matching=0, inserted=0))
            with self.assertRaisesRegex(RuntimeError, "caller rollback"):
                with db.transaction():
                    self.assertEqual(stage(db, batch, approval, reference, apply=True)["inserted"], 2)
                    raise RuntimeError("caller rollback")
            self.assertEqual(stage(db, batch, approval, reference)["matching"], 0)
            with self.assertRaisesRegex(RuntimeError, "fault rollback"):
                with db.transaction():
                    db.execute("ALTER TABLE accounting.accounts DISABLE TRIGGER record_change")
                    with self.assertRaisesRegex(ValueError, "audit conflicts"):
                        stage(db, batch, approval, reference, apply=True)
                    self.assertEqual(stage(db, batch, approval, reference)["matching"], 0)
                    raise RuntimeError("fault rollback")

        gate = Barrier(2)
        def compete(_):
            with connect(self.owner, maintenance=True) as db:
                gate.wait(timeout=10)
                return stage(db, batch, approval, reference, apply=True)["inserted"]

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(compete, range(2))), [0, 2])
        other = company.model_copy(update={"id": uuid4(), "slug": uuid4().hex})
        bootstrap(Settings(catalog=Catalog(companies=[other]), database_url=self.owner))
        with connect(self.owner, maintenance=True) as db:
            unrelated = chart(other)
            with self.assertRaisesRegex(ValueError, "another company"):
                stage(db, unrelated, unrelated.review(), reference, apply=True)
            duplicate_ids = ChartSeedV1(other, tuple(
                item.model_copy(update={"company_id": other.id}) for item in batch.entries
            ))
            with self.assertRaisesRegex(ValueError, "another company"):
                stage(db, duplicate_ids, duplicate_ids.review(), uuid4(), apply=True)
            self.assertEqual(stage(db, batch, approval, reference, apply=True),
                             dict(source=2, matching=2, inserted=0))
            with self.assertRaises(ValueError):
                stage(db, batch, approval, uuid4())
            edited = chart(company)
            with self.assertRaises(ValueError):
                stage(db, edited, edited.review(), reference, apply=True)
            self.assertIsNone(db.execute(
                "SELECT FROM accounting.memberships WHERE company_id=%s", (company.id,)
            ).fetchone())

    def test_recovery_detects_stale_and_reassigned_grants(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1, verify_grants

        captured = (self.a, self.b, self.viewer)
        current = (self.b, self.viewer)
        review = GrantReviewV1(captured, current)
        self.assertEqual(
            verify_grants(self.api, GrantReviewV1(captured, captured)),
            dict(active=3, revoked=0),
        )
        with self.assertRaises(PermissionError):
            verify_grants(self.owner, review)
        with self.assertRaisesRegex(ValueError, "requires review"):
            verify_grants(self.api, review)
        # The same subject retains two independent companies. A role change
        # in the third company must not be mistaken for a revocation.
        import psycopg

        with psycopg.connect(
            host="127.0.0.1", port=55457, dbname="books_tmp", user="regression"
        ) as admin:
            self.assertEqual(
                admin.execute(
                    """UPDATE accounting.memberships SET role='viewer'
                   WHERE company_id=%s AND subject=%s""",
                    (self.a.company.id, self.a.subject),
                ).rowcount,
                1,
            )
        with self.assertRaisesRegex(ValueError, "requires review"):
            verify_grants(self.api, review)
        with psycopg.connect(
            host="127.0.0.1", port=55457, dbname="books_tmp", user="regression"
        ) as admin:
            self.assertEqual(
                admin.execute(
                    """UPDATE accounting.memberships SET active=false
                   WHERE company_id=%s AND subject=%s""",
                    (self.a.company.id, self.a.subject),
                ).rowcount,
                1,
            )
        self.assertEqual(verify_grants(self.api, review), dict(active=2, revoked=1))
        with self.assertRaisesRegex(ValueError, "requires review"):
            verify_grants(self.api, GrantReviewV1(current, captured))

    def test_migration_and_first_company(self):
        migrate(self.base, "books_api")
        bootstrap(self.base)
        with connect(self.owner, maintenance=True) as db:
            self.assertEqual(
                db.execute(
                    "SELECT name FROM accounting.companies WHERE slug='ithute-digital-solutions'"
                ).fetchone()["name"],
                "Ithute Digital Solutions",
            )
            self.assertEqual(
                db.execute("SELECT count(*) AS n FROM accounting.revisions").fetchone()[
                    "n"
                ],
                6,
            )
        with self.assertRaises(ValueError):
            migrate(
                self.base.model_copy(
                    update={"database_url": url("books_owner", "other_tmp")}
                ),
                "books_api",
            )
        with self.assertRaises(PermissionError):
            migrate(self.base, "regression")

    def test_roles_and_missing_context(self):
        for invalid in (self.owner, url("regression")):
            with self.assertRaises(PermissionError), connect(invalid):
                self.fail()
        with connect(self.api) as db:
            self.assertEqual(
                db.execute("SELECT * FROM accounting.companies").fetchall(), []
            )
            self.assertEqual(
                db.execute("SELECT * FROM accounting.memberships").fetchall(), []
            )

    def test_accounts(self):
        with transaction(self.api, self.a) as a:
            cash = a.add_account(CASH)
            a.add_account(
                Account(code="101", name="Bank", kind="asset", parent_id=cash.id)
            )
        with transaction(self.api, self.b) as b:
            self.assertEqual(b.accounts(), [])
            b.add_account(CASH)
        with self.assertRaises(ForeignKeyViolation), transaction(self.api, self.b) as b:
            b.add_account(
                Account(code="102", name="Bank", kind="asset", parent_id=cash.id)
            )
        with self.assertRaises(ForeignKeyViolation), transaction(self.api, self.a) as a:
            a.add_account(
                Account(code="103", name="Loan", kind="liability", parent_id=cash.id)
            )

    def test_atomic_audit(self):
        with transaction(self.api, self.a) as a:
            before = a.audit()
        with self.assertRaises(UniqueViolation), transaction(self.api, self.a) as a:
            a.add_account(CASH)
            a.add_account(CASH)
        with transaction(self.api, self.a) as a:
            self.assertEqual(a.accounts(), [])
            self.assertEqual(a.audit(), before)
            a.add_account(CASH)
            self.assertEqual(a.audit()[-1]["actor"], self.a.subject)
            self.assertEqual(a.audit()[-1]["state"]["code"], "100")

    def test_periods(self):
        with transaction(self.api, self.a) as a:
            year = a.add_year(YEAR)
            jan = a.add_period(year.id, JAN)
            self.assertEqual(a.years(), [year])
            self.assertTrue(a.close_period(jan.id).closed)
            self.assertTrue(a.periods()[0].closed)
            with self.assertRaises(LookupError):
                a.close_period(jan.id)
        with transaction(self.api, self.b) as b:
            b.add_year(YEAR)
            with self.assertRaises(LookupError):
                b.add_period(year.id, JAN)
        with self.assertRaises(ExclusionViolation), transaction(self.api, self.a) as a:
            a.add_year(JAN)
        with self.assertRaises(ExclusionViolation), transaction(self.api, self.a) as a:
            a.add_period(year.id, Dates(starts=JAN.ends, ends=YEAR.ends))
        with self.assertRaises(CheckViolation), transaction(self.api, self.a) as a:
            a.add_period(year.id, Dates(starts=YEAR.ends, ends=date(2028, 1, 1)))
        with connect(self.api) as db:
            authorize(db, self.a)
            self.assertEqual(
                db.execute("UPDATE accounting.periods SET closed=false").rowcount, 0
            )

    def test_rls_even_without_filters(self):
        with connect(self.api) as db:
            authorize(db, self.a)
            self.assertEqual(
                [
                    r["company_id"]
                    for r in db.execute("SELECT * FROM accounting.companies")
                ],
                [self.a.company.id],
            )
            self.assertTrue(
                all(
                    r["company_id"] == self.a.company.id
                    for r in db.execute("SELECT * FROM accounting.audit")
                )
            )
        with self.assertRaises(InsufficientPrivilege), connect(self.api) as db:
            authorize(db, self.a)
            db.execute(
                "INSERT INTO accounting.accounts(company_id,code,name,kind) VALUES (%s,'100','Cash','asset')",
                (self.b.company.id,),
            )

    def test_no_privilege_escalation(self):
        for query in [
            "DELETE FROM accounting.audit",
            "UPDATE accounting.memberships SET role='owner'",
            "DELETE FROM accounting.accounts",
            "TRUNCATE accounting.periods",
            "UPDATE accounting.audit SET actor='other'",
        ]:
            with (
                self.subTest(query=query),
                self.assertRaises(InsufficientPrivilege),
                connect(self.api) as db,
            ):
                authorize(db, self.a)
                db.execute(query)
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.viewer) as books,
        ):
            books.add_account(CASH)
        with transaction(self.api, self.viewer) as books:
            self.assertEqual(books.audit(), [])

    def test_revoked_grant_never_restored(self):
        client = TestClient(
            create_app(self.settings.model_copy(update={"database_url": self.api}))
        )
        path = "/api/v1/accounting/companies"
        headers = {"Authorization": "Bearer " + self.token}
        self.assertEqual(len(client.get(path, headers=headers).json()), 3)
        chart = f"{path}/{self.a.company.id}/accounts"
        with transaction(self.api, self.a) as books:
            seeded = books.add_account(CASH)
        response = client.get(chart, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [seeded.model_dump(mode="json")])
        self.assertEqual(client.get(f"{path}/{self.b.company.id}/accounts", headers=headers).json(), [])
        self.assertEqual(client.get(f"{path}/{uuid4()}/accounts", headers=headers).status_code, 404)
        self.assertEqual(client.post(chart, headers=headers, json={}).status_code, 405)
        with connect(self.owner, maintenance=True) as db:
            db.execute(
                "UPDATE accounting.memberships SET active=false WHERE company_id=%s",
                (self.a.company.id,),
            )
        with self.assertRaises(ValueError):
            provision(self.settings)
        self.assertEqual(
            client.get(f"{path}/{self.a.company.id}", headers=headers).status_code, 404
        )
        self.assertEqual(client.get(chart, headers=headers).status_code, 404)
        report = f"{path}/{self.a.company.id}/statements"
        self.assertEqual(client.get(report, headers=headers,
            params={"starts": str(JAN.starts), "ends": str(JAN.ends)}).status_code, 404)
        self.assertEqual(len(client.get(path, headers=headers).json()), 2)
        with self.assertRaises(PermissionError), transaction(self.api, self.a):
            self.fail()

    def test_racing_periods(self):
        with transaction(self.api, self.a) as books:
            year = books.add_year(YEAR)
        ready = Barrier(2)

        def create():
            try:
                with transaction(self.api, self.a) as books:
                    ready.wait(timeout=5)
                    books.add_period(year.id, JAN)
                return "created"
            except ExclusionViolation:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(create) for _ in range(2)]
            self.assertCountEqual(
                [job.result(timeout=10) for job in jobs], ["created", "conflict"]
            )
        with transaction(self.api, self.a) as books:
            self.assertEqual(len(books.periods()), 1)
            self.assertEqual(
                sum(entry["entity"] == "periods" for entry in books.audit()), 1
            )

    def test_migration_failure_rolls_back(self):
        target = url("books_owner", "rollback_tmp")
        settings = self.base.model_copy(update={"database_url": target})
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for f in MIGRATIONS.glob("*.sql"):
                (folder / f.name).write_bytes(f.read_bytes())
            (folder / "999_failure.sql").write_text("SELECT 1/0")
            with (
                patch("ithute_accounting.persistence.database.MIGRATIONS", folder),
                patch("ithute_accounting.persistence.migrate.MIGRATIONS", folder),
                self.assertRaises(DivisionByZero),
            ):
                migrate(settings, "books_api")
        with connect(target, maintenance=True) as db:
            self.assertIsNone(
                db.execute("SELECT to_regnamespace('accounting') AS id").fetchone()[
                    "id"
                ]
            )
        migrate(settings, "books_api")
        with connect(target, maintenance=True) as db:
            db.execute("UPDATE accounting.revisions SET digest='changed'")
        with self.assertRaises(ValueError):
            migrate(settings, "books_api")

    def test_bad_config_cannot_overwrite(self):
        first = self.base.catalog.companies[0]
        wrong = first.model_copy(update={"currency": "USD"})
        with self.assertRaises(ValueError):
            bootstrap(
                Settings(catalog=Catalog(companies=[wrong]), database_url=self.owner)
            )
        bootstrap(self.base)

    def test_membership_role_mismatch(self):
        altered = self.viewer.model_copy(
            update={"grant": self.viewer.grant.model_copy(update={"role": "owner"})}
        )
        with self.assertRaises(PermissionError), transaction(self.api, altered):
            self.fail()


class LedgerTests(PostgresCase):
    def setUp(self):
        super().setUp()
        members = []
        for role in ("approver", "clerk", "viewer"):
            members.append(
                {
                    "subject": uuid4().hex,
                    "token_sha256": secrets.token_hex(32),
                    "grants": [{"company_id": self.a.company.id, "role": role}],
                }
            )
        access = Access(members=members)
        provision(self.settings.model_copy(update={"access": access}))
        self.approver, self.clerk, self.reader = [
            Scope(subject=m.subject, grant=m.grants[0], company=self.a.company)
            for m in access.members
        ]
        with self.books(self.a) as books:
            year = books.add_year(YEAR)
            self.jan = books.add_period(year.id, JAN)
            books.add_period(year.id, Dates(starts=date(2027, 2, 1), ends=YEAR.ends))
            self.cash = books.add_account(CASH).id
            self.income = books.add_account(
                Account(code="400", kind="income", name="Sales")
            ).id
            self.tax = books.add_account(
                Account(code="200", kind="liability", name="Tax")
            ).id
            self.equity = books.add_account(
                Account(code="300", kind="equity", name="Capital")
            ).id
        self.sale = Journal(
            reference="S1",
            description="Sale",
            posted_on=JAN.ends,
            currency="LSL",
            lines=[
                Line(account_id=self.cash, debit_minor=150),
                Line(account_id=self.income, credit_minor=150),
            ],
        )
        self.rule = Rule(
            source="billing",
            kind="invoice",
            debit=self.cash,
            credit=self.income,
            tax=self.tax,
            enabled=True,
        )
        self.event = SourceEvent(
            version="1",
            source="billing",
            kind="invoice",
            source_id="S1",
            occurred_at="2027-01-31T23:30:00Z",
            company_id=self.a.company.id,
            currency="LSL",
            gross_minor=150,
            tax_minor=30,
        )
        self.posting = PostgresPostingRepository(self.api)

    def books(self, scope):
        return transaction(self.api, scope)

    def sale_id(self):
        with self.books(self.clerk) as books:
            return books.ledger.submit(self.sale)

    def approve(self, jid):
        with self.books(self.approver) as books:
            books.ledger.approve(jid)

    def test_read_only_statements(self):
        client = TestClient(create_app(self.settings.model_copy(update={"database_url": self.api})))
        headers = {"Authorization": "Bearer " + self.token}
        path = "/api/v1/accounting/companies"
        def get(company, starts=JAN.starts, ends=JAN.ends):
            return client.get(
                f"{path}/{company}/statements", headers=headers,
                params={"starts": str(starts), "ends": str(ends)},
            )

        cid = self.a.company.id
        self.assertEqual(get(uuid4()).status_code, 404)
        self.assertEqual(get(cid, JAN.ends, JAN.starts).status_code, 422)
        self.assertEqual(client.post(f"{path}/{cid}/statements", headers=headers).status_code, 405)
        pending = self.sale_id()
        self.assertEqual(get(cid).json()["profit_minor"], "0")
        self.approve(pending)
        response = get(cid)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        report = response.json()
        self.assertEqual(report["company_id"], str(cid))
        self.assertEqual(report["currency"], self.a.company.currency)
        self.assertEqual(report["profit_minor"], "150")
        self.assertEqual(report["assets_minor"], "150")
        self.assertEqual(get(self.viewer.company.id).json()["assets_minor"], "0")
        later = get(cid,date(2027,2,1),YEAR.ends).json()
        self.assertEqual(later["profit_minor"], "0")
        self.assertEqual(later["unclosed_earnings_minor"], "150")
        self.assertEqual(later["assets_minor"], "150")
        with self.books(self.reader) as books:
            self.assertEqual(books.ledger.reports.statements(JAN,self.a.company.currency),report)

    def test_review_and_reports(self):
        jid = self.sale_id()
        with self.books(self.reader) as books:
            self.assertEqual(books.ledger.pending()[0]["id"], jid)
            self.assertEqual(books.ledger.reports.trial_balance(YEAR.ends), [])
        with self.assertRaises(InsufficientPrivilege), self.books(self.reader) as books:
            books.ledger.approve(jid)
        self.approve(jid)
        with self.books(self.a) as books:
            gl = books.ledger
            self.assertEqual(gl.journal(jid)["decided_by"], self.approver.subject)
            self.assertEqual(gl.pending(), [])
            self.assertEqual(gl.reports.trial_balance(YEAR.starts), [])
            self.assertEqual(
                [r["debit_minor"] for r in gl.reports.trial_balance(YEAR.ends)],
                [150, 0],
            )
            self.assertEqual(gl.reports.income_statement(JAN)["profit_minor"], 150)
            self.assertEqual(
                gl.reports.balance_sheet(YEAR.ends),
                {
                    "assets_minor": 150,
                    "liabilities_minor": 0,
                    "equity_minor": 0,
                    "unclosed_earnings_minor": 150,
                },
            )
            self.assertEqual(books.audit()[-1]["state"]["status"], "posted")
        with self.assertRaises(CheckViolation):
            self.approve(jid)

    def test_maker_checker_and_rejection(self):
        with self.books(self.a) as books:
            jid = books.ledger.submit(self.sale)
        with self.assertRaises(CheckViolation), self.books(self.a) as books:
            books.ledger.approve(jid)
        with self.books(self.approver) as books:
            books.ledger.reject(jid, "Duplicate receipt")
            self.assertEqual(
                books.ledger.journal(jid)["rejection"], "Duplicate receipt"
            )
            self.assertFalse(books.ledger.reports.trial_balance(YEAR.ends))
        with self.assertRaises(CheckViolation):
            self.approve(jid)

    def test_reversal_carries_forward(self):
        jid = self.sale_id()
        self.approve(jid)
        reversal = Reversal(
            reversal_of=jid,
            reference="R1",
            description="Correction",
            posted_on=date(2027, 2, 1),
            currency="LSL",
        )
        with self.books(self.a) as books:
            books.close_period(self.jan.id)
            rid = books.ledger.submit(reversal)
        self.approve(rid)
        with self.books(self.reader) as books:
            gl = books.ledger
            self.assertEqual(gl.journal(jid)["lines"][0]["debit_minor"], 150)
            self.assertEqual(gl.journal(rid)["lines"][0]["credit_minor"], 150)
            self.assertEqual(gl.reports.income_statement(YEAR)["profit_minor"], 0)
            self.assertEqual(gl.reports.income_statement(JAN)["profit_minor"], 150)
            movement = gl.reports.movements(
                self.cash, Dates(starts=reversal.posted_on, ends=YEAR.ends)
            )
            self.assertEqual(len(movement), 1)
            self.assertEqual(movement[0]["balance_minor"], 0)
        for target in (jid, rid):
            with self.assertRaises(CheckViolation), self.books(self.a) as books:
                books.ledger.submit(
                    reversal.model_copy(
                        update={"reversal_of": target, "reference": "R2"}
                    )
                )

    def test_period_rechecked(self):
        jid = self.sale_id()
        with self.books(self.a) as books:
            books.close_period(self.jan.id)
        with self.assertRaises(CheckViolation):
            self.approve(jid)
        with self.assertRaises(CheckViolation):
            self.sale_id()

    def test_raw_sql_cannot_post_unbalanced_or_mutate(self):
        doc = self.sale.model_dump(mode="json")
        doc["lines"][0]["debit_minor"] = 151
        with self.assertRaises(CheckViolation), connect(self.api) as db:
            authorize(db, self.a)
            db.execute(
                "SELECT accounting.submit(%s,%s::jsonb)",
                (self.a.company.id, json.dumps(doc)),
            )
        jid = self.sale_id()
        self.approve(jid)
        for query in [
            "UPDATE accounting.journals SET status='pending'",
            "DELETE FROM accounting.journal_lines",
            "UPDATE accounting.journal_lines SET debit_minor=0",
            "DELETE FROM accounting.journals",
            "INSERT INTO accounting.journal_lines DEFAULT VALUES",
        ]:
            with (
                self.subTest(query=query),
                self.assertRaises(InsufficientPrivilege),
                connect(self.api) as db,
            ):
                authorize(db, self.a)
                db.execute(query)

    def test_cross_company(self):
        jid = self.sale_id()
        self.approve(jid)
        with self.books(self.b) as books:
            other = books.add_account(CASH).id
            self.assertEqual(books.ledger.reports.trial_balance(YEAR.ends), [])
            with self.assertRaises(LookupError):
                books.ledger.journal(jid)
        with self.assertRaises(ForeignKeyViolation), self.books(self.a) as books:
            books.ledger.submit(
                self.sale.model_copy(
                    update={
                        "reference": "S2",
                        "lines": (
                            Line(account_id=other, debit_minor=150),
                            self.sale.lines[1],
                        ),
                    }
                )
            )
        with self.assertRaises(ValueError):
            self.posting.post_once(self.b, self.event)
        with self.assertRaises(CheckViolation), self.books(self.a) as books:
            books.ledger.submit(
                self.sale.model_copy(update={"currency": "USD", "reference": "S2"})
            )

    def test_opening(self):
        with self.assertRaises(CheckViolation), self.books(self.a) as books:
            books.ledger.submit(
                self.sale.model_copy(
                    update={"kind": "opening", "posted_on": YEAR.starts}
                )
            )
        opening = self.sale.model_copy(
            update={
                "kind": "opening",
                "posted_on": YEAR.starts,
                "lines": (
                    self.sale.lines[0],
                    Line(account_id=self.equity, credit_minor=150),
                ),
            }
        )
        with self.books(self.a) as books:
            first = books.ledger.submit(opening)
            second = books.ledger.submit(opening.model_copy(update={"reference": "S2"}))
        self.approve(first)
        with self.assertRaises(UniqueViolation):
            self.approve(second)
        with self.books(self.reader) as books:
            self.assertEqual(
                books.ledger.reports.balance_sheet(YEAR.ends)["equity_minor"], 150
            )

    def test_source_retry_and_versioning(self):
        with self.assertRaises(CheckViolation):
            self.posting.post_once(self.a, self.event)
        with self.books(self.a) as books:
            version = books.ledger.configure(self.rule)
        jid = self.posting.post_once(self.a, self.event)
        with self.books(self.a) as books:
            books.ledger.configure(self.rule.model_copy(update={"enabled": False}))
            journal = books.ledger.journal(jid)
            self.assertEqual(journal["posted_on"], date(2027, 2, 1))
            self.assertEqual(journal["rule_version"], version)
            self.assertEqual(
                [r["credit_minor"] for r in journal["lines"]], [0, 120, 30]
            )
            books.close_period(journal["period_id"])
        self.assertEqual(jid, self.posting.post_once(self.a, self.event))
        with self.assertRaises(UniqueViolation):
            self.posting.post_once(
                self.a, self.event.model_copy(update={"gross_minor": 155})
            )
        with self.assertRaises(CheckViolation):
            self.posting.post_once(
                self.a, self.event.model_copy(update={"source_id": "next"})
            )

    def test_concurrent_retry(self):
        with self.books(self.a) as books:
            books.ledger.configure(self.rule)
        barrier = Barrier(2)

        def worker():
            barrier.wait(timeout=5)
            return self.posting.post_once(self.a, self.event)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(worker) for _ in range(2)]
            self.assertEqual(len({task.result(timeout=10) for task in jobs}), 1)
        with self.books(self.a) as books:
            self.assertEqual(
                books.ledger.reports.income_statement(YEAR)["profit_minor"], 120
            )

    def test_roles_and_rule_accounts(self):
        for scope in (self.clerk, self.approver, self.reader):
            with self.assertRaises(InsufficientPrivilege), self.books(scope) as books:
                books.ledger.configure(self.rule)
        with self.books(self.a) as books:
            books.ledger.configure(self.rule)
        with self.assertRaises(InsufficientPrivilege):
            self.posting.post_once(self.clerk, self.event)
        with self.assertRaises(InsufficientPrivilege), self.books(self.reader) as books:
            books.ledger.submit(self.sale)

    def test_credit_note_expense_and_cash_rules(self):
        with self.books(self.a) as books:
            expense = books.add_account(
                Account(code="500", kind="expense", name="Expense")
            ).id
            for kind, debit, credit, vat in (
                ("payment", self.cash, self.equity, 0),
                ("refund", self.equity, self.cash, 0),
                ("credit_note", self.income, self.cash, 30),
                ("expense", expense, self.cash, 30),
            ):
                books.ledger.configure(
                    Rule(
                        kind=kind,
                        source="billing",
                        debit=debit,
                        credit=credit,
                        tax=self.tax if vat else None,
                        enabled=True,
                    )
                )
                entry = books.ledger.post_event(
                    self.event.model_copy(update={"kind": kind, "tax_minor": vat})
                )
                lines = books.ledger.journal(entry)["lines"]
                self.assertEqual(sum(l["credit_minor"] for l in lines), 150)
                self.assertEqual(sum(l["debit_minor"] for l in lines), 150)
                if vat:
                    self.assertEqual(
                        lines[-1],
                        {"account_id": self.tax, "debit_minor": 30, "credit_minor": 0},
                    )
            self.assertEqual(
                books.ledger.reports.income_statement(YEAR),
                {"income_minor": -120, "expenses_minor": 120, "profit_minor": -240},
            )

    def test_source_disabled_and_company_replay(self):
        with self.books(self.a) as books:
            books.ledger.configure(self.rule)
            books.ledger.configure(self.rule.model_copy(update={"enabled": False}))
        with self.assertRaises(CheckViolation):
            self.posting.post_once(self.a, self.event)
        with self.books(self.b) as books:
            year = books.add_year(YEAR)
            books.add_period(year.id, YEAR)
            debit = books.add_account(CASH).id
            credit = books.add_account(
                Account(code="400", name="Income", kind="income")
            ).id
            books.ledger.configure(
                Rule(
                    source="billing",
                    kind="invoice",
                    debit=debit,
                    credit=credit,
                    enabled=True,
                )
            )
            entry = books.ledger.post_event(
                self.event.model_copy(update={"company_id": self.b.company.id})
            )
            self.assertEqual(len(books.ledger.journal(entry)["lines"]), 2)
        with self.books(self.a) as books:
            with self.assertRaises(LookupError):
                books.ledger.journal(entry)
            books.ledger.configure(self.rule)
            self.assertNotEqual(books.ledger.post_event(self.event), entry)

    def test_period_close_cannot_overtake_approval(self):
        jid = self.sale_id()
        with self.books(self.approver) as books:
            books.ledger.approve(jid)
            with self.assertRaises(LockNotAvailable), connect(self.api) as db:
                authorize(db, self.a)
                db.execute("SET LOCAL lock_timeout='150ms'")
                db.execute(
                    "UPDATE accounting.periods SET closed=true WHERE id=%s",
                    (self.jan.id,),
                )
        with self.books(self.a) as books:
            books.close_period(self.jan.id)
            self.assertEqual(books.ledger.journal(jid)["status"], "posted")

    def test_source_and_audit_rollback(self):
        with self.books(self.a) as books:
            books.ledger.configure(self.rule)
            before = books.audit()
        with self.assertRaises(RuntimeError), self.books(self.a) as books:
            books.ledger.post_event(self.event)
            raise RuntimeError("Rollback")
        with self.books(self.a) as books:
            self.assertEqual(before, books.audit())
            self.assertFalse(books.ledger.reports.trial_balance(YEAR.ends))
            books.ledger.post_event(self.event)


class SalesTests(PostgresCase):
    def setUp(self):
        super().setUp()
        with self.books() as b:
            year = b.add_year(YEAR)
            self.jan = b.add_period(year.id, JAN)
            b.add_period(year.id, Dates(starts=date(2027, 2, 1), ends=YEAR.ends))
            self.customer = b.sales.add_customer(
                Customer(code="C1", name="Buyer", email="buyer@example.test")
            )
            self.other = b.sales.add_customer(Customer(code="C2", name="Other"))
            self.cash = b.add_account(CASH).id
            self.ar = b.add_account(
                Account(code="110", kind="asset", name="Debtors")
            ).id
            self.tax = b.add_account(
                Account(code="200", kind="liability", name="VAT")
            ).id
            self.income = b.add_account(
                Account(code="400", kind="income", name="Sales")
            ).id
            for kind, debit, credit, tax in (
                ("invoice", self.ar, self.income, self.tax),
                ("payment", self.cash, self.ar, None),
                ("refund", self.ar, self.cash, None),
                ("credit_note", self.income, self.ar, self.tax),
            ):
                b.ledger.configure(
                    Rule(
                        kind=kind,
                        source="accounting",
                        debit=debit,
                        credit=credit,
                        tax=tax,
                        enabled=True,
                    )
                )

        self.invoice = Sale(
            reference="INV1",
            kind="invoice",
            customer_id=self.customer,
            currency="LSL",
            issued=JAN.starts,
            deadline=JAN.ends,
            tax_bps=1500,
            items=[Item(description="Service", quantity=2, unit_minor=500)],
        )
        self.mailbox = uuid4()

    def books(self):
        return transaction(self.api, self.a)

    def issue(self, doc):
        with self.books() as b:
            return b.sales.record(doc)

    def settlement(self, kind, ref, items, issued=JAN.ends, **kwargs):
        return Settlement(
            reference=ref,
            kind=kind,
            issued=issued,
            currency="LSL",
            customer_id=self.customer,
            detail="Bank",
            amount_minor=sum(items.values()),
            allocations=[
                Allocation(invoice_id=k, amount_minor=v) for k, v in items.items()
            ],
            **kwargs,
        )

    def test_quote_conversion(self):
        quote = self.issue(
            self.invoice.model_copy(update={"reference": "Q1", "kind": "quotation"})
        )
        with self.books() as b:
            self.assertFalse(b.ledger.reports.trial_balance(YEAR.ends))
            self.assertFalse(b.receivables.outstanding(YEAR.ends))
        inv = self.invoice.model_copy(update={"quote_id": quote})
        for change in (
            {"tax_bps": 1400},
            {"customer_id": self.other},
            {"issued": date(2027, 2, 1), "deadline": YEAR.ends},
        ):
            with self.assertRaises(CheckViolation):
                self.issue(inv.model_copy(update=change))
        key = self.issue(inv)
        self.assertEqual(self.issue(inv), key)
        with self.assertRaises(UniqueViolation):
            self.issue(inv.model_copy(update={"reference": "INV2"}))
        with self.assertRaises(UniqueViolation):
            self.issue(inv.model_copy(update={"tax_bps": 0}))
        with self.books() as b:
            self.assertEqual(b.sales.document(key)["tax_minor"], 150)
            self.assertEqual(len(b.sales.documents(self.customer)), 2)
            self.assertEqual(
                b.ledger.reports.income_statement(YEAR)["profit_minor"], 1000
            )

    def test_split_and_refund(self):
        first = self.issue(self.invoice)
        second = self.issue(self.invoice.model_copy(update={"reference": "INV2"}))
        payment = self.issue(
            self.settlement("payment", "P1", {first: 1150, second: 500})
        )
        refund = self.settlement(
            "refund", "R1", {first: 400}, issued=date(2027, 2, 1), payment_id=payment
        )
        self.issue(refund)
        with self.assertRaises(CheckViolation):
            self.issue(
                self.settlement(
                    "refund", "R2", {first: 751}, issued=YEAR.ends, payment_id=payment
                )
            )
        with self.books() as b:
            self.assertEqual(b.receivables.ageing(JAN.ends)["current"], 650)
            self.assertEqual(b.receivables.ageing(date(2027, 2, 1))["1-30"], 1050)
            self.assertEqual(b.receivables.ageing(YEAR.ends)["91+"], 1050)
            statement = b.receivables.statement(
                self.customer, Dates(starts=date(2027, 2, 1), ends=YEAR.ends)
            )
            self.assertEqual(
                (statement["opening_minor"], statement["closing_minor"]), (650, 1050)
            )
            self.assertEqual(
                b.ledger.reports.movements(self.ar, YEAR)[-1]["balance_minor"], 1050
            )

    def test_credit_tax_and_limits(self):
        inv = self.issue(self.invoice)
        amounts = [1, 575, 574]
        keys = [
            self.issue(self.settlement("credit_note", f"C{i}", {inv: v}))
            for i, v in enumerate(amounts)
        ]
        with self.books() as b:
            self.assertEqual(sum(b.sales.document(k)["tax_minor"] for k in keys), 150)
            self.assertEqual(b.receivables.outstanding(YEAR.ends), [])
            self.assertEqual(
                b.ledger.reports.balance_sheet(YEAR.ends)["liabilities_minor"], 0
            )
        with self.assertRaises(CheckViolation):
            self.issue(self.settlement("credit_note", "excess", {inv: 1}))

    def test_payment_race(self):
        inv = self.issue(self.invoice)
        ready = Barrier(2)

        def attempt(ref):
            ready.wait(timeout=5)
            try:
                self.issue(self.settlement("payment", ref, {inv: 800}))
                return True
            except CheckViolation:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt, ["A", "B"])), [True, False])
        with self.books() as b:
            self.assertEqual(
                b.receivables.outstanding(YEAR.ends)[0]["outstanding_minor"], 350
            )
            self.assertEqual(len(b.ledger.reports.movements(self.ar, YEAR)), 2)

    def test_company_customer_isolation(self):
        inv = self.issue(self.invoice)
        pay = self.settlement("payment", "P1", {inv: 150})
        with self.assertRaises(CheckViolation):
            self.issue(pay.model_copy(update={"customer_id": self.other}))
        with self.assertRaises(CheckViolation):
            self.issue(
                self.invoice.model_copy(update={"currency": "USD", "reference": "INV2"})
            )
        with transaction(self.api, self.b) as other:
            self.assertFalse(other.sales.customers())
            self.assertFalse(other.receivables.outstanding(YEAR.ends))
            with self.assertRaises(LookupError):
                other.sales.document(inv)
        with self.assertRaises(CheckViolation), transaction(self.api, self.b) as other:
            other.sales.record(pay)
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.viewer) as other,
        ):
            other.sales.record(self.invoice)
        with self.assertRaises(InsufficientPrivilege), connect(self.api) as db:
            authorize(db, self.a)
            db.execute("DELETE FROM accounting.sales")

    def test_atomic_ledger_and_close(self):
        inv = self.issue(self.invoice)
        with self.books() as b:
            journal = b.sales.document(inv)["journal_id"]
            b.ledger.configure(
                Rule(
                    source="accounting",
                    kind="payment",
                    debit=self.cash,
                    credit=self.income,
                    enabled=True,
                )
            )
        with self.assertRaises(CheckViolation):
            self.issue(self.settlement("payment", "P1", {inv: 100}))
        with self.assertRaises(CheckViolation), self.books() as b:
            b.ledger.submit(
                Reversal(
                    reversal_of=journal,
                    reference="R1",
                    description="Correction",
                    posted_on=JAN.ends,
                    currency="LSL",
                )
            )
        with self.books() as b:
            self.assertEqual(len(b.sales.documents(self.customer)), 1)
            self.assertFalse(b.ledger.reports.movements(self.cash, YEAR))
            b.close_period(self.jan.id)
        self.assertEqual(self.issue(self.invoice), inv)
        with self.assertRaises(CheckViolation):
            self.issue(self.invoice.model_copy(update={"reference": "INV2"}))

    def test_imail_snapshot(self):
        inv = self.issue(self.invoice)
        pay = self.issue(self.settlement("payment", "P1", {inv: 300}))
        bridge = MailDocuments(
            self.api, (Binding(self.a.company.id, self.a.subject, self.mailbox),)
        )
        with self.books() as b:
            b.sales.update_customer(
                self.customer, Customer(code="C1", name="New"), active=False
            )
        with self.assertRaises(CheckViolation):
            self.issue(self.invoice.model_copy(update={"reference": "INV2"}))
        with self.assertRaises(PermissionError):
            bridge.prepare(self.a, uuid4(), inv)
        with self.assertRaises(PermissionError):
            bridge.prepare(self.b, self.mailbox, inv)
        with self.assertRaises(PermissionError):
            MailDocuments(self.api).prepare(self.a, self.mailbox, inv)
        doc = bridge.prepare(self.a, self.mailbox, inv)
        self.assertEqual(
            (doc["party"], doc["tax"], doc["items"][0]["price"]),
            ("Buyer", "15.00", "5.00"),
        )
        self.assertNotIn("customer_id", doc)
        receipt = bridge.prepare(self.a, self.mailbox, pay)
        self.assertEqual(
            (receipt["kind"], receipt["tax"], receipt["items"][0]["price"]),
            ("receipt", "0.00", "3.00"),
        )

    def test_retried_payment_and_raw_allocation_guard(self):
        inv = self.issue(self.invoice)
        pay = self.settlement("payment", "P1", {inv: 300})
        first = self.issue(pay)
        self.assertEqual(self.issue(pay), first)
        with self.assertRaises(UniqueViolation):
            self.issue(self.settlement("payment", "P1", {inv: 400}))
        raw = pay.model_dump(mode="json", exclude_none=True)
        raw.update(reference="P2", amount_minor=301)
        with self.assertRaises(CheckViolation), connect(self.api) as db:
            authorize(db, self.a)
            db.execute(
                "SELECT accounting.record_sale(%s,%s::jsonb)",
                (self.a.company.id, json.dumps(raw)),
            )
        with self.books() as b:
            self.assertEqual(
                b.receivables.statement(self.customer, YEAR)["closing_minor"], 850
            )
            self.assertEqual(len(b.ledger.reports.movements(self.cash, YEAR)), 1)

    def test_round_half_up_and_exact_credits(self):
        doc = self.invoice.model_copy(
            update={"items": (Item(description="Small", quantity=1, unit_minor=10),)}
        )
        key = self.issue(doc)
        with self.books() as b:
            self.assertEqual(b.sales.document(key)["gross_minor"], 12)
            self.assertEqual(b.sales.document(key)["tax_minor"], 2)
        for i in range(12):
            self.issue(self.settlement("credit_note", f"CR{i}", {key: 1}))
        with self.books() as b:
            self.assertFalse(b.receivables.outstanding(YEAR.ends))
            self.assertEqual(
                b.ledger.reports.balance_sheet(YEAR.ends)["liabilities_minor"], 0
            )


class PurchasesTests(PostgresCase):
    def setUp(self):
        super().setUp()
        with self.books() as b:
            year = b.add_year(YEAR)
            self.jan = b.add_period(year.id, JAN)
            b.add_period(year.id, Dates(starts=date(2027, 2, 1), ends=YEAR.ends))
            self.vendor = b.purchases.add_supplier(
                ap.Supplier(code="S1", name="Vendor")
            )
            self.other = b.purchases.add_supplier(ap.Supplier(code="S2", name="Other"))
            self.cash = b.add_account(CASH).id
            self.vat = b.add_account(
                Account(code="110", kind="asset", name="Input tax")
            ).id
            self.due = b.add_account(
                Account(code="200", kind="liability", name="Trade payables")
            ).id
            self.cost = b.add_account(
                Account(code="500", kind="expense", name="Services")
            ).id
            for kind, debit, credit, tax in (
                ("bill", self.cost, self.due, self.vat),
                ("expense", self.cost, self.cash, self.vat),
                ("payment", self.due, self.cash, None),
                ("refund", self.cash, self.due, None),
                ("credit_note", self.due, self.cost, self.vat),
            ):
                b.ledger.configure(
                    Rule(
                        source="purchases",
                        kind=kind,
                        debit=debit,
                        credit=credit,
                        tax=tax,
                        enabled=True,
                    )
                )
        self.bill = ap.Purchase(
            reference="B1",
            kind="bill",
            supplier_id=self.vendor,
            supplier_reference="S-1",
            issued=YEAR.starts,
            deadline=JAN.ends,
            currency="LSL",
            tax_bps=1500,
            items=[ap.Item(description="Transport", quantity=2, unit_minor=500)],
        )
        self.order = self.bill.model_copy(
            update={"kind": "order", "reference": "PO1", "supplier_reference": None}
        )
        self.expense = self.bill.model_copy(
            update={"kind": "expense", "reference": "E1", "deadline": None}
        )

    def books(self):
        return transaction(self.api, self.a)

    def record(self, doc):
        with self.books() as b:
            return b.purchases.record(doc)

    def settle(self, kind, ref, parts, issued=JAN.ends, payment_id=None):
        return ap.Settlement(
            kind=kind,
            reference=ref,
            detail="Transfer",
            currency="LSL",
            supplier_id=self.vendor,
            supplier_reference=ref if kind == "credit_note" else None,
            issued=issued,
            amount_minor=sum(parts.values()),
            payment_id=payment_id,
            allocations=[
                ap.Allocation(bill_id=k, amount_minor=v) for k, v in parts.items()
            ],
        )

    def test_order_bill_and_duplicate_guard(self):
        order = self.record(self.order)
        with self.books() as b:
            self.assertFalse(b.payables.outstanding(YEAR.ends))
            self.assertFalse(b.ledger.reports.trial_balance(YEAR.ends))
        bill = self.bill.model_copy(update={"order_id": order})
        for bad in ({"supplier_id": self.other}, {"tax_bps": 0}):
            with self.assertRaises(CheckViolation):
                self.record(bill.model_copy(update=bad))
        key = self.record(bill)
        self.assertEqual(key, self.record(bill))
        with self.assertRaises(UniqueViolation):
            self.record(
                bill.model_copy(update={"reference": "B2", "supplier_reference": "S-2"})
            )
        with self.assertRaises(UniqueViolation):
            self.record(self.expense.model_copy(update={"supplier_reference": "s-1"}))
        with self.books() as b:
            doc = b.purchases.document(key)
            self.assertEqual(doc["gross_minor"], 1150)
            self.assertEqual(doc["tax_minor"], 150)
            self.assertEqual(
                b.ledger.reports.income_statement(YEAR)["expenses_minor"], 1000
            )
            self.assertEqual(
                b.ledger.reports.movements(self.vat, YEAR)[0]["debit_minor"], 150
            )
            self.assertEqual(
                b.ledger.reports.balance_sheet(YEAR.ends)["liabilities_minor"], 1150
            )

    def test_expense_paid_once(self):
        key = self.record(self.expense)
        with self.books() as b:
            self.assertEqual(len(b.purchases.documents(self.vendor)), 1)
            self.assertFalse(b.payables.outstanding(YEAR.ends))
            self.assertFalse(b.payables.statement(self.vendor, YEAR)["entries"])
            self.assertEqual(
                b.ledger.reports.movements(self.cash, YEAR)[0]["credit_minor"], 1150
            )
            self.assertEqual(
                b.ledger.reports.income_statement(YEAR)["expenses_minor"], 1000
            )
        with self.assertRaises(CheckViolation):
            self.record(self.settle("payment", "P", {key: 100}))

    def test_split_payment_refund_ageing(self):
        first = self.record(self.bill)
        second = self.record(
            self.bill.model_copy(
                update={"reference": "B2", "supplier_reference": "S-2"}
            )
        )
        payment = self.record(self.settle("payment", "PAY", {first: 1150, second: 500}))
        refund = self.settle("refund", "R", {first: 400}, date(2027, 2, 1), payment)
        self.record(refund)
        with self.assertRaises(CheckViolation):
            self.record(self.settle("refund", "R2", {first: 751}, YEAR.ends, payment))
        with self.assertRaises(CheckViolation):
            self.record(self.settle("payment", "P2", {first: 100}))
        with self.books() as b:
            self.assertEqual(b.payables.ageing(JAN.ends)["current"], 650)
            self.assertEqual(b.payables.ageing(date(2027, 2, 1))["1-30"], 1050)
            self.assertEqual(b.payables.ageing(YEAR.ends, self.vendor)["91+"], 1050)
            stmt = b.payables.statement(
                self.vendor, Dates(starts=date(2027, 2, 1), ends=YEAR.ends)
            )
            self.assertEqual(
                (stmt["opening_minor"], stmt["closing_minor"]), (650, 1050)
            )
            self.assertEqual(
                b.ledger.reports.movements(self.due, YEAR)[-1]["balance_minor"], -1050
            )
            self.assertEqual(
                b.ledger.reports.movements(self.cash, YEAR)[-1]["balance_minor"], -1250
            )

    def test_credit_rounding(self):
        key = self.record(self.bill)
        credits = [
            self.record(self.settle("credit_note", f"CN{i}", {key: v}))
            for i, v in enumerate([1, 575, 574])
        ]
        with self.assertRaises(CheckViolation):
            self.record(self.settle("credit_note", "CN4", {key: 1}))
        with self.books() as b:
            self.assertEqual(
                sum(b.purchases.document(k)["tax_minor"] for k in credits), 150
            )
            self.assertEqual(
                b.ledger.reports.movements(self.vat, YEAR)[-1]["balance_minor"], 0
            )
            self.assertFalse(b.payables.outstanding(YEAR.ends))
            self.assertEqual(
                b.ledger.reports.income_statement(YEAR)["expenses_minor"], 0
            )

    def test_payment_race_and_retry(self):
        key = self.record(self.bill)
        ready = Barrier(2)

        def attempt(ref):
            ready.wait(timeout=5)
            try:
                self.record(self.settle("payment", ref, {key: 800}))
                return ref
            except CheckViolation:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            refs = list(filter(None, pool.map(attempt, ["P1", "P2"])))
        self.assertEqual(len(refs), 1)
        self.record(self.settle("payment", refs[0], {key: 800}))
        with self.assertRaises(UniqueViolation):
            self.record(self.settle("payment", refs[0], {key: 100}))
        with self.books() as b:
            self.assertEqual(
                b.payables.outstanding(YEAR.ends)[0]["outstanding_minor"], 350
            )
            self.assertEqual(len(b.ledger.reports.movements(self.cash, YEAR)), 1)

    def test_supplier_company_and_currency(self):
        key = self.record(self.bill)
        payment = self.settle("payment", "PAY", {key: 100})
        for change in ({"supplier_id": self.other}, {"currency": "USD"}):
            with self.assertRaises(CheckViolation):
                self.record(payment.model_copy(update=change))
        with transaction(self.api, self.b) as b:
            self.assertFalse(b.purchases.suppliers())
            self.assertFalse(b.payables.outstanding(YEAR.ends))
            with self.assertRaises(LookupError):
                b.purchases.document(key)
        with self.assertRaises(CheckViolation), transaction(self.api, self.b) as b:
            b.purchases.record(payment)
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.viewer) as b,
        ):
            b.purchases.record(self.bill)
        with self.assertRaises(InsufficientPrivilege), connect(self.api) as db:
            authorize(db, self.a)
            db.execute("DELETE FROM accounting.purchases")

    def test_financial_rollback_and_close(self):
        key = self.record(self.bill)
        with self.books() as b:
            jid = b.purchases.document(key)["journal_id"]
            b.ledger.configure(
                Rule(
                    source="purchases",
                    kind="payment",
                    debit=self.cost,
                    credit=self.cash,
                    enabled=True,
                )
            )
        with self.assertRaises(CheckViolation):
            self.record(self.settle("payment", "P1", {key: 100}))
        with self.assertRaises(CheckViolation), self.books() as b:
            b.ledger.submit(
                Reversal(
                    reversal_of=jid,
                    reference="REV",
                    description="Reversal",
                    currency="LSL",
                    posted_on=JAN.ends,
                )
            )
        with self.books() as b:
            self.assertFalse(b.ledger.reports.movements(self.cash, YEAR))
            self.assertEqual(len(b.purchases.documents(self.vendor)), 1)
            b.close_period(self.jan.id)
        self.assertEqual(key, self.record(self.bill))
        with self.assertRaises(CheckViolation):
            self.record(
                self.bill.model_copy(
                    update={"reference": "B2", "supplier_reference": "S-2"}
                )
            )

    def test_mailbox_binding(self):
        mail = uuid4()
        link = SupplierLink(
            Binding(self.a.company.id, self.a.subject, mail), self.vendor, uuid4()
        )
        order = self.record(self.order)
        bill = self.record(self.bill.model_copy(update={"order_id": order}))
        bridge = MailPurchases(self.api, (link,))
        for scope, box in ((self.a, uuid4()), (self.b, mail)):
            with self.assertRaises(PermissionError):
                bridge.prepare(scope, box, order)
        with self.assertRaises(ValueError):
            bridge.prepare(self.a, mail, bill)
        parent = uuid4()
        doc = MailPurchases(self.api, (link,), {(link, order): parent}).prepare(
            self.a, mail, bill
        )
        self.assertEqual(doc["parent"], str(parent))
        self.assertNotIn("supplier", doc)
        doc = bridge.prepare(self.a, mail, order)
        self.assertEqual(doc["supplier"], str(link.mailbox_supplier_id))
        self.assertEqual(doc["amount"], "11.50")

    def test_direct_source_bypass_and_audit_rollback(self):
        with self.books() as b:
            before = b.audit()
        fake = {
            "kind": "source",
            "currency": "LSL",
            "reference": "FORGED",
            "description": "Missing bill",
            "event": {
                "source": "purchases",
                "kind": "bill",
                "source_id": "bad",
                "version": "1",
                "company_id": str(self.a.company.id),
                "currency": "LSL",
                "gross_minor": 1150,
                "tax_minor": 150,
                "occurred_at": "2027-01-01T10:00:00Z",
            },
        }
        with self.assertRaises(CheckViolation), connect(self.api) as db:
            authorize(db, self.a)
            db.execute(
                "SELECT accounting.submit(%s,%s::jsonb)",
                (self.a.company.id, json.dumps(fake)),
            )
        self.assertTrue(db.closed)
        with self.assertRaises(RuntimeError), self.books() as b:
            b.purchases.record(self.bill)
            raise RuntimeError("Abort")
        with self.books() as b:
            self.assertEqual(before, b.audit())
            self.assertFalse(b.ledger.reports.trial_balance(YEAR.ends))
            self.assertFalse(b.purchases.documents(self.vendor))

    def test_supplier_deactivation_and_history(self):
        key = self.record(self.bill)
        with self.books() as b:
            b.purchases.update_supplier(
                self.vendor, ap.Supplier(code="S1", name="Renamed"), active=False
            )
            self.assertEqual(b.purchases.document(key)["supplier_name"], "Vendor")
        with self.assertRaises(CheckViolation):
            self.record(self.order)
        self.record(self.settle("payment", "P", {key: 1150}))
        with self.books() as b:
            self.assertFalse(b.payables.outstanding(YEAR.ends))

    def test_half_cent_and_disabled_rules(self):
        bill = self.bill.model_copy(
            update={"items": (ap.Item(description="Small", quantity=1, unit_minor=10),)}
        )
        key = self.record(bill)
        with self.books() as b:
            self.assertEqual(b.purchases.document(key)["gross_minor"], 12)
            b.ledger.configure(
                Rule(
                    source="purchases",
                    kind="payment",
                    debit=self.due,
                    credit=self.cash,
                    enabled=False,
                )
            )
        with self.assertRaises(CheckViolation):
            self.record(self.settle("payment", "P", {key: 12}))
        for i in range(12):
            self.record(self.settle("credit_note", f"C{i}", {key: 1}))
        with self.books() as b:
            self.assertEqual(
                b.ledger.reports.movements(self.vat, YEAR)[-1]["balance_minor"], 0
            )


class BankingTests(PostgresCase):
    def setUp(self):
        super().setUp()
        access = Access(
            members=[
                {
                    "subject": uuid4().hex,
                    "token_sha256": secrets.token_hex(32),
                    "grants": [{"company_id": self.a.company.id, "role": role}],
                }
                for role in ("approver", "clerk", "viewer")
            ]
        )
        provision(self.settings.model_copy(update={"access": access}))
        self.reviewer, self.clerk, self.reader = [
            Scope(subject=m.subject, grant=m.grants[0], company=self.a.company)
            for m in access.members
        ]
        with self.books() as b:
            year = b.add_year(YEAR)
            self.period = b.add_period(year.id, JAN)
            b.add_period(year.id, Dates(starts=date(2027, 2, 1), ends=YEAR.ends))
            self.bank = b.add_account(CASH).id
            self.second = b.add_account(
                Account(code="101", name="Savings", kind="asset")
            ).id
            self.till = b.add_account(
                Account(code="102", name="Petty cash", kind="asset")
            ).id
            self.sales = b.add_account(
                Account(code="400", name="Sales", kind="income")
            ).id
            self.cost = b.add_account(
                Account(code="500", name="Costs", kind="expense")
            ).id
            b.cash.register(self.bank, "bank")
            b.cash.register(self.second, "bank")
            b.cash.register(self.till, "petty_cash")
        self.deposit = Movement(
            kind="deposit",
            account_id=self.bank,
            counterpart_id=self.sales,
            amount_minor=1000,
            posted_on=YEAR.starts,
            reference="D1",
            currency="LSL",
            description="Deposit",
        )
        self.statement = Statement.from_csv(
            b'external_id,booked,amount_minor,description\r\nX,2027-01-02,1000,"Cash, received"\r\n',
            account_id=self.bank,
            reference="JAN",
            currency="LSL",
            starts=YEAR.starts,
            ends=JAN.ends,
            opening_minor=0,
            closing_minor=1000,
        )

    def books(self):
        return transaction(self.api, self.a)

    def request(self, ref, **changes):
        with transaction(self.api, self.clerk) as b:
            return b.cash.request(
                self.deposit.model_copy(update={"reference": ref, **changes})
            )

    def approve(self, jid):
        with transaction(self.api, self.reviewer) as b:
            b.ledger.approve(jid)

    def post(self, ref, **changes):
        jid = self.request(ref, **changes)
        self.approve(jid)
        return jid

    def statement_id(self):
        with transaction(self.api, self.clerk) as b:
            return b.banking.import_statement(self.statement)

    def test_maker_checker_and_flow(self):
        jid = self.request("D1")
        self.assertEqual(self.request("D1"), jid)
        with self.assertRaises(UniqueViolation):
            self.request("D1", amount_minor=1)
        with self.books() as b:
            self.assertFalse(b.cash.cashbook(self.bank, YEAR))
        self.approve(jid)
        self.post("T1", kind="transfer", counterpart_id=self.second, amount_minor=300)
        self.post("F1", kind="fee", counterpart_id=self.cost, amount_minor=20)
        self.post("I1", kind="interest", amount_minor=10)
        self.post(
            "W1",
            kind="withdrawal",
            counterpart_id=self.cost,
            amount_minor=40,
            posted_on=YEAR.ends,
        )
        with transaction(self.api, self.reader) as b:
            self.assertEqual(
                [x["balance_minor"] for x in b.cash.balances(YEAR.ends)], [650, 300, 0]
            )
            self.assertEqual(
                b.cash.flow(YEAR),
                {
                    "opening_minor": 0,
                    "inflow_minor": 1010,
                    "outflow_minor": 60,
                    "closing_minor": 950,
                },
            )
            later = Dates(starts=date(2027, 2, 1), ends=YEAR.ends)
            self.assertEqual(b.cash.flow(later)["opening_minor"], 990)
            self.assertEqual(b.cash.cashbook(self.bank, later)[0]["balance_minor"], 650)
            self.assertEqual(
                b.ledger.reports.balance_sheet(YEAR.ends)["assets_minor"], 950
            )

    def test_physical_cash_and_backdating(self):
        self.post("Fund", account_id=self.till, posted_on=JAN.ends)
        jid = self.request(
            "TooEarly",
            account_id=self.till,
            kind="withdrawal",
            counterpart_id=self.cost,
            amount_minor=1,
        )
        with self.assertRaises(CheckViolation):
            self.approve(jid)
        with self.books() as b:
            self.assertEqual(b.ledger.journal(jid)["status"], "pending")
            self.assertEqual(b.cash.cashbook(self.till, YEAR)[0]["balance_minor"], 1000)

    def test_competing_withdrawals(self):
        self.post("Fund", account_id=self.till)
        ids = [
            self.request(
                ref,
                account_id=self.till,
                counterpart_id=self.cost,
                kind="withdrawal",
                amount_minor=700,
            )
            for ref in ("WA", "WB")
        ]
        ready = Barrier(2)

        def attempt(jid):
            ready.wait(timeout=5)
            try:
                self.approve(jid)
                return True
            except CheckViolation:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt, ids)), [True, False])
        with self.books() as b:
            self.assertEqual(b.cash.cashbook(self.till, YEAR)[-1]["balance_minor"], 300)

    def test_registration_permissions_and_scope(self):
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.reader) as b,
        ):
            b.cash.request(self.deposit)
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.clerk) as b,
        ):
            b.cash.register(self.cost, "bank")
        with self.assertRaises(ForeignKeyViolation), self.books() as b:
            b.cash.register(self.cost, "bank")
        with transaction(self.api, self.b) as b:
            foreign = b.add_account(CASH).id
            b.cash.register(foreign, "bank")
            self.assertFalse(b.cash.cashbook(self.bank, YEAR))
        for change in (
            {"kind": "transfer", "counterpart_id": foreign},
            {"kind": "fee"},
            {"currency": "USD"},
            {"kind": "deposit", "counterpart_id": self.second},
            {"kind": "interest", "account_id": self.till},
        ):
            with self.assertRaises(CheckViolation):
                self.request("bad", **change)
        with self.assertRaises(CheckViolation), self.books() as b:
            b.banking.import_statement(
                self.statement.model_copy(update={"account_id": foreign})
            )

    def test_import_retry_and_conflicts(self):
        sid = self.statement_id()
        self.assertEqual(sid, self.statement_id())
        next_month = {
            "reference": "FEB",
            "starts": date(2027, 2, 1),
            "ends": date(2027, 2, 28),
            "opening_minor": 1000,
            "closing_minor": 2000,
            "rows": (
                self.statement.rows[0].model_copy(update={"booked": date(2027, 2, 1)}),
            ),
        }
        with self.assertRaises(UniqueViolation), self.books() as b:
            b.banking.import_statement(self.statement.model_copy(update=next_month))
        with self.assertRaises(UniqueViolation), self.books() as b:
            b.banking.import_statement(
                self.statement.model_copy(update={"rows": (), "closing_minor": 0})
            )
        for change in (
            {"reference": "OVERLAP"},
            {"currency": "USD"},
            {"account_id": self.till},
            next_month | {"opening_minor": 0, "closing_minor": 1000},
        ):
            with self.assertRaises(CheckViolation), self.books() as b:
                b.banking.import_statement(self.statement.model_copy(update=change))
        with self.books() as b:
            self.assertEqual(len(b.banking.statements(self.bank)), 1)
            self.assertFalse(b.ledger.reports.trial_balance(YEAR.ends))
            self.assertEqual(b.banking.reconciliation(sid)["difference_minor"], 1000)
            self.assertNotEqual(
                b.banking.import_statement(
                    self.statement.model_copy(update={"account_id": self.second})
                ),
                sid,
            )

    def test_reconcile_and_audited_unmatch(self):
        sid = self.statement_id()
        jid = self.post("D1")
        with self.books() as b:
            row = b.banking.rows(sid)[0]
            before = b.banking.reconciliation(sid)
            self.assertEqual(before["difference_minor"], 0)
            self.assertFalse(before["reconciled"])
            self.assertEqual(len(before["unmatched_lines"]), 1)
            mid = b.banking.match(row["id"], jid, 1)
            self.assertEqual(mid, b.banking.match(row["id"], jid, 1))
            self.assertTrue(b.banking.reconciliation(sid)["reconciled"])
            b.banking.unmatch(mid, "Wrong reference")
            self.assertEqual(b.banking.reconciliation(sid), before)
            self.assertEqual(
                b.audit()[-1]["state"]["removal_reason"], "Wrong reference"
            )
            self.assertEqual(len(b.cash.cashbook(self.bank, YEAR)), 1)

    def test_invalid_matches(self):
        sid = self.statement_id()
        with self.books() as b:
            rid = b.banking.rows(sid)[0]["id"]
        for jid in (
            self.request("Pending"),
            self.post("Other", account_id=self.second),
            self.post("Late", posted_on=JAN.ends),
            self.post("Amount", amount_minor=999),
            self.post("Sign", kind="withdrawal", counterpart_id=self.cost),
        ):
            with self.assertRaises(CheckViolation), self.books() as b:
                b.banking.match(rid, jid, 1)
        with transaction(self.api, self.b) as b:
            self.assertFalse(b.banking.rows(sid))
            with self.assertRaises(LookupError):
                b.banking.reconciliation(sid)
        jid = self.post("Correct")
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.clerk) as b,
        ):
            b.banking.match(rid, jid, 1)
        with self.books() as b:
            b.banking.match(rid, jid, 1)
        other = self.post("Another")
        with self.assertRaises(UniqueViolation), self.books() as b:
            b.banking.match(rid, other, 1)

    def test_import_database_guard(self):
        doc = self.statement.model_dump(mode="json")
        doc["closing_minor"] = 990
        with self.assertRaises(CheckViolation), connect(self.api) as db:
            authorize(db, self.a)
            db.execute(
                "SELECT accounting.import_statement(%s,%s::jsonb)",
                (self.a.company.id, json.dumps(doc)),
            )
        with self.books() as b:
            self.assertFalse(b.banking.statements(self.bank))
        with self.assertRaises(InsufficientPrivilege), connect(self.api) as db:
            authorize(db, self.a)
            db.execute("DELETE FROM accounting.bank_rows")

    def test_existing_supplier_payment(self):
        with self.books() as b:
            vendor = b.purchases.add_supplier(ap.Supplier(code="V1", name="Supplier"))
            b.ledger.configure(
                Rule(
                    source="purchases",
                    kind="expense",
                    debit=self.cost,
                    credit=self.bank,
                    enabled=True,
                )
            )
            doc = b.purchases.record(
                ap.Purchase(
                    kind="expense",
                    supplier_id=vendor,
                    reference="EXP",
                    supplier_reference="S1",
                    issued=YEAR.starts,
                    currency="LSL",
                    tax_bps=0,
                    items=[ap.Item(description="Service", quantity=1, unit_minor=125)],
                )
            )
            jid = b.purchases.document(doc)["journal_id"]
            row = BankRow(
                external_id="E1",
                booked=JAN.ends,
                amount_minor=-125,
                description="Service",
            )
            sid = b.banking.import_statement(
                self.statement.model_copy(
                    update={"closing_minor": -125, "rows": (row,)}
                )
            )
            b.banking.match(b.banking.rows(sid)[0]["id"], jid, 2)
            self.assertTrue(b.banking.reconciliation(sid)["reconciled"])
            self.assertEqual(b.cash.flow(YEAR)["outflow_minor"], 125)
            self.assertEqual(len(b.cash.cashbook(self.bank, YEAR)), 1)

    def test_competing_matches(self):
        jid = self.post("Deposit")
        row = self.statement.rows[0]
        statement = self.statement.model_copy(
            update={
                "rows": (row, row.model_copy(update={"external_id": "Y"})),
                "closing_minor": 2000,
            }
        )
        with self.books() as b:
            sid = b.banking.import_statement(statement)
            ids = [r["id"] for r in b.banking.rows(sid)]
        barrier = Barrier(2)

        def attempt(rid):
            barrier.wait(timeout=5)
            try:
                with self.books() as b:
                    b.banking.match(rid, jid, 1)
                return True
            except UniqueViolation:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt, ids)), [True, False])
        with self.books() as b:
            report = b.banking.reconciliation(sid)
            self.assertEqual(len(report["unmatched_rows"]), 1)
            self.assertEqual(report["difference_minor"], 1000)
            self.assertFalse(report["reconciled"])

    def test_customer_payment_and_reversal_visibility(self):
        with self.books() as b:
            debtor = b.add_account(
                Account(code="120", name="Receivables", kind="asset")
            ).id
            b.ledger.configure(
                Rule(
                    source="accounting",
                    kind="invoice",
                    debit=debtor,
                    credit=self.sales,
                    enabled=True,
                )
            )
            b.ledger.configure(
                Rule(
                    source="accounting",
                    kind="payment",
                    debit=self.bank,
                    credit=debtor,
                    enabled=True,
                )
            )
            customer = b.sales.add_customer(Customer(code="A", name="Buyer"))
            invoice = b.sales.record(
                Sale(
                    reference="Invoice",
                    kind="invoice",
                    issued=YEAR.starts,
                    deadline=JAN.ends,
                    currency="LSL",
                    customer_id=customer,
                    tax_bps=0,
                    items=[Item(description="Sale", quantity=1, unit_minor=1000)],
                )
            )
            payment = b.sales.record(
                Settlement(
                    reference="Paid",
                    kind="payment",
                    issued=YEAR.starts,
                    currency="LSL",
                    customer_id=customer,
                    detail="Bank",
                    amount_minor=1000,
                    allocations=[Allocation(invoice_id=invoice, amount_minor=1000)],
                )
            )
            sid = b.banking.import_statement(self.statement)
            b.banking.match(
                b.banking.rows(sid)[0]["id"], b.sales.document(payment)["journal_id"], 1
            )
            self.assertTrue(b.banking.reconciliation(sid)["reconciled"])
            self.assertEqual(b.cash.flow(JAN)["inflow_minor"], 1000)
            self.assertFalse(b.receivables.outstanding(JAN.ends))
        fee = self.post("Fee", kind="fee", counterpart_id=self.cost, amount_minor=20)
        with self.books() as b:
            undo = b.ledger.submit(
                Reversal(
                    reference="Undo",
                    description="Fee correction",
                    currency="LSL",
                    posted_on=JAN.ends,
                    reversal_of=fee,
                )
            )
        self.approve(undo)
        with self.books() as b:
            report = b.banking.reconciliation(sid)
            self.assertEqual(report["difference_minor"], 0)
            self.assertFalse(report["reconciled"])
            self.assertEqual(len(report["unmatched_lines"]), 2)

    def test_closed_period_and_cash_audit(self):
        jid = self.request("D1")
        with self.books() as b:
            b.close_period(self.period.id)
        with self.assertRaises(CheckViolation):
            self.approve(jid)
        with self.assertRaises(CheckViolation):
            self.request("D2")
        with self.books() as b:
            self.assertEqual(b.ledger.journal(jid)["status"], "pending")
            self.assertEqual(
                len([v for v in b.audit() if v["entity"] == "cash_commands"]), 1
            )
            self.assertEqual(b.cash.flow(YEAR)["closing_minor"], 0)


class InventoryTests(PostgresCase):
    def books(self):
        return transaction(self.api, self.a)

    def setUp(self):
        super().setUp()
        with self.books() as b:
            self.period = b.add_period(b.add_year(YEAR).id, YEAR)
            inv = b.inventory
            self.locations = []
            for code in ("A", "B"):
                warehouse = inv.add_warehouse(Entry(code=code, name=code))
                self.locations.append(
                    inv.add_location(warehouse, Entry(code="MAIN", name="Floor"))
                )
            self.src, self.dst = self.locations

            def account(code, kind):
                return b.add_account(Account(code=code, name=code, kind=kind)).id

            self.asset = account("120", "asset")
            self.cogs = account("510", "expense")
            self.variance = account("520", "expense")
            self.product = Product(
                code="SKU",
                name="Part",
                costing="fifo",
                stock_account=self.asset,
                cogs_account=self.cogs,
                variance_account=self.variance,
                reorder_level=1,
            )
            self.pid = inv.add_product(self.product)
            self.avg = inv.add_product(
                self.product.model_copy(update={"code": "AVG", "costing": "average"})
            )
            self.service = inv.add_product(
                Product(code="LAB", name="Labour", kind="service")
            )
            self.vendor = b.purchases.add_supplier(ap.Supplier(code="V", name="Vendor"))
            self.buyer = b.sales.add_customer(Customer(code="C", name="Buyer"))
            for source, kind, debit, credit, tax in (
                (
                    "purchases",
                    "bill",
                    account("500", "expense"),
                    account("200", "liability"),
                    account("130", "asset"),
                ),
                (
                    "accounting",
                    "invoice",
                    account("110", "asset"),
                    account("400", "income"),
                    account("210", "liability"),
                ),
            ):
                b.ledger.configure(
                    Rule(
                        source=source,
                        kind=kind,
                        debit=debit,
                        credit=credit,
                        tax=tax,
                        enabled=True,
                    )
                )

    def move(self, ref, kind, qty, **kwargs):
        cmd = StockMove(
            reference=ref,
            kind=kind,
            quantity=qty,
            day=kwargs.pop("day", YEAR.starts),
            reason="Test",
            product_id=kwargs.pop("product_id", self.pid),
            location_id=kwargs.pop("location_id", self.src),
            **kwargs,
        )
        with self.books() as b:
            return b.inventory.move(cmd)

    def check_stock(self, qty, cost, product=None):
        with self.books() as b:
            rows = b.inventory.balances(YEAR.ends)
            selected = [r for r in rows if r["product_id"] == (product or self.pid)]
            self.assertEqual(
                (
                    sum(r["quantity"] for r in selected),
                    sum(r["value_minor"] for r in selected),
                ),
                (qty, cost),
            )
            totals = {
                r["id"]: r["debit_minor"] - r["credit_minor"]
                for r in b.ledger.reports.trial_balance(YEAR.ends)
            }
            self.assertEqual(
                totals.get(self.asset, 0), sum(r["value_minor"] for r in rows)
            )

    def test_fifo_transfer_and_reorder(self):
        self.move("A", "receipt", 2, unit_minor=101)
        self.move("B", "receipt", 3, unit_minor=200)
        self.move("T", "transfer", 4, destination_id=self.dst)
        self.check_stock(5, 802)
        with self.books() as b:
            self.assertIsNone(b.inventory.history(self.pid)[-1]["journal_id"])
            self.assertEqual(
                [
                    r["location_id"]
                    for r in b.inventory.balances(YEAR.ends, low_only=True)
                    if r["product_id"] == self.pid
                ],
                [self.src],
            )
        self.move("S", "issue", 3, location_id=self.dst)
        self.check_stock(2, 400)

    def test_average_residual(self):
        self.move("A", "receipt", 1, unit_minor=1, product_id=self.avg)
        self.move("B", "receipt", 2, unit_minor=2, product_id=self.avg)
        for i, cost in enumerate((3, 1, 0)):
            self.move(f"I{i}", "issue", 1, product_id=self.avg)
            self.check_stock(2 - i, cost, self.avg)

    def test_stocktake_and_retry(self):
        first = self.move("R", "receipt", 5, unit_minor=3)
        self.assertEqual(first, self.move("R", "receipt", 5, unit_minor=3))
        with self.assertRaises(UniqueViolation):
            self.move("R", "receipt", 4, unit_minor=3)
        self.move("C", "count", 3, expected=5)
        with self.assertRaises(CheckViolation):
            self.move("BAD", "count", 1, expected=5)
        self.move("N", "count", 3, expected=3)
        self.move("P", "adjustment", 2, unit_minor=10)
        self.move("M", "adjustment", -1)
        self.check_stock(4, 26)
        with self.books() as b:
            self.assertEqual(len(b.inventory.history(self.pid)), 5)

    def test_period_and_control_account(self):
        self.move("R", "receipt", 3, day=JAN.ends, unit_minor=100)
        with self.assertRaises(CheckViolation):
            self.move("EARLY", "issue", 1)
        with self.assertRaises(CheckViolation), self.books() as b:
            b.cash.register(self.asset, "bank")
        with self.books() as b:
            b.close_period(self.period.id)
        with self.assertRaises(CheckViolation):
            self.move("LATE", "issue", 1, day=JAN.ends)
        self.check_stock(3, 300)

    def test_isolation_and_permissions(self):
        self.move("R", "receipt", 3, unit_minor=100)
        cmd = StockMove(
            reference="I",
            kind="issue",
            product_id=self.pid,
            location_id=self.src,
            day=YEAR.starts,
            quantity=1,
            reason="Test",
        )
        with transaction(self.api, self.b) as other:
            self.assertFalse(other.inventory.catalog())
            self.assertFalse(other.inventory.history(self.pid))
            self.assertFalse(other.inventory.balances(YEAR.ends))
        with self.assertRaises(CheckViolation), transaction(self.api, self.b) as other:
            other.inventory.move(cmd)
        with (
            self.assertRaises(InsufficientPrivilege),
            transaction(self.api, self.viewer) as other,
        ):
            other.inventory.move(cmd)
        with (
            self.assertRaises(ForeignKeyViolation),
            transaction(self.api, self.b) as other,
        ):
            other.inventory.add_product(self.product)
        with self.assertRaises(InsufficientPrivilege), self.books() as b:
            b._conn.execute("UPDATE accounting.stock_layers SET quantity=0")
        with self.assertRaises(InsufficientPrivilege), self.books() as b:
            b._conn.execute(
                "SELECT accounting.apply_stock(%s,'{}',NULL,NULL)", (self.a.company.id,)
            )
        self.check_stock(3, 300)

    def test_invalid_locations_and_service(self):
        for data in ({"product_id": self.service}, {"location_id": uuid4()}):
            with self.assertRaises(CheckViolation):
                self.move("R", "receipt", 1, unit_minor=2, **data)
        with self.assertRaises(CheckViolation):
            self.move("T", "transfer", 1, destination_id=self.src)
        self.check_stock(0, 0)

    def test_competing_issues(self):
        self.move("R", "receipt", 3, unit_minor=2)
        start = Barrier(2)

        def issue(ref):
            start.wait(timeout=10)
            try:
                self.move(ref, "issue", 2)
                return True
            except CheckViolation:
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(issue, ("A", "B"))), 1)
        self.check_stock(1, 2)

    def test_trade_costs_and_atomic_rollback(self):
        part = Item(
            description="Part",
            product_id=self.pid,
            location_id=self.src,
            quantity=3,
            unit_minor=100,
        )
        labour = Item(
            description="Labour", product_id=self.service, quantity=1, unit_minor=200
        )
        terms = {
            "issued": YEAR.starts,
            "deadline": JAN.ends,
            "currency": "LSL",
            "tax_bps": 1500,
        }
        order = ap.Purchase(
            reference="PO",
            kind="order",
            supplier_id=self.vendor,
            items=[part, labour],
            **terms,
        )
        with self.books() as b:
            oid = b.purchases.record(order)
        self.check_stock(0, 0)
        bill = order.model_copy(
            update={
                "reference": "B",
                "kind": "bill",
                "supplier_reference": "V1",
                "order_id": oid,
            }
        )
        with self.books() as b:
            self.assertEqual(b.purchases.record(bill), b.purchases.record(bill))
        self.check_stock(3, 300)
        line = part.model_copy(update={"quantity": 2, "unit_minor": 500})
        sale = Sale(
            reference="S",
            kind="invoice",
            customer_id=self.buyer,
            items=[line, line],
            **terms,
        )
        with self.assertRaises(CheckViolation), self.books() as b:
            b.sales.record(sale)
        self.check_stock(3, 300)
        with self.books() as b:
            self.assertFalse(b.receivables.outstanding(YEAR.ends))
            sale = sale.model_copy(update={"items": (line,)})
            self.assertEqual(b.sales.record(sale), b.sales.record(sale))
            balances = {
                r["code"]: r["debit_minor"] - r["credit_minor"]
                for r in b.ledger.reports.trial_balance(YEAR.ends)
            }
            self.assertEqual(
                balances,
                {
                    "120": 100,
                    "510": 200,
                    "500": 200,
                    "200": -575,
                    "130": 75,
                    "110": 1150,
                    "400": -1000,
                    "210": -150,
                },
            )
            self.assertEqual(len(b.inventory.history(self.pid)), 2)
        self.check_stock(1, 100)

    def test_cannot_bypass_or_reverse_control_account(self):
        self.move("R", "receipt", 3, unit_minor=100)
        with self.books() as b:
            jid = b.inventory.history(self.pid)[0]["journal_id"]
            self.assertEqual(
                [r["location_id"] for r in b.inventory.locations()], self.locations
            )
        with self.assertRaises(CheckViolation), self.books() as b:
            b.ledger.submit(
                Reversal(
                    reference="REV",
                    description="Manual reversal",
                    currency="LSL",
                    posted_on=JAN.ends,
                    reversal_of=jid,
                )
            )
        with self.assertRaises(CheckViolation), self.books() as b:
            b.ledger.submit(
                Journal(
                    reference="J",
                    description="Manual journal",
                    currency="LSL",
                    posted_on=JAN.ends,
                    lines=[
                        Line(account_id=self.asset, debit_minor=100),
                        Line(account_id=self.variance, credit_minor=100),
                    ],
                )
            )
        self.check_stock(3, 300)


class JournalErrorMappingTests(unittest.TestCase):
    def test_journal_persistence_maps_only_expected_rejections(self):
        from psycopg.errors import (
            CheckViolation, ForeignKeyViolation, InsufficientPrivilege,
            UniqueViolation, ConnectionFailure,
        )
        from ithute_accounting.persistence.database import (
            JournalConflict, JournalDenied, journal_errors,
        )
        for error, mapped in (
            (CheckViolation, JournalConflict),
            (ForeignKeyViolation, JournalConflict),
            (UniqueViolation, JournalConflict),
            (InsufficientPrivilege, JournalDenied),
        ):
            with self.subTest(error=error), self.assertRaises(mapped) as caught:
                with journal_errors():
                    raise error("Synthetic private database detail")
            self.assertNotIn("private database detail", str(caught.exception))
        failure = ConnectionFailure("Synthetic outage")
        with self.assertRaises(ConnectionFailure) as caught:
            with journal_errors():
                raise failure
        self.assertIs(caught.exception, failure)

