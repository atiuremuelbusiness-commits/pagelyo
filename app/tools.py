"""Tool catalogue: accepted inputs, how files are combined, plan requirements, UI options, localized slugs."""

IMAGES = {"jpg", "png", "webp", "tiff", "heic"}
WORD = {"docx", "odt", "doc"}

# combine: "one" = one input file ; "many" = all files into one result ; batch tools run file by file (zip)
TOOLS = {
    "pdf_to_word":    {"accept": {"pdf"}, "combine": "one", "cat": "convert", "options": ["lang"]},
    "image_to_word":  {"accept": IMAGES, "combine": "many", "cat": "ocr", "options": ["lang"]},
    "word_to_pdf":    {"accept": WORD, "combine": "one", "cat": "convert", "options": []},
    "pdf_to_jpg":     {"accept": {"pdf"}, "combine": "one", "cat": "convert", "options": ["dpi", "pages"]},
    "pdf_to_png":     {"accept": {"pdf"}, "combine": "one", "cat": "convert", "options": ["dpi", "pages"]},
    "image_to_pdf":   {"accept": IMAGES, "combine": "many", "cat": "convert", "options": ["pagesize", "orientation"]},
    "merge":          {"accept": {"pdf"}, "combine": "many", "cat": "organize", "options": ["ranges"]},
    "split":          {"accept": {"pdf"}, "combine": "one", "cat": "organize", "options": ["split_mode", "pages"]},
    "compress":       {"accept": {"pdf"}, "combine": "one", "cat": "optimize", "options": ["level"]},
    "organize":       {"accept": {"pdf"}, "combine": "one", "cat": "organize", "options": ["page_editor"]},
    "rotate":         {"accept": {"pdf"}, "combine": "one", "cat": "organize", "options": ["angle", "pages"]},
    "ocr":            {"accept": {"pdf"} | IMAGES, "combine": "one", "cat": "ocr", "options": ["lang", "ocr_output", "pages"]},
    "protect":        {"accept": {"pdf"}, "combine": "one", "cat": "security", "options": ["password"]},
    "unlock":         {"accept": {"pdf"}, "combine": "one", "cat": "security", "options": ["password"]},
    "page_numbers":   {"accept": {"pdf"}, "combine": "one", "cat": "edit", "options": ["position", "number_format"]},
    "watermark":      {"accept": {"pdf"}, "combine": "one", "cat": "edit", "options": ["wm_text", "opacity"]},
    "extract_text":   {"accept": {"pdf"}, "combine": "one", "cat": "extract", "options": ["lang"]},
    "extract_images": {"accept": {"pdf"}, "combine": "one", "cat": "extract", "options": []},
}

