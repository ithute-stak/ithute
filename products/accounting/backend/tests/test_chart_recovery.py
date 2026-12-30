from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID, uuid4

from ithute_accounting.configuration.settings import load
from ithute_accounting.persistence import chart_recovery as charts
from ithute_accounting.persistence.journal_recovery import (
    CompanyBooksV1,
    JournalReviewV1,
    verify_runtime_portfolio,
)


class ChartTests(TestCase):
    def setUp(self):
        self.company = load({}).catalog.companies[0]
        self.parent = dict(
            company_id=self.company.id,
            id=UUID(int=1),
            code="100",
            name="Assets",
            kind="asset",
            parent_id=None,
        )
        self.child = dict(
            self.parent,
            id=UUID(int=2),
            code="101",
            name="Cash",
            parent_id=self.parent["id"],
        )
        self.review = charts._measure(self.company, [self.parent, self.child])

    def test_changed_chart_same_count(self):
        for change in (
            dict(name="Other"),
            dict(parent_id=None),
            dict(id=UUID(int=3)),
            dict(code="102"),
        ):
            changed = charts._measure(
                self.company, [self.parent, dict(self.child, **change)]
            )
            self.assertEqual(changed.count, self.review.count)
            with patch.object(charts, "review_charts", return_value=(changed,)):
                with self.assertRaisesRegex(ValueError, "inventory differs"):
                    charts.verify_charts(None, (self.review,))
        self.assertNotIn(self.review.digest, repr(self.review))

    def test_dependency_and_ownership(self):
        for rows in (
            [self.child],
            [self.parent, self.parent],
            [self.child, self.parent],
            [self.parent, dict(self.child, company_id=uuid4())],
            [self.parent, dict(self.child, kind="expense")],
            [self.parent, dict(self.child, code=self.parent["code"])],
            [dict(self.parent, parent_id=self.child["id"]), self.child],
            [dict(self.parent, id=UUID(int=0))],
        ):
            with self.assertRaises(ValueError):
                charts._measure(self.company, rows)
        later = dict(self.parent, id=UUID(int=3))
        chart = charts._measure(
            self.company, [dict(self.child, parent_id=later["id"]), later]
        )
        self.assertEqual(chart.count, 2)

    def test_approval_and_coverage(self):
        with patch.object(charts, "connect") as connect:
            for bad in (
                (),
                [self.review],
                (self.review, self.review),
                (replace(self.review, count=True),),
                (replace(self.review, digest="bad"),),
            ):
                with self.assertRaises(ValueError):
                    charts.verify_charts(None, bad)
            connect.assert_not_called()
        empty = charts._measure(self.company, [])
        with patch.object(charts, "review_charts", return_value=(empty,)):
            self.assertEqual(
                charts.verify_charts(None, (empty,)), {"companies": 1, "accounts": 0}
            )

    def test_reject_mismatched_company_before_login(self):
        from ithute_accounting.persistence.recovery import GrantReviewV1

        other = self.company.model_copy(update={"name": "Other"})
        journal = JournalReviewV1(self.company.id, 0, 0, "a" * 64)
        with self.assertRaisesRegex(ValueError, "Chart company coverage"):
            verify_runtime_portfolio(
                None,
                (CompanyBooksV1(other, journal),),
                GrantReviewV1((), ()),
                charts=(self.review,),
            )
