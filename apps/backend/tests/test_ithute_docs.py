import base64
import io
import os

from typing import get_args
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1 import webmail
from app.services import ithute_docs as docs


PNG = "iVBORw0KGgoAAAANSUhEUgAAABQAAAAKCAYAAAC0VX7mAAAAG0lEQVQoz2NkaGj4z0BFwERNw0YNHDVwsBgIAG2CAhO0v/HpAAAAAElFTkSuQmCC"
JPG = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/2wBDAQMDAwQDBAgEBAgQCwkLEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBD/wAARCAAUAAoDAREAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAn/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFgEBAQEAAAAAAAAAAAAAAAAAAAYJ/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8Anu1TQ4AAAAD/2Q=="


def read_pdf(encoded):
    from pypdf import PdfReader
    return PdfReader(io.BytesIO(base64.b64decode(encoded)))


def links(encoded):
    return [annotation.get_object()["/A"]["/URI"] for page in read_pdf(encoded).pages
            for annotation in page.get("/Annots", []) if annotation.get_object()["/Subtype"] == "/Link"]


@pytest.mark.parametrize("logo", [PNG, JPG])
def test_logo_embedded(logo):
    doc = docs.Document(**sample(kind="delivery", detail="Maseru", logo=logo,
                                items=[dict(description="Box")]))
    page = read_pdf(docs.render(doc, "sender@example.org")["pdf_base64"]).pages[0]
    assert any(obj.get_object()["/Subtype"] == "/Image" for obj in page["/Resources"]["/XObject"].values())
    assert "Delivery note" in page.extract_text()


def test_reject_oversized_and_animated_logo():
    raw = base64.b64decode(PNG)
    for bad in (raw[:16] + (2049).to_bytes(4, "big") + raw[20:], raw[:33] + b"acTL" + raw[33:], raw[:-3]):
        with pytest.raises(ValueError):
            docs.logo_image(base64.b64encode(bad).decode())


def test_report_repeats_headers_and_preserves_amounts():
    from decimal import Decimal
    from app.services.imail_reports import pdf
    report = pdf("Customer statement", "Test", [
        ("Activity", ["Customer", "Change"], [480, 180],
         [["Example", Decimal("12345.67")] for _ in range(85)])])
    pages = read_pdf(base64.b64encode(report)).pages
    assert len(pages) > 1
    texts = [page.extract_text() for page in pages]
    assert all("Change" in body for body in texts)
    assert sum(body.count("12,345.67") for body in texts) == 85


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
    body = sample(kind="delivery", detail="Maseru", logo=PNG,
                  items=[dict(description="W"*100, quantity=2)]*50)
    assert client.post(url, json=body).status_code == 401
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("test@example.org", ""))
    with monkeypatch.context() as guard:
        guard.setattr(webmail.imail_archive, "next_reference", Mock(side_effect=AssertionError))
        proof = client.post("/webmail/business-documents/draft", json={**body, "reference": ""})
        assert proof.status_code == 200
        assert "no-store" in proof.headers["cache-control"]
        assert proof.json()["number"] == "DRAFT"
        assert all("DRAFT" in p.extract_text() for p in read_pdf(proof.json()["pdf_base64"]).pages)
    response = client.post(url, json=body)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    data = response.json()
    assert data["filename"] == "DLV-A-1.pdf"
    assert data["summary"] == "Units delivered  100"
    assert len(read_pdf(data["pdf_base64"]).pages) > 2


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



def test_encrypted_archive_and_concurrent_updates(monkeypatch):
    from uuid import uuid4
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    store.archive.create(engine)
    store.ledger.create(engine)
    store.activity.create(engine)
    store.reviews.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    url = "/webmail/business-documents/archive"
    first, second = uuid4(), uuid4()
    current = [first]
    with Session(engine) as db:
        app.dependency_overrides[webmail.get_db] = lambda: db
        assert client.get(url, params={"category": "document"}).status_code == 401
        monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("a@example.org", ""))
        monkeypatch.setattr(store, "owner", lambda db, address: current[0])
        profile = dict(company="Private Organisation", accent="navy", currency="LSL",
                       letterhead=PNG, primary_color="#12485A", secondary_color="#992201")
        form = sample(kind="delivery", detail="Maseru", party="Private Recipient",
                      items=[dict(description="Equipment", quantity=7)])
        for category, data in [("profile", profile), ("document", form)]:
            saved = client.post(url, json={"data": data}).json()
            assert saved["revision"] == 1
            path = url + "/" + saved["id"]
            listing = client.get(url, params={"category": category})
            assert listing.json()["items"][0]["id"] == saved["id"]
            assert "no-store" in listing.headers["cache-control"]
            assert "payload" not in listing.text
            response = client.get(path)
            assert response.json()["data"]["company"] == data["company"]
            if category == "profile":
                assert store.employer_brand(db, first, data["company"])["letterhead"] == PNG
                assert store.employer_brand(db, second, data["company"]) == {}
                assert response.json()["data"]["primary_color"] == "#12485A"
            patch = {**saved, "data": {**data, "company": "Private Revision"}}
            current[0] = second
            assert client.get(path).status_code == 404
            assert client.get(url, params={"category": category}).json()["items"] == []
            assert client.post(url, json=patch).status_code == 409
            current[0] = first
            assert client.post(url, json=patch).json()["revision"] == 2
            assert client.post(url, json=patch).status_code == 409
            assert client.get(path).json()["data"]["company"] == "Private Revision"
        brand = "/webmail/business-documents/branding"
        assert client.get(brand).json()["profile"] is None
        original = client.get(path).json()
        assert client.post(brand, json={"id": saved["id"], "revision": 2}).status_code == 404
        layouts = dict(invoice="classic", quotation="luxury", delivery="legal", receipt="modern", payslip="minimal")
        for invalid in ({"invoice": "unknown"}, {"contract": "banner"}):
            assert client.post(url, json={"data": {**profile, "layouts": invalid}}).status_code == 422
        details = {kind: dict(footer=f"{kind} footer", signature=PNG, account=f"{kind}-001") for kind in layouts}
        for invalid in ({"letter": {}}, {"invoice": {"signature": "bm90YWxvZ28="}},
                        {"invoice": {"footer": "x"*181}}, {"invoice": {"account": "abc\n123"}}):
            assert client.post(url, json={"data": {**profile, "details_by_kind": invalid}}).status_code == 422
        first_profile = client.post(url, json={"data": {**profile, "logo": PNG, "layout": "banner",
            "details_by_kind": details,
            "layouts": layouts, "company": "Private Revision"}}).json()
        other = client.post(url, json={"data": {**profile, "company": "Other Business"}}).json()
        assert client.post(brand, json=first_profile).json()["active"]
        data = client.get(brand).json()["profile"]["data"]
        assert data["layouts"] == layouts and data["logo"] == data["letterhead"] == PNG
        for kind, layout in layouts.items():
            source = docs.Document(**sample(company="Private Revision")).model_copy(update={"kind": kind})
            copy = store.branded_copy(db, first, source)
            assert copy.print_details.account == kind + "-001"
            assert copy.print_details.footer == kind + " footer"
            assert copy.layout == layout and copy.logo == copy.letterhead == PNG
            assert copy.primary_color == profile["primary_color"] and copy.secondary_color == profile["secondary_color"]
        assert store.employer_brand(db, first, "Private Revision")["layout"] == "minimal"
        assert store.employer_brand(db, first, "Private Revision")["print_details"].account == "payslip-001"
        assert "layouts" not in store.employer_brand(db, first, "Private Revision")
        assert client.post(brand, json=other).json()["active"]
        assert client.get(brand).json()["profile"]["id"] == other["id"]
        assert "details_by_kind" not in client.get(brand).json()["profile"]["data"]
        assert "layouts" not in client.get(brand).json()["profile"]["data"]
        assert store.employer_brand(db, first, " PRIVATE revision ")["logo"] == PNG
        assert client.get(path).json() == original
        assert client.get(path, params={"as_template": True}).json()["data"]["logo"] == PNG
        assert sum(p["is_default"] for p in client.get(url, params={"category": "profile"}).json()["items"]) == 2
        current[0] = second
        assert client.get(brand).json()["profile"] is None
        assert client.post(brand, json=other).status_code == 404
        current[0] = first
        assert client.post(url, json={**other, "data": profile}).status_code == 409
        changed = client.post(url, json={**other, "data": {**profile, "company": "Other Business",
                                                           "primary_color": "#345678"}}).json()
        assert client.get(brand).json()["profile"]["data"]["primary_color"] == "#345678"
        assert client.post(brand, json=other).status_code == 409
        assert client.post(brand, json={**changed, "clear": True}).status_code == 200
        assert client.get(brand).json()["profile"] is None
        assert store.default_profile(db, first, "Private Revision")["data"].logo == PNG
        assert client.get(path).json() == original
        for row in db.execute(select(store.archive)):
            assert "Private" not in row.caption and "Private" not in row.payload



