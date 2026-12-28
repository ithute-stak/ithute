import json
import secrets
import time
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from ithute_shared import ProductAccess, ProductSession


class AccessTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "sessions.json"
        self.token = "billing." + secrets.token_urlsafe(32)
        self.headers = {"Authorization": "Bearer " + self.token}
        self.row = {
            "token_sha256": sha256(self.token.encode()).hexdigest(),
            "tenant": "a", "subject": "member", "permissions": ["billing.read"],
            "product": "billing", "active": True, "expires_at": int(time.time()) + 120,
        }
        self.url = "/api/v1/billing/session"
        self.write(self.row)
        self.client = self.make_client()

    def write(self, *records):
        self.path.write_text(json.dumps(records))

    def make_client(self, verify=None):
        with patch.dict("os.environ", {"ITHUTE_BILLING_SESSIONS_FILE": str(self.path)}):
            access = ProductAccess("billing", verify)
        app = FastAPI()
        access.install(app)

        @app.get("/read/{tenant_id}")
        async def read(grant=Depends(access.require("billing.read"))):
            return grant.subject

        @app.get("/write/{tenant_id}")
        async def write(grant=Depends(access.require("billing.manage"))):
            return grant.subject

        return TestClient(app)

    def test_exact_product_tenant_and_permission(self):
        response = self.client.get(self.url, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertNotIn(self.token, response.text)
        self.assertNotIn("token_sha256", response.text)
        self.assertEqual(self.client.get("/read/a",headers=self.headers).json(), "member")
        for url in ("/read/b", "/write/a"):
            self.assertEqual(self.client.get(url,headers={**self.headers, "X-Tenant":"a","X-Role":"owner"}).status_code,403)

    def test_no_ambient_credentials(self):
        for headers in ({}, {"Cookie":"session="+self.token},
                        {"Authorization":"Bearer imail."+self.token},
                        [("Authorization","Bearer "+self.token)]*2):
            self.assertEqual(self.client.get(self.url,headers=headers).status_code,401)

    def test_revocation_and_expiry(self):
        for rows in [(),(self.row,self.row),({**self.row,"active":False},),({**self.row,"expires_at":int(time.time())},)]:
            self.write(*rows)
            self.assertEqual(self.client.get(self.url,headers=self.headers).status_code,401)

    def test_missing_or_misbound_store(self):
        self.write({**self.row,"product":"hosting"})
        self.assertEqual(self.client.get(self.url,headers=self.headers).status_code,503)
        self.path.unlink()
        self.assertEqual(self.client.get(self.url,headers=self.headers).status_code,503)

    def test_custom_provider_cannot_fall_back(self):
        async def wrong_product(token):
            return ProductSession("identity","member","a",frozenset(),self.row["expires_at"])

        async def unavailable(token):
            raise TimeoutError(token)

        for verify,status in [(wrong_product,401),(unavailable,503)]:
            response = self.make_client(verify).get(self.url,headers=self.headers)
            self.assertEqual(response.status_code,status)
            self.assertNotIn(self.token,response.text)
