"""Verify business API scope before reading a provider. Synthetic sessions only."""

from importlib import import_module
from pathlib import Path
import sys
from time import time
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from ithute_shared import ProductSession

ROOT = Path(__file__).resolve().parents[2]
READS = {
    "billing": ("summary", "billing.read"),
    "business_documents": ("documents", "documents.read"),
    "customer_operations": ("profile", "customer.read"),
    "developer": ("requests", "developer.read"),
    "domains": ("claims", "dns.read"),
    "hardware": ("equipment", "hardware.read"),
    "hosting": ("usage", "hosting.read"),
    "mail_operations": ("mailboxes", "mail.read"),
    "operations": ("servers", "operations.read"),
    "security": ("summary", "security.read"),
}


def exercise(product, resource, permission):
    tenant = str(uuid4())
    subject = str(uuid4())
    calls = []

    def provider(*args):
        calls.append(product)
        raise HTTPException(503, "Synthetic provider offline")

    async def verify(token):
        if token == "unknown":
            return None
        if token == "offline":
            raise OSError("Synthetic verifier offline")
        rights = {permission}
        if product == "hardware" and token != "nonowner":
            rights.add("platform.owner")
        return ProductSession(
            product if token != "other" else "unrelated",
            subject,
            tenant,
            frozenset() if token == "ungranted" else frozenset(rights),
            int(time()) + (-30 if token == "expired" else 60),
        )

    factory = import_module("ithute_" + product).create_app
    if product == "billing":
        app = factory(verify=verify, sessions=provider, meter=provider)
    elif product == "security":
        app = factory(verify=verify, monitor=provider)
    else:
        service = SimpleNamespace(
            sessions=provider, store=object(), workflows=lambda: object()
        )
        app = factory(verify=verify, service=service)
    root = f"/api/v1/{product}/tenants/"
    path = root + tenant + "/" + resource
    with TestClient(app) as client:
        for token, expected in [
            (None, 401),
            ("unknown", 401),
            ("expired", 401),
            ("other", 401),
            ("ungranted", 403),
            ("offline", 503),
        ]:
            response = client.get(
                path, headers={"Authorization": "Bearer " + token} if token else {}
            )
            assert response.status_code == expected, (
                product,
                token,
                response.status_code,
            )
        auth = {"Authorization": "Bearer scoped"}
        denied = client.get(root + str(uuid4()) + "/" + resource, headers=auth)
        assert denied.status_code == 403, (product, denied.status_code)
        if product == "hardware":
            assert (
                client.get(
                    path, headers={"Authorization": "Bearer nonowner"}
                ).status_code
                == 403
            )
        assert not calls, product
        valid = client.get(path, headers=auth)
        assert valid.status_code == 503 and calls == [product], (
            product,
            valid.status_code,
            calls,
        )
        assert client.get(f"/api/v1/{product}/session", headers=auth).status_code == 200
    print(product, "scope and provider isolation passed")


if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "products" / name / "backend" / "src") for name in READS]
    for product, (resource, permission) in READS.items():
        exercise(product, resource, permission)
