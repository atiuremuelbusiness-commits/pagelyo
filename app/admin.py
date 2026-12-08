"""Admin area: stats, users, jobs & errors, payments, settings (prices/limits), blog, messages."""
import os
import re
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import case, func, select

from . import billing, config, i18n, security, tools
from .db import ErrorLog, Job, Message, PageView, Payment, Post, SessionLocal, User, get_setting, now, set_setting

router = APIRouter(prefix="/admin", include_in_schema=False)
ALLOWED_IPS = {ip.strip() for ip in os.environ.get("ADMIN_ALLOWED_IPS", "").split(",") if ip.strip()}


def _guard(request, db):
    from . import auth
    if ALLOWED_IPS and (request.client.host if request.client else "") not in ALLOWED_IPS:
        raise HTTPException(404)
    user = auth.current_user(request, db)
    if not user or not user.is_admin:
        raise HTTPException(404)  # do not reveal the admin area
    return user


def _render(request, db, section, **ctx):
    from .main import render
    return render(request, "admin.html", "en", db, noindex=True, title=f"Admin – {section}", section=section, **ctx)


async def _form(request):
    form = await request.form()
    f = {k: v for k, v in form.items() if isinstance(v, str)}
    if not security.csrf_ok(request.session, f.get("csrf")):
        raise HTTPException(400, "csrf")
    return f


def stats(db):
    d = now()
    day0 = d.replace(hour=0, minute=0, second=0, microsecond=0)
    c = lambda q: db.scalar(q) or 0
    users = c(select(func.count(User.id)))
    paying = c(select(func.count(User.id)).where(User.plan != "free", User.subscription_status.in_(["active", "trialing", "past_due"])))
    jobs_total = c(select(func.count(Job.id)))
    jobs_failed = c(select(func.count(Job.id)).where(Job.status == "failed"))
    return {
        "signups_today": c(select(func.count(User.id)).where(User.created_at >= day0)),
        "signups_7d": c(select(func.count(User.id)).where(User.created_at >= d - timedelta(days=7))),
        "signups_30d": c(select(func.count(User.id)).where(User.created_at >= d - timedelta(days=30))),
        "users": users,
        "active_30d": c(select(func.count(User.id)).where(User.last_login_at >= d - timedelta(days=30))),
        "jobs_today": c(select(func.count(Job.id)).where(Job.created_at >= day0)),
        "jobs_7d": c(select(func.count(Job.id)).where(Job.created_at >= d - timedelta(days=7))),
        "jobs_total": jobs_total,
        "jobs_ok": c(select(func.count(Job.id)).where(Job.status.in_(["done", "expired"]))),
        "jobs_failed": jobs_failed,
        "fail_rate": round(100 * jobs_failed / jobs_total, 1) if jobs_total else 0,
        "revenue_30d": c(select(func.sum(Payment.amount)).where(Payment.status == "paid", Payment.created_at >= d - timedelta(days=30))) / 100,
        "revenue_total": c(select(func.sum(Payment.amount)).where(Payment.status == "paid")) / 100,
        "active_subs": paying,
        "conversion_rate": round(100 * paying / users, 2) if users else 0,
        "views_30d": c(select(func.sum(PageView.count)).where(PageView.day >= str(date.today() - timedelta(days=30)))),
        "errors_7d": c(select(func.count(ErrorLog.id)).where(ErrorLog.created_at >= d - timedelta(days=7))),
        "messages_open": c(select(func.count(Message.id)).where(Message.handled.is_(False))),
    }


@router.get("", response_class=HTMLResponse)
def admin_home(request: Request):
    with SessionLocal() as db:
        _guard(request, db)
        by_tool = db.execute(select(Job.tool, func.count(Job.id), func.sum(case((Job.status == "failed", 1), else_=0)))
                             .group_by(Job.tool).order_by(func.count(Job.id).desc())).all()
        top_pages = db.execute(select(PageView.path, func.sum(PageView.count))
                               .where(PageView.day >= str(date.today() - timedelta(days=30)))
                               .group_by(PageView.path).order_by(func.sum(PageView.count).desc()).limit(20)).all()
        daily = db.execute(select(PageView.day, func.sum(PageView.count)).where(PageView.day >= str(date.today() - timedelta(days=14)))
                           .group_by(PageView.day).order_by(PageView.day)).all()
        return _render(request, db, "dashboard", s=stats(db), by_tool=by_tool, top_pages=top_pages, daily=daily)


@router.get("/users", response_class=HTMLResponse)
def admin_users(request: Request, q: str = ""):
    with SessionLocal() as db:
        _guard(request, db)
        stmt = select(User).order_by(User.created_at.desc()).limit(200)
        if q:
            stmt = stmt.where(User.email.ilike(f"%{q}%"))
        return _render(request, db, "users", users=db.scalars(stmt).all(), q=q)


@router.post("/users/{uid}")
async def admin_user_update(request: Request, uid: int):
    f = await _form(request)
    with SessionLocal() as db:
        me = _guard(request, db)
        user = db.get(User, uid)
        if not user:
            raise HTTPException(404)
        action = f.get("action")
        if action == "plan" and f.get("plan") in ("free", "premium", "pro"):
            user.plan = f["plan"]
            user.subscription_status = "manual" if f["plan"] != "free" else ""  # manual grant, no Stripe
        elif action == "toggle_admin" and user.id != me.id:
            user.is_admin = not user.is_admin
        elif action == "logout_all":
            user.session_version += 1
        elif action == "delete" and user.id != me.id:
            billing.cancel_subscription(user)
            for j in db.scalars(select(Job).where(Job.user_id == user.id)):
                j.user_id, j.filename = None, ""
            for u in db.scalars(select(User).where(User.referred_by == user.id)):
                u.referred_by = None
            db.delete(user)
        db.commit()
    return RedirectResponse("/admin/users", 303)


