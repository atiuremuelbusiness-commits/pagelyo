"""Integration tests through the real HTTP app (TestClient runs the startup: DB + job workers)."""
import io
import json
import re
import time
import zipfile

import pytest
import stripe
from fastapi.testclient import TestClient
from PIL import Image

from app import i18n, tools
from app.db import Job, Payment, SessionLocal, User, get_setting, set_setting
from app.main import app
from conftest import make_text_pdf, needs_tesseract, text_image


@pytest.fixture(scope="module", autouse=True)
def client():
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture(autouse=True)
def reset_rate_limits():
    from app import security
    security.limiter.hits.clear()


def fresh():
    return TestClient(app, base_url="https://testserver")


def csrf_of(c, path="/en/"):
    html = c.get(path).text
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


def upload(c, tool, name, data):
    return c.post(f"/api/upload?tool={tool}", files={"file": (name, data)})


def run_job(c, tool, file_ids, options=None, wait=60):
    token = csrf_of(c)
    r = c.post("/api/jobs", json={"tool": tool, "files": file_ids, "options": options or {}},
               headers={"X-CSRF-Token": token})
    if r.status_code != 200:
        return r.json()
    jid = r.json()["id"]
    end = time.time() + wait
    while time.time() < end:
        st = c.get(f"/api/jobs/{jid}").json()
        if st["status"] in ("done", "failed"):
            return st
        time.sleep(0.2)
    raise AssertionError("job timeout")


def pdf_bytes(tmp, pages=2):
    return make_text_pdf(tmp / "doc.pdf", pages=pages).read_bytes()


def signup(c, email, password="password123", lang="en"):
    token = csrf_of(c, f"/{lang}/signup")
    return c.post(f"/{lang}/signup", data={"csrf": token, "email": email, "password": password, "terms": "on",
                                          "name": "Test"}, follow_redirects=False)


# ---------------------------------------------------------------- pages & SEO

def test_i18n_bundles_complete():
    assert i18n.check_bundles() == {}


def test_every_public_page_renders_in_every_language(client):
    for lang in i18n.LANGS:
        paths = [f"/{lang}/"] + [f"/{lang}/{s[lang]}" for s in i18n.PAGES.values()]
        paths += [f"/{lang}/{tools.SLUGS[t][lang]}" for t in tools.TOOLS]
        paths += [f"/{lang}/{v['slugs'][lang]}" for v in tools.VARIANTS.values()]
        paths += [f"/{lang}/login", f"/{lang}/signup", f"/{lang}/forgot"]
        for p in paths:
            r = client.get(p)
            assert r.status_code == 200, p
            assert f'<html lang="{lang}">' in r.text


