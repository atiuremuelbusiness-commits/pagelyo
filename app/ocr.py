"""OCR with Tesseract: text, layout (paragraphs, headings, tables) and DOCX / searchable PDF output."""
import io
import os
import statistics

import cv2
import numpy as np
import pymupdf
import pytesseract
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.shared import Pt
from PIL import Image, ImageOps

from . import config

if config.TESSERACT:
    pytesseract.pytesseract.tesseract_cmd = config.TESSERACT

LANGS = {"en": "eng", "fr": "fra", "es": "spa", "de": "deu", "it": "ita", "pt": "por"}


# env var instead of --tessdata-dir: pytesseract keeps the quotes on Windows, which breaks paths
if config.TESSDATA_DIR:
    os.environ["TESSDATA_PREFIX"] = config.TESSDATA_DIR


def _tess_config(extra=""):
    return extra.strip()


def available_languages():
    try:
        have = set(pytesseract.get_languages(config=_tess_config()))
    except Exception:
        return []
    return [k for k, v in LANGS.items() if v in have]


def tess_lang(codes):
    """'fr,en' or ['fr','en'] -> 'fra+eng' (unknown codes dropped, default English)."""
    if isinstance(codes, str):
        codes = [c.strip() for c in codes.replace("+", ",").split(",")]
    out = [LANGS[c] for c in codes if c in LANGS]
    return "+".join(dict.fromkeys(out)) or "eng"


def prepare(img: Image.Image) -> Image.Image:
    """Orientation from EXIF, grayscale, upscale small images (Tesseract likes ~300 dpi text)."""
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    img = img.convert("L")
    if max(img.size) < 1800:
        f = 1800 / max(img.size)
        img = img.resize((int(img.width * f), int(img.height * f)), Image.LANCZOS)
    # no cutoff: on a sparse page the text is <1% of pixels and a cutoff would erase it
    return _remove_rules(ImageOps.autocontrast(img))


def _remove_rules(img):
    """Erase long horizontal/vertical lines (table borders): Tesseract skips text rows boxed by rules."""
    a = np.array(img)
    ink = (a < 128).astype(np.uint8) * 255
    # far longer than any glyph stroke, so large bold headings are left intact
    h_len, v_len = max(150, a.shape[1] // 12), max(150, a.shape[0] // 12)
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1)))
    rules |= cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len)))
    if not rules.any():
        return img
    a[cv2.dilate(rules, np.ones((3, 3), np.uint8)) > 0] = 255
    return Image.fromarray(a)


# ---------------------------------------------------------------- layout

def _units(img, lang):
    """Tesseract lines as units: {key, words:[(x0,y0,x1,y1,text)], x0,y0,x1,y1,h}."""
    d = pytesseract.image_to_data(img, lang=lang, config=_tess_config("--oem 1 --psm 3"),
                                  output_type=pytesseract.Output.DICT)
    units = {}
    for i, text in enumerate(d["text"]):
        text = (text or "").strip()
        if not text or float(d["conf"][i]) < 0:
            continue
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
        units.setdefault(key, []).append((x, y, x + w, y + h, text))
    out = []
    for key, words in units.items():  # dict keeps Tesseract reading order
        words.sort()
        out.append({
            "key": key, "words": words,
            "x0": min(w[0] for w in words), "y0": min(w[1] for w in words),
            "x1": max(w[2] for w in words), "y1": max(w[3] for w in words),
            "h": statistics.median(w[3] - w[1] for w in words),
        })
    return out


def _segments(unit):
    """Split a line on wide gaps (table columns)."""
    segs, cur = [], [unit["words"][0]]
    for w in unit["words"][1:]:
        if w[0] - cur[-1][2] > 1.8 * unit["h"]:
            segs.append(cur)
            cur = [w]
        else:
            cur.append(w)
    segs.append(cur)
    return [{"x0": s[0][0], "x1": s[-1][2], "text": " ".join(w[4] for w in s)} for s in segs]


def _rows(units):
    """Group units of all blocks into visual rows by vertical position."""
    rows = []
    for u in sorted(units, key=lambda u: (u["y0"] + u["y1"]) / 2):
        yc = (u["y0"] + u["y1"]) / 2
        if rows and abs(rows[-1]["yc"] - yc) < 0.6 * max(u["h"], rows[-1]["h"]):
            rows[-1]["units"].append(u)
        else:
            rows.append({"yc": yc, "h": u["h"], "units": [u]})
    for r in rows:
        r["units"].sort(key=lambda u: u["x0"])
        r["cells"] = [s for u in r["units"] for s in _segments(u)]
    return rows


