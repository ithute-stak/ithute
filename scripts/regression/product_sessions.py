"""Exercise every standalone session endpoint against every other product token."""

import os
import secrets
import sys
import time
import tomllib
import unittest
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
CATALOG = tomllib.loads((ROOT / "products/catalog.toml").read_text())["products"]
# These have dedicated tests for mailbox sessions, company grants and document owners.
NATIVE = {"imail", "office", "accounting"}
SCOPED = sorted(CATALOG.keys() - NATIVE)


class ProductSessions(unittest.TestCase):
    def test_matrix(self):
        paths = [str(ROOT / "shared/backend/src")] + [
            str(ROOT / "products" / product / "backend/src") for product in SCOPED
        ]
        with patch.object(sys, "path", paths + sys.path), patch.dict(os.environ, {}, clear=True):
            from ithute_shared import ProductSession

            tokens = {name: name + "." + secrets.token_urlsafe(32) for name in CATALOG}
            sessions = {
                token: ProductSession(name, "example", "tenant", frozenset(), int(time.time()) + 600)
                for name, token in tokens.items()
            }

            async def resolve(token):
                return sessions.get(token)

            for name in SCOPED:
                factory = import_module("ithute_" + name).create_app
                url = f"/api/v1/{name}/session"
                headers = {"Authorization": "Bearer " + tokens[name]}
                with TestClient(factory()) as disabled:
                    self.assertEqual(disabled.get(url, headers=headers).status_code, 401)
                with TestClient(factory(verify=resolve)) as client:
                    for source, token in tokens.items():
                        with self.subTest(product=name, source=source):
                            result = client.get(url, headers={"Authorization": "Bearer " + token})
                            self.assertEqual(result.status_code, 200 if source == name else 401)
                            self.assertNotIn(token, result.text)
                            if source == name:
                                self.assertEqual(result.json()["product"], name)
                    revoked = sessions.pop(tokens[name])
                    self.assertEqual(client.get(url, headers=headers).status_code, 401)
                    sessions[tokens[name]] = revoked


if __name__ == "__main__":
    unittest.main()
