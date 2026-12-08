import json
from functools import lru_cache
from pathlib import Path

LANGS = ["en", "fr", "es", "de", "it", "pt"]
DEFAULT = "en"
LOCALE_DIR = Path(__file__).parent / "locales"

# Localized slugs of public pages (SEO). Account pages use plain English slugs and are noindex.
PAGES = {
    "tools":   {"en": "tools", "fr": "outils", "es": "herramientas", "de": "werkzeuge", "it": "strumenti", "pt": "ferramentas"},
    "pricing": {"en": "pricing", "fr": "tarifs", "es": "precios", "de": "preise", "it": "prezzi", "pt": "precos"},
    "about":   {"en": "about", "fr": "a-propos", "es": "sobre-nosotros", "de": "ueber-uns", "it": "chi-siamo", "pt": "sobre"},
    "contact": {"en": "contact", "fr": "contact", "es": "contacto", "de": "kontakt", "it": "contatti", "pt": "contacto"},
    "faq":     {"en": "faq", "fr": "faq", "es": "preguntas-frecuentes", "de": "faq", "it": "faq", "pt": "perguntas-frequentes"},
    "privacy": {"en": "privacy", "fr": "confidentialite", "es": "privacidad", "de": "datenschutz", "it": "privacy", "pt": "privacidade"},
    "terms":   {"en": "terms", "fr": "conditions-generales", "es": "condiciones", "de": "agb", "it": "termini", "pt": "termos"},
    "cookies": {"en": "cookies", "fr": "cookies", "es": "cookies", "de": "cookies", "it": "cookie", "pt": "cookies"},
    "legal":   {"en": "legal-notice", "fr": "mentions-legales", "es": "aviso-legal", "de": "impressum", "it": "note-legali", "pt": "informacao-legal"},
    "blog":    {"en": "blog", "fr": "blog", "es": "blog", "de": "blog", "it": "blog", "pt": "blog"},
    "free_converter": {"en": "free-pdf-converter", "fr": "convertisseur-pdf-gratuit", "es": "conversor-pdf-gratis", "de": "kostenloser-pdf-konverter", "it": "convertitore-pdf-gratis", "pt": "conversor-pdf-gratis"},
}


@lru_cache(maxsize=None)
def bundle(lang):
    return json.loads((LOCALE_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def _get(data, key):
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def t(lang, key, **kw):
    """Translate 'ui.key' style keys, fall back to English, then to the key itself."""
    val = _get(bundle(lang), key)
    if val is None:
        val = _get(bundle(DEFAULT), key)
    if val is None:
        return key
    if kw and isinstance(val, str):
        try:
            return val.format(**kw)
        except (KeyError, IndexError):
            return val
    return val


def page_by_slug(lang, slug):
    for pid, slugs in PAGES.items():
        if slugs.get(lang) == slug:
            return pid
    return None


def best_lang(accept_language: str):
    for part in (accept_language or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in LANGS:
            return code
    return DEFAULT


def check_bundles():
    """Every language must define the same UI and tool keys as English (used by tests)."""
    ref = bundle(DEFAULT)
    missing = {}
    for lang in LANGS:
        b = bundle(lang)
        miss = [k for k in ref["ui"] if k not in b["ui"]] + [f"errors.{k}" for k in ref["ui"]["errors"] if k not in b["ui"].get("errors", {})]
        miss += [f"tools.{k}" for k in ref["tools"] if k not in b.get("tools", {})]
        if miss:
            missing[lang] = miss
    return missing
