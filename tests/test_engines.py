import zipfile

import pymupdf
import pytest
from docx import Document
from PIL import Image

from app import engines
from app.engines import EngineError, parse_pages
from conftest import (make_image_pdf, make_text_pdf, needs_soffice, needs_tesseract, text_image)


def docx_text(path):
    d = Document(path)
    text = "\n".join(p.text for p in d.paragraphs)
    cells = [c.text for t in d.tables for row in t.rows for c in row.cells]
    return text, d.tables, cells


# ---------------------------------------------------------------- helpers

def test_parse_pages():
    assert parse_pages("", 4) == [0, 1, 2, 3]
    assert parse_pages("1-2, 4", 4) == [0, 1, 3]
    assert parse_pages("3-", 5) == [2, 3, 4]
    for bad in ("0", "6", "3-2", "a", "1-9"):
        with pytest.raises(EngineError):
            parse_pages(bad, 5)


# ---------------------------------------------------------------- PDF -> Word

def test_pdf_to_word_text_pdf_keeps_text_and_table(tmp):
    src = make_text_pdf(tmp / "report.pdf", pages=3)
    r = engines.run("pdf_to_word", [src], tmp / "out")
    assert r["file"].suffix == ".docx" and r["ocr"] is False
    text, tables, cells = docx_text(r["file"])
    assert "Chapter 1" in text and "Chapter 3" in text and "body text of page 2" in text
    assert tables, "the ruled table must become a real Word table"
    assert {"Product", "Apples", "2.40"} <= {c.strip() for c in cells}


@needs_tesseract
def test_pdf_to_word_scanned_pdf_uses_ocr(tmp):
    img = text_image(["# Quarterly report", "Revenue grew by twelve percent this quarter.",
                      "The team shipped three new products."])
    src = make_image_pdf(tmp / "scan.pdf", [img])
    r = engines.run("pdf_to_word", [src], tmp / "out", {"lang": "en"})
    assert r["ocr"] is True
    text, _, _ = docx_text(r["file"])
    assert "Revenue grew" in text and "three new products" in text


def test_pdf_to_word_corrupt(tmp):
    bad = tmp / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 garbage")
    with pytest.raises(EngineError):
        engines.run("pdf_to_word", [bad], tmp / "out")


# ---------------------------------------------------------------- Image -> Word (OCR)

def test_ocr_missing_engine_is_a_clean_error(tmp, monkeypatch):
    monkeypatch.setattr(engines.ocr.pytesseract.pytesseract, "tesseract_cmd", str(tmp / "no-tesseract.exe"))
    p = tmp / "x.png"
    text_image(["Hello"]).save(p)
    with pytest.raises(EngineError) as e:
        engines.run("image_to_word", [p], tmp / "out", {"lang": "en"})
    assert e.value.code == "engine_unavailable"


@needs_tesseract
def test_image_to_word_english_paragraphs_heading(tmp):
    img = text_image(["# Meeting notes", "We agreed to move the launch to March.",
                      "Marketing will prepare the campaign.", "", "Next meeting is on Friday."])
    p = tmp / "notes.png"
    img.save(p)
    r = engines.run("image_to_word", [p], tmp / "out", {"lang": "en"})
    text, _, _ = docx_text(r["file"])
    assert "Meeting notes" in text and "launch to March" in text and "Friday" in text
    d = Document(r["file"])
    assert any(par.style.name.startswith("Heading") and "Meeting" in par.text for par in d.paragraphs), \
        "large title must become a Word heading"


@needs_tesseract
def test_image_to_word_french_accents(tmp):
    img = text_image(["Le château se trouve près de la forêt.", "Élève, garçon, déjà, où, cœur."])
    p = tmp / "fr.jpg"
    img.save(p, quality=92)
    r = engines.run("image_to_word", [p], tmp / "out", {"lang": "fr"})
    text, _, _ = docx_text(r["file"])
    assert "château" in text and "forêt" in text and "Élève" in text