def test_tool_page_seo(client):
    html = client.get("/fr/pdf-en-word").text
    assert "<title>Convertir PDF en Word" in html
    assert 'hreflang="de" href="http://localhost:8000/de/pdf-in-word"' in html
    assert 'hreflang="x-default"' in html and 'rel="canonical"' in html
    data = [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
    assert {"WebApplication", "FAQPage", "BreadcrumbList"} <= {d["@type"] for d in data}
    assert 'property="og:title"' in html


def test_sitemap_robots_404(client):
    sm = client.get("/sitemap.xml").text
    assert "/es/pdf-a-word" in sm and "/it/convertire-pdf-in-docx" in sm and 'hreflang="x-default"' in sm
    assert "Disallow: /api/" in client.get("/robots.txt").text
    r = client.get("/en/does-not-exist")
    assert r.status_code == 404 and "noindex" in r.text
    assert client.get("/xx/").status_code == 404
    assert client.get("/", headers={"accept-language": "de-DE,de;q=0.9"}, follow_redirects=False).headers["location"] == "/de/"


def test_security_headers(client):
    h = client.get("/en/").headers
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"


# ---------------------------------------------------------------- upload validation

def test_upload_checks_real_type(client, tmp):
    assert upload(client, "pdf_to_word", "fake.pdf", b"MZ\x90\x00 not a pdf").json()["error"] == "bad_type"
    png = io.BytesIO()
    Image.new("RGB", (50, 50)).save(png, "PNG")
    assert upload(client, "pdf_to_word", "image.pdf", png.getvalue()).json()["error"] == "bad_type"
    assert upload(client, "image_to_pdf", "x.png", b"\x89PNG\r\n\x1a\n broken").json()["error"] == "corrupt_file"
    assert upload(client, "pdf_to_word", "empty.pdf", b"").json()["error"] in ("empty_file", "no_files")
    assert upload(client, "nope", "a.pdf", b"%PDF-").status_code == 404
    r = upload(client, "pdf_to_word", "../../etc/passwd.pdf", pdf_bytes(tmp))
    assert r.status_code == 200 and "/" not in r.json()["name"] and r.json()["pages"] == 2


def test_upload_zip_bomb_docx_rejected(client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (400 * 1024 * 1024))
    assert upload(client, "word_to_pdf", "bomb.docx", buf.getvalue()).json()["error"] == "suspicious_file"


def test_upload_size_limit(client):
    big = b"%PDF-1.4\n" + b"0" * (16 * 1024 * 1024)  # anonymous limit is 15 MB
    r = upload(client, "compress", "big.pdf", big)
    assert r.status_code == 413 and r.json()["error"] == "too_large"


# ---------------------------------------------------------------- full flows

def test_full_flow_pdf_to_word_and_download(client, tmp):
    fid = upload(client, "pdf_to_word", "report.pdf", pdf_bytes(tmp)).json()["id"]
    st = run_job(client, "pdf_to_word", [fid])
    assert st["status"] == "done" and st["filename"] == "report.docx" and st["expires_in"] > 0
    r = client.get(f"/api/jobs/{st['id']}/download")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    from docx import Document
    assert "Chapter 1" in "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs)


def test_results_and_uploads_are_deleted_after_ttl(client, tmp):
    from app import config, jobs
    st = run_job(client, "compress", [upload(client, "compress", "a.pdf", pdf_bytes(tmp)).json()["id"]])
    pending = upload(client, "compress", "b.pdf", pdf_bytes(tmp)).json()["id"]
    job_dir = config.TMP_DIR / "jobs" / st["id"]
    assert job_dir.exists() and jobs.UPLOADS[pending]["path"].exists()
    old = time.time() - config.FILE_TTL_MINUTES * 60 - 10
    jobs.RUNTIME[st["id"]]["created"] = old
    jobs.UPLOADS[pending]["created"] = old
    upload_path = jobs.UPLOADS[pending]["path"]
    jobs.cleanup()
    assert not job_dir.exists() and not upload_path.exists()
    assert client.get(f"/api/jobs/{st['id']}/download").status_code == 404
    with SessionLocal() as db:
        assert db.get(Job, st["id"]).status == "expired"


def test_interrupted_jobs_fail_on_restart(client):
    from app import jobs
    with SessionLocal() as db:
        db.add(Job(id="interrupted0000000000000", client_key="k", tool="compress", status="running"))
        db.commit()
    jobs.recover_interrupted()
    with SessionLocal() as db:
        j = db.get(Job, "interrupted0000000000000")
        assert j.status == "failed" and j.error == "interrupted"


def test_other_session_cannot_access_files_or_results(client, tmp):
    fid = upload(client, "compress", "a.pdf", pdf_bytes(tmp)).json()["id"]
    st = run_job(client, "compress", [fid])
    other = fresh()
    assert other.get(f"/api/jobs/{st['id']}").status_code == 404
    assert other.get(f"/api/jobs/{st['id']}/download").status_code == 404
    fid2 = upload(client, "compress", "b.pdf", pdf_bytes(tmp)).json()["id"]
    assert run_job(other, "compress", [fid2])["error"] == "expired"


def test_merge_split_organize_via_api(client, tmp):
    a = upload(client, "merge", "a.pdf", pdf_bytes(tmp, 3)).json()["id"]
    b = upload(client, "merge", "b.pdf", pdf_bytes(tmp, 2)).json()["id"]
    st = run_job(client, "merge", [b, a], {"ranges": ["1", "2-3"]})
    assert st["status"] == "done"
    o = upload(client, "organize", "o.pdf", pdf_bytes(tmp, 3)).json()
    thumb = client.get(f"/api/files/{o['id']}/thumb/2")
    assert thumb.status_code == 200 and thumb.content[:4] == b"\x89PNG"
    st = run_job(client, "organize", [o["id"]], {"pages": [{"n": 2, "rotate": 90}]})
    assert st["status"] == "done"


def test_engine_error_is_reported(client, tmp):
    fid = upload(client, "split", "a.pdf", pdf_bytes(tmp, 2)).json()["id"]
    st = run_job(client, "split", [fid], {"mode": "extract", "pages": "5"})
    assert st["status"] == "failed" and st["error"] == "bad_pages"


def test_jobs_require_csrf(client, tmp):
    fid = upload(client, "compress", "a.pdf", pdf_bytes(tmp)).json()["id"]
    r = client.post("/api/jobs", json={"tool": "compress", "files": [fid]})
    assert r.status_code == 403


def test_batch_is_premium_and_quota(tmp):
    c = fresh()
    ids = [upload(c, "compress", f"{i}.pdf", pdf_bytes(tmp)).json()["id"] for i in range(2)]
    assert run_job(c, "compress", ids)["error"] == "batch_premium"
    # premium user can batch
    p = fresh()
    signup(p, "premium@example.com")
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="premium@example.com").one()
        u.plan, u.subscription_status = "premium", "manual"
        db.commit()
    ids = [upload(p, "compress", f"{i}.pdf", pdf_bytes(tmp)).json()["id"] for i in range(3)]
    st = run_job(p, "compress", ids)
    assert st["status"] == "done" and st["filename"].endswith(".zip") and st["count"] == 3
    # anonymous daily quota
    anon = get_setting(SessionLocal(), "anonymous")
    with SessionLocal() as db:
        set_setting(db, "anonymous", {**anon, "daily_jobs": 0})
    try:
        q = fresh()
        fid = upload(q, "compress", "x.pdf", pdf_bytes(tmp)).json()["id"]
        assert run_job(q, "compress", [fid])["error"] == "quota"
    finally:
        with SessionLocal() as db:
            set_setting(db, "anonymous", anon)


