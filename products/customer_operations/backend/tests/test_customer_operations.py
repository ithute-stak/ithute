import unittest

from ithute_customer_operations import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Customer Operations")
        self.assertFalse(app.routes)
        self.assertIsNot(app, create_app())