def test_business_ledger_directory_and_series(monkeypatch):
    from decimal import Decimal
    from uuid import uuid4
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.series, store.ledger, store.activity, store.reviews):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    first, second = uuid4(), uuid4()
    current = [first]
    root = "/webmail/business-documents"
    url, invoices = root + "/archive", root + "/invoices"
    with Session(engine) as db:
        app.dependency_overrides[webmail.get_db] = lambda: db
        assert client.get(invoices).status_code == 401
        monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("a@example.org", ""))
        monkeypatch.setattr(store, "owner", lambda db, address: current[0])
        delivery = sample(kind="delivery", reference="", detail="Maseru", items=[dict(description="Box")])
        for expected in ["000001", "000002"]:
            assert client.post(root + "/render", json=delivery).json()["number"] == "DLV-2026-" + expected
        for category in ["customer", "supplier", "product", "service"]:
            extra = dict(price="10.25", currency="LSL") if category in ("product", "service") else dict(contact="Maseru")
            item = dict(category=category, name="Example", **extra)
            key = client.post(url, json={"data": item}).json()["id"]
            assert client.get(url + "/" + key).json()["data"]["category"] == category
            assert len(client.get(url, params={"category": category}).json()["items"]) == 1
        monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000.00")})
        invoice = sample(issued="2000-01-01", detail="2000-01-31")
        entry = client.post(url, json={"track": True, "data": invoice}).json()
        assert client.post(url, json={"track": True, "data": invoice}).status_code == 409
        assert client.post(url, json={**entry, "data": invoice}).status_code == 409
        assert client.post(url, json={"track": True, "data": dict(invoice, currency="USD", reference="A-2")}).status_code == 200
        overview = client.get(invoices).json()
        assert overview["outstanding"] == {"LSL": "12000.00", "USD": "12000.00"}
        assert overview["items"][0]["status"] == "Overdue"
        pay = invoices + "/" + entry["id"] + "/payments"
        payment = dict(revision=1, amount="10.01", receipt="Private-Receipt")
        assert client.post(pay, json=payment).json()["balance"] == "11989.99"
        assert client.post(pay, json=dict(payment, receipt="R2")).status_code == 409
        assert client.post(pay, json=dict(payment, revision=2)).status_code == 409
        assert client.post(pay, json=dict(payment, revision=2, receipt="R2", amount="11990")).status_code == 422
        current[0] = second
        assert client.get(invoices).json()["items"] == []
        assert client.post(pay, json=payment).status_code == 404
        assert client.post(root + "/render", json=delivery).json()["number"] == "DLV-2026-000001"
        current[0] = first
        assert client.post(pay, json=dict(payment, revision=2, receipt="R2", amount="11989.99")).json()["balance"] == "0.00"
        assert client.get(invoices).json()["items"][-1]["status"] == "Paid"
        assert "Private-Receipt" not in db.scalar(select(store.ledger.c.payload))

        from datetime import date
        reverse = invoices + "/" + entry["id"] + "/reversals"
        undo = dict(revision=3, original="R2", reason="Wrong receipt")
        assert client.post(reverse, json=undo).json()["balance"] == "11989.99"
        assert client.post(reverse, json=dict(undo, revision=4)).status_code == 409
        credit = dict(kind="credit", revision=4, receipt="CN-1", amount="89.99", reason="Returned items")
        assert client.post(pay, json=credit).json()["balance"] == "11900.00"
        credit_url = invoices + "/" + entry["id"] + "/credits/3"
        assert base64.b64decode(client.get(credit_url).json()["content"]).startswith(b"%PDF-")
        today = store.local_today()
        selection = dict(month=today.isoformat(), customer="invoice:" + entry["id"])
        report = client.post(root + "/reports", json=selection).json()
        assert report["totals"]["LSL"]["Closing"] == "11900.00"
        assert report["totals"]["LSL"]["91+"] == "11900.00"
        assert report["totals"]["LSL"]["Credits"] == "89.99"
        assert report["totals"]["LSL"]["Reversed"] == "11989.99"
        current[0] = second
        assert client.get(credit_url).status_code == 404
        assert client.post(root + "/reports", json=selection).json()["totals"] == {}
        assert client.post(reverse, json=undo).status_code == 404
        current[0] = first
        repeat = invoices + "/" + entry["id"] + "/repeat"
        monkeypatch.setattr(store, "local_today", lambda: date(2000, 1, 31))
        assert client.post(repeat, json=dict(action="start", revision=5)).json()["next_issue"] == "2000-02-01"
        assert client.post(repeat, json=dict(action="generate", revision=6)).status_code == 409
        monkeypatch.setattr(store, "local_today", lambda: date(2000, 2, 1))
        assert client.post(repeat, json=dict(action="generate", revision=6)).json()["next_issue"] == "2000-03-01"
        assert client.post(repeat, json=dict(action="generate", revision=6)).status_code == 409
        assert client.post(repeat, json=dict(action="stop", revision=7)).json()["next_issue"] is None
        assert client.post(repeat, json=dict(action="start", revision=8)).json()["next_issue"] == "2000-03-01"
        documents = client.get(url, params={"category": "document"}).json()["items"]
        draft = client.get(url + "/" + documents[0]["id"]).json()
        assert not draft["tracked"] and draft["data"]["detail"] == "2000-03-02"
        assert len(client.get(invoices).json()["items"]) == 2


def test_month_end_and_statement_exports(monkeypatch):
    from datetime import date
    from openpyxl import load_workbook
    from app.services import imail_reports as reports
    from app.services import imail_archive as store
    assert store.following_month(date(2024, 1, 31), 31) == date(2024, 2, 29)
    assert store.following_month(date(2024, 2, 29), 31) == date(2024, 3, 31)
    from uuid import uuid4
    data = dict(id=uuid4(), customer_id=str(uuid4()), issued="2026-01-01", due="2026-01-29", party="=Example", reference="INV-1",
                total="100.00", currency="LSL", payments=[
                    dict(recorded="2026-01-31T23:00:00+00:00", amount="25.50", receipt="R1"),
                    dict(recorded="2026-03-01T00:00:00+00:00", amount="10.00", receipt="R2")])
    monkeypatch.setattr(store, "dashboard", lambda *_: {"items": [data, dict(data, customer_id=str(uuid4()))]})
    monkeypatch.setattr(store, "local_today", lambda: date(2026, 3, 2))
    def run(fmt):
        return reports.generate(None, None, reports.Selection(month="2026-02-01", customer="customer:" + data["customer_id"], output=fmt))

    row = run("screen")["totals"]["LSL"]
    assert row["Opening"] == "100.00" and row["Closing"] == row["1–30"] == "74.50"
    assert base64.b64decode(run("pdf")["content"]).startswith(b"%PDF-")
    workbook = load_workbook(io.BytesIO(base64.b64decode(run("xlsx")["content"])))
    assert workbook["Activity"]["C4"].data_type == "s"
    assert workbook["Activity"]["G4"].value == -25.50