@needs_tesseract
def test_image_to_word_via_api(client, tmp):
    buf = io.BytesIO()
    text_image(["Hello from the scanner.", "Second line of text."]).save(buf, "JPEG", quality=90)
    fid = upload(client, "image_to_word", "scan.jpg", buf.getvalue()).json()["id"]
    st = run_job(client, "image_to_word", [fid], {"lang": ["en"]})
    assert st["status"] == "done" and "scanner" in st["text"]


# ---------------------------------------------------------------- auth & account

def test_signup_login_logout_reset(tmp):
    c = fresh()
    r = signup(c, "Alice@Example.com")
    assert r.status_code == 303 and r.headers["location"] == "/en/dashboard"
    assert "Hello Test" in c.get("/en/dashboard").text
    assert signup(fresh(), "alice@example.com").headers["location"].endswith("err_exists")
    assert signup(fresh(), "bad-email").headers["location"].endswith("err_email")
    assert signup(fresh(), "short@example.com", "123").headers["location"].endswith("err_password")
    token = csrf_of(c)
    c.post("/en/logout", data={"csrf": token})
    assert c.get("/en/dashboard", follow_redirects=False).headers["location"].startswith("/en/login")
    t2 = csrf_of(c, "/en/login")
    bad = c.post("/en/login", data={"csrf": t2, "email": "alice@example.com", "password": "nope"}, follow_redirects=False)
    assert bad.headers["location"].endswith("err_login")
    ok = c.post("/en/login", data={"csrf": t2, "email": "alice@example.com", "password": "password123"}, follow_redirects=False)
    assert ok.headers["location"] == "/en/dashboard"
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="alice@example.com").one()
        assert u.password_hash.startswith("scrypt$") and "password123" not in u.password_hash
        from app import auth
        reset = auth.reset_token(u)
    t2 = csrf_of(c)  # session (and CSRF token) is renewed at login
    r = c.post("/en/reset", data={"csrf": t2, "token": reset, "password": "newpassword1"}, follow_redirects=False)
    assert r.headers["location"] == "/en/dashboard"
    # token is single use: the password changed so it no longer validates
    t2 = csrf_of(c)
    r = c.post("/en/reset", data={"csrf": t2, "token": reset, "password": "again12345"}, follow_redirects=False)
    assert "err_token" in r.headers["location"]


def test_login_without_csrf_rejected():
    c = fresh()
    r = c.post("/en/login", data={"email": "x@example.com", "password": "y"})
    assert r.status_code == 400


def test_login_rate_limit():
    c = fresh()
    token = csrf_of(c, "/en/login")
    codes = [c.post("/en/login", data={"csrf": token, "email": "brute@example.com", "password": "x"},
                    follow_redirects=False).headers["location"] for _ in range(12)]
    assert codes[-1].endswith("err_rate")


