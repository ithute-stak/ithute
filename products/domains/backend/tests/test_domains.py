import unittest

from ithute_domains import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Domains")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/domains/session"])
        self.assertEqual(app.state.access.product, "domains")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
