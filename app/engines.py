"""Conversion engines. Pure functions: input files -> output files in `out` dir.

Each engine has the signature  fn(inputs: list[Path], out: Path, opts: dict, progress) -> dict
and returns {"file": Path, ...extra} where extra may hold "text" (preview) or stats.
"""
import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from . import config, ocr

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:  # HEIC support is optional
    pass

Image.MAX_IMAGE_PIXELS = 120_000_000  # decompression-bomb guard


class EngineError(Exception):
    """Error shown to the user (message key + optional detail)."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def parse_pages(spec, count):
    """'1-3, 5, 8-' -> [0,1,2,4,7..count-1]. Empty spec -> all pages. 1-based input."""
    spec = (spec or "").replace(" ", "")
    if not spec:
        return list(range(count))
    pages = []
    for part in spec.split(","):
        if not part:
            continue
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                a = int(a) if a else 1
                b = int(b) if b else count
            else:
                a = b = int(part)
        except ValueError:
            raise EngineError("bad_pages", part)
        if a < 1 or b > count or a > b:
            raise EngineError("bad_pages", part)
        pages.extend(range(a - 1, b))
    return pages


def _open_pdf(path, password=None):
    try:
        doc = pymupdf.open(path)
    except Exception:
        raise EngineError("corrupt_file")
    if doc.needs_pass and not (password and doc.authenticate(password)):
        doc.close()
        raise EngineError("pdf_password")
    return doc


def _zip(files, out_path):
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, Path(f).name)
    return out_path


def _stem(path):
    return Path(path).stem


def load_images(path):
    """All frames of an image file (multi-page TIFF -> several)."""
    try:
        img = Image.open(path)
        frames = []
        for i in range(getattr(img, "n_frames", 1)):
            img.seek(i)
            frames.append(img.copy())
        return frames
    except Exception:
        raise EngineError("corrupt_file")


def check_ocr_pages(n, opts):
    limit = opts.get("max_ocr_pages")
    if limit and n > limit:
        raise EngineError("ocr_page_limit", str(limit))


def has_text_layer(doc, min_chars_per_page=25):
    chars = sum(len(p.get_text().strip()) for p in doc)
    return chars >= min_chars_per_page * max(doc.page_count, 1)


# ---------------------------------------------------------------- PDF -> Word

def pdf_to_word(inputs, out, opts, progress):
    src = inputs[0]
    target = out / f"{_stem(src)}.docx"
    with _open_pdf(src) as doc:
        scanned = not has_text_layer(doc)
        pages = doc.page_count
    if scanned:  # image-only PDF: OCR it
        check_ocr_pages(pages, opts)
        text = ocr.images_to_docx(list(ocr.page_images(src, dpi=300)), target, ocr.tess_lang(opts.get("lang", "en")), progress)
        return {"file": target, "text": text[:5000], "ocr": True, "pages": pages}
    from pdf2docx import Converter
    cv = Converter(str(src))
    try:
        cv.convert(str(target), multi_processing=False)
    except Exception as e:
        raise EngineError("conversion_failed", type(e).__name__)
    finally:
        cv.close()
    progress(1)
    return {"file": target, "ocr": False, "pages": pages}


# ---------------------------------------------------------------- Image -> Word / OCR

def image_to_word(inputs, out, opts, progress):
    images = [im for p in inputs for im in load_images(p)]
    check_ocr_pages(len(images), opts)
    name = _stem(inputs[0]) if len(inputs) == 1 else "images"
    target = out / f"{name}.docx"
    text = ocr.images_to_docx(images, target, ocr.tess_lang(opts.get("lang", "en")), progress)
    if not text.strip():
        raise EngineError("no_text_found")
    return {"file": target, "text": text[:5000]}


def ocr_tool(inputs, out, opts, progress):
    """PDF or images -> searchable PDF (default) or plain text."""
    lang = ocr.tess_lang(opts.get("lang", "en"))
    src = inputs[0]
    if Path(src).suffix.lower() == ".pdf":
        with _open_pdf(src) as doc:
            pages = parse_pages(opts.get("pages"), doc.page_count)
        images = list(ocr.page_images(src, dpi=300, pages=pages))
        name = _stem(src)
    else:
        images = [im for p in inputs for im in load_images(p)]
        name = _stem(src) if len(inputs) == 1 else "ocr"
    check_ocr_pages(len(images), opts)
    if opts.get("output") == "txt":
        target = out / f"{name}.txt"
        texts = []
        for i, img in enumerate(images):
            texts.append(ocr.blocks_to_text(ocr.analyse(img, lang)))
            progress((i + 1) / len(images))
        text = "\n\n".join(texts)
        target.write_text(text, encoding="utf-8")
    else:
        target = out / f"{name}-ocr.pdf"
        text = ocr.searchable_pdf(images, target, lang, progress)
    return {"file": target, "text": text[:5000]}


# ---------------------------------------------------------------- Word -> PDF

def word_to_pdf(inputs, out, opts, progress):
    if not config.SOFFICE:
        raise EngineError("engine_unavailable", "LibreOffice")
    src = inputs[0]
    # a private LibreOffice profile per job allows parallel conversions
    with tempfile.TemporaryDirectory(dir=out) as profile:
        cmd = [config.SOFFICE, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--norestore",
               "--nologo", "--convert-to", "pdf", "--outdir", str(out), str(src)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=config.JOB_TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired:
            raise EngineError("timeout")
    produced = out / f"{_stem(src)}.pdf"
    if not produced.exists():
        raise EngineError("conversion_failed", "LibreOffice")
    progress(1)
    return {"file": produced}


# ---------------------------------------------------------------- PDF -> images

def pdf_to_image(inputs, out, opts, progress):
    fmt = "png" if opts.get("format") == "png" else "jpg"
    dpi = max(50, min(int(opts.get("dpi") or 150), 600))
    src = inputs[0]
    files = []
    with _open_pdf(src) as doc:
        pages = parse_pages(opts.get("pages"), doc.page_count)
        for i, n in enumerate(pages):
            pix = doc[n].get_pixmap(dpi=dpi, alpha=False)
            f = out / f"{_stem(src)}-{n + 1}.{fmt}"
            if fmt == "png":
                pix.save(f)
            else:
                pix.pil_save(f, format="JPEG", quality=90, optimize=True)
            files.append(f)
            progress((i + 1) / len(pages))
    if len(files) == 1:
        return {"file": files[0]}
    return {"file": _zip(files, out / f"{_stem(src)}-{fmt}.zip"), "count": len(files)}


# ---------------------------------------------------------------- Images -> PDF

PAGE_SIZES = {"a4": pymupdf.paper_rect("a4"), "letter": pymupdf.paper_rect("letter")}


def image_to_pdf(inputs, out, opts, progress):
    size = opts.get("pagesize", "a4")
    landscape = opts.get("orientation") == "landscape"
    margin = 0 if size == "fit" else 28
    pdf = pymupdf.open()
    images = [im for p in inputs for im in load_images(p)]
    for i, img in enumerate(images):
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        if size == "fit":
            rect = pymupdf.Rect(0, 0, img.width * 72 / 96, img.height * 72 / 96)
        else:
            rect = PAGE_SIZES.get(size, PAGE_SIZES["a4"])
            if landscape or (opts.get("orientation") == "auto" and img.width > img.height):
                rect = pymupdf.Rect(0, 0, rect.height, rect.width)
        page = pdf.new_page(width=rect.width, height=rect.height)
        page.insert_image(page.rect + (margin, margin, -margin, -margin), stream=buf.getvalue(), keep_proportion=True)
        progress((i + 1) / len(images))
    name = _stem(inputs[0]) if len(inputs) == 1 else "images"
    target = out / f"{name}.pdf"
    pdf.save(target, garbage=3, deflate=True)
    return {"file": target, "pages": len(images)}


# ---------------------------------------------------------------- Merge / split / organize

def merge(inputs, out, opts, progress):
    if len(inputs) < 2:
        raise EngineError("need_two_files")
    ranges = opts.get("ranges") or []  # optional page selection per file
    result = pymupdf.open()
    for i, src in enumerate(inputs):
        with _open_pdf(src) as doc:
            spec = ranges[i] if i < len(ranges) else ""
            for n in parse_pages(spec, doc.page_count):
                result.insert_pdf(doc, from_page=n, to_page=n)
        progress((i + 1) / len(inputs))
    target = out / "merged.pdf"
    result.save(target, garbage=3, deflate=True)
    return {"file": target, "pages": result.page_count}


def split(inputs, out, opts, progress):
    """mode 'ranges': '1-3,4-6' -> one file per range ; 'each': one file per page ; 'extract': pages -> one file."""
    src = inputs[0]
    mode = opts.get("mode", "each")
    files = []
    with _open_pdf(src) as doc:
        if mode == "extract":
            groups = [parse_pages(opts.get("pages"), doc.page_count)]
        elif mode == "ranges":
            groups = [parse_pages(r, doc.page_count) for r in (opts.get("pages") or "").split(",") if r.strip()]
            if not groups:
                raise EngineError("bad_pages", "")
        else:
            groups = [[n] for n in range(doc.page_count)]
        for i, g in enumerate(groups):
            part = pymupdf.open()
            for n in g:
                part.insert_pdf(doc, from_page=n, to_page=n)
            label = f"{g[0] + 1}" if len(g) == 1 else f"{g[0] + 1}-{g[-1] + 1}"
            f = out / f"{_stem(src)}-{label}.pdf"
            part.save(f, garbage=3, deflate=True)
            files.append(f)
            progress((i + 1) / len(groups))
    if len(files) == 1:
        return {"file": files[0]}
    return {"file": _zip(files, out / f"{_stem(src)}-split.zip"), "count": len(files)}


def organize(inputs, out, opts, progress, suffix="organized"):
    """opts.pages = [{"n": 1-based source page, "rotate": 0|90|180|270}, ...] in the wanted order.
    Pages left out are deleted."""
    src = inputs[0]
    plan = opts.get("pages")
    with _open_pdf(src) as doc:
        if not plan:
            plan = [{"n": i + 1, "rotate": 0} for i in range(doc.page_count)]
        result = pymupdf.open()
        for item in plan:
            n = int(item["n"]) - 1
            if not 0 <= n < doc.page_count:
                raise EngineError("bad_pages", str(n + 1))
            result.insert_pdf(doc, from_page=n, to_page=n)
            rot = int(item.get("rotate", 0)) % 360
            if rot % 90:
                raise EngineError("bad_rotation")
            page = result[-1]
            page.set_rotation((page.rotation + rot) % 360)
    if not result.page_count:
        raise EngineError("no_pages_left")
    target = out / f"{_stem(src)}-{suffix}.pdf"
    result.save(target, garbage=3, deflate=True)
    progress(1)
    return {"file": target, "pages": result.page_count}


def rotate(inputs, out, opts, progress):
    src = inputs[0]
    angle = int(opts.get("angle", 90))
    with _open_pdf(src) as doc:
        plan = [{"n": n + 1, "rotate": angle if n in set(parse_pages(opts.get("pages"), doc.page_count)) else 0}
                for n in range(doc.page_count)]
    return organize(inputs, out, {"pages": plan}, progress, suffix="rotated")


# ---------------------------------------------------------------- Compress

COMPRESSION = {  # dpi_threshold, dpi_target, jpeg quality
    "low": (220, 200, 85),
    "medium": (160, 144, 70),
    "high": (110, 96, 50),
}


def compress(inputs, out, opts, progress):
    src = inputs[0]
    level = opts.get("level", "medium")
    threshold, target_dpi, quality = COMPRESSION.get(level, COMPRESSION["medium"])
    target = out / f"{_stem(src)}-compressed.pdf"
    with _open_pdf(src) as doc:
        doc.rewrite_images(dpi_threshold=threshold, dpi_target=target_dpi, quality=quality)
        doc.subset_fonts()
        doc.scrub(metadata=False, xml_metadata=False, thumbnails=True, reset_fields=False, reset_responses=False)
        doc.save(target, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1)
    before, after = os.path.getsize(src), os.path.getsize(target)
    if after >= before:  # never return a bigger file
        shutil.copyfile(src, target)
        after = before
    progress(1)
    return {"file": target, "before": before, "after": after}


# ---------------------------------------------------------------- Security

def protect(inputs, out, opts, progress):
    password = opts.get("password") or ""
    if len(password) < 4:
        raise EngineError("password_too_short")
    src = inputs[0]
    target = out / f"{_stem(src)}-protected.pdf"
    with _open_pdf(src) as doc:
        if doc.is_encrypted:
            raise EngineError("already_encrypted")
        doc.save(target, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password,
                 garbage=3, deflate=True)
    progress(1)
    return {"file": target}


def unlock(inputs, out, opts, progress):
    """Removes protection only with the document's password (the user must own the rights)."""
    src = inputs[0]
    doc = pymupdf.open(src)
    if not doc.needs_pass and not doc.is_encrypted:
        doc.close()
        raise EngineError("not_encrypted")
    if doc.needs_pass and not doc.authenticate(opts.get("password") or ""):
        doc.close()
        raise EngineError("pdf_password")
    target = out / f"{_stem(src)}-unlocked.pdf"
    doc.save(target, encryption=pymupdf.PDF_ENCRYPT_NONE, garbage=3, deflate=True)
    doc.close()
    progress(1)
    return {"file": target}


