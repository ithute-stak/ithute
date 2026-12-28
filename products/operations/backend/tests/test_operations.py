import unittest

from ithute_operations import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Operations")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/operations/session"])
        self.assertEqual(app.state.access.product, "operations")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