def test_staff_review_scope_and_version(monkeypatch):
    from decimal import Decimal
    from uuid import uuid4
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.ledger, store.activity, store.reviews):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    tenant, owner, reviewer, other = uuid4(), uuid4(), uuid4(), uuid4()
    current = [owner]
    root = "/webmail/business-documents"
    archive = root + "/archive"
    with Session(engine) as db:
        db.execute(text("CREATE TABLE mailboxes (id CHAR(32), tenant_id CHAR(32), address TEXT, status TEXT)"))
        for actor, address in [(owner, "owner"), (reviewer, "staff"), (other, "outside")]:
            db.execute(text("INSERT INTO mailboxes VALUES (:id, :tenant, :address, 'active')"),
                       dict(id=actor.hex, tenant=(tenant if actor != other else uuid4()).hex,
                            address=address+"@example.org"))
        db.commit()
        app.dependency_overrides[webmail.get_db] = lambda: db
        monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("a@example.org", ""))
        monkeypatch.setattr(store, "owner", lambda db, address: current[0])
        monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000")})
        customer = client.post(archive, json={"data": dict(category="customer", name="Customer",
                               phone="123", address="Maseru")}).json()
        form = sample(customer_id=customer["id"], payment_url="https://portal.pay.ithute.co.ls/p/p_abc123456789xyz")
        entry = client.post(archive, json={"data": form}).json()
        assert client.get(archive, params=dict(category="document", kind="invoice", search="a-1")).json()["items"]
        assert not client.get(archive, params=dict(category="document", kind="receipt")).json()["items"]
        review = root + "/reviews/" + entry["id"]
        def assign(address, revision=1):
            return client.post(review + "/assign", json=dict(reviewer=address+"@example.org", revision=revision))

        assert assign("outside").status_code == assign("owner").status_code == 422
        assert assign("staff").status_code == 200
        assert client.post(archive, json=dict(entry, data=form, track=True)).status_code == 409
        decision = dict(revision=1, status="approved")
        assert client.post(review + "/decision", json=decision).status_code == 404
        current[0] = other
        assert not client.get(root + "/reviews").json()["items"]
        assert client.get(review + "/preview?revision=1").status_code == 404
        assert client.post(archive, json={"data": form}).status_code == 422
        current[0] = reviewer
        assert client.get(archive + "/" + entry["id"]).status_code == 404
        assert client.get(root + "/reviews").json()["items"][0]["assigned"]
        current[0] = owner
        entry = client.post(archive, json=dict(entry, data=form)).json()
        current[0] = reviewer
        assert client.post(review + "/decision", json=decision).status_code == 404
        current[0] = owner
        assert assign("staff", 2).status_code == 200
        current[0] = reviewer
        assert client.post(review + "/decision", json=dict(decision, revision=2)).status_code == 200
        current[0] = owner
        assert client.post(archive, json=dict(entry, data=dict(form, notes="Changed"), track=True)).status_code == 409
        assert client.post(archive, json=dict(entry, data=form, track=True)).status_code == 200
        events = client.get(root + "/activity").json()["items"]
        assert any(e["actor"] == str(reviewer) and e["action"] == "Review approved" for e in events)
        assert not any("payment_url" in e for e in events)


def test_invoice_payment_link_is_restricted(monkeypatch):
    from decimal import Decimal
    monkeypatch.setattr(docs, "totals", lambda doc: dict(total=Decimal("12000"), gross=Decimal("12000"), tax=Decimal(0)))
    url = "https://portal.pay.ithute.co.ls/p/p_abc123456789xyz"
    result = docs.render(docs.Document(**sample(payment_url=url)), "a@example.org")
    assert links(result["pdf_base64"]) == [url]
    for bad in [url+"?next=x", url.replace(".ls/", ".ls.example.com/"), url.replace("https:", "http:")]:
        with pytest.raises(ValidationError):
            docs.Document(**sample(payment_url=bad))