# ---------------------------------------------------------------- Stamping

def _anchor(rect, position, w, h, margin=24):
    x = {"left": rect.x0 + margin, "center": (rect.width - w) / 2, "right": rect.x1 - margin - w}
    y = {"top": rect.y0 + margin, "bottom": rect.y1 - margin - h}
    vert, horiz = (position or "bottom-center").split("-")
    return pymupdf.Point(x.get(horiz, x["center"]), y.get(vert, y["bottom"]) + h * 0.8)


def page_numbers(inputs, out, opts, progress):
    src = inputs[0]
    fmt = opts.get("format") or "{n}"
    start = int(opts.get("start") or 1)
    size = 10
    with _open_pdf(src) as doc:
        total = doc.page_count
        for i, page in enumerate(doc):
            label = fmt.replace("{n}", str(i + start)).replace("{total}", str(total + start - 1))
            w = pymupdf.get_text_length(label, fontname="helv", fontsize=size)
            page.insert_text(_anchor(page.rect, opts.get("position"), w, size), label, fontsize=size,
                             fontname="helv", color=(0.2, 0.2, 0.2), rotate=0, morph=None)
        target = out / f"{_stem(src)}-numbered.pdf"
        doc.save(target, garbage=3, deflate=True)
    progress(1)
    return {"file": target}


