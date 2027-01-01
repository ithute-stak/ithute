import json
import secrets
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient
from ithute_accounting import create_app
from ithute_accounting.access.membership import Directory
from ithute_accounting.configuration.settings import Access, Catalog, Settings, load
from ithute_accounting.contracts.events import SourceEvent

URL = "/api/v1/accounting/companies"


class AccountingTests(unittest.TestCase):
    def setUp(self):
        (self.first,) = load({}).catalog.companies
        self.second = self.first.model_copy(
            update={"id": uuid4(), "name": "Example", "slug": "example"}
        )
        self.catalog = Catalog(companies=(self.first, self.second))
        self.token = secrets.token_urlsafe()
        self.headers = {"Authorization": "Bearer " + self.token}
        self.member = {
            "subject": "test",
            "token_sha256": sha256(self.token.encode()).hexdigest(),
            "grants": [{"company_id": self.first.id, "role": "owner"}],
        }
        self.event = {
            "version": "1",
            "company_id": self.first.id,
            "source": "billing",
            "kind": "invoice",
            "source_id": "test",
            "occurred_at": "2026-12-01T00:00:00Z",
            "currency": "LSL",
            "gross_minor": 100,
            "tax_minor": 5,
        }

    def client(self):
        access = Access(members=[self.member])
        return TestClient(create_app(Settings(catalog=self.catalog, access=access)))

    def test_account_lifecycle_is_optional_and_bound_to_exact_local_authority(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        settings=Settings(catalog=self.catalog,access=Access(members=[self.member]))
        route="/api/v1/accounting/auth/account/redeem"
        self.assertEqual(TestClient(create_app(settings)).post(route,json={}).status_code,404)
        login=SimpleNamespace(product="accounting",install=Mock())
        adapter=SimpleNamespace(login=login,withdrawal=None,install=Mock())
        for invalid_login,invalid_adapter in (
            (None,adapter),
            (SimpleNamespace(product="identity",install=Mock()),adapter),
            (login,SimpleNamespace(login=object(),install=Mock())),
            (login,SimpleNamespace(login=login,withdrawal=object(),install=Mock())),
            (login,SimpleNamespace(login=login)),
        ):
            with self.assertRaises(ValueError):
                create_app(settings,login=invalid_login,account_lifecycle=invalid_adapter)
        adapter.install.assert_not_called()
        login.install.assert_not_called()
        app=create_app(settings,login=login,account_lifecycle=adapter)
        login.install.assert_called_once_with(app,"accounting")
        adapter.install.assert_called_once_with(app)
        client=TestClient(app)
        self.assertEqual(client.get("/health").json(),{"status":"ok"})
        # Existing legacy company authority is unaffected by optional local
        # lifecycle registration; it still sees only its existing grant.
        self.assertEqual(client.get(URL,headers=self.headers).json(),
                         TestClient(create_app(settings)).get(URL,headers=self.headers).json())

    def test_bootstrap(self):
        self.assertEqual(self.first.name, "Ithute Digital Solutions")
        self.assertEqual(str(self.first.id), "5724528b-0a0c-41e5-9459-8871701f3a07")
        self.assertEqual(
            (self.first.currency, self.first.timezone), ("LSL", "Africa/Maseru")
        )
        client = TestClient(create_app(load({})))
        self.assertEqual(client.get("/health").json(), {"status": "ok"})
        self.assertEqual(client.get(URL, headers=self.headers).status_code, 401)

    def test_override_files_replace_defaults(self):
        with TemporaryDirectory() as folder:
            company = Path(folder) / "companies.toml"
            company.write_text(
                f'[[companies]]\nid="{self.second.id}"\nslug="other"\n'
                'name="Other"\ntimezone="UTC"\ncurrency="USD"'
            )
            access = Path(folder) / "access.toml"
            access.write_text(
                f'[[members]]\nsubject="one"\ntoken_sha256="{self.member["token_sha256"]}"'
                f'\n[[members.grants]]\ncompany_id="{self.second.id}"\nrole="viewer"'
            )
            settings = load(
                {"ACCOUNTING_COMPANIES_FILE": company, "ACCOUNTING_ACCESS_FILE": access}
            )
            result = TestClient(create_app(settings)).get(URL, headers=self.headers)
            self.assertEqual([c["name"] for c in result.json()], ["Other"])

    def test_no_global_owner(self):
        client = self.client()
        response = client.get(URL, headers=self.headers)
        self.assertEqual(response.json(), [self.first.model_dump(mode="json")])
        self.assertIn("no-store", response.headers["cache-control"])
        for cid in (self.second.id, uuid4()):
            self.assertEqual(
                client.get(f"{URL}/{cid}", headers=self.headers).status_code, 404
            )
        self.assertEqual(client.post(URL, headers=self.headers).status_code, 405)

    def test_multi_company(self):
        self.member["grants"].append({"company_id": self.second.id, "role": "viewer"})
        client = self.client()
        self.assertEqual(len(client.get(URL, headers=self.headers).json()), 2)
        self.assertEqual(
            client.get(f"{URL}/{self.second.id}", headers=self.headers).json()["name"],
            "Example",
        )

    def test_no_grants(self):
        self.member["grants"] = []
        self.assertEqual(self.client().get(URL, headers=self.headers).json(), [])

    def test_bad_auth(self):
        for headers in (
            {},
            {"Authorization": "Bearer wrong"},
            list(self.headers.items()) * 2,
        ):
            self.assertEqual(self.client().get(URL, headers=headers).status_code, 401)

    def test_invalid_grants(self):
        for cid in (uuid4(), self.first.id):
            self.member["grants"] = self.member["grants"][:1] + [
                {"company_id": cid, "role": "viewer"}
            ]
            with self.assertRaises(ValueError):
                self.client()

    def test_configuration(self):
        for change in [
            {"slug": self.first.slug},
            {"id": self.first.id},
            {"currency": "lsl"},
            {"timezone": "Unknown/Zone"},
            {"name": " "},
            {"unexpected": True},
        ]:
            with self.assertRaises(ValueError):
                Catalog(companies=[self.first, self.second.model_dump() | change])

    def test_database_is_separate(self):
        host = "postgresql://localhost/host"
        self.assertIsNone(load({"DATABASE_URL": host}).database_url)
        for bad in (
            host,
            host.replace("host/host", "host/%68ost"),
            "sqlite:///db",
            host + "2?dbname=host",
            "postgresql://localhost/postgres",
            "",
        ):
            with self.assertRaises(ValueError):
                load({"DATABASE_URL": host, "ACCOUNTING_DATABASE_URL": bad})
        settings = load(
            {
                "DATABASE_URL": host,
                "ACCOUNTING_DATABASE_URL": "postgresql://a:private@localhost/books",
            }
        )
        self.assertNotIn("private", repr(settings) + settings.model_dump_json())

    def test_static_scope_requires_exact_subject_and_tenant_on_every_lookup(self):
        other = {
            "subject": "Test",
            "token_sha256": secrets.token_hex(32),
            "grants": [{"company_id": self.second.id, "role": "viewer"}],
        }
        self.member["grants"].append({"company_id": self.second.id, "role": "clerk"})
        members = Access(members=[self.member, other]).members
        directory = Directory(self.catalog.companies, members)
        first, second = directory.resolve(self.token)
        one, two = str(self.first.id), str(self.second.id)
        self.assertEqual(directory.for_subject("test", one), (first,))
        self.assertEqual(directory.for_subject("test", two), (second,))
        self.assertEqual(directory.for_subject("Test", two)[0].grant.role, "viewer")
        for subject, tenant in (
            ("Test", one), ("missing", two), ("test", self.second.id.hex),
            ("test", two + " "), ("test", None), (None, one),
        ):
            self.assertEqual(directory.for_subject(subject, tenant), ())
        replacement = Directory(self.catalog.companies, (members[1],))
        self.assertEqual(replacement.for_subject("test", one), ())
        self.assertEqual(replacement.for_subject("test", two), ())
        self.assertIsNone(replacement.resolve(self.token))

    def test_source_identity(self):
        self.member["grants"].append({"company_id": self.second.id, "role": "viewer"})
        scopes = Directory(
            self.catalog.companies, Access(members=[self.member]).members
        ).resolve(self.token)
        keys = set()
        for scope in scopes:
            for kind in ("invoice", "payment", "credit_note", "expense", "refund"):
                event = SourceEvent(
                    **(self.event | {"company_id": scope.company.id, "kind": kind})
                )
                keys.add(event.key_for(scope))
                self.assertEqual(
                    event.key_for(scope),
                    event.model_copy(update={"gross_minor": 200}).key_for(scope),
                )
        self.assertEqual(len(keys), 10)
        for change in ({"company_id": self.second.id}, {"currency": "USD"}):
            with self.assertRaises(ValueError):
                SourceEvent(**(self.event | change)).key_for(scopes[0])

    def test_malformed_events(self):
        for change in [{"gross_minor": v} for v in (True, 0, -1, 1.5, "100")] + [
            {"source": "imail"},
            {"tax_minor": 101},
            {"tax_minor": -1},
            {"occurred_at": "2026-12-01T12:00:00"},
            {"version": "2"},
            {"source_id": " "},
        ]:
            with self.assertRaises(ValueError):
                SourceEvent(**(self.event | change))

    def test_chart_requires_company_and_database(self):
        client = self.client()
        url = f"{URL}/{self.first.id}/accounts"
        self.assertEqual(client.get(url).status_code, 401)
        self.assertEqual(
            client.get(f"{URL}/{self.second.id}/accounts", headers=self.headers).status_code, 404
        )
        response = client.get(url, headers=self.headers)
        self.assertEqual(response.status_code, 503)
        self.assertIn("no-store", response.headers["cache-control"])

    def test_chart_rechecks_authorization_and_uses_the_requested_scope(self):
        from unittest.mock import patch
        from ithute_accounting.persistence.models import ChartEntry

        settings = Settings(
            catalog=self.catalog, access=Access(members=[self.member]),
            database_url="postgresql://localhost/accounting_fixture",
        )
        client = TestClient(create_app(settings))
        url = f"{URL}/{self.first.id}/accounts"
        entry = ChartEntry(id=uuid4(), company_id=self.first.id, code="100",
                           name="Cash", kind="asset")
        with (
            patch("ithute_accounting.persistence.repository.DatabaseDirectory._checked",
                  side_effect=lambda scopes: scopes),
            patch("ithute_accounting.api.directory.transaction") as tx,
        ):
            tx.return_value.__enter__.return_value.accounts.return_value = [entry]
            response = client.get(url, headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), [entry.model_dump(mode="json")])
            self.assertEqual(tx.call_args.args[1].company, self.first)
            tx.side_effect = PermissionError("fixture revocation")
            revoked = client.get(url, headers=self.headers)
            self.assertEqual(revoked.status_code, 404)
            self.assertNotIn("fixture revocation", revoked.text)

    def test_statement_access_and_scope(self):
        from unittest.mock import patch

        params = {"starts": "2027-01-01", "ends": "2027-01-31"}
        url = f"{URL}/{self.first.id}/statements"
        client = self.client()
        self.assertEqual(client.get(url, params=params).status_code, 401)
        self.assertEqual(client.get(url, headers=self.headers).status_code, 422)
        self.assertEqual(client.get(
            url, headers=self.headers, params=dict(params, ends="2026-12-31")
        ).status_code, 422)
        self.assertEqual(client.get(
            url, headers=self.headers, params=params
        ).status_code, 503)
        settings = Settings(
            catalog=self.catalog, access=Access(members=[self.member]),
            database_url="postgresql://localhost/accounting_fixture",
        )
        client = TestClient(create_app(settings))
        with (
            patch("ithute_accounting.persistence.repository.DatabaseDirectory._checked",
                  side_effect=lambda scopes: scopes),
            patch("ithute_accounting.api.directory.transaction") as tx,
        ):
            other = f"{URL}/{self.second.id}/statements"
            self.assertEqual(client.get(
                other, headers=self.headers, params=params
            ).status_code, 404)
            tx.assert_not_called()
            report = tx.return_value.__enter__.return_value.ledger.reports.statements
            report.return_value = {"company_id": str(self.first.id), **params}
            response = client.get(url, headers=self.headers, params=params)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertEqual(tx.call_args.args[1].company, self.first)
            dates, currency = report.call_args.args
            self.assertEqual(dates.model_dump(mode="json"), params)
            self.assertEqual(currency, self.first.currency)
            report.side_effect = ArithmeticError("private fixture totals")
            response = client.get(url, headers=self.headers, params=params)
            self.assertEqual(response.status_code, 409)
            self.assertNotIn("private fixture", response.text)
            tx.side_effect = PermissionError("fixture revocation")
            self.assertEqual(client.get(
                url, headers=self.headers, params=params
            ).status_code, 404)

    def test_contracts(self):
        folder = Path(__file__).resolve().parents[2] / "contracts"
        for name, actual in [
            ("openapi", create_app(load({})).openapi()),
            ("source-event", SourceEvent.model_json_schema()),
        ]:
            self.assertEqual(
                json.loads((folder / f"{name}.v1.json").read_text()), actual
            )
