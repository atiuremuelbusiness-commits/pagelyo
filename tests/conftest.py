import io
import os
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp(prefix="pagelyo-test-"))
os.environ.setdefault("TMP_DIR", str(_tmp / "tmp"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp / 'test.db'}")
os.environ.setdefault("SECRET_KEY", "test-secret-key-test-secret-key-0123456789")
os.environ.setdefault("ADMIN_EMAIL", "admin@example.com")
# never let tests reach real services configured in a developer's .env (set before app.config reads it)
os.environ.update({"APP_ENV": "development", "STRIPE_SECRET_KEY": "", "STRIPE_PUBLISHABLE_KEY": "",
                   "STRIPE_WEBHOOK_SECRET": "whsec_test_secret", "SMTP_HOST": "", "CLAMAV_HOST": ""})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

from app import config  # noqa: E402

needs_tesseract = pytest.mark.skipif(not config.TESSERACT, reason="Tesseract not installed")
needs_soffice = pytest.mark.skipif(not config.SOFFICE, reason="LibreOffice not installed")

FONT_CANDIDATES = [r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/usr/share/fonts/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]


def font(size):
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def text_image(lines, size=(1700, 2200), font_size=40, table=None, quality=None, blur=0, start_y=120):
    """Render printed text (and optionally a ruled table) like a scanned page."""
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    y = start_y
    for line in lines:
        fs = font_size * 2 if line.startswith("# ") else font_size
        d.text((140, y), line.removeprefix("# "), fill="black", font=font(fs))
        y += int(fs * 1.7)
    if table:
        y += 40
        col_w = 380
        for r, row in enumerate(table):
            for c, cell in enumerate(row):
                x = 140 + c * col_w
                d.rectangle([x, y, x + col_w, y + 80], outline="black", width=2)
                d.text((x + 20, y + 18), cell, fill="black", font=font(font_size))
            y += 80
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if quality:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality)
        img = Image.open(io.BytesIO(buf.getvalue()))
    return img


def make_text_pdf(path, pages=3, table=True):
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 80), f"Chapter {i + 1}", fontsize=22)
        page.insert_textbox(pymupdf.Rect(72, 110, 520, 300),
                            f"This is the body text of page {i + 1}. " * 8, fontsize=11)
        if table and i == 0:
            x0, y0, w, h = 72, 330, 150, 24
            rows = [["Product", "Qty", "Price"], ["Apples", "3", "1.20"], ["Pears", "5", "2.40"]]
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    rect = pymupdf.Rect(x0 + c * w, y0 + r * h, x0 + (c + 1) * w, y0 + (r + 1) * h)
                    page.draw_rect(rect, color=(0, 0, 0), width=0.8)
                    page.insert_text((rect.x0 + 6, rect.y0 + 16), cell, fontsize=11)
    doc.save(path)
    return path


def make_image_pdf(path, images, dpi=150):
    """PDF made only of page images (a 'scan')."""
    doc = pymupdf.open()
    for img in images:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=90)
        w, h = img.width * 72 / dpi, img.height * 72 / dpi
        page = doc.new_page(width=w, height=h)
        page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(path)
    return path


@pytest.fixture
def tmp(tmp_path):
    return tmp_path
