import logging
import re
import smtplib
import secrets
from email.message import EmailMessage

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from . import config
from .db import User, now

log = logging.getLogger("pagelyo.auth")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
_reset = URLSafeTimedSerializer(config.SECRET_KEY, salt="password-reset")


def valid_email(email):
    return bool(EMAIL_RE.match(email or ""))


def session_owner(request):
    """Random per-browser id that owns uploads and jobs (works for anonymous visitors too)."""
    if "sid" not in request.session:
        request.session["sid"] = secrets.token_urlsafe(16)
    return request.session["sid"]


def current_user(request, db):
    uid = request.session.get("uid")
    if not uid:
        return None
    user = db.get(User, uid)
    if not user or user.session_version != request.session.get("sv"):
        request.session.pop("uid", None)
        return None
    return user


def login(request, user, db):
    sid = request.session.get("sid")
    request.session.clear()  # new session on login (fixation protection), keep upload owner id
    request.session["sid"] = sid or secrets.token_urlsafe(16)
    request.session["uid"] = user.id
    request.session["sv"] = user.session_version
    user.last_login_at = now()
    if config.ADMIN_EMAIL and user.email == config.ADMIN_EMAIL and not user.is_admin:
        user.is_admin = True
    db.commit()


def logout(request):
    request.session.clear()


def reset_token(user):
    # includes part of the hash: token dies as soon as the password changes
    return _reset.dumps({"uid": user.id, "h": user.password_hash[-12:]})


def read_reset_token(token, db, max_age=3600):
    try:
        data = _reset.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    user = db.get(User, data.get("uid"))
    return user if user and user.password_hash[-12:] == data.get("h") else None


def send_mail(to, subject, body):
    if not config.SMTP_HOST:
        log.warning("SMTP not configured; mail to %s not sent. Subject: %s\n%s", to, subject, body)
        return False
    msg = EmailMessage()
    msg["From"] = config.MAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as s:
        s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)
    return True