def test_ipay_merchant_binding_and_hosted_collection(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from uuid import UUID, uuid4
    from decimal import Decimal
    import httpx
    from sqlalchemy import create_engine, text, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store, imail_ipay as gateway

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.ledger, store.reviews, store.activity, gateway.jobs):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    owner, outsider = uuid4(), uuid4()
    acting = [owner]
    monkeypatch.delenv("IMAIL_IPAY_ENABLED", raising=False)
    assert not gateway.available(owner)
    cfg = dict(merchant="sample", application="sample-app", key="fixture")
    monkeypatch.setattr(gateway, "binding", lambda _: cfg)
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda req, token: ("a@example.org", ""))
    monkeypatch.setattr(store, "owner", lambda db, address: acting[0])
    monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000")})
    monkeypatch.setattr(docs, "totals", lambda doc: dict(total=Decimal("12000"), gross=Decimal("12000"), tax=Decimal("0")))
    calls = []
    checkout = {}
    payment = {}
    checkout_url = "https://portal.pay.ithute.co.ls/pay/chk_abcdefghijklmnop"

    def fake(cfg, path, payload=None, key=None):
        if payload:
            calls.append(key)
            if len(calls) == 1:
                raise httpx.ReadTimeout("simulated lost reply")
            checkout.update(session="cs_abcdefghijklmnop", merchant="sample", application="sample-app",
                environment="live", reference=key, status="open", currency="LSL", amount="12000.00",
                payment=None, expires_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
            return dict(payload, public_id=checkout["session"], checkout_url=checkout_url)
        assert path == gateway.ROOT + "/" + checkout["session"] + "/collection"
        return checkout

    monkeypatch.setattr(gateway, "request", fake)
    with Session(engine) as db:
        db.execute(text("CREATE TABLE mailboxes (id CHAR(32), address TEXT, status TEXT)"))
        db.execute(text("INSERT INTO mailboxes VALUES (:id, 'a@example.org', 'active')"), {"id": owner.hex})
        db.commit()
        app.dependency_overrides[webmail.get_db] = lambda: db
        prefix = "/webmail/business-documents"
        entry = client.post(prefix + "/archive", json=dict(track=True, data=sample())).json()
        url = prefix + "/invoices/" + entry["id"]
        invoice = UUID(entry["id"])

        def item():
            return client.get(prefix + "/invoices").json()["items"][0]

        def command(action):
            return client.post(url + "/ipay", json=dict(action=action, revision=item()["revision"]))

        assert command("create").json()["status"] == "unavailable"
        assert command("create").status_code == 409
        assert command("check").json()["status"] == "open"
        assert len(calls) == 2 and calls[0] == calls[1]
        assert item()["ipay"]["url"] == checkout_url
        assert links(client.get(url + "/ipay/invoice").json()["content"]) == [checkout_url]
        assert client.post(url + "/payments", json=dict(amount="10", receipt="R", revision=item()["revision"])).status_code == 409
        acting[0] = outsider
        assert client.post(url + "/ipay", json=dict(action="check", revision=3)).status_code == 404
        assert client.get(url + "/ipay/invoice").status_code == 404
        acting[0] = owner
        assert client.get(url + "/ipay/receipt").status_code == 409
        checkout["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        assert command("check").json()["status"] == "expired"
        assert command("retry").json()["status"] == "open"
        assert calls[-1] != calls[0]
        payment.update(status="unknown", provider="mpesa", reference=calls[-1], currency="LSL",
                       id="pi_abcdefghijklmnop", amount="12000.00")
        checkout.update(payment=payment, status="processing")
        assert command("check").json()["status"] == "pending"
        assert command("retry").status_code == 409
        payment.update(status="succeeded", amount="12001")
        assert command("check").json()["status"] == "review"
        payment["amount"] = "12000.00"
        checkout["merchant"] = "wrong"
        assert command("check").json()["status"] == "review"
        checkout["merchant"] = "sample"
        checkout["environment"] = "test"
        assert command("check").json()["status"] == "review"
        assert item()["balance"] == "12000.00"
        checkout["environment"] = "live"
        monkeypatch.setattr(gateway, "SessionLocal", lambda: Session(engine))
        db.execute(gateway.jobs.update().values(due=datetime.now(timezone.utc) - timedelta(minutes=1)))
        db.commit()
        gateway.tick()
        gateway.tick()
        assert item()["balance"] == "0.00"
        assert len(item()["payments"]) == 1
        assert gateway.reconcile(db, owner, invoice, cfg)["status"] == "paid"
        assert command("retry").status_code == 409
        assert db.scalar(select(gateway.jobs.c.settlement)) == payment["id"]
        assert base64.b64decode(client.get(url + "/ipay/receipt").json()["content"]).startswith(b"%PDF-")
        assert "candidate" not in item()["ipay"]
        assert "fixture" not in str(item())


def test_ipay_failed_checkout_requires_terminal_agreement(monkeypatch):
    from app.services import imail_ipay as gateway
    attempt = dict(session="cs_demo", merchant="m", application="a", reference="IM-ref", amount="50.00")
    row = dict(attempt, currency="LSL", environment="live", status="processing",
               payment=dict(provider="mpesa", id="pi_abcdefghijklmnop", status="failed",
                            currency="LSL", amount="50", reference="IM-ref"))
    monkeypatch.setattr(gateway, "request", lambda *_: row)
    assert gateway.examine(attempt, attempt) == "pending"
    row["status"] = "failed"
    assert gateway.examine(attempt, attempt) == "failed"


@pytest.mark.parametrize("layout", get_args(docs.Layout))
def test_layout_pagination_and_branding(layout):
    doc = docs.Document(**sample(kind="delivery", layout=layout, detail="Maseru", logo=PNG,
                                 company="Maseru Studio", items=[dict(description="Package")]*50))
    result = docs.render(doc, "staff@example.org")
    pages = read_pdf(result["pdf_base64"]).pages
    assert len(pages) > 1
    text = [page.extract_text() for page in pages]
    assert all("Maseru Studio" in body and "Delivery note" in body for body in text)
    assert sum(body.count("Package") for body in text) == 50
    assert result["summary"] == "Units delivered  50"


def test_invoice_branding_and_order(monkeypatch):
    worker = Mock()
    worker.json.return_value = dict(gross="12000.00", deductions="0.00", tax="0.00", total="12000.00")
    monkeypatch.setattr(docs.httpx, "post", Mock(return_value=worker))
    doc = docs.Document(**sample(layout="luxury", registration="REG-12", vat_number="VAT-27",
                                ship_to="Maseru", purchase_order="PO-14", payment_terms="Within 30 days",
                                signatory="Sales office", closing="Thank you"))
    result = docs.render(doc, "staff@example.org")
    page = read_pdf(result["pdf_base64"]).pages[0].extract_text()
    assert "DRAFT" not in page
    for value in ("REG-12", "VAT-27", "Maseru", "PO-14", "Within 30 days", "Sales office", "Thank you"):
        assert value in page


def test_invoice_email_tracks_once_on_success(monkeypatch):
    from decimal import Decimal
    from uuid import uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.series, store.ledger, store.activity, store.reviews):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    mailbox = uuid4()
    sender = "staff@example.org"
    from datetime import date
    monkeypatch.setattr(store, "owner", lambda *a: mailbox)
    monkeypatch.setattr(store, "local_today", lambda: date(2027, 1, 21))
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda *a: (sender, ""))
    monkeypatch.setattr(webmail, "prepare_first_contact", lambda *a, **kw: (Mock(id=mailbox), Mock(public_dict=lambda: {})))
    monkeypatch.setattr(webmail, "decorate_first_contact_text", lambda text, plan: text)
    monkeypatch.setattr(webmail, "decorate_first_contact_html", lambda html, plan: html)
    monkeypatch.setattr(webmail, "record_successful_send", Mock())
    monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000.00")})
    monkeypatch.setattr(docs, "totals", lambda doc: dict(total=Decimal("12000.00"),
                        gross=Decimal("12000.00"), tax=Decimal("0.00"), deductions=Decimal("0.00")))
    smtp = Mock(return_value={"sent": True})
    monkeypatch.setattr(webmail, "send_rich_message", smtp)
    with Session(engine) as db:
        app.dependency_overrides[webmail.get_db] = lambda: db

        url = "/webmail/business-documents/render"

        def attachment(query=None, **params):
            rendered = client.post(url, params=query, json=sample(**params)).json()
            return dict(filename=rendered["filename"], content_b64=rendered["pdf_base64"],
                        content_type="application/pdf", invoice_ticket=rendered["invoice_ticket"])

        def send(*files):
            return client.post("/webmail/send-rich", json={"to": ["buyer@example.org"], "attachments": list(files)})

        query = {"draft_key": "a" * 32}
        pdf = attachment(query)
        assert attachment(query)["invoice_ticket"]
        drafts = store.listing(db, mailbox, "document", 0)["items"]
        assert len(drafts) == 1 and drafts[0]["status"] == "Draft"
        assert drafts[0]["revision"] == 1
        edit = {"invoice_id": str(drafts[0]["id"]), "invoice_revision": 1}
        pdf = attachment(edit, notes="Updated")
        assert client.post(url, params=edit, json=sample(notes="Stale")).status_code == 409
        assert not store.dashboard(db, mailbox)["items"]
        assert send(dict(pdf, content_b64="YWJj")).status_code == 412
        assert send(dict(pdf, invoice_ticket="invalid")).status_code == 412
        smtp.assert_not_called()
        smtp.side_effect = webmail.WebmailError("Unable to send rich message")
        assert send(pdf).status_code >= 400
        smtp.side_effect = None
        assert store.listing(db, mailbox, "document", 0)["items"][0]["status"] == "Draft"
        assert not store.dashboard(db, mailbox)["items"]
        assert send().status_code == 202
        assert not store.dashboard(db, mailbox)["items"]
        result = send(pdf)
        assert result.status_code == 202
        assert "invoice_ticket" not in smtp.call_args.args[9][0]
        from uuid import UUID
        entry = UUID(result.json()["tracked_invoices"][0]["id"])
        assert entry == drafts[0]["id"]
        assert store.read(db, mailbox, entry)["tracked"]
        assert store.listing(db, mailbox, "document", 0)["items"][0]["status"] == "Sent"
        assert store.dashboard(db, mailbox)["items"][0]["status"] == "Sent"
        assert store.dashboard(db, mailbox)["outstanding"] == {"LSL": "12000.00"}
        store.record(db, mailbox, entry, store.Payment(revision=1, amount="100.00", receipt="R1"))
        assert send(pdf).status_code == 202
        assert store.dashboard(db, mailbox)["outstanding"] == {"LSL": "11900.00"}
        assert len(store.listing(db, mailbox, "document", 0)["items"]) == 1
        assert store.listing(db, mailbox, "document", 0)["items"][0]["status"] == "Partially paid"
        monkeypatch.setattr(store, "local_today", lambda: date(2027, 1, 22))
        assert store.dashboard(db, mailbox)["items"][0]["status"] == "Overdue"
        assert store.listing(db, mailbox, "document", 0)["items"][0]["status"] == "Overdue"
        assert client.post(url, params=edit, json=sample(party="Other")).status_code == 409
        saved = store.save(db, mailbox, store.Save(data=docs.Document(**sample(reference="INV-2"))))
        second = dict(attachment({"invoice_id": str(saved["id"]), "invoice_revision": 1}, reference="INV-2"), invoice_id=str(saved["id"]), invoice_revision=1)
        assert send(second).status_code == 202
        assert store.read(db, mailbox, saved["id"])["tracked"]
        assert len(store.listing(db, mailbox, "document", 0)["items"]) == 2
        assert store.dashboard(db, mailbox)["outstanding"] == {"LSL": "23900.00"}
        store.record(db, mailbox, entry, store.Payment(revision=2, amount="11900.00", receipt="R2"))
        assert store.listing(db, mailbox, "document", 0, search="A-1")["items"][0]["status"] == "Paid"
        assert store.dashboard(db, mailbox)["items"][-1]["status"] == "Paid"


