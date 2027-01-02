"""Wire validation and scope checks independent of a PostgreSQL service."""
from unittest import TestCase
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError

from ithute_accounting import create_app
from ithute_accounting.api.manual_journals import Decision, ManualEntry
from ithute_accounting.configuration.settings import load


class ManualJournalContract(TestCase):
    def setUp(self):
        self.body = dict(reference="J-1", description=" Synthetic entry ", posted_on="2027-01-31",
                         debit_account=str(uuid4()), credit_account=str(uuid4()),
                         amount_minor="9007199254740993")

    def test_exact_minor_units_and_distinct_account_ids(self):
        entry = ManualEntry.model_validate(self.body)
        journal = entry.journal("LSL")
        self.assertEqual(journal.kind, "manual")
        self.assertEqual(journal.description, "Synthetic entry")
        self.assertEqual(journal.lines[0].debit_minor, 9007199254740993)
        self.assertEqual(journal.lines[1].credit_minor, 9007199254740993)
        self.assertEqual(str(journal.lines[0].account_id), self.body["debit_account"])
        self.assertEqual(str(journal.lines[1].account_id), self.body["credit_account"])

    def test_reject_unbalanced_or_noncanonical_input_shape(self):
        for bad in (
            {"amount_minor": 42}, {"amount_minor": "0"}, {"amount_minor": "01"},
            {"amount_minor": "-1"}, {"amount_minor": "1.0"}, {"amount_minor": "9223372036854775808"},
            {"credit_account": self.body["debit_account"]}, {"posted_on": "2027-02-29"},
            {"reference": "invalid reference"}, {"description": "  "}, {"kind": "opening"},
            {"currency": "USD"}, {"submitted_by": "other"}, {"decided_by": "other"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                ManualEntry.model_validate({**self.body, **bad})

    def test_decision_reason_and_no_identity_override(self):
        self.assertEqual(Decision(reference="J-1", decision="reject", reason=" reason ").reason, "reason")
        self.assertIsNone(Decision(reference="J-1", decision="approve").reason)
        for bad in (
            {"decision": "reject"}, {"decision": "reject", "reason": " "},
            {"decision": "approve", "reason": "not allowed"}, {"decision": "cancel"},
            {"decision": "approve", "reviewer": "other"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                Decision.model_validate({"reference": "J-1", **bad})

    def test_default_factory_remains_read_only_and_explicit_enable_requires_dependencies(self):
        settings = load({})
        company = settings.catalog.companies[0]
        root = f"/api/v1/accounting/companies/{company.id}/manual-journals"
        with TestClient(create_app(settings)) as client:
            self.assertEqual(client.get(root + "/capabilities").status_code, 404)
            self.assertEqual(client.post(root, json=self.body).status_code, 404)
        with self.assertRaisesRegex(ValueError, "dedicated Accounting database"):
            create_app(settings, manual_journals=True)
