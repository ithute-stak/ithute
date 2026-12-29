"""In-memory PDF drawing shared by iMail documents and business reports."""

import base64
import io

import cairocffi as cairo
import imagesize
from cairocffi.pixbuf import decode_to_image_surface

A4 = (210 * 72 / 25.4, 297 * 72 / 25.4)


def logo_image(encoded):
    if not encoded:
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 262500:
            raise ValueError()
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            if b"acTL" in raw or not raw.endswith(b"IEND\xaeB`\x82"):
                raise ValueError()
            expected = "png"
        elif raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"):
            expected = "jpeg"
        else:
            raise ValueError()
        dimensions = imagesize.get(io.BytesIO(raw), exif_rotation=False)
        if not all(1 <= n <= 2048 for n in dimensions):
            raise ValueError()
        surface, kind = decode_to_image_surface(raw)
        if (
            kind != expected
            or (surface.get_width(), surface.get_height()) != dimensions
        ):
            raise ValueError()
        return surface
    except Exception as exc:
        raise ValueError("Invalid logo") from exc


class BusinessPDF:
    """All positions use points measured from the bottom left of the page."""

    def __init__(self, title, author="iMail", landscape=False):
        self.stream = io.BytesIO()
        self.width, self.height = A4[::-1] if landscape else A4
        self.surface = cairo.PDFSurface(self.stream, self.width, self.height)
        self.surface.set_metadata(cairo.PDF_METADATA_TITLE, title)
        self.surface.set_metadata(cairo.PDF_METADATA_AUTHOR, author)
        self.ctx = cairo.Context(self.surface)
        self.page = 1

    def _color(self, color):
        self.ctx.set_source_rgb(*(c / 255 for c in bytes.fromhex(color[1:])))

    def box(self, x, y, w, h, color):
        self._color(color)
        self.ctx.rectangle(x, self.height - y - h, w, h)
        self.ctx.fill()

    def _measure(self, value, size, bold):
        self.ctx.select_font_face(
            "Liberation Sans",
            cairo.FONT_SLANT_NORMAL,
            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
        )
        self.ctx.set_font_size(size)
        return self.ctx.text_extents(value)[4]

    def text(
        self, x, y, value, size=10, bold=False, color="#142d39", end=False, limit=None
    ):
        width = self._measure(value, size, bold)
        if limit and width > limit:
            width = self._measure(value, size * limit / width, bold)
        self._color(color)
        self.ctx.move_to(x - width if end else x, self.height - y)
        self.ctx.show_text(value)
        self.ctx.new_path()

    def lines(self, value, space, size=10, bold=False):
        result, line = [], ""
        for word in value.split():
            candidate = f"{line} {word}" if line else word
            if line and self._measure(candidate, size, bold) > space:
                result.append(line)
                candidate = word
            line = candidate
            while self._measure(line, size, bold) > space and len(line) > 1:
                low, high = 1, len(line)
                while low + 1 < high:
                    mid = (low + high) // 2
                    if self._measure(line[:mid], size, bold) <= space:
                        low = mid
                    else:
                        high = mid
                result.append(line[:low])
                line = line[low:]
        return result + ([line] if line else [])

    def logo(self, image, x, y, w, h):
        iw, ih = image.get_width(), image.get_height()
        scale = min(w / iw, h / ih)
        self.ctx.save()
        self.ctx.translate(
            x + (w - iw * scale) / 2, self.height - y - (h + ih * scale) / 2
        )
        self.ctx.scale(scale, scale)
        self.ctx.rectangle(0, 0, iw, ih)
        self.ctx.clip()
        self.ctx.set_source_surface(image)
        self.ctx.get_source().set_extend(cairo.EXTEND_PAD)
        self.ctx.paint()
        self.ctx.restore()

    def link(self, url, x, y, w, h):
        # Document validation restricts URLs to iPay and a public identifier.
        if any(c in url for c in ("'", "\\", "\n", "\r")):
            raise ValueError("Invalid link")
        self.ctx.tag_begin(
            cairo.TAG_LINK, f"uri='{url}' rect=[{x} {self.height - y - h} {w} {h}]"
        )
        self.ctx.tag_end(cairo.TAG_LINK)

    def next_page(self):
        self.ctx.show_page()
        self.page += 1

    def finish(self):
        self.surface.finish()
        return self.stream.getvalue()