def test_invoice_tracking_survives_mime_draft():
    from email.message import EmailMessage
    from app.services.webmail import _draft_invoice_metadata, _editable_draft

    msg = EmailMessage()
    msg["Message-ID"] = "<invoice@example.org>"
    msg.set_content("Invoice attached")
    msg.add_attachment(b"%PDF-test", maintype="application", subtype="pdf", filename="invoice.pdf")
    meta = dict(invoice_ticket="A" * 1500, invoice_id="doc", invoice_revision=3)
    _draft_invoice_metadata(msg.get_payload()[-1], meta)
    restored = _editable_draft(msg.as_bytes(), "<invoice@example.org>")["attachments"][0]
    assert all(restored[k] == value for k, value in meta.items())


def test_scheduled_invoice_commits_only_after_delivery(monkeypatch):
    from contextlib import nullcontext
    from decimal import Decimal
    from types import SimpleNamespace
    from uuid import uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.services import imail_archive as store, scheduled_mail as jobs

    engine = create_engine("sqlite://")
    for table in (store.archive, store.ledger, store.activity, store.reviews):
        table.create(engine)
    sender = SimpleNamespace(id=uuid4(), address="a@example.org", status=jobs.MailboxStatus.active)
    doc = docs.Document(**sample())
    token = store.invoice_ticket(sender.address, doc, "YWJj")
    row = SimpleNamespace(status="sending", mailbox_id=sender.id, connected_account_id=None,
                          auth_secret_encrypted="secret", subject="Invoice", body_text="", body_html="",
                          request_read_receipt=False, to_json=["b@example.org"], cc_json=[], bcc_json=[],
                          attachments_json=[dict(content_b64="YWJj", invoice_ticket=token)])
    monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000.00")})
    monkeypatch.setattr(jobs, "decrypt_secret", lambda token: "test")
    smtp = Mock(return_value={"sent": False})
    monkeypatch.setattr(jobs, "send_rich_message", smtp)
    with Session(engine) as db:
        monkeypatch.setattr(jobs, "SessionLocal", lambda: nullcontext(db))
        monkeypatch.setattr(db, "get", lambda model, key: row if model is jobs.ScheduledMail else sender)
        jobs._deliver(str(uuid4()))
        assert row.status == "failed"
        assert store.dashboard(db, sender.id)["items"] == []
        row.status, row.auth_secret_encrypted = "sending", "secret"
        smtp.return_value = {"sent": True}
        jobs._deliver(str(uuid4()))
        assert row.status == "sent"
        assert store.dashboard(db, sender.id)["outstanding"] == {"LSL": "12000.00"}
        assert smtp.call_args.kwargs["attachments"] == [dict(content_b64="YWJj")]


def test_automatic_receipts_and_retries(monkeypatch):
    from decimal import Decimal
    from uuid import uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.ledger, store.reviews, store.series, store.activity):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    mailbox = uuid4()
    current = [mailbox]
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda *args: ("staff@example.org", "test"))
    monkeypatch.setattr(store, "owner", lambda *args: current[0])
    monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000.00")})
    monkeypatch.setattr(webmail, "prepare_first_contact", lambda *a, **kw: (Mock(), Mock()))
    monkeypatch.setattr(webmail, "decorate_first_contact_text", lambda text, plan: text)
    monkeypatch.setattr(webmail, "decorate_first_contact_html", lambda html, plan: html)
    monkeypatch.setattr(webmail, "record_successful_send", Mock())
    smtp = Mock(return_value={"sent": True})
    monkeypatch.setattr(webmail, "send_rich_message", smtp)
    with Session(engine) as db:
        app.dependency_overrides[webmail.get_db] = lambda: db

        def customer(contact, previous=None):
            return store.save(db, mailbox, store.Save(**(previous or {}), data=store.DirectoryEntry(
                category="customer", name="Customer", contact=contact)))

        contact = customer("accounts@example.org")
        receipt_profile = store.save(db, mailbox, store.Save(data=store.Profile(company="Example",
            accent="navy", currency="LSL", layouts={"receipt": "legal"},
            details_by_kind={"receipt": {"account": "Receipt-only", "footer": "Customer copy"}})))
        store.choose_brand(db, mailbox, store.BrandChoice(**receipt_profile))
        invoice = docs.Document(**sample(customer_id=contact["id"], layout="emerald",
            print_details={"account": "Invoice-only"}))
        saved = store.save(db, mailbox, store.Save(track=True, data=invoice))
        path = f"/webmail/business-documents/invoices/{saved['id']}"
        pay = path + "/payments"
        first = dict(revision=1, receipt="BANK-1", amount="1500")
        result = client.post(pay, json=first).json()
        assert store.receipt_entry(db, mailbox, saved["id"], 0)[-1]["receipt_layout"] == "legal"
        assert result["balance"] == "10500.00"
        assert result["receipt_status"] == "sent"
        assert smtp.call_args.args[2] == ["accounts@example.org"]
        file = smtp.call_args.kwargs["attachments"][0]
        assert file["content_type"] == "application/pdf"
        page = read_pdf(file["content_b64"]).pages[0].extract_text()
        assert "Invoice-only" not in page and "Receipt-only" in page and "Customer copy" in page
        assert "receipt_details" not in str(store.dashboard(db, mailbox))
        for value in ("BANK-1", "A-1", "1,500.00", "10,500.00", result["receipt_number"]):
            assert value in page
        assert client.post(pay, json=first).status_code == 409
        assert client.post(path + "/receipts/0/email?attempt=1").status_code == 409
        assert smtp.call_count == 1
        smtp.side_effect = webmail.WebmailError("SMTP unavailable")
        second = dict(revision=2, receipt="BANK-2", amount="500")
        result2 = client.post(pay, json=second).json()
        assert result2["balance"] == "10000.00" and result2["receipt_status"] == "unconfirmed"
        assert result2["receipt_number"] != result["receipt_number"]
        smtp.side_effect = None
        retry = path + "/receipts/1/email?attempt=1"
        assert client.post(retry).json()["receipt_status"] == "sent"
        assert client.post(retry).status_code == 409
        assert smtp.call_count == 3
        assert store.dashboard(db, mailbox)["outstanding"] == {"LSL": "10000.00"}
        contact = customer("55512345", contact)
        third = dict(revision=3, receipt="BANK-3", amount="10000")
        final = client.post(pay, json=third).json()
        assert final["receipt_status"] == "no_email" and final["balance"] == "0.00"
        assert smtp.call_count == 3
        customer("new@example.org", contact)
        assert client.post(path + "/receipts/2/email?attempt=1").json()["receipt_status"] == "sent"
        assert smtp.call_args.args[2] == ["new@example.org"]
        assert "0.00" in smtp.call_args.args[6]
        original = client.get(path + "/receipts/0").json()
        assert "10,500.00" in read_pdf(original["content"]).pages[0].extract_text()
        current[0] = uuid4()
        assert client.get(path + "/receipts/0").status_code == 404
        assert client.post(retry).status_code == 404
        current[0] = mailbox
        assert client.post(path + "/reversals", json=dict(
            revision=4, original="BANK-3", reason="Correction")).status_code == 200
        assert client.get(path + "/receipts/2").status_code == 409
        assert client.post(pay, json=dict(revision=5, kind="credit", receipt="C1",
                                          amount="10", reason="Discount")).status_code == 200
        assert smtp.call_count == 4


