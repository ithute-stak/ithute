import unittest

from ithute_developer import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Developer")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/developer/session"])
        self.assertEqual(app.state.access.product, "developer")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
