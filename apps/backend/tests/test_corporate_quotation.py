from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace

from pypdf import PdfReader

from app.services import corporate_quotation, finance_documents, finance_invoice_multi, finance_invoice_v2
from app.services.corporate_quotation import pack_metadata, render_corporate_quote_pdf, unpack_metadata


def test_all_finance_pdf_renderers_share_approved_header():
    paths = [
        corporate_quotation._HEADER_PATH,
        finance_documents._HEADER_PATH,
        finance_invoice_multi._HEADER_PATH,
        finance_invoice_v2._HEADER_PATH,
    ]
    assert all(path == paths[0] for path in paths)
    assert paths[0].name == "finance_invoice_header.jpg"
    assert paths[0].is_file()


def test_corporate_quote_metadata_round_trip():
    raw = pack_metadata({"mailbox_count": 20, "storage_gb": 50, "recipient_cc": ["support@example.co.ls"]}, "Client note")
    data = unpack_metadata(raw)
    assert data["mailbox_count"] == 20
    assert data["storage_gb"] == 50
    assert data["recipient_cc"] == ["support@example.co.ls"]
    assert data["notes"] == "Client note"


def test_corporate_quote_pdf_is_two_page_document():
    notes = pack_metadata({
        "mailbox_count": 20,
        "storage_gb": 50,
        "retail_monthly_minor": 800000,
        "monthly_total_minor": 700000,
        "quarterly_total_minor": 1950000,
        "annual_total_minor": 7200000,
        "validity_days": 30,
        "recipient_cc": ["support@example.co.ls"],
        "prepared_by": "Koetlisi Theko",
        "prepared_email": "thekoetlisi@ithute.co.ls",
        "prepared_phone": "+266 5900 1394",
    })
    document = SimpleNamespace(
        notes=notes,
        recipient_email="letebele@example.co.ls",
        document_number="QT-2026-0001",
        client_name="Global IT",
        created_at=datetime(2026, 10, 1, tzinfo=timezone.utc),
        total_minor=7200000,
    )
    pdf = render_corporate_quote_pdf(document)
    assert pdf.startswith(b"%PDF")
    assert len(PdfReader(BytesIO(pdf)).pages) == 2
