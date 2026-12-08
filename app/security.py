import hashlib
import hmac
import secrets
import threading
import time
from datetime import date

from . import config


# ---------------------------------------------------------------- passwords (scrypt, stdlib)

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        calc = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


def client_key(ip: str) -> str:
    """Anonymous visitor key: IP hashed with a secret and the day (cannot be reversed, rotates daily)."""
    return hashlib.sha256(f"{config.SECRET_KEY}|{date.today()}|{ip}".encode()).hexdigest()[:32]


# ---------------------------------------------------------------- rate limiting (sliding window, in memory)

class RateLimiter:
    def __init__(self):
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int, window: int) -> bool:
        t = time.time()
        with self.lock:
            q = [x for x in self.hits.get(key, []) if x > t - window]
            if len(q) >= limit:
                self.hits[key] = q
                return False
            q.append(t)
            self.hits[key] = q
            if len(self.hits) > 50_000:  # memory bound
                self.hits = {k: v for k, v in self.hits.items() if v and v[-1] > t - 3600}
            return True


limiter = RateLimiter()

CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
       "script-src 'self' https://js.stripe.com; frame-src https://js.stripe.com https://checkout.stripe.com; "
       "connect-src 'self'; form-action 'self' https://checkout.stripe.com https://billing.stripe.com; "
       "frame-ancestors 'none'; base-uri 'self'; object-src 'none'")


def security_headers(response):
    h = response.headers
    h.setdefault("Content-Security-Policy", CSP)
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "strict-origin-when-cross-origin"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), interest-cohort=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    if config.PROD:
        h["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
    return response


def csrf_token(session) -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def csrf_ok(session, token) -> bool:
    return bool(token) and hmac.compare_digest(str(session.get("csrf", "")), str(token))
