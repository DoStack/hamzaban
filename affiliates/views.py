from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET

from affiliates.models import AffiliateCommission, AffiliateReferral
from affiliates.services import (
    CurrencyUnsupported,
    RateMissing,
    balances_for,
    ensure_code,
    performance_for,
    quote_commission,
    rate_for_currency,
)
from constants.models import SystemConfig
from constants.services import get_config


def referral_landing(request, code):
    from affiliates.models import AffiliateCode

    normalized = (code or "").strip().upper()
    if AffiliateCode.objects.filter(code=normalized).exists():
        request.session["hamzaban_referral_code"] = normalized
    params = {"ref": normalized}
    for key in ("utm_source", "utm_medium", "utm_campaign"):
        value = (request.GET.get(key) or "").strip()
        if value:
            params[key] = value[:80]
    return redirect(f"{reverse('register')}?{urlencode(params)}")


def safe_next(value):
    text = str(value or "").strip()
    if not text.startswith("/") or text.startswith("//") or "\\" in text or "://" in text:
        return ""
    return text


def take_referral_code(request, explicit=""):
    code = (explicit or "").strip() or request.session.pop("hamzaban_referral_code", "")
    request.session.pop("hamzaban_referral_code", None)
    return code


def _bounded_int(raw, default, low, high):
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return min(max(value, low), high)


@require_GET
def affiliate_offer(request):
    try:
        percent = get_config("AFFILIATE_COMMISSION_PERCENT")
        cap = get_config("AFFILIATE_MAX_COMMISSION_USD")
        enabled = get_config("AFFILIATE_ENABLED")
    except SystemConfig.DoesNotExist:
        return JsonResponse({"ok": False, "message": "تنظیم همکاری در دسترس نیست.", "errors": {}}, status=503)

    def _shown_rate(currency):
        try:
            value = rate_for_currency(currency)
        except SystemConfig.DoesNotExist:
            return None
        return None if value is None else str(value)

    payload = {
        "ok": True,
        "enabled": bool(enabled),
        "percent": str(percent),
        "max_commission_usd": str(cap),
        "usd_to_toman_rate": _shown_rate("IRR"),
        "usd_to_eur_rate": _shown_rate("EUR"),
        "estimate": True,
    }
    if "successful_sessions" in request.GET:
        count = _bounded_int(request.GET.get("successful_sessions"), 20, 1, 100)
        per_session = Decimal(cap).quantize(Decimal("0.01"))
        payload.update({
            "successful_sessions": count,
            "commission_per_session": str(per_session),
            "earnings": str((per_session * count).quantize(Decimal("0.01"))),
            "commission_currency": "USD",
        })
        return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
    if "price" not in request.GET:
        return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
    currency = request.GET.get("currency", "USD")
    if currency not in {"USD", "IRR", "EUR"}:
        return JsonResponse({"ok": False, "message": "این ارز برای محاسبه پشتیبانی نمی‌شود.", "errors": {}}, status=400)
    try:
        price = Decimal(request.GET.get("price") or "0")
    except InvalidOperation:
        return JsonResponse({"ok": False, "message": "مبلغ جلسه معتبر نیست.", "errors": {}}, status=400)
    if price < 0 or price > Decimal("1000000000"):
        return JsonResponse({"ok": False, "message": "مبلغ جلسه خارج از محدوده است.", "errors": {}}, status=400)
    clients = _bounded_int(request.GET.get("clients"), 20, 1, 100)
    sessions = _bounded_int(request.GET.get("sessions"), 4, 1, 12)
    try:
        per_session, money_currency = quote_commission(price, currency, percent, cap, rate_for_currency(currency))
    except (SystemConfig.DoesNotExist, RateMissing):
        message = "نرخ تبدیل دلار به یورو هنوز تنظیم نشده است." if currency == "EUR" else "نرخ تبدیل دلار به تومان هنوز تنظیم نشده است."
        return JsonResponse({"ok": False, "message": message, "errors": {}}, status=400)
    except CurrencyUnsupported:
        return JsonResponse({"ok": False, "message": "این ارز برای محاسبه پشتیبانی نمی‌شود.", "errors": {}}, status=400)
    monthly_sessions = clients * sessions
    payload.update({
        "clients": clients,
        "sessions_per_client": sessions,
        "monthly_sessions": monthly_sessions,
        "commission_per_session": str(per_session),
        "monthly_earnings": str(per_session * monthly_sessions),
        "commission_currency": money_currency,
    })
    if money_currency == "IRR":
        per_toman = (per_session / Decimal("10")).quantize(Decimal("1"))
        payload["commission_per_session_toman"] = str(per_toman)
        payload["monthly_earnings_toman"] = str((per_toman * monthly_sessions).quantize(Decimal("1")))
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@require_GET
def affiliate_summary(request):
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "message": "برای دیدن معرفی وارد شوید.", "errors": {}}, status=401)
    profile = ensure_code(request.user)
    totals = balances_for(request.user)
    try:
        page = int(request.GET.get("page", 1))
    except (TypeError, ValueError):
        page = 1
    period = request.GET.get("period", "all")
    status = request.GET.get("status", "")
    if period not in {"all", "month", "last"}:
        period = "all"
    if status not in {"", "registered", "idle", "sessions", "earning"}:
        status = ""
    report = performance_for(request.user, period, status, page)
    payout_currency = get_config("AFFILIATE_CURRENCY")
    minimum = get_config("AFFILIATE_MINIMUM_PAYOUT") or 0
    available = totals.get(payout_currency, {}).get("available", 0)
    commissions = list(AffiliateCommission.objects.filter(affiliate=request.user).order_by("-created_at"))
    counts = {status: 0 for status, _label in AffiliateCommission.Status.choices}
    for row in commissions:
        counts[row.status] += 1
    return JsonResponse(
        {
            "ok": True,
            "code": profile.code,
            "link": request.build_absolute_uri(reverse("affiliate_ref", args=[profile.code])),
            "referral_code": profile.code,
            "referral_url": request.build_absolute_uri(
                f"{reverse('affiliate_ref', args=[profile.code])}?utm_source=client_app&utm_medium=referral&utm_campaign=affiliate"
            ),
            "total_referrals": report["total_referrals"],
            "completed_sessions": report["completed_sessions"],
            "confirmed_sessions": report["confirmed_sessions"],
            "earnings": report["earnings"],
            "referrals": report["referrals"],
            "period": report["period"],
            "referred_count": AffiliateReferral.objects.filter(affiliate=request.user).count(),
            "payout_currency": payout_currency,
            "minimum_payout": str(minimum),
            "payout_ready": available > 0 and available >= minimum,
            "counts": counts,
            "balances": [
                {
                    "currency": currency,
                    "pending": str(bucket["pending"]),
                    "available": str(bucket["available"]),
                    "paid": str(bucket["paid"]),
                    "reversed": str(bucket["reversed"]),
                    "earned": str(bucket["earned"]),
                }
                for currency, bucket in sorted(totals.items())
            ],
            "commissions": [
                {
                    "amount": str(row.commission_amount),
                    "currency": row.commission_currency,
                    "date": row.created_at.isoformat(),
                    "session_id": row.session_id,
                    "status": row.status,
                    "awaiting_rate": row.awaiting_rate,
                }
                for row in commissions
            ],
        },
        json_dumps_params={"ensure_ascii": False},
    )
