import json
import logging
import re
from datetime import date
from pathlib import Path

import markdown as md
import pymupdf
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import func, select
from starlette.middleware.sessions import SessionMiddleware

from . import auth, billing, config, files, i18n, jobs, ocr, security, tools
from .db import Job, Message, PageView, Post, SessionLocal, User, get_setting, init_db, now
from .i18n import LANGS, PAGES, t

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("pagelyo")
HERE = Path(__file__).parent

app = FastAPI(title=f"{config.SITE_NAME} API", docs_url="/api/docs" if not config.PROD else None,
              redoc_url=None, openapi_url="/api/openapi.json" if not config.PROD else None)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")

from . import admin  # noqa: E402  registered before the catch-all /{lang}/{slug} pages

app.include_router(admin.router)

KIND_LABEL = {"pdf": "PDF", "jpg": "JPG", "png": "PNG", "webp": "WEBP", "tiff": "TIFF", "heic": "HEIC",
              "docx": "DOCX", "doc": "DOC", "odt": "ODT"}
KIND_ACCEPT = {"pdf": ".pdf,application/pdf", "jpg": ".jpg,.jpeg,image/jpeg", "png": ".png,image/png",
               "webp": ".webp,image/webp", "tiff": ".tif,.tiff,image/tiff", "heic": ".heic,.heif,image/heic",
               "docx": ".docx", "doc": ".doc", "odt": ".odt"}
OCR_TOOLS = {"image_to_word", "ocr"}
BOT_RE = re.compile(r"bot|crawl|spider|slurp|preview|monitor", re.I)


# ---------------------------------------------------------------- middleware

@app.middleware("http")
async def headers_and_analytics(request: Request, call_next):
    response = await call_next(request)
    security.security_headers(response)
    path = request.url.path
    if (request.method == "GET" and response.status_code == 200
            and response.headers.get("content-type", "").startswith("text/html")
            and not path.startswith(("/admin", "/api")) and not BOT_RE.search(request.headers.get("user-agent", ""))):
        try:
            with SessionLocal() as db:
                pv = db.get(PageView, (str(date.today()), path[:200]))
                if pv:
                    pv.count += 1
                else:
                    db.add(PageView(day=str(date.today()), path=path[:200], count=1))
                db.commit()
        except Exception:
            pass
    return response


app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, session_cookie="pg_session",
                   max_age=30 * 24 * 3600, same_site="lax", https_only=config.PROD)


@app.on_event("startup")
def startup():
    init_db()
    jobs.start()
    log.info("LibreOffice: %s | Tesseract: %s | OCR langs: %s", config.SOFFICE, config.TESSERACT,
             ocr.available_languages())


# ---------------------------------------------------------------- helpers

def url(lang, page=None, tool=None, variant=None):
    if tool:
        return f"/{lang}/{tools.SLUGS[tool][lang]}"
    if variant:
        return f"/{lang}/{tools.VARIANTS[variant]['slugs'][lang]}"
    if page:
        return f"/{lang}/{PAGES[page][lang]}" if page in PAGES else f"/{lang}/{page}"
    return f"/{lang}/"


def alternates(page=None, tool=None, variant=None, home=False):
    return {lg: config.BASE_URL + (url(lg) if home else url(lg, page, tool, variant)) for lg in LANGS}


def fmt_size(n):
    n = n or 0
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def render(request, name, lang, db, status=200, **ctx):
    auth.session_owner(request)  # set the owner id before parallel uploads race to create it
    user = auth.current_user(request, db)
    plan, lim = billing.limits(db, user)
    base = {
        "request": request, "lang": lang, "langs": LANGS, "user": user, "plan": plan, "limits": lim,
        "t": lambda key, **kw: t(lang, key if "." in key else f"ui.{key}", **kw),
        "url": lambda page=None, tool=None, variant=None, lg=None: url(lg or lang, page, tool, variant),
        "csrf": security.csrf_token(request.session), "config": config, "tools": tools,
        "lang_name": lambda lg: i18n.bundle(lg)["lang_name"], "fmt_size": fmt_size,
        "alternates": ctx.pop("alternates", None), "noindex": ctx.pop("noindex", False),
        "canonical": None, "jsonld": [],
    }
    base.update(ctx)
    if base["alternates"] and not base["canonical"]:
        base["canonical"] = base["alternates"][lang]
    return templates.TemplateResponse(request, name, base, status_code=status)


