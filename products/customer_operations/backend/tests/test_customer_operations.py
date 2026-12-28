import unittest

from ithute_customer_operations import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Customer Operations")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/customer_operations/session"])
        self.assertEqual(app.state.access.product, "customer_operations")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
