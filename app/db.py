import json
import secrets
from datetime import datetime, timezone

from sqlalchemy import (Boolean, DateTime, ForeignKey, Integer, String, Text, BigInteger, create_engine, func,
                        select)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from . import config


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC everywhere


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(100), default="")
    lang: Mapped[str] = mapped_column(String(5), default="en")
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    plan: Mapped[str] = mapped_column(String(20), default="free")  # free | premium | pro
    plan_interval: Mapped[str] = mapped_column(String(10), default="")  # month | year
    stripe_customer_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    stripe_subscription_id: Mapped[str] = mapped_column(String(64), default="")
    subscription_status: Mapped[str] = mapped_column(String(30), default="")
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    referral_code: Mapped[str] = mapped_column(String(16), unique=True, default=lambda: secrets.token_hex(4))
    referred_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    bonus_conversions: Mapped[int] = mapped_column(Integer, default=0)  # referral rewards
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    session_version: Mapped[int] = mapped_column(Integer, default=0)  # bump to log out everywhere


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    client_key: Mapped[str] = mapped_column(String(64), index=True)  # hashed IP (+day salt) for anonymous quotas
    tool: Mapped[str] = mapped_column(String(30), index=True)
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)  # queued running done failed expired
    error: Mapped[str] = mapped_column(String(200), default="")
    filename: Mapped[str] = mapped_column(String(255), default="")  # result name, shown in history (logged-in only)
    files_in: Mapped[int] = mapped_column(Integer, default=1)
    bytes_in: Mapped[int] = mapped_column(BigInteger, default=0)
    bytes_out: Mapped[int] = mapped_column(BigInteger, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    stripe_invoice_id: Mapped[str] = mapped_column(String(64), unique=True)
    amount: Mapped[int] = mapped_column(Integer)  # cents
    currency: Mapped[str] = mapped_column(String(3), default="eur")
    status: Mapped[str] = mapped_column(String(20))  # paid | failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Post(Base):
    __tablename__ = "posts"
    id: Mapped[int] = mapped_column(primary_key=True)
    lang: Mapped[str] = mapped_column(String(5), index=True)
    slug: Mapped[str] = mapped_column(String(160), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(300), default="")
    body_md: Mapped[str] = mapped_column(Text, default="")
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="contact")  # contact | feedback | gdpr
    email: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text)
    handled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class PageView(Base):
    """Cookieless first-party analytics: daily counters only, no personal data."""
    __tablename__ = "pageviews"
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    path: Mapped[str] = mapped_column(String(200), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class ErrorLog(Base):
    __tablename__ = "errors"
    id: Mapped[int] = mapped_column(primary_key=True)
    where: Mapped[str] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


_connect_args = {"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {}
if config.DATABASE_URL.startswith("sqlite:///"):
    from pathlib import Path
    Path(config.DATABASE_URL.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(config.DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def init_db():
    Base.metadata.create_all(engine)  # dev convenience; production uses `alembic upgrade head`


# ---------------------------------------------------------------- settings (prices, limits) editable by admin

DEFAULT_SETTINGS = {
    "plans": {
        "free":    {"daily_jobs": 15, "max_mb": 20, "max_files": 3, "batch": False, "ocr_pages": 5, "history": False, "priority": 2},
        "premium": {"daily_jobs": 300, "max_mb": 100, "max_files": 20, "batch": True, "ocr_pages": 100, "history": True, "priority": 1},
        "pro":     {"daily_jobs": 2000, "max_mb": 300, "max_files": 50, "batch": True, "ocr_pages": 500, "history": True, "priority": 0},
    },
    "anonymous": {"daily_jobs": 10, "max_mb": 15, "max_files": 3, "batch": False, "ocr_pages": 3, "history": False, "priority": 3},
    # amounts in cents; stripe price ids are created/filled from the admin
    "prices": {
        "premium_month": {"amount": 499, "currency": "eur", "stripe_price": ""},
        "premium_year": {"amount": 1999, "currency": "eur", "stripe_price": "", "promo": True},
        "pro_month": {"amount": 999, "currency": "eur", "stripe_price": ""},
    },
    "referral_bonus": 50,
}


def get_setting(db, key):
    row = db.get(Setting, key)
    return json.loads(row.value) if row else DEFAULT_SETTINGS.get(key)


def set_setting(db, key, value):
    row = db.get(Setting, key)
    if row:
        row.value = json.dumps(value)
    else:
        db.add(Setting(key=key, value=json.dumps(value)))
    db.commit()


def count(db, stmt):
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