def watermark(inputs, out, opts, progress):
    src = inputs[0]
    text = (opts.get("text") or "").strip()[:80]
    if not text:
        raise EngineError("watermark_empty")
    opacity = max(0.05, min(float(opts.get("opacity") or 0.25), 1))
    with _open_pdf(src) as doc:
        for page in doc:
            r = page.rect
            size = max(18, min(r.width, r.height) / max(len(text), 6) * 1.4)
            w = pymupdf.get_text_length(text, fontname="helv", fontsize=size)
            center = pymupdf.Point(r.width / 2, r.height / 2)
            mat = pymupdf.Matrix(-45)  # diagonal, bottom-left to top-right
            page.insert_text(pymupdf.Point(center.x - w / 2, center.y + size / 3), text, fontsize=size,
                             fontname="helv", color=(0.5, 0.5, 0.5), fill_opacity=opacity,
                             stroke_opacity=opacity, morph=(center, mat), overlay=True)
        target = out / f"{_stem(src)}-watermarked.pdf"
        doc.save(target, garbage=3, deflate=True)
    progress(1)
    return {"file": target}


# ---------------------------------------------------------------- Extraction

def extract_text(inputs, out, opts, progress):
    src = inputs[0]
    with _open_pdf(src) as doc:
        if not has_text_layer(doc):
            return ocr_tool(inputs, out, {**opts, "output": "txt"}, progress)
        text = "\n\n".join(page.get_text() for page in doc)
    target = out / f"{_stem(src)}.txt"
    target.write_text(text, encoding="utf-8")
    progress(1)
    return {"file": target, "text": text[:5000]}