def _tables(rows, page_width):
    """Runs of >=2 consecutive rows with >=2 short cells -> tables (list of rows of cells + unit ids)."""
    def tabular(r):
        return len(r["cells"]) >= 2 and all(len(c["text"]) <= 60 for c in r["cells"])

    tables, run = [], []
    for r in rows + [None]:
        if r is not None and tabular(r):
            run.append(r)
            continue
        if len(run) >= 2:
            tol = max(page_width * 0.02, 2 * statistics.median(x["h"] for x in run))
            anchors = []
            for x0 in sorted(c["x0"] for rr in run for c in rr["cells"]):
                if not anchors or x0 - anchors[-1][-1] > tol:
                    anchors.append([x0])
                else:
                    anchors[-1].append(x0)
            cols = [min(a) for a in anchors]
            if len(cols) >= 2:
                grid = []
                for rr in run:
                    line = [""] * len(cols)
                    for c in rr["cells"]:
                        idx = max(i for i, a in enumerate(cols) if a <= c["x0"] + tol)
                        line[idx] = (line[idx] + " " + c["text"]).strip()
                    grid.append(line)
                tables.append({"grid": grid, "ids": {id(u) for rr in run for u in rr["units"]}})
        run = []
    return tables


def analyse(img: Image.Image, lang="eng"):
    """Returns a list of blocks: {'type':'p'|'h1'|'h2', 'text', 'align'} or {'type':'table','grid'}."""
    img = prepare(img)
    units = _units(img, lang)
    if not units:
        return []
    med_h = statistics.median(u["h"] for u in units)
    left = min(u["x0"] for u in units)
    right = max(u["x1"] for u in units)
    tables = _tables(_rows(units), img.width)
    table_of = {uid: t for t in tables for uid in t["ids"]}

    blocks, emitted, para, para_key = [], set(), [], None

    def flush():
        nonlocal para
        if not para:
            return
        text = ""
        for u in para:
            line = " ".join(w[4] for w in u["words"])
            if text.endswith("-") and line[:1].islower():
                text = text[:-1] + line
            else:
                text = (text + " " + line).strip()
        h = statistics.median(u["h"] for u in para)
        kind = "h1" if h > 1.8 * med_h else "h2" if h > 1.35 * med_h else "p"
        x0, x1 = min(u["x0"] for u in para), max(u["x1"] for u in para)
        centered = (x1 - x0) < 0.7 * (right - left) and abs((x0 - left) - (right - x1)) < 0.08 * (right - left)
        blocks.append({"type": kind, "text": text, "align": "center" if centered else "left",
                       "size": round(11 * h / med_h, 1)})
        para = []

    for u in units:
        t = table_of.get(id(u))
        if t is not None:
            flush()
            if id(t) not in emitted:
                emitted.add(id(t))
                blocks.append({"type": "table", "grid": t["grid"]})
            continue
        key = u["key"][:2]
        if key != para_key:
            flush()
            para_key = key
        para.append(u)
    flush()
    return blocks


def blocks_to_text(blocks):
    out = []
    for b in blocks:
        if b["type"] == "table":
            out.append("\n".join("\t".join(r) for r in b["grid"]))
        else:
            out.append(b["text"])
    return "\n\n".join(out)


def write_docx(pages_blocks, out_path):
    doc = Document()
    doc.styles["Normal"].font.size = Pt(11)
    for i, blocks in enumerate(pages_blocks):
        if i:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        for b in blocks:
            if b["type"] == "table":
                ncols = max(len(r) for r in b["grid"])
                table = doc.add_table(rows=len(b["grid"]), cols=ncols)
                table.style = "Table Grid"
                for r, row in enumerate(b["grid"]):
                    for c, val in enumerate(row):
                        table.cell(r, c).text = val
                doc.add_paragraph()
                continue
            if b["type"] in ("h1", "h2"):
                p = doc.add_heading(b["text"], level=1 if b["type"] == "h1" else 2)
            else:
                p = doc.add_paragraph(b["text"])
            if b.get("align") == "center":
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.save(out_path)


def images_to_docx(images, out_path, lang="eng", progress=None):
    """images: list of PIL images (one per page). Returns recognised plain text."""
    pages = []
    for i, img in enumerate(images):
        pages.append(analyse(img, lang))
        if progress:
            progress((i + 1) / len(images))
    write_docx(pages, out_path)
    return "\n\n".join(blocks_to_text(p) for p in pages)


def searchable_pdf(images, out_path, lang="eng", progress=None):
    """Image pages -> PDF with an invisible text layer (selectable, searchable). Returns text."""
    out = pymupdf.open()
    texts = []
    for i, img in enumerate(images):
        img = ImageOps.exif_transpose(img).convert("RGB")
        pdf = pytesseract.image_to_pdf_or_hocr(img, extension="pdf", lang=lang, config=_tess_config("--oem 1"))
        with pymupdf.open("pdf", pdf) as page_doc:
            texts.append(page_doc[0].get_text())
            out.insert_pdf(page_doc)
        if progress:
            progress((i + 1) / len(images))
    out.save(out_path, garbage=3, deflate=True)
    return "\n\n".join(texts)


def page_images(pdf_path, dpi=300, pages=None):
    """Render PDF pages to PIL images (for OCR)."""
    with pymupdf.open(pdf_path) as doc:
        for n in (pages or range(doc.page_count)):
            pix = doc[n].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            yield Image.open(io.BytesIO(pix.tobytes("png")))
