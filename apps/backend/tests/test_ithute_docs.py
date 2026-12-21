import base64
import io
import os

from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from app.api.v1 import webmail
from app.services import ithute_docs as docs


def sample(**overrides):
    return dict(dict(kind="invoice", issued="2026-12-21", detail="2027-01-21",
                     company="Example", party="Customer", reference="A-1",
                     items=[dict(description="Licence", quantity=20, price="450"),
                            dict(description="Setup", quantity=20, price="150")]), **overrides)


@pytest.mark.skipif(not os.getenv("ITHUTE_JAVA_WORKER_URL"), reason="Run in Multi-Engine CI")
@pytest.mark.parametrize("kind,params,expected", [
    ("quotation", {}, "Quoted total  LSL 12,000.00"),
    ("invoice", dict(tax="10", items=[dict(description="Fee", price="0.05")]), "Amount due  LSL 0.06"),
    ("receipt", dict(detail="Cash"), "Amount received  LSL 12,000.00"),
    ("payslip", dict(detail="December", items=[dict(description="Salary", price="9000"),
                                              dict(description="Advance", deduction=True, price="1000")]),
     "Net pay  LSL 8,000.00"),
])
def test_worker_reconciles(kind, params, expected):
    result = docs.render(docs.Document(**sample(kind=kind, **params)), "test@example.org")
    assert result["summary"] == expected
    assert base64.b64decode(result["pdf_base64"]).startswith(b"%PDF-")


def test_delivery_access_and_pagination(monkeypatch):
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    url = "/webmail/business-documents/render"
    logo = io.BytesIO()
    Image.new("RGB", (20, 10)).save(logo, "PNG")
    body = sample(kind="delivery", detail="Maseru", logo=base64.b64encode(logo.getvalue()).decode(),
                  items=[dict(description="W"*100, quantity=2)]*50)
    assert client.post(url, json=body).status_code == 401
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("test@example.org", ""))
    response = client.post(url, json=body)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    data = response.json()
    assert data["filename"] == "DLV-A-1.pdf"
    assert data["summary"] == "Units delivered  100"
    assert base64.b64decode(data["pdf_base64"]).count(b"/Type /Page") > 2


@pytest.mark.parametrize("params", [
    dict(detail="2026-12-20"), dict(reference="../"), dict(tax="100.01"), dict(items=[]),
    dict(kind="delivery"), dict(items=[dict(description="Fee", price="0.005")]),
    dict(items=[dict(description="Fee", deduction=True)]), dict(company=" "),
])
def test_invalid_fields(params):
    with pytest.raises(ValidationError):
        docs.Document(**sample(**params))


def test_invalid_logo_and_mismatch(monkeypatch):
    with pytest.raises(ValueError):
        docs.logo_image("bm90YWxvZ28=")
    response = Mock()
    response.json.return_value = {}
    monkeypatch.setattr(docs.httpx, "post", Mock(return_value=response))
    with pytest.raises(RuntimeError):
        docs.totals(docs.Document(**sample()))