# Localized URL slugs (SEO). Keys must exist for every language.
SLUGS = {
    "pdf_to_word":    {"en": "pdf-to-word", "fr": "pdf-en-word", "es": "pdf-a-word", "de": "pdf-in-word", "it": "pdf-in-word", "pt": "pdf-para-word"},
    "image_to_word":  {"en": "image-to-word", "fr": "image-en-word", "es": "imagen-a-word", "de": "bild-in-word", "it": "immagine-in-word", "pt": "imagem-para-word"},
    "word_to_pdf":    {"en": "word-to-pdf", "fr": "word-en-pdf", "es": "word-a-pdf", "de": "word-in-pdf", "it": "word-in-pdf", "pt": "word-para-pdf"},
    "pdf_to_jpg":     {"en": "pdf-to-jpg", "fr": "pdf-en-jpg", "es": "pdf-a-jpg", "de": "pdf-in-jpg", "it": "pdf-in-jpg", "pt": "pdf-para-jpg"},
    "pdf_to_png":     {"en": "pdf-to-png", "fr": "pdf-en-png", "es": "pdf-a-png", "de": "pdf-in-png", "it": "pdf-in-png", "pt": "pdf-para-png"},
    "image_to_pdf":   {"en": "jpg-to-pdf", "fr": "jpg-en-pdf", "es": "jpg-a-pdf", "de": "jpg-in-pdf", "it": "jpg-in-pdf", "pt": "jpg-para-pdf"},
    "merge":          {"en": "merge-pdf", "fr": "fusionner-pdf", "es": "unir-pdf", "de": "pdf-zusammenfuegen", "it": "unire-pdf", "pt": "juntar-pdf"},
    "split":          {"en": "split-pdf", "fr": "diviser-pdf", "es": "dividir-pdf", "de": "pdf-teilen", "it": "dividere-pdf", "pt": "dividir-pdf"},
    "compress":       {"en": "compress-pdf", "fr": "compresser-pdf", "es": "comprimir-pdf", "de": "pdf-komprimieren", "it": "comprimere-pdf", "pt": "comprimir-pdf"},
    "organize":       {"en": "organize-pdf", "fr": "organiser-pdf", "es": "organizar-pdf", "de": "pdf-organisieren", "it": "organizzare-pdf", "pt": "organizar-pdf"},
    "rotate":         {"en": "rotate-pdf", "fr": "pivoter-pdf", "es": "rotar-pdf", "de": "pdf-drehen", "it": "ruotare-pdf", "pt": "girar-pdf"},
    "ocr":            {"en": "pdf-ocr", "fr": "ocr-pdf", "es": "ocr-pdf", "de": "pdf-ocr", "it": "ocr-pdf", "pt": "ocr-pdf"},
    "protect":        {"en": "protect-pdf", "fr": "proteger-pdf", "es": "proteger-pdf", "de": "pdf-schuetzen", "it": "proteggere-pdf", "pt": "proteger-pdf"},
    "unlock":         {"en": "unlock-pdf", "fr": "deverrouiller-pdf", "es": "desbloquear-pdf", "de": "pdf-entsperren", "it": "sbloccare-pdf", "pt": "desbloquear-pdf"},
    "page_numbers":   {"en": "add-page-numbers", "fr": "numeroter-pdf", "es": "numerar-pdf", "de": "seitenzahlen-einfuegen", "it": "numerare-pdf", "pt": "numerar-pdf"},
    "watermark":      {"en": "watermark-pdf", "fr": "filigrane-pdf", "es": "marca-de-agua-pdf", "de": "pdf-wasserzeichen", "it": "filigrana-pdf", "pt": "marca-dagua-pdf"},
    "extract_text":   {"en": "pdf-to-text", "fr": "pdf-en-texte", "es": "pdf-a-texto", "de": "pdf-in-text", "it": "pdf-in-testo", "pt": "pdf-para-texto"},
    "extract_images": {"en": "extract-images-from-pdf", "fr": "extraire-images-pdf", "es": "extraer-imagenes-pdf", "de": "bilder-aus-pdf-extrahieren", "it": "estrarre-immagini-pdf", "pt": "extrair-imagens-pdf"},
}

# Extra SEO landing pages: same engine, keyword-specific copy. (variant id -> tool, accepted subset, slugs)
VARIANTS = {
    "jpg_to_word": {"tool": "image_to_word", "fmt": "JPG", "slugs": {"en": "jpg-to-word", "fr": "jpg-en-word", "es": "jpg-a-word", "de": "jpg-in-word", "it": "jpg-in-word", "pt": "jpg-para-word"}},
    "png_to_word": {"tool": "image_to_word", "fmt": "PNG", "slugs": {"en": "png-to-word", "fr": "png-en-word", "es": "png-a-word", "de": "png-in-word", "it": "png-in-word", "pt": "png-para-word"}},
    "pdf_to_docx": {"tool": "pdf_to_word", "fmt": "DOCX", "slugs": {"en": "convert-pdf-to-docx", "fr": "convertir-pdf-en-docx", "es": "convertir-pdf-a-docx", "de": "pdf-in-docx-umwandeln", "it": "convertire-pdf-in-docx", "pt": "converter-pdf-para-docx"}},
}

CATEGORIES = ["convert", "ocr", "organize", "optimize", "edit", "security", "extract"]

# Featured on the home page, in this order
FEATURED = ["pdf_to_word", "image_to_word", "word_to_pdf", "pdf_to_jpg", "image_to_pdf", "merge",
            "split", "compress", "organize", "ocr"]


def tool_by_slug(lang, slug):
    for tid, slugs in SLUGS.items():
        if slugs.get(lang) == slug:
            return tid, None
    for vid, v in VARIANTS.items():
        if v["slugs"].get(lang) == slug:
            return v["tool"], vid
    return None, None


assert all(set(s) == {"en", "fr", "es", "de", "it", "pt"} for s in SLUGS.values()), "missing slug translation"
assert set(SLUGS) == set(TOOLS)
