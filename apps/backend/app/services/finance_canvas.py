"""Cairo drawing operations used by the existing fixed-layout finance templates."""
from math import pi
from pathlib import Path

import cairocffi as cairo
from cairocffi.pixbuf import decode_to_image_surface

from app.services.imail_pdf import A4, BusinessPDF


class ImageReader:
    """Read server-managed branding files and embedded artwork only."""

    def __init__(self, source):
        raw = source.read() if hasattr(source, "read") else Path(source).read_bytes()
        try:
            if not raw.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
                raise ValueError("Unrecognized finance artwork")
            self.surface, _ = decode_to_image_surface(raw)
        except Exception as exc:
            raise ValueError("Unreadable finance artwork") from exc

    def getSize(self):
        return self.surface.get_width(), self.surface.get_height()


class Canvas(BusinessPDF):
    def __init__(self, output, pagesize=A4):
        if pagesize != A4:
            raise ValueError("Finance templates require A4")
        super().__init__("", "Ithute")
        self.output = output
        self._pagesize = A4
        self.states = []
        self.fill_color = self.stroke_color = "#000000"
        self.setFont("Helvetica", 12)

    def setTitle(self, value):
        self.surface.set_metadata(cairo.PDF_METADATA_TITLE, value)

    def saveState(self):
        self.states.append((self.fill_color, self.stroke_color, self.font, self.size))
        self.ctx.save()

    def restoreState(self):
        self.ctx.restore()
        self.fill_color, self.stroke_color, self.font, self.size = self.states.pop()

    def setFillColor(self, color):
        self.fill_color = color

    def setStrokeColor(self, color):
        self.stroke_color = color

    def setLineWidth(self, width):
        self.ctx.set_line_width(width)

    def setFont(self, name, size):
        self.font, self.size = name, size

    def stringWidth(self, value, font=None, size=None):
        return self._measure(str(value), size or self.size, "Bold" in (font or self.font))

    def drawString(self, x, y, value):
        self.text(x, y, str(value), self.size, "Bold" in self.font, self.fill_color)

    def drawRightString(self, x, y, value):
        self.drawString(x-self.stringWidth(value), y, value)

    def drawCentredString(self, x, y, value):
        self.drawString(x-self.stringWidth(value)/2, y, value)

    def drawImage(self, image, x, y, width, height, preserveAspectRatio=False, mask=None):
        if preserveAspectRatio:
            return self.logo(image.surface, x, y, width, height)
        iw, ih = image.getSize()
        self.ctx.save()
        self.ctx.translate(x, self.height-y-height)
        self.ctx.scale(width/iw, height/ih)
        self.ctx.set_source_surface(image.surface)
        self.ctx.rectangle(0, 0, iw, ih)
        self.ctx.fill()
        self.ctx.restore()

    def _paint(self, stroke, fill):
        if fill:
            self._color(self.fill_color)
            self.ctx.fill_preserve()
        if stroke:
            self._color(self.stroke_color)
            self.ctx.stroke()
        self.ctx.new_path()

    def line(self, x, y, x2, y2):
        self.ctx.move_to(x, self.height-y)
        self.ctx.line_to(x2, self.height-y2)
        self._paint(True, False)

    def bezier(self, x, y, x1, y1, x2, y2, x3, y3):
        self.ctx.move_to(x, self.height-y)
        self.ctx.curve_to(x1, self.height-y1, x2, self.height-y2, x3, self.height-y3)
        self._paint(True, False)

    def rect(self, x, y, w, h, stroke=1, fill=0):
        self.ctx.rectangle(x, self.height-y-h, w, h)
        self._paint(stroke, fill)

    def roundRect(self, x, y, w, h, r, stroke=1, fill=0):
        top = self.height-y-h
        for i, (cx, cy) in enumerate(((x+w-r, top+r), (x+w-r, top+h-r),
                                     (x+r, top+h-r), (x+r, top+r))):
            self.ctx.arc(cx, cy, r, (i-1)*pi/2, i*pi/2)
        self.ctx.close_path()
        self._paint(stroke, fill)

    def circle(self, x, y, r, stroke=1, fill=0):
        self.ctx.arc(x, self.height-y, r, 0, 2*pi)
        self._paint(stroke, fill)

    def ellipse(self, x, y, x2, y2, stroke=1, fill=0):
        self.ctx.save()
        self.ctx.translate((x+x2)/2, self.height-(y+y2)/2)
        self.ctx.scale((x2-x)/2, (y2-y)/2)
        self.ctx.arc(0, 0, 1, 0, 2*pi)
        self.ctx.restore()
        self._paint(stroke, fill)

    def showPage(self):
        self.next_page()

    def save(self):
        self.output.write(self.finish())
