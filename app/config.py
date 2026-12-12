import os
import secrets
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_file():
    # minimal .env loader: KEY=VALUE lines, real env vars win
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.split(" #")[0].strip().strip('"'))


_load_env_file()


def env(key, default=None):
    return os.environ.get(key, default)


ENV = env("APP_ENV", "development")
# cache-busting version for /static files (changes whenever a static file changes)
ASSET_V = str(int(max((p.stat().st_mtime for p in (ROOT / "app" / "static").rglob("*") if p.is_file()), default=0)))
PROD = ENV == "production"
BASE_URL = env("BASE_URL", "http://localhost:8000").rstrip("/")
SITE_NAME = env("SITE_NAME", "Papyfy")
SECRET_KEY = env("SECRET_KEY") or ("" if PROD else "dev-" + secrets.token_hex(16))
if PROD and len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY (32+ chars) is required in production")

DATA_DIR = Path(env("DATA_DIR", str(ROOT / "data")))
DATABASE_URL = env("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'papyfy.db').as_posix()}")
TMP_DIR = Path(env("TMP_DIR", str(DATA_DIR / "tmp")))
FILE_TTL_MINUTES = int(env("FILE_TTL_MINUTES", "60"))
WORKERS = int(env("WORKERS", "2"))
JOB_TIMEOUT_SECONDS = int(env("JOB_TIMEOUT_SECONDS", "300"))
ADMIN_EMAIL = (env("ADMIN_EMAIL") or "").lower()


def _find(exe, *candidates):
    found = shutil.which(exe)
    if found:
        return found
    for c in candidates:
        if Path(c).exists():
            return c
    return None


SOFFICE = env("SOFFICE_PATH") or _find("soffice", r"C:\Program Files\LibreOffice\program\soffice.exe", "/usr/bin/soffice")
TESSERACT = env("TESSERACT_PATH") or _find("tesseract", r"C:\Program Files\Tesseract-OCR\tesseract.exe", "/usr/bin/tesseract")
TESSDATA_DIR = env("TESSDATA_DIR") or (str(ROOT / "tessdata") if (ROOT / "tessdata").exists() else None)
CLAMAV_HOST = env("CLAMAV_HOST")  # optional "host:port" of clamd
CLAMAV_PORT = int(env("CLAMAV_PORT", "3310"))

STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", "")
STRIPE_PUBLISHABLE_KEY = env("STRIPE_PUBLISHABLE_KEY", "")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", "")

SMTP_HOST = env("SMTP_HOST")
SMTP_PORT = int(env("SMTP_PORT", "587"))
SMTP_USER = env("SMTP_USER")
SMTP_PASSWORD = env("SMTP_PASSWORD")
MAIL_FROM = env("MAIL_FROM", "no-reply@localhost")
CONTACT_EMAIL = env("CONTACT_EMAIL", "contact@example.com")

# Legal identity shown in the legal pages (to fill before launch)
COMPANY_NAME = env("COMPANY_NAME", "[Raison sociale à compléter]")
COMPANY_ADDRESS = env("COMPANY_ADDRESS", "[Adresse à compléter]")
COMPANY_ID = env("COMPANY_ID", "[SIRET à compléter]")
COMPANY_PHONE = env("COMPANY_PHONE", "[Téléphone à compléter]")
PUBLICATION_DIRECTOR = env("PUBLICATION_DIRECTOR", "[Directeur de la publication à compléter]")
VAT_NOTE = env("VAT_NOTE", "Prix TTC.")  # e.g. "TVA non applicable, art. 293 B du CGI" under the VAT franchise
MEDIATOR = env("MEDIATOR", "[médiateur à compléter]")
HOSTING_PROVIDER = env("HOSTING_PROVIDER", "[Hébergeur à compléter]")
SOURCE_URL = env("SOURCE_URL", "[lien du dépôt de code source à compléter]")  # AGPL: PyMuPDF