@router.get("/jobs", response_class=HTMLResponse)
def admin_jobs(request: Request, status: str = ""):
    with SessionLocal() as db:
        _guard(request, db)
        stmt = select(Job).order_by(Job.created_at.desc()).limit(300)
        if status:
            stmt = stmt.where(Job.status == status)
        errors = db.scalars(select(ErrorLog).order_by(ErrorLog.created_at.desc()).limit(50)).all()
        return _render(request, db, "jobs", jobs=db.scalars(stmt).all(), errors=errors, job_status=status)


@router.get("/payments", response_class=HTMLResponse)
def admin_payments(request: Request):
    with SessionLocal() as db:
        _guard(request, db)
        rows = db.execute(select(Payment, User.email).outerjoin(User, User.id == Payment.user_id)
                          .order_by(Payment.created_at.desc()).limit(300)).all()
        subs = db.scalars(select(User).where(User.plan != "free").order_by(User.current_period_end)).all()
        return _render(request, db, "payments", payments=rows, subs=subs)


@router.get("/settings", response_class=HTMLResponse)
def admin_settings(request: Request):
    with SessionLocal() as db:
        _guard(request, db)
        return _render(request, db, "settings", plans=get_setting(db, "plans"), anon=get_setting(db, "anonymous"),
                       prices=get_setting(db, "prices"), referral_bonus=get_setting(db, "referral_bonus"),
                       stripe_on=billing.stripe_enabled(), saved=request.query_params.get("saved"))


LIMIT_FIELDS = {"daily_jobs": int, "max_mb": int, "max_files": int, "ocr_pages": int, "priority": int}


@router.post("/settings")
async def admin_settings_save(request: Request):
    f = await _form(request)
    with SessionLocal() as db:
        _guard(request, db)
        plans = get_setting(db, "plans")
        anon = get_setting(db, "anonymous")
        for name, target in list(plans.items()) + [("anonymous", anon)]:
            for field, typ in LIMIT_FIELDS.items():
                v = f.get(f"{name}.{field}")
                if v is not None and v.strip().lstrip("-").isdigit():
                    target[field] = max(0, typ(v))
            for flag in ("batch", "history"):
                if f"{name}.present" in f:
                    target[flag] = f.get(f"{name}.{flag}") == "on"
        set_setting(db, "plans", plans)
        set_setting(db, "anonymous", anon)
        prices = get_setting(db, "prices")
        for key, p in prices.items():
            v = (f.get(f"price.{key}") or "").replace(",", ".").strip()
            if re.fullmatch(r"\d{1,4}(\.\d{1,2})?", v):
                cents = round(float(v) * 100)
                if cents != p["amount"]:
                    p["amount"] = cents
                    p["stripe_price"] = ""  # a new Stripe Price is created at next checkout (old subscribers keep theirs)
            if f.get(f"stripe.{key}") is not None:
                sp = f[f"stripe.{key}"].strip()
                if sp == "" or sp.startswith("price_"):
                    p["stripe_price"] = sp or p["stripe_price"]
        set_setting(db, "prices", prices)
        if (f.get("referral_bonus") or "").isdigit():
            set_setting(db, "referral_bonus", int(f["referral_bonus"]))
    return RedirectResponse("/admin/settings?saved=1", 303)


@router.get("/posts", response_class=HTMLResponse)
def admin_posts(request: Request, edit: int = 0):
    with SessionLocal() as db:
        _guard(request, db)
        posts = db.scalars(select(Post).order_by(Post.created_at.desc())).all()
        return _render(request, db, "posts", posts=posts, post=db.get(Post, edit) if edit else None, langs=i18n.LANGS)


@router.post("/posts")
async def admin_post_save(request: Request):
    f = await _form(request)
    with SessionLocal() as db:
        _guard(request, db)
        post = db.get(Post, int(f["id"])) if f.get("id", "").isdigit() else Post()
        if f.get("action") == "delete" and post.id:
            db.delete(post)
        else:
            post.lang = f.get("lang") if f.get("lang") in i18n.LANGS else "en"
            post.title = f.get("title", "")[:200]
            post.slug = re.sub(r"[^a-z0-9-]+", "-", (f.get("slug") or post.title).lower()).strip("-")[:160] or "post"
            post.description = f.get("description", "")[:300]
            post.body_md = f.get("body_md", "")
            post.published = f.get("published") == "on"
            db.add(post)
        db.commit()
    return RedirectResponse("/admin/posts", 303)


@router.get("/messages", response_class=HTMLResponse)
def admin_messages(request: Request):
    with SessionLocal() as db:
        _guard(request, db)
        msgs = db.scalars(select(Message).order_by(Message.handled, Message.created_at.desc()).limit(300)).all()
        return _render(request, db, "messages", messages=msgs)


@router.post("/messages/{mid}")
async def admin_message_update(request: Request, mid: int):
    await _form(request)
    with SessionLocal() as db:
        _guard(request, db)
        m = db.get(Message, mid)
        if m:
            m.handled = not m.handled
            db.commit()
    return RedirectResponse("/admin/messages", 303)
