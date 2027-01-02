import unittest

from ithute_mail_operations import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Mail Operations")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/mail_operations/session"])
        self.assertEqual(app.state.access.product, "mail_operations")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
