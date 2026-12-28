import unittest

from ithute_imail import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "iMail")
        self.assertFalse(app.routes)
        self.assertIsNot(app, create_app())