@needs_tesseract
@pytest.mark.parametrize("lang,line,word", [
    ("es", "La niña comió una manzana pequeña en el jardín.", "niña"),
    ("de", "Die Straße führt über die Brücke zum Schloss.", "Straße"),
    ("it", "La città è piena di gente perché è festa.", "città"),
    ("pt", "A informação está disponível na região.", "informação"),
])
def test_image_to_word_other_languages(tmp, lang, line, word):
    p = tmp / f"{lang}.png"
    text_image([line]).save(p)
    r = engines.run("image_to_word", [p], tmp / "out", {"lang": lang})
    assert word in docx_text(r["file"])[0]


@needs_tesseract
def test_image_to_word_table(tmp):
    img = text_image(["Price list"], table=[["Item", "Qty", "Total"], ["Paper", "10", "25"], ["Ink", "2", "40"]])
    p = tmp / "table.png"
    img.save(p)
    r = engines.run("image_to_word", [p], tmp / "out", {"lang": "en"})
    _, tables, cells = docx_text(r["file"])
    assert tables, "aligned columns must be rebuilt as a Word table"
    flat = " ".join(cells)
    assert "Paper" in flat and "Ink" in flat and "40" in flat


@needs_tesseract
def test_image_to_word_invoice_heading_and_ruled_table_fr(tmp):
    img = text_image(["# Facture n° 2026-042", "Le château a été livré près de la forêt."],
                     table=[["Article", "Quantité", "Prix"], ["Papier", "10", "25"], ["Encre", "2", "40"]])
    p = tmp / "facture.png"
    img.save(p)
    r = engines.run("image_to_word", [p], tmp / "out", {"lang": "fr"})
    text, tables, cells = docx_text(r["file"])
    assert "Facture n° 2026-042" in text and "château" in text
    assert tables and {"Papier", "Encre", "Quantité", "40"} <= set(cells)


@needs_tesseract
def test_image_to_word_low_quality_and_multi_images(tmp):
    a = tmp / "a.jpg"
    b = tmp / "b.tiff"
    text_image(["First page of the scanned letter."], blur=1.2, quality=35).save(a)
    text_image(["Second page with the signature."], size=(1200, 1600), font_size=30).save(b)
    r = engines.run("image_to_word", [a, b], tmp / "out", {"lang": "en"})
    text, _, _ = docx_text(r["file"])
    assert "First page" in text and "Second page" in text


@needs_tesseract
def test_image_to_word_heic(tmp):
    pillow_heif = pytest.importorskip("pillow_heif")
    p = tmp / "photo.heic"
    pillow_heif.from_pillow(text_image(["Photo taken with a phone camera."])).save(p, quality=90)
    r = engines.run("image_to_word", [p], tmp / "out", {"lang": "en"})
    assert "phone camera" in docx_text(r["file"])[0]


@needs_tesseract
def test_image_without_text(tmp):
    p = tmp / "blank.png"
    Image.new("RGB", (800, 600), "white").save(p)
    with pytest.raises(EngineError) as e:
        engines.run("image_to_word", [p], tmp / "out", {"lang": "en"})
    assert e.value.code == "no_text_found"


@needs_tesseract
def test_ocr_searchable_pdf_and_txt(tmp):
    src = make_image_pdf(tmp / "scan.pdf", [text_image(["Invoice number 2048", "Total due: 150 euros"])])
    r = engines.run("ocr", [src], tmp / "out", {"lang": "en"})
    with pymupdf.open(r["file"]) as d:
        assert "Invoice number 2048" in d[0].get_text()
    r2 = engines.run("ocr", [src], tmp / "out2", {"lang": "en", "output": "txt"})
    assert "150 euros" in r2["file"].read_text(encoding="utf-8")


