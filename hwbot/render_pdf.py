"""Homework as a clean A4 PDF in the style of the tutor's own files (Times-like serif, plain)."""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from .models import Homework, Section
from .unsplash import Photo

FONT = "HWSerif"
_registered = False


def _register_fonts(fonts_dir: Path) -> None:
    global _registered
    if _registered:
        return
    files = {
        FONT: "LiberationSerif-Regular.ttf",
        FONT + "-Bold": "LiberationSerif-Bold.ttf",
        FONT + "-Italic": "LiberationSerif-Italic.ttf",
        FONT + "-BoldItalic": "LiberationSerif-BoldItalic.ttf",
    }
    for name, fname in files.items():
        pdfmetrics.registerFont(TTFont(name, str(Path(fonts_dir) / fname)))
    pdfmetrics.registerFontFamily(
        FONT, normal=FONT, bold=FONT + "-Bold", italic=FONT + "-Italic", boldItalic=FONT + "-BoldItalic"
    )
    _registered = True


def _para(text: str) -> str:
    return escape(text).replace("\n", "<br/>")


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName=FONT, fontSize=12, leading=16)
    return {
        "heading": ParagraphStyle("heading", parent=base, fontName=FONT + "-Bold", spaceBefore=16, spaceAfter=4, keepWithNext=1),
        "instruction": ParagraphStyle("instruction", parent=base, spaceAfter=4, keepWithNext=1),
        "item": ParagraphStyle("item", parent=base, leftIndent=26, bulletIndent=6, bulletFontName=FONT, bulletFontSize=12, spaceAfter=2),
        "line": ParagraphStyle("line", parent=base, spaceAfter=0),
        "credit": ParagraphStyle("credit", parent=base, fontName=FONT + "-Italic", fontSize=8.5, leading=11,
                                 textColor=colors.HexColor("#777777"), alignment=TA_CENTER, spaceBefore=3, spaceAfter=8),
    }


def _section_flowables(s: Section, st: dict[str, ParagraphStyle], photo: Photo | None, show_photo: bool):
    out = []
    head = []
    if s.heading:
        head.append(Paragraph(_para(s.heading), st["heading"]))
    if s.instruction:
        head.append(Paragraph(_para(s.instruction), st["instruction"]))
    out.extend(head)

    if show_photo and photo and photo.image:
        img_w, img_h = ImageReader(io.BytesIO(photo.image)).getSize()
        max_w, max_h = 13 * cm, 9.5 * cm
        scale = min(max_w / img_w, max_h / img_h)
        img = Image(io.BytesIO(photo.image), width=img_w * scale, height=img_h * scale)
        img.hAlign = "CENTER"
        out.append(Spacer(1, 4))
        out.append(KeepTogether([img, Paragraph(_para(photo.credit), st["credit"])]))

    if s.type == "vocab_list":
        for it in s.items:
            line = f"{it.text} - {it.answer}" if it.answer else it.text
            out.append(Paragraph(_para(line), st["line"]))
    elif s.type == "exercise":
        for n, it in enumerate(s.items, 1):
            out.append(Paragraph(_para(it.text), st["item"], bulletText=f"{n}."))
    else:
        for it in s.items:
            out.append(Paragraph(_para(it.text), st["item"], bulletText="•"))
    return out


def render_pdf(hw: Homework, *, student_name: str, fonts_dir: Path, photo: Photo | None = None) -> bytes:
    _register_fonts(fonts_dir)
    st = _styles()
    buf = io.BytesIO()
    date = datetime.now().strftime("%d.%m.%Y")

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont(FONT, 9)
        canvas.setFillColor(colors.HexColor("#888888"))
        canvas.drawString(2.2 * cm, A4[1] - 1.3 * cm, f"{student_name}  ·  Homework  ·  {date}")
        canvas.drawCentredString(A4[0] / 2, 1.2 * cm, str(doc.page))
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=2.2 * cm, rightMargin=2.2 * cm, topMargin=2.0 * cm, bottomMargin=2.0 * cm,
        title=f"Homework - {student_name}", author="",
    )
    story = []
    photo_placed = False
    for s in hw.sections:
        show = (not photo_placed) and s.type == "speaking" and bool(s.picture_keyword.strip())
        story.extend(_section_flowables(s, st, photo, show))
        photo_placed = photo_placed or show
    if not story:
        story.append(Paragraph("(empty homework)", st["line"]))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
