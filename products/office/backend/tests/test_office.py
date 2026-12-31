import unittest

from ithute_office import create_app


class StandaloneTest(unittest.TestCase):
    def test_independent_app(self):
        app = create_app()
        self.assertEqual(app.title, "Office")
        self.assertFalse(app.routes)
        self.assertIsNot(app, create_app())


    def test_explicit_license_restricts_but_never_grants_documents(self):
        import asyncio
        import json
        from types import SimpleNamespace
        from fastapi import APIRouter, Depends

        actor = SimpleNamespace(tenant="fixture-a", subject="person",
                                permissions={"office.documents"})
        access = SimpleNamespace(authenticate=lambda: actor)
        owner_calls = []

        def owner(tenant, subject):
            owner_calls.append((tenant, subject))
            return "fixture@example.invalid", "synthetic-owner"

        def routes(prefix, resolve):
            router = APIRouter(prefix=prefix)

            @router.post("/probe")
            def probe(binding=Depends(resolve)):
                return {"owner": binding[1]}
            return router

        app = create_app(login=SimpleNamespace(install=lambda *_: access),
                         cloud=SimpleNamespace(routes=routes), owner=owner)
        async def request():
            messages = []

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                messages.append(message)

            await app({"type": "http", "http_version": "1.1", "scheme": "https",
                       "method": "POST", "path": "/api/v1/office/documents/probe",
                       "query_string": b"", "headers": []}, receive, send)
            start, body = messages
            return start["status"], dict(start["headers"]), json.loads(body["body"])

        def call():
            return asyncio.run(request())

        self.assertEqual(call()[0], 200)  # unconfigured compatibility
        access.licenses = SimpleNamespace(
            permits=lambda tenant, permission: tenant == "fixture-a" and
            permission == "office.documents")
        self.assertEqual(call()[0], 200)
        actor.tenant = "fixture-b"
        status, headers, body = call()
        self.assertEqual(status, 403)
        self.assertEqual(headers[b"cache-control"], b"no-store")
        self.assertEqual(body["detail"], "Feature unavailable")
        actor.tenant = "fixture-a"
        actor.permissions.clear()
        self.assertEqual(call()[0], 403)
        self.assertEqual(owner_calls, [("fixture-a", "person")] * 2)