def check_lang(lang):
    if lang not in LANGS:
        raise HTTPException(404)


def require_csrf(request, token):
    if not security.csrf_ok(request.session, token):
        raise HTTPException(400, "csrf")


def client_ip(request):
    return request.client.host if request.client else "0.0.0.0"


def tool_info(lang, tid):
    spec = tools.TOOLS[tid]
    return {"id": tid, "name": t(lang, f"tools.{tid}.name"), "short": t(lang, f"tools.{tid}.short"),
            "url": url(lang, tool=tid), "cat": spec["cat"]}


def faq_vars(db):
    free = get_setting(db, "plans")["free"]
    return {"ttl": config.FILE_TTL_MINUTES, "jobs": free["daily_jobs"], "mb": free["max_mb"], "files": free["max_files"]}


# ---------------------------------------------------------------- pages

@app.get("/", include_in_schema=False)
def root(request: Request):
    return RedirectResponse(f"/{i18n.best_lang(request.headers.get('accept-language', ''))}/", status_code=302)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True, "libreoffice": bool(config.SOFFICE), "tesseract": bool(config.TESSERACT)}


@app.get("/{lang}/", response_class=HTMLResponse, include_in_schema=False)
def home(request: Request, lang: str):
    check_lang(lang)
    with SessionLocal() as db:
        featured = [tool_info(lang, tid) for tid in tools.FEATURED]
        jsonld = [{"@context": "https://schema.org", "@type": "WebSite", "name": config.SITE_NAME,
                   "url": config.BASE_URL + url(lang), "inLanguage": lang},
                  {"@context": "https://schema.org", "@type": "Organization", "name": config.SITE_NAME,
                   "url": config.BASE_URL, "logo": config.BASE_URL + "/static/img/logo.svg"}]
        return render(request, "home.html", lang, db, featured=featured, alternates=alternates(home=True),
                      title=f"{config.SITE_NAME} – {t(lang, 'ui.hero_title')}",
                      description=t(lang, "ui.hero_sub"), jsonld=jsonld, n_tools=len(tools.TOOLS))


def tools_by_cat(lang):
    return [(cat, t(lang, f"ui.cat_{cat}"), [tool_info(lang, tid) for tid, s in tools.TOOLS.items() if s["cat"] == cat])
            for cat in tools.CATEGORIES]


def tool_page(request, lang, tid, variant, db):
    spec = tools.TOOLS[tid]
    plan, lim = billing.limits(db, auth.current_user(request, db))
    name = t(lang, f"tools.{tid}.name")
    if variant:
        title, h1, desc = (t(lang, f"variants.{variant}.title"), t(lang, f"variants.{variant}.h1"),
                           t(lang, f"variants.{variant}.desc"))
        alts = alternates(variant=variant)
    else:
        title, h1, desc = t(lang, f"tools.{tid}.title"), name, t(lang, f"tools.{tid}.desc")
        alts = alternates(tool=tid)
    fv = faq_vars(db)
    faqs = [(t(lang, "ui.faq_free_q", name=name), t(lang, "ui.faq_free_a", name=name, **fv)),
            (t(lang, "ui.faq_safe_q"), t(lang, "ui.faq_safe_a", **fv)),
            (t(lang, "ui.faq_device_q", name=name), t(lang, "ui.faq_device_a", name=name))]
    related = [tool_info(lang, x) for x, s in tools.TOOLS.items() if x != tid and s["cat"] == spec["cat"]]
    related += [tool_info(lang, x) for x in tools.FEATURED if x != tid and x not in {r["id"] for r in related}]
    accept = sorted(spec["accept"], key=list(KIND_LABEL).index)
    page_url = config.BASE_URL + (url(lang, variant=variant) if variant else url(lang, tool=tid))
    jsonld = [
        {"@context": "https://schema.org", "@type": "WebApplication", "name": f"{config.SITE_NAME} {name}",
         "url": page_url, "applicationCategory": "BusinessApplication", "operatingSystem": "Any",
         "description": desc, "inLanguage": lang,
         "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"}},
        {"@context": "https://schema.org", "@type": "FAQPage",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": config.SITE_NAME, "item": config.BASE_URL + url(lang)},
            {"@type": "ListItem", "position": 2, "name": t(lang, "ui.nav_tools"), "item": config.BASE_URL + url(lang, "tools")},
            {"@type": "ListItem", "position": 3, "name": h1, "item": page_url}]},
    ]
    tool_cfg = {"id": tid, "combine": spec["combine"], "options": spec["options"], "batch": lim["batch"],
                "maxFiles": lim["max_files"], "maxMb": lim["max_mb"], "lang": lang,
                "accept": ",".join(KIND_ACCEPT[k] for k in accept),
                "ocrLangs": ocr.available_languages() or list(ocr.LANGS)}
    return render(request, "tool.html", lang, db, tool=tid, spec=spec, title=title, h1=h1, description=desc,
                  intro=t(lang, f"tools.{tid}.intro"), formats=", ".join(KIND_LABEL[k] for k in accept),
                  faqs=faqs, related=related[:6], alternates=alts, jsonld=jsonld, tool_cfg=tool_cfg,
                  ocr_langs=tool_cfg["ocrLangs"])