def test_reminder_schedule_and_existing_invoices():
    from datetime import date, datetime, timedelta
    from app.services import imail_archive as store, imail_reminders as reminders

    start = date(2030, 1, 10)
    now = datetime(2030, 1, 10, 9, tzinfo=store.LOCAL)
    invoice = dict(customer_id="customer", total="100", payments=[], due="2030-01-13")
    candidate = reminders._candidate
    assert candidate(invoice, now, None) is None
    assert candidate(invoice, now - timedelta(minutes=1), start) is None
    assert candidate(invoice, now, start) == "before"
    assert candidate(dict(invoice, due="2030-01-14"), now, start) is None
    assert candidate(invoice, now + timedelta(days=3), start) is None
    assert candidate(invoice, now + timedelta(days=4), start) == "overdue"
    assert candidate(dict(invoice, payments=[dict(amount="100")]), now, start) is None
    assert candidate(dict(invoice, reminders_enabled=False), now, start) is None
    assert candidate(dict(invoice, customer_id=None), now, start) is None
    assert candidate(dict(invoice, ipay={"status": "review"}), now, start) is None
    assert candidate(dict(invoice, tracked_at="2030-01-10T09:05:00+02:00"),
                     now + timedelta(hours=1), start) is None
    old = dict(invoice, due="2030-01-09")
    assert candidate(old, now, start) is None
    assert candidate(dict(old, reminders_enabled=True), now, start) == "overdue"
    today = dict(invoice, due=start.isoformat())
    assert candidate(today, now, start) is None
    assert candidate(today, now + timedelta(days=1), start) == "overdue"


def test_automatic_reminder_delivery_and_balance(monkeypatch):
    from datetime import date, datetime, timedelta
    from decimal import Decimal
    from types import SimpleNamespace
    from uuid import uuid4
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.services import imail_archive as store, imail_reminders as reminders

    engine = create_engine("sqlite://")
    for table in (store.archive, store.ledger, store.reviews, store.activity):
        table.create(engine)
    mailbox = SimpleNamespace(id=uuid4(), address="office@example.org", tenant_id=uuid4(),
                              status=store.MailboxStatus.active)
    def session():
        db = Session(engine)
        db.get = lambda model, key: mailbox if key == mailbox.id else None
        return db

    start = date(2030, 1, 10)
    now = datetime(2030, 1, 10, 9, tzinfo=store.LOCAL)
    monkeypatch.setenv("IMAIL_REMINDERS_START", start.isoformat())
    monkeypatch.setattr(reminders, "SessionLocal", session)
    monkeypatch.setattr(store, "totals", lambda doc: {"total": Decimal("12000")})
    smtp = Mock(return_value=SimpleNamespace(status="queued"))
    monkeypatch.setattr(reminders.transactional_mail, "send_message", smtp)
    def scan(day):
        return reminders.process_reminders(start, lambda: now + timedelta(days=day))

    with session() as db:
        def customer(contact, previous=None):
            return store.save(db, mailbox.id, store.Save(**(previous or {}), data=store.DirectoryEntry(
                category="customer", name="Customer", contact=contact)))
        customer_row = customer("55512345")
        def invoice(reference):
            doc = docs.Document(**sample(reference=reference, detail="2030-01-13", customer_id=customer_row["id"]))
            return store.save(db, mailbox.id, store.Save(data=doc, track=True))["id"]
        key = invoice("REM-1")
        assert scan(0) == 0
        smtp.assert_not_called()
        customer_row = customer("accounts@example.org", customer_row)
        assert scan(0) == 1
        assert scan(0) == scan(1) == scan(3) == 0
        assert smtp.call_count == 1
        assert smtp.call_args.kwargs["recipients"] == ["accounts@example.org"]
        assert smtp.call_args.kwargs["tenant_id"] == mailbox.tenant_id
        assert "12,000.00" in smtp.call_args.kwargs["text_body"]
        store.record(db, mailbox.id, key, store.Payment(
            kind="credit", receipt="CN", amount="125.50", revision=1, reason="Discount"))
        customer_row = customer("updated@example.org", customer_row)
        assert scan(4) == 1
        assert scan(5) == 0
        assert smtp.call_args.kwargs["recipients"] == ["updated@example.org"]
        assert "11,874.50" in smtp.call_args.kwargs["text_body"]
        assert "Overdue" in smtp.call_args.kwargs["subject"]
        row = store.dashboard(db, mailbox.id)["items"][0]
        assert row["revision"] == 2
        assert row["reminders"]["before"]["status"] == row["reminders"]["overdue"]["status"] == "submitted"
        failed = invoice("REM-2")
        reminders.configure(db, mailbox.id, failed, reminders.Preference(enabled=False, revision=1))
        assert scan(4) == 0
        reminders.configure(db, mailbox.id, failed, reminders.Preference(enabled=True, revision=2))
        smtp.side_effect = RuntimeError("transport interrupted")
        assert scan(4) == scan(5) == 0
        assert smtp.call_count == 3
        status = next(i for i in store.dashboard(db, mailbox.id)["items"] if i["id"] == failed)
        assert status["reminders"]["overdue"]["status"] == "unconfirmed"