@needs_tesseract
def test_ocr_page_limit(tmp):
    src = make_image_pdf(tmp / "scan.pdf", [text_image(["one"]), text_image(["two"])])
    with pytest.raises(EngineError) as e:
        engines.run("ocr", [src], tmp / "out", {"lang": "en", "max_ocr_pages": 1})
    assert e.value.code == "ocr_page_limit"


# ---------------------------------------------------------------- Word -> PDF

@needs_soffice
def test_word_to_pdf_multipage_with_table_and_image(tmp):
    d = Document()
    d.add_heading("Annual report", 1)
    for i in range(60):
        d.add_paragraph(f"Paragraph {i} of the annual report with enough words to fill lines.")
    t = d.add_table(rows=2, cols=2)
    t.style = "Table Grid"
    t.cell(0, 0).text, t.cell(1, 1).text = "Cell A", "Cell D"
    img = tmp / "logo.png"
    Image.new("RGB", (200, 100), "#0E6B5C").save(img)
    d.add_picture(str(img))
    src = tmp / "report.docx"
    d.save(src)
    r = engines.run("word_to_pdf", [src], tmp / "out")
    with pymupdf.open(r["file"]) as pdf:
        assert pdf.page_count >= 2
        text = "".join(p.get_text() for p in pdf)
        assert "Annual report" in text and "Cell D" in text
        assert any(p.get_images() for p in pdf)


# ---------------------------------------------------------------- PDF <-> images

def test_pdf_to_jpg_and_png(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=3)
    r = engines.run("pdf_to_jpg", [src], tmp / "jpg", {"dpi": 100})
    assert r["file"].suffix == ".zip" and r["count"] == 3
    with zipfile.ZipFile(r["file"]) as z:
        assert len(z.namelist()) == 3
    one = engines.run("pdf_to_png", [src], tmp / "png", {"dpi": 72, "pages": "2"})
    assert one["file"].suffix == ".png"
    w, h = Image.open(one["file"]).size
    assert abs(w - 595) <= 2 and abs(h - 842) <= 2  # A4 at 72 dpi = 1 px per point


def test_image_to_pdf_sizes_orientation(tmp):
    a, b = tmp / "a.png", tmp / "b.webp"
    Image.new("RGB", (1200, 800), "red").save(a)
    Image.new("RGB", (800, 1200), "blue").save(b)
    r = engines.run("image_to_pdf", [a, b], tmp / "out", {"pagesize": "a4", "orientation": "auto"})
    with pymupdf.open(r["file"]) as d:
        assert d.page_count == 2
        assert d[0].rect.width > d[0].rect.height  # landscape image -> landscape page
        assert d[1].rect.width < d[1].rect.height
    r2 = engines.run("image_to_pdf", [a], tmp / "out2", {"pagesize": "letter", "orientation": "portrait"})
    with pymupdf.open(r2["file"]) as d:
        assert round(d[0].rect.width) == 612


# ---------------------------------------------------------------- organize family

def test_merge_with_ranges(tmp):
    a = make_text_pdf(tmp / "a.pdf", pages=3)
    b = make_text_pdf(tmp / "b.pdf", pages=2)
    r = engines.run("merge", [a, b], tmp / "out", {"ranges": ["1,3", ""]})
    with pymupdf.open(r["file"]) as d:
        assert d.page_count == 4
        assert "page 3" in d[1].get_text()
    with pytest.raises(EngineError):
        engines.run("merge", [a], tmp / "out2")


def test_split_modes(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=4)
    each = engines.run("split", [src], tmp / "each", {"mode": "each"})
    with zipfile.ZipFile(each["file"]) as z:
        assert len(z.namelist()) == 4
    ranges = engines.run("split", [src], tmp / "ranges", {"mode": "ranges", "pages": "1-2, 3-4"})
    assert ranges["count"] == 2
    ext = engines.run("split", [src], tmp / "ext", {"mode": "extract", "pages": "2,4"})
    with pymupdf.open(ext["file"]) as d:
        assert d.page_count == 2 and "page 4" in d[1].get_text()