@app.get("/{lang}/blog/{slug}", response_class=HTMLResponse, include_in_schema=False)
def blog_post(request: Request, lang: str, slug: str):
    check_lang(lang)
    with SessionLocal() as db:
        post = db.scalar(select(Post).where(Post.lang == lang, Post.slug == slug, Post.published.is_(True)))
        if not post:
            raise HTTPException(404)
        body = Markup(md.markdown(post.body_md, extensions=["tables", "fenced_code", "toc"]))  # admin-authored
        jsonld = [{"@context": "https://schema.org", "@type": "Article", "headline": post.title,
                   "description": post.description, "datePublished": post.created_at.date().isoformat(),
                   "dateModified": post.updated_at.date().isoformat(), "inLanguage": lang,
                   "publisher": {"@type": "Organization", "name": config.SITE_NAME}}]
        canonical = f"{config.BASE_URL}/{lang}/blog/{slug}"
        return render(request, "blog_post.html", lang, db, post=post, body=body, title=post.title,
                      description=post.description, jsonld=jsonld, canonical=canonical,
                      alternates={lang: canonical})


@app.get("/{lang}/{slug}", response_class=HTMLResponse, include_in_schema=False)
def page(request: Request, lang: str, slug: str):
    check_lang(lang)
    with SessionLocal() as db:
        tid, variant = tools.tool_by_slug(lang, slug)
        if tid:
            return tool_page(request, lang, tid, variant, db)
        pid = i18n.page_by_slug(lang, slug)
        user = auth.current_user(request, db)
        if pid == "tools":
            return render(request, "tools.html", lang, db, cats=tools_by_cat(lang), alternates=alternates("tools"),
                          title=f"{t(lang, 'ui.tools_title')} – {config.SITE_NAME}", description=t(lang, "ui.tools_sub"))
        if pid == "free_converter":
            return render(request, "tools.html", lang, db, cats=tools_by_cat(lang), alternates=alternates("free_converter"),
                          title=t(lang, "free_converter.title"), h1=t(lang, "free_converter.h1"),
                          description=t(lang, "free_converter.desc"))
        if pid == "pricing":
            return render(request, "pricing.html", lang, db, alternates=alternates("pricing"),
                          title=f"{t(lang, 'ui.pricing_title')} – {config.SITE_NAME}", description=t(lang, "ui.pricing_sub"),
                          plans=get_setting(db, "plans"), prices=get_setting(db, "prices"),
                          stripe_on=billing.stripe_enabled(), n_tools=len(tools.TOOLS))
        if pid == "faq":
            fv = faq_vars(db)
            faqs = [(q.format(**fv), a.format(**fv)) for q, a in t(lang, "faq")]
            jsonld = [{"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]}]
            return render(request, "faq.html", lang, db, faqs=faqs, alternates=alternates("faq"), jsonld=jsonld,
                          title=f"{t(lang, 'ui.faq_page_title')} – {config.SITE_NAME}", description=faqs[0][1])
        if pid == "about":
            return render(request, "about.html", lang, db, paragraphs=t(lang, "about"), alternates=alternates("about"),
                          title=f"{t(lang, 'ui.about_title')}", description=t(lang, "about")[0][:155])
        if pid == "contact":
            return render(request, "contact.html", lang, db, alternates=alternates("contact"),
                          title=f"{t(lang, 'ui.contact_title')} – {config.SITE_NAME}", description=t(lang, "ui.contact_sub"),
                          sent=request.query_params.get("sent"))
        if pid in ("privacy", "terms", "cookies", "legal"):
            src = "fr" if lang == "fr" else "en"
            return render(request, f"legal/{pid}_{src}.html", lang, db, alternates=alternates(pid),
                          title=f"{t(lang, 'ui.' + ('legal_notice' if pid == 'legal' else pid))} – {config.SITE_NAME}",
                          description=t(lang, "ui.footer_note"), legal_note=t(lang, "ui.legal_en_note"),
                          plans=get_setting(db, "plans"), prices=get_setting(db, "prices"))
        if pid == "blog":
            posts = db.scalars(select(Post).where(Post.lang == lang, Post.published.is_(True))
                               .order_by(Post.created_at.desc())).all()
            return render(request, "blog_list.html", lang, db, posts=posts, alternates=alternates("blog"),
                          title=f"{t(lang, 'ui.blog_title')} – {config.SITE_NAME}", description=t(lang, "ui.blog_sub"))
        # account pages (not indexed)
        if slug in ("login", "signup", "forgot"):
            if user:
                return RedirectResponse(url(lang, "dashboard"), 303)
            if slug == "signup" and request.query_params.get("ref"):
                request.session["ref"] = request.query_params["ref"][:16]
            return render(request, f"auth_{slug}.html", lang, db, noindex=True, title=t(lang, f"ui.{slug}_title")
                          if slug != "forgot" else t(lang, "ui.reset_title"), error=request.query_params.get("e"),
                          info=request.query_params.get("i"), next=request.query_params.get("next", ""))
        if slug == "reset":
            return render(request, "auth_reset.html", lang, db, noindex=True, title=t(lang, "ui.reset_title"),
                          token=request.query_params.get("token", ""), error=request.query_params.get("e"))
        if slug == "dashboard":
            if not user:
                return RedirectResponse(url(lang, "login") + "?next=dashboard", 303)
            return dashboard(request, lang, db, user)
        if slug == "pricing-cancel":
            return RedirectResponse(url(lang, "pricing"), 303)
        raise HTTPException(404)


def dashboard(request, lang, db, user):
    plan, lim = billing.limits(db, user)
    history = []
    if lim.get("history"):
        history = db.scalars(select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(100)).all()
    referrals = db.scalar(select(func.count(User.id)).where(User.referred_by == user.id))
    return render(request, "dashboard.html", lang, db, noindex=True, title=t(lang, "ui.dash_title"),
                  used=billing.used_today(db, user, None), history=history, referrals=referrals,
                  prices=get_setting(db, "prices"), stripe_on=billing.stripe_enabled(),
                  referral_url=f"{config.BASE_URL}/{lang}/signup?ref={user.referral_code}",
                  bonus=get_setting(db, "referral_bonus"), checkout=request.query_params.get("checkout"),
                  info=request.query_params.get("i"))


# ---------------------------------------------------------------- auth forms

async def form_data(request):
    form = await request.form()
    return {k: (v if isinstance(v, str) else "") for k, v in form.items()}


@app.post("/{lang}/login", include_in_schema=False)
async def login_post(request: Request, lang: str):
    check_lang(lang)
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    email = f.get("email", "").strip().lower()
    if not security.limiter.allow(f"login:{client_ip(request)}", 10, 300) or \
            not security.limiter.allow(f"login:{email}", 10, 900):
        return RedirectResponse(url(lang, "login") + "?e=err_rate", 303)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if not user or not security.verify_password(f.get("password", ""), user.password_hash):
            return RedirectResponse(url(lang, "login") + "?e=err_login", 303)
        auth.login(request, user, db)
    nxt = f.get("next", "")
    return RedirectResponse(url(lang, nxt) if nxt in ("dashboard", "pricing") else url(lang, "dashboard"), 303)


@app.post("/{lang}/signup", include_in_schema=False)
async def signup_post(request: Request, lang: str):
    check_lang(lang)
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    email = f.get("email", "").strip().lower()
    password = f.get("password", "")
    err = None
    if not security.limiter.allow(f"signup:{client_ip(request)}", 5, 3600):
        err = "err_rate"
    elif f.get("website"):  # honeypot field, invisible to humans
        err = "err_generic"
    elif not auth.valid_email(email):
        err = "err_email"
    elif len(password) < 8 or len(password) > 200:
        err = "err_password"
    elif not f.get("terms"):
        err = "err_terms"
    if err:
        return RedirectResponse(url(lang, "signup") + f"?e={err}", 303)
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            return RedirectResponse(url(lang, "signup") + "?e=err_exists", 303)
        user = User(email=email, password_hash=security.hash_password(password), name=f.get("name", "")[:100].strip(),
                    lang=lang)
        ref = request.session.pop("ref", None)
        if ref:
            referrer = db.scalar(select(User).where(User.referral_code == ref))
            if referrer:
                user.referred_by = referrer.id
                referrer.bonus_conversions += int(get_setting(db, "referral_bonus") or 0)
        db.add(user)
        db.commit()
        auth.login(request, user, db)
    return RedirectResponse(url(lang, "dashboard"), 303)


@app.post("/{lang}/logout", include_in_schema=False)
async def logout_post(request: Request, lang: str):
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    auth.logout(request)
    return RedirectResponse(url(lang if lang in LANGS else "en"), 303)


@app.post("/{lang}/forgot", include_in_schema=False)
async def forgot_post(request: Request, lang: str):
    check_lang(lang)
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    email = f.get("email", "").strip().lower()
    if security.limiter.allow(f"forgot:{client_ip(request)}", 5, 3600):
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.email == email))
            if user:
                link = f"{config.BASE_URL}/{lang}/reset?token={auth.reset_token(user)}"
                auth.send_mail(user.email, f"{config.SITE_NAME} – {t(lang, 'ui.reset_title')}",
                               f"{t(lang, 'ui.reset_title')}:\n{link}\n\n(1 h)")
    return RedirectResponse(url(lang, "forgot") + "?i=reset_sent", 303)  # same answer: no account enumeration