def test_monthly_employee_payslips(monkeypatch):
    from datetime import datetime
    from uuid import uuid4, UUID
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.series, store.ledger, store.activity, store.reviews):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    # This synthetic mailbox yields an employee UUID containing the salary's digits.
    box, other = UUID("00000000-0000-0000-0000-000000003968"), uuid4()
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda *a: ("staff@example.org", ""))
    monkeypatch.setattr(store, "owner", lambda *a: box)
    smtp = Mock(side_effect=AssertionError)
    monkeypatch.setattr(webmail, "send_rich_message", smtp)
    archive = "/webmail/business-documents/archive"
    monthly = "/webmail/business-documents/payslips"
    employee = dict(category="employee", number="E-1", company="Example", name="Employee One",
                    email="employee@example.org", position="Manager", salary="6000.00")
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[webmail.get_db] = session
    profile = client.post(archive, json=dict(data=employee)).json()
    assert client.post(archive, json=dict(data=dict(employee, number="e-1"))).status_code == 409
    assert client.post(archive, json=dict(data=dict(employee, email="bad", number="E2"))).status_code == 422
    listing = client.get(archive, params=dict(category="employee"))
    assert listing.status_code == 200
    # The full serialized response may contain salary digits in an opaque ID.
    # Require the exact public metadata shape and values instead: no salary,
    # payload, email, position or other employee fields can enter the listing.
    listed = listing.json()
    assert set(listed) == {"more", "items"} and listed["more"] is False
    (row,) = listed["items"]
    assert set(row) == {"id", "revision", "updated", "caption"}
    assert row["id"] == profile["id"] == "0298f011-e6b7-5be2-bc43-b88d6000179e"
    assert row["revision"] == 1 and row["caption"] == "E-1 · Employee One"
    assert isinstance(row["updated"], str)
    datetime.fromisoformat(row["updated"])
    request = dict(employee_id=profile["id"], revision=1, month="2026-12", salary="6000.00",
                   adjustments=[dict(description="Bonus", price="200.00"),
                                dict(description="Insurance", price="100.00", deduction=True)])
    monkeypatch.setattr(store, "owner", lambda *a: other)
    assert client.post(monthly, json=request).status_code == 404
    monkeypatch.setattr(store, "owner", lambda *a: box)
    assert client.post(monthly, json=dict(request, month="2026-13")).status_code == 422
    assert client.post(monthly, json=dict(request, adjustments=[
        dict(description="Excess", price="7000", deduction=True)])).status_code == 422
    saved = client.post(monthly, json=request)
    assert saved.status_code == 201, saved.text
    assert client.post(monthly, json=request).status_code == 409
    url = archive + "/" + saved.json()["id"]
    doc = client.get(url).json()["data"]
    assert doc["employee_id"] == profile["id"] and doc["detail"] == "2026-12"
    assert client.post(archive, json=dict(saved.json(), data=dict(doc, employee_id=None))).status_code == 409
    pdf = client.post("/webmail/business-documents/render", json=doc).json()
    assert pdf["summary"] == "Net pay  LSL 5,880.00"
    assert "Insurance" in read_pdf(pdf["pdf_base64"]).pages[0].extract_text()
    assert len(client.get(archive, params=dict(category="document", kind="payslip",
                                              search="2026-12")).json()["items"]) == 1
    assert client.post(monthly, json=dict(request, month="2027-01")).status_code == 201
    assert doc["items"][-1]["price"] == "220.00"
    recurring = [
        dict(kind="allowance", description="Transport", price="1000"),
        dict(kind="pension", description="Approved pension", price="300"),
        dict(kind="deduction", description="Loan", price="100"),
    ]
    for invalid in [recurring * 2, [dict(recurring[2], description="P.A.Y.E.")],
                    [dict(recurring[0], price="0")]]:
        assert client.post(archive, json=dict(profile, data=dict(employee, recurring=invalid))).status_code == 422
    updated = client.post(archive, json=dict(profile, data=dict(employee, recurring=recurring))).json()
    req = dict(request, month="2027-02", revision=2, adjustments=[])
    assert client.post(monthly, json=dict(req, month="2027-04")).status_code == 422
    assert client.post(monthly, json=dict(req, adjustments=[
        dict(description="PAYE", price="300", deduction=True)])).status_code == 422
    roster = client.post(monthly + "/roster", json={"month": req["month"]}).json()["items"][0]
    estimate = client.post(monthly + "/estimate", json=req).json()
    assert "Taxable LSL 6700.00" in estimate["tax_note"]
    assert "PAYE LSL 342.00" in estimate["tax_note"]
    assert "Net LSL 6258.00" in estimate["summary"] and estimate["summary"] in roster["estimate"]
    for month in ("2027-02", "2027-03"):
        new = client.post(monthly, json=dict(req, month=month))
        assert new.status_code == 201, new.text
        source = client.get(archive + "/" + new.json()["id"]).json()["data"]
        assert [i["price"] for i in source["items"]] == ["6000.00", "1000", "300", "100", "342.00"]
        assert client.post("/webmail/business-documents/render", json=source).json()["summary"] == "Net pay  LSL 6,258.00"
    zero = client.post(monthly, json=dict(req, month="2026-09", salary="3000"))
    assert zero.status_code == 201, zero.text
    edited = client.post(archive, json=dict(updated, data=dict(employee, recurring=[], active=False, salary="8000")))
    assert edited.status_code == 200
    assert client.post(monthly, json=dict(request, month="2026-08", revision=3)).status_code == 409
    assert client.get(url).json()["data"] == doc
    with Session(engine) as db:
        assert not store.dashboard(db, box)["items"]
        assert "employee@example.org" not in db.execute(store.archive.select().where(
            store.archive.c.id == UUID(profile["id"]))).one().payload
    smtp.assert_not_called()


def test_payroll_run(monkeypatch):
    from uuid import uuid4, UUID
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.series, store.ledger, store.activity, store.reviews):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    box, other = uuid4(), uuid4()
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda *a: ("staff@example.org", ""))
    monkeypatch.setattr(store, "owner", lambda *a: box)
    smtp = Mock(side_effect=AssertionError)
    monkeypatch.setattr(webmail, "send_rich_message", smtp)
    archive = "/webmail/business-documents/archive"
    monthly = "/webmail/business-documents/payslips"
    employee = dict(category="employee", number="E-1", company="Example", name="Employee One",
                    email="employee@example.org", position="Manager", salary="6000.00")
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[webmail.get_db] = session
    profile = client.post(archive, json=dict(data=employee)).json()
    def add(i, **kwargs):
        values = dict(employee, number=f"N{i}", name=f"Worker {i}", email=f"worker{i}@example.org")
        values.update(kwargs)
        response = client.post(archive, json=dict(data=values))
        assert response.status_code == 200, response.text
        return response.json()

    add(0, active=False)
    for i in range(1, 28):
        add(i)
    month = {"month": "2027-03"}
    roster = lambda: client.post(monthly + "/roster", json=month).json()["items"]
    staff = roster()
    assert len(staff) == 28 and all(s["status"] == "missing" for s in staff)
    assert "N0" not in [s["number"] for s in staff]
    checks = []
    for member in staff[:3]:
        check = dict(month, employee_id=member["employee_id"], revision=member["revision"])
        assert client.post(monthly, json=dict(check, salary=member["salary"])).status_code == 201
        checks.append(check)
    review, send = monthly + "/review", monthly + "/send"
    tickets = [client.post(review, json=check).json()["ticket"] for check in checks]
    assert all(s["status"] == "ready" for s in roster()[:3])
    deliveries = [dict(check, ticket=ticket) for check, ticket in zip(checks, tickets)]
    assert client.post(send, json=dict(deliveries[0], email="other@example.org")).status_code == 422
    assert client.post(send, json=dict(deliveries[0], ticket=tickets[1])).status_code == 409
    monkeypatch.setattr(store, "owner", lambda *a: other)
    assert not roster()
    assert client.post(send, json=deliveries[0]).status_code == 404
    monkeypatch.setattr(store, "owner", lambda *a: box)
    assert client.post(archive, json=dict(profile, data=dict(employee, email="changed@example.org"))).status_code == 200
    assert client.post(send, json=deliveries[0]).status_code == 409
    add(30, email=staff[1]["email"])
    assert client.post(send, json=deliveries[1]).status_code == 409
    smtp.assert_not_called()
    monkeypatch.setattr(webmail, "prepare_first_contact", lambda *a, **kw: (Mock(), Mock()))
    monkeypatch.setattr(webmail, "decorate_first_contact_text", lambda text, plan: text)
    monkeypatch.setattr(webmail, "decorate_first_contact_html", lambda html, plan: html)
    monkeypatch.setattr(webmail, "record_successful_send", Mock())
    smtp.side_effect = [{"sent": True}, TimeoutError()]
    assert client.post(send, json=deliveries[2]).json()["status"] == "sent"
    assert client.post(send, json=deliveries[2]).status_code == 409
    check = dict(checks[0], revision=2)
    retry = dict(check, ticket=client.post(review, json=check).json()["ticket"])
    assert client.post(send, json=retry).json()["status"] == "unconfirmed"
    assert client.post(send, json=retry).status_code == 409
    assert smtp.call_count == 2
    for call, recipient, name in zip(smtp.call_args_list, [staff[2]["email"], "changed@example.org"],
                                     [staff[2]["name"], employee["name"]]):
        assert call.args[2:5] == ([recipient], [], [])
        attachment, = call.kwargs["attachments"]
        assert name in read_pdf(attachment["content_b64"]).pages[0].extract_text()
        assert "6000" not in call.args[6]
    assert [s["status"] for s in roster()[:3]] == ["unconfirmed", "shared email", "sent"]


