import unittest

from ithute_imail.search import (
    MailSearchPlan,
    filter_attachment_rows,
    literal_search_args,
    message_timestamp,
    parse_mail_search,
    search_args,
)


class SearchTest(unittest.TestCase):
    def test_connected_plan(self):
        plan = parse_mail_search('invoice FROM:"A B" is:unread has:attachment')
        self.assertIsInstance(plan, MailSearchPlan)
        self.assertEqual(
            plan.criteria, ["FROM", '"A B"', "UNSEEN", "TEXT", '"invoice"']
        )
        self.assertEqual(plan.free_text, ["invoice"])
        self.assertTrue(plan.post_filter_required)

    def test_dates_and_flags(self):
        self.assertEqual(
            search_args("after:2024-02-29 -is:starred before:2025-02-29"),
            ("SINCE", "29-Feb-2024", "UNFLAGGED", "TEXT", '"before:2025-02-29"'),
        )
        self.assertEqual(search_args("has:attachment"), ("ALL",))

    def test_attachment_order_and_exclusion(self):
        rows = [{}, {"attachments": ["a"]}, {"attachments": []}]
        self.assertIs(filter_attachment_rows(rows, "all"), rows)
        self.assertEqual(
            filter_attachment_rows(rows, "-has:attachment"), [rows[0], rows[2]]
        )
        self.assertEqual(
            filter_attachment_rows(rows, "has:attachment -has:attachment"), []
        )

    def test_message_ordering(self):
        self.assertEqual(message_timestamp("Thu, 01 Jan 1970 02:00:01 +0200"), 1.0)
        self.assertEqual(message_timestamp("invalid"), 0.0)

    def test_literal_and_advanced_queries_are_distinct(self):
        self.assertEqual(
            literal_search_args('  is:read "a"  '), ("TEXT", r'"is:read \"a\""')
        )
        self.assertEqual(literal_search_args("  "), ("ALL",))
        self.assertEqual(
            literal_search_args("x" * 300), ("TEXT", '"' + "x" * 255 + '"')
        )
        self.assertEqual(search_args("x" * 600), ("TEXT", '"' + "x" * 500 + '"'))
        self.assertEqual(search_args("a" * 1000 + " is:read"), search_args("a" * 500))
