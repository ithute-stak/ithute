import unittest

from ithute_security import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Security")
        self.assertFalse(app.routes)
        self.assertIsNot(app, create_app())