@app.post("/{lang}/reset", include_in_schema=False)
async def reset_post(request: Request, lang: str):
    check_lang(lang)
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    with SessionLocal() as db:
        user = auth.read_reset_token(f.get("token", ""), db)
        if not user:
            return RedirectResponse(url(lang, "forgot") + "?e=err_token", 303)
        if len(f.get("password", "")) < 8:
            return RedirectResponse(url(lang, "reset") + f"?token={f.get('token')}&e=err_password", 303)
        user.password_hash = security.hash_password(f["password"])
        user.session_version += 1  # log out other sessions
        db.commit()
        auth.login(request, user, db)
    return RedirectResponse(url(lang, "dashboard"), 303)


@app.post("/{lang}/contact", include_in_schema=False)
async def contact_post(request: Request, lang: str):
    check_lang(lang)
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    kind = "feedback" if f.get("kind") == "feedback" else "contact"
    back = url(lang, "dashboard") if kind == "feedback" else url(lang, "contact")
    email = f.get("email", "").strip().lower()
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        if user:
            email = user.email
        if f.get("website") or not f.get("message", "").strip() or not auth.valid_email(email) \
                or not security.limiter.allow(f"contact:{client_ip(request)}", 5, 3600):
            return RedirectResponse(back + "?e=err_generic", 303)
        db.add(Message(kind=kind, email=email, subject=f.get("subject", "")[:200], body=f["message"][:5000]))
        db.commit()
    try:
        auth.send_mail(config.CONTACT_EMAIL, f"[{config.SITE_NAME} {kind}] {f.get('subject', '')[:100]}",
                       f"From: {email}\n\n{f['message'][:5000]}")
    except Exception:
        log.exception("contact mail failed")
    return RedirectResponse(back + ("?i=thanks" if kind == "feedback" else "?sent=1"), 303)


