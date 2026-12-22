from io import BytesIO
from unittest.mock import patch, MagicMock

from app.services.finance_canvas import A4
from app.services.finance_canvas import Canvas

from app.services.finance_branding import draw_brand_header, draw_contact_footer


def test_footer_renders_both_contacts_without_literal_escape_artifacts():
    buffer = BytesIO()
    c = Canvas(buffer, pagesize=A4)
    draw_contact_footer(c)
    c.save()
    data = buffer.getvalue()
    assert data.startswith(b"%PDF")
    from pypdf import PdfReader
    text = PdfReader(BytesIO(data)).pages[0].extract_text()
    assert "59001394" in text
    assert "thekoetlisi@ithute.co.ls" in text
    assert "Victorial Hotel Room 111" in text


def test_branded_header_draws_approved_art_when_provisioned(tmp_path):
    asset = tmp_path / "banner.jpg"
    asset.write_bytes(b"test placeholder")
    c = Canvas(BytesIO(), pagesize=A4)
    with patch("app.services.finance_branding.ASSET", asset), patch("app.services.finance_branding.ImageReader", return_value=MagicMock()) as reader, patch.object(c, "drawImage") as draw:
        draw_brand_header(c, *A4)
    reader.assert_called_once_with(str(asset))
    draw.assert_called_once()
