"""Plans, quotas and Stripe subscriptions (Checkout, customer portal, webhooks)."""
import logging
from datetime import datetime, timedelta, timezone

import stripe
from sqlalchemy import select

from . import config
from .db import Job, Payment, User, count, get_setting, now, set_setting

log = logging.getLogger("pagelyo.billing")
stripe.api_key = config.STRIPE_SECRET_KEY

ACTIVE = {"active", "trialing"}


def stripe_enabled():
    return bool(config.STRIPE_SECRET_KEY)


def effective_plan(user):
    if not user:
        return "anonymous"
    if user.plan in ("premium", "pro") and (user.subscription_status in ACTIVE or user.subscription_status == "manual"
                                            or (user.subscription_status == "past_due" and user.current_period_end
                                                and user.current_period_end > now())):
        return user.plan
    return "free"


def limits(db, user):
    plan = effective_plan(user)
    if plan == "anonymous":
        return plan, get_setting(db, "anonymous")
    return plan, get_setting(db, "plans")[plan]


def used_today(db, user, client_key):
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    q = select(Job.id).where(Job.created_at >= start, Job.status != "failed")
    q = q.where(Job.user_id == user.id) if user else q.where(Job.client_key == client_key, Job.user_id.is_(None))
    return count(db, q)


def daily_limit(user, lim):
    return lim["daily_jobs"] + (user.bonus_conversions if user else 0)


# ---------------------------------------------------------------- Stripe

def price_id(db, key):
    """Stripe price for 'premium_month' | 'premium_year' | 'pro_month'. Created on demand from the admin amount."""
    prices = get_setting(db, "prices")
    p = prices.get(key)
    if not p:
        return None
    if p.get("stripe_price"):
        return p["stripe_price"]
    plan, interval = key.split("_")
    product = stripe.Product.create(name=f"{config.SITE_NAME} {plan.capitalize()}", metadata={"plan": plan})
    price = stripe.Price.create(product=product.id, unit_amount=int(p["amount"]), currency=p.get("currency", "eur"),
                                recurring={"interval": interval}, metadata={"plan": plan, "key": key})
    p["stripe_price"] = price.id
    set_setting(db, "prices", prices)
    return price.id


def plan_for_price(db, pid):
    for key, p in get_setting(db, "prices").items():
        if p.get("stripe_price") == pid:
            plan, interval = key.split("_")
            return plan, interval
    return None, None


def checkout_url(db, user, key, lang):
    if not user.stripe_customer_id:
        customer = stripe.Customer.create(email=user.email, metadata={"user_id": str(user.id)})
        user.stripe_customer_id = customer.id
        db.commit()
    session = stripe.checkout.Session.create(
        mode="subscription",
        customer=user.stripe_customer_id,
        client_reference_id=str(user.id),
        line_items=[{"price": price_id(db, key), "quantity": 1}],
        allow_promotion_codes=True,
        automatic_tax={"enabled": False},  # enable once Stripe Tax is configured (EU VAT)
        locale=lang if lang in ("en", "fr", "es", "de", "it", "pt") else "auto",
        success_url=f"{config.BASE_URL}/{lang}/dashboard?checkout=success",
        cancel_url=f"{config.BASE_URL}/{lang}/pricing-cancel",
        subscription_data={"metadata": {"user_id": str(user.id)}},
    )
    return session.url


def portal_url(user, lang):
    s = stripe.billing_portal.Session.create(customer=user.stripe_customer_id,
                                             return_url=f"{config.BASE_URL}/{lang}/dashboard", locale=lang)
    return s.url


def cancel_subscription(user):
    if stripe_enabled() and user.stripe_subscription_id:
        try:
            stripe.Subscription.cancel(user.stripe_subscription_id)
        except stripe.StripeError:
            log.exception("cancel failed")


def _ts(v):
    return datetime.fromtimestamp(v, tz=timezone.utc).replace(tzinfo=None) if v else None


def _sync_subscription(db, sub):
    user = db.scalar(select(User).where(User.stripe_customer_id == sub["customer"]))
    if not user and sub.get("metadata", {}).get("user_id"):
        user = db.get(User, int(sub["metadata"]["user_id"]))
    if not user:
        log.warning("subscription for unknown customer %s", sub["customer"])
        return
    item = sub["items"]["data"][0]
    plan, interval = plan_for_price(db, item["price"]["id"])
    plan = plan or item["price"].get("metadata", {}).get("plan") or "premium"
    user.stripe_customer_id = sub["customer"]
    user.stripe_subscription_id = sub["id"]
    user.subscription_status = sub["status"]
    user.plan = plan if sub["status"] not in ("canceled", "incomplete_expired", "unpaid") else "free"
    user.plan_interval = interval or item["price"].get("recurring", {}).get("interval", "")
    user.current_period_end = _ts(item.get("current_period_end") or sub.get("current_period_end"))
    # recent Stripe API versions schedule portal cancellations with cancel_at instead of cancel_at_period_end
    user.cancel_at_period_end = bool(sub.get("cancel_at_period_end") or sub.get("cancel_at"))
    db.commit()


def handle_event(db, event):
    """Apply a verified Stripe event. Idempotent."""
    kind = event["type"]
    obj = event["data"]["object"]
    if kind == "checkout.session.completed" and obj.get("subscription"):
        sub = stripe.Subscription.retrieve(obj["subscription"]).to_dict() if stripe_enabled() else None
        if sub:
            _sync_subscription(db, sub)
    elif kind in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
        _sync_subscription(db, obj)
    elif kind in ("invoice.paid", "invoice.payment_failed"):
        user = db.scalar(select(User).where(User.stripe_customer_id == obj["customer"]))
        if not db.scalar(select(Payment).where(Payment.stripe_invoice_id == obj["id"])):
            db.add(Payment(user_id=user.id if user else None, stripe_invoice_id=obj["id"],
                           amount=obj.get("amount_paid") if kind == "invoice.paid" else obj.get("amount_due", 0),
                           currency=obj.get("currency", "eur"), status="paid" if kind == "invoice.paid" else "failed"))
        else:
            db.scalar(select(Payment).where(Payment.stripe_invoice_id == obj["id"])).status = \
                "paid" if kind == "invoice.paid" else "failed"
        if user and kind == "invoice.payment_failed":
            user.subscription_status = "past_due"
        db.commit()


def verify_webhook(payload: bytes, sig: str):
    return stripe.Webhook.construct_event(payload, sig, config.STRIPE_WEBHOOK_SECRET).to_dict()