@app.get("/{lang}/account/export", include_in_schema=False)
def export_data(request: Request, lang: str):
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        if not user:
            raise HTTPException(401)
        from .db import Payment
        data = {
            "account": {k: getattr(user, k) for k in ("email", "name", "lang", "plan", "plan_interval", "subscription_status",
                                                      "referral_code", "bonus_conversions")} |
                       {"created_at": str(user.created_at), "current_period_end": str(user.current_period_end)},
            "conversions": [{"date": str(j.created_at), "tool": j.tool, "status": j.status, "file": j.filename,
                             "bytes_in": j.bytes_in, "bytes_out": j.bytes_out}
                            for j in db.scalars(select(Job).where(Job.user_id == user.id))],
            "payments": [{"date": str(p.created_at), "amount_cents": p.amount, "currency": p.currency, "status": p.status}
                         for p in db.scalars(select(Payment).where(Payment.user_id == user.id))],
            "messages": [{"date": str(m.created_at), "subject": m.subject, "body": m.body}
                         for m in db.scalars(select(Message).where(Message.email == user.email))],
        }
    return Response(json.dumps(data, indent=2, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="pagelyo-data.json"'})


@app.post("/{lang}/account/delete", include_in_schema=False)
async def delete_account(request: Request, lang: str):
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        if not user:
            raise HTTPException(401)
        if f.get("confirm", "").strip().upper() not in ("DELETE", "SUPPRIMER"):
            return RedirectResponse(url(lang, "dashboard") + "?i=delete_confirm", 303)
        billing.cancel_subscription(user)
        for j in db.scalars(select(Job).where(Job.user_id == user.id)):
            j.filename = ""
            j.user_id = None
        for m in db.scalars(select(Message).where(Message.email == user.email)):
            db.delete(m)
        for u in db.scalars(select(User).where(User.referred_by == user.id)):
            u.referred_by = None
        db.delete(user)
        db.commit()
    auth.logout(request)
    return RedirectResponse(url(lang), 303)


# ---------------------------------------------------------------- billing

@app.post("/{lang}/billing/checkout", include_in_schema=False)
async def billing_checkout(request: Request, lang: str):
    check_lang(lang)
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        if not user:
            return RedirectResponse(url(lang, "signup"), 303)
        if not billing.stripe_enabled() or f.get("price") not in get_setting(db, "prices"):
            return RedirectResponse(url(lang, "pricing"), 303)
        if billing.effective_plan(user) != "free" and user.stripe_customer_id:
            return RedirectResponse(billing.portal_url(user, lang), 303)
        return RedirectResponse(billing.checkout_url(db, user, f["price"], lang), 303)


@app.post("/{lang}/billing/portal", include_in_schema=False)
async def billing_portal(request: Request, lang: str):
    f = await form_data(request)
    require_csrf(request, f.get("csrf"))
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        if not user or not user.stripe_customer_id or not billing.stripe_enabled():
            return RedirectResponse(url(lang if lang in LANGS else "en", "pricing"), 303)
        return RedirectResponse(billing.portal_url(user, lang), 303)


@app.post("/stripe/webhook", include_in_schema=False)
async def stripe_webhook(request: Request):
    payload = await request.body()
    try:
        event = billing.verify_webhook(payload, request.headers.get("stripe-signature", ""))
    except Exception:
        raise HTTPException(400, "invalid signature")
    with SessionLocal() as db:
        billing.handle_event(db, event)
    return {"received": True}


# ---------------------------------------------------------------- API

def api_error(code, status=400, detail=""):
    return JSONResponse({"error": code, "detail": detail}, status_code=status)


@app.post("/api/upload", tags=["files"])
async def api_upload(request: Request, tool: str):
    """Upload one file (multipart field `file`) for `tool`. Returns its id, detected kind, size and page count."""
    if tool not in tools.TOOLS:
        return api_error("unknown_tool", 404)
    if not security.limiter.allow(f"upload:{client_ip(request)}", 120, 60):
        return api_error("rate", 429)
    owner = auth.session_owner(request)
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        plan, lim = billing.limits(db, user)
    max_bytes = lim["max_mb"] * 1024 * 1024
    if int(request.headers.get("content-length") or 0) > max_bytes + 64 * 1024:
        return api_error("too_large", 413, str(lim["max_mb"]))
    form = await request.form(max_files=1, max_fields=5)
    upload = form.get("file")
    if upload is None or isinstance(upload, str):
        return api_error("no_files")
    try:
        fid, kind, size, path = await files.save_upload(upload, max_bytes, tools.TOOLS[tool]["accept"])
    except files.UploadError as e:
        return api_error(e.code, 413 if e.code == "too_large" else 400, str(lim["max_mb"]) if e.code == "too_large" else e.detail)
    finally:
        await form.close()
    pages = None
    if kind == "pdf":
        try:
            with pymupdf.open(path) as doc:
                pages = doc.page_count if not doc.needs_pass else None
                encrypted = doc.needs_pass
        except Exception:
            path.unlink(missing_ok=True)
            return api_error("corrupt_file")
        if encrypted and tool != "unlock":
            path.unlink(missing_ok=True)
            return api_error("pdf_password")
    jobs.register_upload(owner, fid, upload.filename, kind, size, path, pages)
    return {"id": fid, "name": jobs.safe_name(upload.filename), "kind": kind, "size": size, "pages": pages}


@app.get("/api/files/{fid}/thumb/{n}", tags=["files"])
def api_thumb(request: Request, fid: str, n: int):
    """PNG thumbnail of page n (1-based) of an uploaded PDF, for the page editor."""
    u = jobs.get_upload(auth.session_owner(request), fid)
    if not u or u["kind"] != "pdf" or not u["pages"] or not 1 <= n <= u["pages"]:
        return api_error("expired", 404)
    with pymupdf.open(u["path"]) as doc:
        page = doc[n - 1]
        zoom = 220 / max(page.rect.width, page.rect.height)
        png = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=600"})


PAGE_SPEC_RE = re.compile(r"^[0-9,\- ]{0,200}$")
ALLOWED = {"pagesize": {"a4", "letter", "fit"}, "orientation": {"portrait", "landscape", "auto"},
           "level": {"low", "medium", "high"}, "mode": {"each", "ranges", "extract"}, "output": {"pdf", "txt"},
           "position": {"bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left"}}


def clean_options(raw):
    """Whitelist and type-check user options. Engines validate again."""
    raw = raw if isinstance(raw, dict) else {}
    o = {}
    if isinstance(raw.get("lang"), (str, list)):
        codes = raw["lang"] if isinstance(raw["lang"], list) else raw["lang"].split(",")
        o["lang"] = ",".join([c for c in codes if c in ocr.LANGS][:3]) or "en"
    if isinstance(raw.get("pages"), str) and PAGE_SPEC_RE.match(raw["pages"]):
        o["pages"] = raw["pages"]
    elif isinstance(raw.get("pages"), list):
        o["pages"] = [{"n": int(p.get("n", 0)), "rotate": int(p.get("rotate", 0))}
                      for p in raw["pages"][:5000] if isinstance(p, dict)]
    for k, allowed in ALLOWED.items():
        if raw.get(k) in allowed:
            o[k] = raw[k]
    for k, lo, hi in (("dpi", 50, 600), ("angle", 0, 270), ("start", 0, 100000)):
        try:
            if raw.get(k) not in (None, ""):
                o[k] = max(lo, min(int(raw[k]), hi))
        except (TypeError, ValueError):
            pass
    try:
        if raw.get("opacity") not in (None, ""):
            o["opacity"] = max(0.05, min(float(raw["opacity"]), 1.0))
    except (TypeError, ValueError):
        pass
    for k, n in (("password", 128), ("text", 80), ("format", 30)):
        if isinstance(raw.get(k), str):
            o[k] = raw[k][:n]
    if isinstance(raw.get("ranges"), list):
        o["ranges"] = [r if isinstance(r, str) and PAGE_SPEC_RE.match(r) else "" for r in raw["ranges"][:100]]
    return o


@app.post("/api/jobs", tags=["jobs"])
async def api_create_job(request: Request):
    """Body: {"tool": str, "files": [upload ids], "options": {...}}. Returns {"id": job id}."""
    try:
        body = await request.json()
    except Exception:
        return api_error("bad_request")
    tool = body.get("tool")
    if tool not in tools.TOOLS:
        return api_error("unknown_tool", 404)
    if not security.limiter.allow(f"jobs:{client_ip(request)}", 30, 60):
        return api_error("rate", 429)
    if not security.csrf_ok(request.session, request.headers.get("x-csrf-token")):
        return api_error("csrf", 403)
    owner = auth.session_owner(request)
    ids = body.get("files") if isinstance(body.get("files"), list) else []
    uploads = [jobs.get_upload(owner, str(i)) for i in ids[:200]]
    if not uploads or any(u is None for u in uploads):
        return api_error("expired" if uploads else "no_files")
    spec = tools.TOOLS[tool]
    if any(u["kind"] not in spec["accept"] for u in uploads):
        return api_error("bad_type")
    ckey = security.client_key(client_ip(request))
    with SessionLocal() as db:
        user = auth.current_user(request, db)
        plan, lim = billing.limits(db, user)
        if len(uploads) > lim["max_files"]:
            return api_error("too_many_files", 403)
        if spec["combine"] == "one" and len(uploads) > 1 and not lim["batch"]:
            return api_error("batch_premium", 403)
        if billing.used_today(db, user, ckey) >= lim["daily_jobs"]:
            if user and user.bonus_conversions > 0:
                user.bonus_conversions -= 1
                db.commit()
            else:
                return api_error("quota", 429)
        opts = clean_options(body.get("options"))
        if tool in OCR_TOOLS or tool in ("pdf_to_word", "extract_text"):
            opts["max_ocr_pages"] = lim["ocr_pages"]
        job_id = jobs.submit(tool, uploads, opts, owner, user.id if user else None, ckey, lim["priority"])
    return {"id": job_id}


@app.get("/api/jobs/{job_id}", tags=["jobs"])
def api_job(request: Request, job_id: str):
    st = jobs.status(job_id, auth.session_owner(request))
    return st if st else api_error("expired", 404)


@app.get("/api/jobs/{job_id}/download", tags=["jobs"])
def api_download(request: Request, job_id: str):
    f = jobs.result_file(job_id, auth.session_owner(request))
    if not f:
        return api_error("expired", 404)
    return FileResponse(f, filename=f.name, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- SEO files

@app.get("/robots.txt", include_in_schema=False)
def robots():
    lines = ["User-agent: *", "Disallow: /api/", "Disallow: /admin", "Disallow: /stripe/"]
    for lg in LANGS:
        lines += [f"Disallow: /{lg}/{p}" for p in ("login", "signup", "forgot", "reset", "dashboard", "account/")]
    lines.append(f"Sitemap: {config.BASE_URL}/sitemap.xml")
    return PlainTextResponse("\n".join(lines) + "\n")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    groups = [alternates(home=True)]
    groups += [alternates(page=p) for p in PAGES]
    groups += [alternates(tool=tid) for tid in tools.TOOLS]
    groups += [alternates(variant=v) for v in tools.VARIANTS]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for alts in groups:
        links = "".join(f'<xhtml:link rel="alternate" hreflang="{lg}" href="{href}"/>' for lg, href in alts.items())
        links += f'<xhtml:link rel="alternate" hreflang="x-default" href="{alts["en"]}"/>'
        for href in alts.values():
            out.append(f"<url><loc>{href}</loc>{links}</url>")
    with SessionLocal() as db:
        for p in db.scalars(select(Post).where(Post.published.is_(True))):
            out.append(f"<url><loc>{config.BASE_URL}/{p.lang}/blog/{p.slug}</loc>"
                       f"<lastmod>{p.updated_at.date().isoformat()}</lastmod></url>")
    out.append("</urlset>")
    return Response("\n".join(out), media_type="application/xml")


# ---------------------------------------------------------------- errors

@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return api_error("not_found", 404)
    lang = request.url.path.strip("/").split("/")[0]
    lang = lang if lang in LANGS else "en"
    with SessionLocal() as db:
        return render(request, "error.html", lang, db, status=404, noindex=True, title=t(lang, "ui.e404"))