def test_referral_and_gdpr_export_delete(tmp):
    a = fresh()
    signup(a, "referrer@example.com")
    with SessionLocal() as db:
        code = db.query(User).filter_by(email="referrer@example.com").one().referral_code
    b = fresh()
    b.get(f"/en/signup?ref={code}")
    signup(b, "friend@example.com")
    with SessionLocal() as db:
        assert db.query(User).filter_by(email="referrer@example.com").one().bonus_conversions == 50
    data = b.get("/en/account/export").json()
    assert data["account"]["email"] == "friend@example.com"
    token = csrf_of(b)
    r = b.post("/en/account/delete", data={"csrf": token, "confirm": "DELETE"}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert not db.query(User).filter_by(email="friend@example.com").first()


# ---------------------------------------------------------------- admin

def test_admin_is_protected_and_works():
    assert fresh().get("/admin").status_code == 404
    u = fresh()
    signup(u, "user@example.com")
    assert u.get("/admin").status_code == 404
    a = fresh()
    signup(a, "admin@example.com")  # ADMIN_EMAIL -> admin on login
    for p in ("/admin", "/admin/users", "/admin/jobs", "/admin/payments", "/admin/settings", "/admin/posts", "/admin/messages"):
        assert a.get(p).status_code == 200, p
    token = csrf_of(a)
    r = a.post("/admin/settings", data={"csrf": token, "price.premium_month": "5.99", "free.daily_jobs": "20",
                                        "free.present": "1", "free.history": ""}, follow_redirects=False)
    assert r.status_code == 303
    with SessionLocal() as db:
        assert get_setting(db, "prices")["premium_month"]["amount"] == 599
        assert get_setting(db, "plans")["free"]["daily_jobs"] == 20
        set_setting(db, "prices", {**get_setting(db, "prices"),
                                   "premium_month": {"amount": 499, "currency": "eur", "stripe_price": ""}})
    assert "5,99" not in fresh().get("/fr/tarifs").text
    # blog
    a.post("/admin/posts", data={"csrf": token, "lang": "en", "title": "How to convert PDF to Word",
                                 "description": "A guide", "body_md": "## Steps\n\nUpload the file.", "published": "on"})
    page = fresh().get("/en/blog/how-to-convert-pdf-to-word")
    assert page.status_code == 200 and "<h2" in page.text and '"Article"' in page.text
    assert "/en/blog/how-to-convert-pdf-to-word" in fresh().get("/sitemap.xml").text


# ---------------------------------------------------------------- Stripe webhooks (signed like Stripe does)

def signed(payload):
    ts = int(time.time())
    body = json.dumps(payload)
    sig = stripe.WebhookSignature._compute_signature(f"{ts}.{body}", "whsec_test_secret")
    return body, f"t={ts},v1={sig}"


def test_webhook_rejects_bad_signature(client):
    r = client.post("/stripe/webhook", content=b"{}", headers={"stripe-signature": "t=1,v1=bad"})
    assert r.status_code == 400


def test_webhook_subscription_lifecycle(client):
    c = fresh()
    signup(c, "buyer@example.com")
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="buyer@example.com").one()
        u.stripe_customer_id = "cus_test123"
        prices = get_setting(db, "prices")
        prices["premium_month"]["stripe_price"] = "price_test_pm"
        set_setting(db, "prices", prices)
        db.commit()
    sub = {"id": "sub_1", "object": "subscription", "customer": "cus_test123", "status": "active", "cancel_at_period_end": False,
           "metadata": {}, "items": {"data": [{"current_period_end": int(time.time()) + 30 * 86400,
                                               "price": {"id": "price_test_pm", "recurring": {"interval": "month"}, "metadata": {}}}]}}

    def send(kind, obj):
        body, sig = signed({"id": "evt_" + kind, "object": "event", "type": kind, "data": {"object": obj}})
        return client.post("/stripe/webhook", content=body, headers={"stripe-signature": sig, "content-type": "application/json"})

    assert send("customer.subscription.created", sub).status_code == 200
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="buyer@example.com").one()
        assert (u.plan, u.subscription_status, u.plan_interval) == ("premium", "active", "month")
    assert "Premium" in c.get("/en/dashboard").text
    send("invoice.paid", {"id": "in_1", "customer": "cus_test123", "amount_paid": 499, "currency": "eur"})
    send("invoice.paid", {"id": "in_1", "customer": "cus_test123", "amount_paid": 499, "currency": "eur"})  # idempotent
    send("invoice.payment_failed", {"id": "in_2", "customer": "cus_test123", "amount_due": 499, "currency": "eur"})
    with SessionLocal() as db:
        assert db.query(Payment).filter_by(stripe_invoice_id="in_1").count() == 1
        u = db.query(User).filter_by(email="buyer@example.com").one()
        assert u.subscription_status == "past_due"
        from app import billing
        assert billing.effective_plan(u) == "premium"  # grace until the period ends
    # portal cancellation as sent by recent Stripe API versions: cancel_at set, cancel_at_period_end False
    send("customer.subscription.updated", {**sub, "cancel_at": int(time.time()) + 30 * 86400})
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="buyer@example.com").one()
        assert u.cancel_at_period_end and u.plan == "premium"
    assert "Ends on" in c.get("/en/dashboard").text
    send("customer.subscription.deleted", {**sub, "status": "canceled"})
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="buyer@example.com").one()
        assert u.plan == "free"


def test_checkout_without_stripe_keys_is_safe(client):
    c = fresh()
    signup(c, "nokeys@example.com")
    token = csrf_of(c)
    r = c.post("/en/billing/checkout", data={"csrf": token, "price": "premium_month"}, follow_redirects=False)
    assert r.headers["location"] == "/en/pricing"  # no fake payment
    assert "not configured" in c.get("/en/pricing").text