def extract_images(inputs, out, opts, progress):
    src = inputs[0]
    files, seen = [], set()
    with _open_pdf(src) as doc:
        for pno, page in enumerate(doc):
            for img in page.get_images(full=True):
                xref = img[0]
                if xref in seen:
                    continue
                seen.add(xref)
                data = doc.extract_image(xref)
                if not data or data["width"] < 32 or data["height"] < 32:
                    continue
                f = out / f"page{pno + 1}-img{len(files) + 1}.{data['ext']}"
                f.write_bytes(data["image"])
                files.append(f)
            progress((pno + 1) / doc.page_count)
    if not files:
        raise EngineError("no_images_found")
    return {"file": _zip(files, out / f"{_stem(src)}-images.zip"), "count": len(files)}


ENGINES = {
    "pdf_to_word": pdf_to_word,
    "image_to_word": image_to_word,
    "word_to_pdf": word_to_pdf,
    "pdf_to_jpg": lambda i, o, opts, p: pdf_to_image(i, o, {**opts, "format": "jpg"}, p),
    "pdf_to_png": lambda i, o, opts, p: pdf_to_image(i, o, {**opts, "format": "png"}, p),
    "image_to_pdf": image_to_pdf,
    "merge": merge,
    "split": split,
    "compress": compress,
    "organize": organize,
    "rotate": rotate,
    "ocr": ocr_tool,
    "protect": protect,
    "unlock": unlock,
    "page_numbers": page_numbers,
    "watermark": watermark,
    "extract_text": extract_text,
    "extract_images": extract_images,
}


def run(tool, inputs, out, opts=None, progress=None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        return ENGINES[tool]([Path(p) for p in inputs], out, opts or {}, progress or (lambda f: None))
    except ocr.pytesseract.TesseractNotFoundError:
        raise EngineError("engine_unavailable", "Tesseract")