def test_organize_reorder_rotate_delete(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=3)
    r = engines.run("organize", [src], tmp / "out", {"pages": [{"n": 3, "rotate": 90}, {"n": 1, "rotate": 0}]})
    with pymupdf.open(r["file"]) as d:
        assert d.page_count == 2
        assert "page 3" in d[0].get_text() and d[0].rotation == 90
    with pytest.raises(EngineError):
        engines.run("organize", [src], tmp / "x", {"pages": [{"n": 9, "rotate": 0}]})


def test_rotate_selection(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=3)
    r = engines.run("rotate", [src], tmp / "out", {"angle": 180, "pages": "2"})
    with pymupdf.open(r["file"]) as d:
        assert [p.rotation for p in d] == [0, 180, 0]


# ---------------------------------------------------------------- compress

def test_compress_levels_reduce_image_pdf(tmp):
    import io
    import random
    random.seed(1)
    img = Image.effect_noise((2400, 3200), 60).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=buf.getvalue())
    src = tmp / "heavy.pdf"
    doc.save(src)
    sizes = {}
    for level in ("low", "medium", "high"):
        r = engines.run("compress", [src], tmp / level, {"level": level})
        assert r["after"] <= r["before"]
        sizes[level] = r["after"]
        with pymupdf.open(r["file"]) as d:
            assert d.page_count == 1
    assert sizes["high"] < sizes["low"] < src.stat().st_size


def test_compress_never_grows(tmp):
    src = make_text_pdf(tmp / "small.pdf", pages=1, table=False)
    r = engines.run("compress", [src], tmp / "out", {"level": "high"})
    assert r["after"] <= r["before"]


# ---------------------------------------------------------------- security & stamping & extraction

def test_protect_and_unlock(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=1)
    p = engines.run("protect", [src], tmp / "p", {"password": "s3cret!"})
    with pymupdf.open(p["file"]) as d:
        assert d.needs_pass and d.authenticate("s3cret!")
        assert "AES" in (d.metadata or {}).get("encryption", "")
    with pytest.raises(EngineError):
        engines.run("unlock", [p["file"]], tmp / "u0", {"password": "wrong"})
    u = engines.run("unlock", [p["file"]], tmp / "u", {"password": "s3cret!"})
    with pymupdf.open(u["file"]) as d:
        assert not d.needs_pass and "Chapter 1" in d[0].get_text()
    with pytest.raises(EngineError):
        engines.run("protect", [src], tmp / "p2", {"password": "ab"})


def test_page_numbers_and_watermark(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=3, table=False)
    n = engines.run("page_numbers", [src], tmp / "n", {"format": "{n} / {total}", "position": "bottom-right"})
    with pymupdf.open(n["file"]) as d:
        assert "2 / 3" in d[1].get_text()
    w = engines.run("watermark", [src], tmp / "w", {"text": "DRAFT", "opacity": 0.3})
    with pymupdf.open(w["file"]) as d:
        assert all("DRAFT" in p.get_text() for p in d)


def test_extract_text_and_images(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=2)
    r = engines.run("extract_text", [src], tmp / "t")
    assert "Chapter 2" in r["file"].read_text(encoding="utf-8")
    pdf = make_image_pdf(tmp / "img.pdf", [Image.new("RGB", (300, 300), "green"), Image.new("RGB", (200, 200), "red")])
    r2 = engines.run("extract_images", [pdf], tmp / "i")
    assert r2["count"] == 2
    with pytest.raises(EngineError):
        engines.run("extract_images", [src], tmp / "i2")


def test_password_protected_input_rejected(tmp):
    src = make_text_pdf(tmp / "doc.pdf", pages=1)
    p = engines.run("protect", [src], tmp / "p", {"password": "s3cret!"})
    with pytest.raises(EngineError) as e:
        engines.run("compress", [p["file"]], tmp / "c")
    assert e.value.code == "pdf_password"
