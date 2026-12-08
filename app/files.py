"""Upload handling: streamed size limit, real type detection by content, zip-bomb guard, optional ClamAV."""
import secrets
import socket
import struct
import zipfile
from pathlib import Path

from PIL import Image

from . import config

CHUNK = 1024 * 1024


class UploadError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail


def sniff(head: bytes):
    """Detect the real file kind from its first bytes (never trust the extension)."""
    if head.startswith(b"%PDF-") or b"%PDF-" in head[:1024]:
        return "pdf"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis", b"hevc"):
        return "heic"
    if head.startswith(b"PK\x03\x04"):
        return "zip"  # refined by check_office()
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "doc"  # legacy Office (OLE2)
    return None


def check_office(path: Path):
    """A .docx/.odt is a zip: verify its structure and guard against zip bombs."""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            total = sum(i.file_size for i in z.infolist())
            if total > 300 * CHUNK or len(names) > 5000:
                raise UploadError("suspicious_file")
            if "word/document.xml" in names:
                return "docx"
            if "mimetype" in names and z.read("mimetype").startswith(b"application/vnd.oasis.opendocument.text"):
                return "odt"
    except zipfile.BadZipFile:
        pass
    raise UploadError("bad_type")


def check_image(path: Path):
    try:
        with Image.open(path) as im:
            im.verify()
    except Image.DecompressionBombError:
        raise UploadError("suspicious_file")
    except Exception:
        raise UploadError("corrupt_file")


def clamav_clean(path: Path) -> bool:
    """Scan with clamd INSTREAM if CLAMAV_HOST is set. Returns True when clean (or scanner not configured)."""
    if not config.CLAMAV_HOST:
        return True
    with socket.create_connection((config.CLAMAV_HOST, config.CLAMAV_PORT), timeout=30) as s:
        s.sendall(b"zINSTREAM\0")
        with open(path, "rb") as f:
            while chunk := f.read(CHUNK):
                s.sendall(struct.pack("!L", len(chunk)) + chunk)
        s.sendall(struct.pack("!L", 0))
        reply = s.recv(4096)
    return reply.rstrip(b"\0").endswith(b"OK")


EXT = {"pdf": ".pdf", "jpg": ".jpg", "png": ".png", "webp": ".webp", "tiff": ".tiff", "heic": ".heic",
       "docx": ".docx", "odt": ".odt", "doc": ".doc"}


async def save_upload(upload, max_bytes: int, allowed: set):
    """Stream an UploadFile to TMP_DIR/uploads, enforcing size and type. Returns (file_id, kind, size, path)."""
    folder = config.TMP_DIR / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    file_id = secrets.token_urlsafe(16)
    tmp = folder / f"{file_id}.part"
    size = 0
    head = b""
    try:
        with open(tmp, "wb") as f:
            while chunk := await upload.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise UploadError("too_large", str(max_bytes))
                if len(head) < 2048:
                    head += chunk[:2048]
                f.write(chunk)
        if size == 0:
            raise UploadError("empty_file")
        kind = sniff(head)
        if kind == "zip":
            kind = check_office(tmp)
        if kind is None or kind not in allowed:
            raise UploadError("bad_type", kind or "unknown")
        if kind in ("jpg", "png", "webp", "tiff", "heic"):
            check_image(tmp)
        if not clamav_clean(tmp):
            raise UploadError("malware")
        final = folder / f"{file_id}{EXT[kind]}"
        tmp.rename(final)
        return file_id, kind, size, final
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def upload_path(file_id: str):
    if not file_id or not file_id.replace("-", "").replace("_", "").isalnum():
        return None
    for p in (config.TMP_DIR / "uploads").glob(f"{file_id}.*"):
        if p.suffix != ".part":
            return p
    return None