@pytest.mark.parametrize("gross,pension,taxable,tax", [
    ("5100", "0", "5100", "0.00"),
    ("6480", "0", "6480", "276.00"),
    ("10000", "0", "10000", "1332.00"),
    ("10000", "3000", "8000", "732.00"),
    ("6480.05", "0", "6480.05", "276.02"),
])
def test_resident_paye_schedule(gross, pension, taxable, tax):
    from decimal import Decimal
    from app.services.imail_archive import resident_paye
    for month in ("2026-04", "2027-03"):
        assert resident_paye(month, Decimal(gross), Decimal(pension)) == (Decimal(taxable), Decimal(tax))


def test_manual_and_non_lsl_payroll():
    from app.services.imail_archive import Employee, payroll_lines
    fields = dict(category="employee", number="A", company="Staff", name="Test", email="a@example.org",
                  currency="USD", salary="8000")
    with pytest.raises(ValidationError):
        Employee(**fields, paye_mode="resident")
    for employee in [Employee(**fields), Employee(**dict(fields, currency="LSL"), paye_mode="manual")]:
        items, note, summary = payroll_lines(employee, "2026-04", "8000", [
            docs.Line(description="PAYE", price="500", deduction=True)])
        assert len(items) == 2 and note == "Manual tax" and "7500.00" in summary


def test_payroll_report(monkeypatch):
    from uuid import uuid4, UUID
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.services import imail_archive as store

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    for table in (store.archive, store.series, store.ledger, store.activity, store.reviews):
        table.create(engine)
    app = FastAPI()
    app.include_router(webmail.router)
    client = TestClient(app)
    box, other = uuid4(), uuid4()
    monkeypatch.setattr(webmail, "_scoped_credentials", lambda *a: ("staff@example.org", ""))
    monkeypatch.setattr(store, "owner", lambda *a: box)
    smtp = Mock(side_effect=AssertionError)
    monkeypatch.setattr(webmail, "send_rich_message", smtp)
    archive = "/webmail/business-documents/archive"
    monthly = "/webmail/business-documents/payslips"
    employee = dict(category="employee", number="E-1", company="Example", name="Employee One",
                    email="employee@example.org", position="Manager", salary="6000.00")
    def session():
        with Session(engine) as db:
            yield db
    app.dependency_overrides[webmail.get_db] = session
    from openpyxl import load_workbook
    report = monthly + "/report"
    month = {"month": "2026-12"}

    def view(**options):
        result = client.post(report, json=dict(month, **options))
        assert result.status_code == 200, result.text[:100]
        assert "no-store" in result.headers["cache-control"]
        return result.json()

    assert view()["groups"] == []
    assert client.post(report, json={"month": "2026-13"}).status_code == 422
    for i in range(30):
        data = dict(employee, number=f"E-{i}", currency="USD" if i == 28 else "LSL",
                    name=f"Worker {i}", recurring=[dict(kind="allowance", description="Travel", price="500")])
        profile = client.post(archive, json=dict(data=data)).json()
        if i == 29:
            continue
        payload = dict(month, employee_id=profile["id"], revision=1, salary="6000",
                       adjustments=[dict(description="Bonus", price="100"),
                                    dict(description="Loan", deduction=True, price="50")])
        if i == 28:
            payload["adjustments"].append(dict(description="PAYE", deduction=True, price="75"))
        result = client.post(monthly, json=payload)
        assert result.status_code == 201, result.text
        if i == 0:
            changed = dict(data, active=False, name="Renamed", salary="9999", recurring=[])
            assert client.post(archive, json=dict(profile, data=changed)).status_code == 200
    screen = view()
    assert screen["count"] == 29 and screen["missing"] == [["E-29", "Worker 29"]]
    assert "Renamed" not in str(screen) and "Worker 0" in str(screen)
    lsl, usd = screen["groups"]
    assert lsl["currency"] == "LSL" and len(lsl["employees"]) == 28
    assert lsl["totals"] == ["168000.00", "14000.00", "2800.00", "184800.00",
                             "8736.00", "1400.00", "10136.00", "174664.00"]
    assert usd["totals"][-4:] == ["75.00", "50.00", "125.00", "6475.00"]
    assert not view(month="2026-11")["groups"]
    pdf = read_pdf(view(output="pdf", version=screen["version"])["content"])
    assert len(pdf.pages) > 1
    data = " ".join(p.extract_text() for p in pdf.pages)
    assert "174,664.00" in data and "Worker 29" in data and "PAYE" in data
    book = load_workbook(io.BytesIO(base64.b64decode(view(output="xlsx")["content"])))
    assert book["Totals"]["I4"].value == 174664
    assert book["Employees LSL"].max_row == 31
    assert book["Employees USD"]["I4"].value == 6475
    assert book["Missing payslips"]["A4"].value == "E-29"
    assert client.post(report, json=dict(month, output="pdf", version="old")).status_code == 409
    monkeypatch.setattr(store, "owner", lambda *a: other)
    assert view()["count"] == 0 and not view()["missing"]
    smtp.assert_not_called()


def test_legacy_payroll_uses_saved_descriptions():
    from app.services.imail_payroll_report import amounts
    doc = Mock(allowance_indices=None, items=[
        docs.Line(description="Basic salary", price="5000"),
        docs.Line(description="Travel allowance", price="200"),
        docs.Line(description="Bonus", price="150", quantity=2),
        docs.Line(description="P.A.Y.E.", price="80", deduction=True)])
    values, uncertain = amounts(doc)
    assert uncertain and values == (5000, 200, 300, 5500, 80, 0, 80, 5420)


@pytest.mark.parametrize("kind", docs.KINDS)
@pytest.mark.parametrize("layout", get_args(docs.Layout))
def test_custom_stationery_on_all_pages(kind, layout):
    from decimal import Decimal
    doc = docs.Document(**sample(kind=kind, layout=layout, company="Brand A", logo=PNG,
        primary_color="#FFE48A", secondary_color="#654321", letterhead=JPG,
        print_details=dict(footer="Private stationery", signature=PNG, signed_by="Sam Example",
            bank="Test Bank", account="000123", holder="Studio", branch="001", reference="Example ref"),
        tagline="Independent studio", items=[dict(description="Design", quantity=1)] * 50))
    pdf = docs._render(doc, "staff@example.org",
        dict.fromkeys(["gross", "total", "tax", "deductions"], Decimal("0")))
    pages = read_pdf(pdf["pdf_base64"]).pages
    assert len(pages) > 1
    full = " ".join(page.extract_text() for page in pages)
    for word in ("Sam Example", "Test Bank", "000123", "Example ref", "BANKING DETAILS"):
        assert full.count(word) == 1
    for page in pages:
        text = page.extract_text()
        assert "Private stationery" in text
        assert "Independent studio" in text and docs.KINDS[kind][0] in text
        assert len(page["/Resources"]["/XObject"]) >= 2


def test_stationery_input():
    assert docs.foreground("#FFFFEE") == "#000000"
    assert docs.foreground("#101010") == "#ffffff"
    with pytest.raises(ValidationError):
        docs.Document(**sample(primary_color="red"))
    with pytest.raises(ValueError):
        docs.render(docs.Document(**sample(kind="delivery", items=[dict(description="Boxes")],
                    letterhead="bm90YWxvZ28=")), "test@example.org")
