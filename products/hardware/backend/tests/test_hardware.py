import unittest

from ithute_hardware import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Hardware")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/hardware/session"])
        self.assertEqual(app.state.access.product, "hardware")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
