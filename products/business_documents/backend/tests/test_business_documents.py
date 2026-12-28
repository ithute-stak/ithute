import unittest

from ithute_business_documents import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Business Documents")
        self.assertEqual([r.path for r in app.routes], ["/api/v1/business_documents/session"])
        self.assertEqual(app.state.access.product, "business_documents")
        self.assertIsNot(app.state.access, create_app().state.access)
        self.assertIsNot(app, create_app())
