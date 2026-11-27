import secrets
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone

from affiliates.models import AffiliateCode, AffiliateCommission, AffiliateReferral
from constants.services import get_config
from constants.values import REWARD_TRIGGER
from therapy.models import Booking, Receipt

_CODE_DIGITS = "0123456789"
_CODE_LENGTH = 6
_USD = "USD"
_EUR = "EUR"
_TOMAN = "IRR"
_RIAL_PER_TOMAN = Decimal("10")


class RateMissing(Exception):
    pass


class CurrencyUnsupported(Exception):
    pass


def _money(amount, currency):
    quantum = Decimal("1") if currency == _TOMAN else Decimal("0.01")
    return Decimal(amount).quantize(quantum, rounding=ROUND_HALF_UP)


def rate_for_currency(currency):
    if currency == _TOMAN:
        return get_config("USD_TO_TOMAN_RATE")
    if currency == _EUR:
        return get_config("USD_TO_EUR_RATE")
    return None


def quote_commission(eligible, currency, percent, cap_usd, rate):
    raw = Decimal(eligible) * Decimal(percent) / Decimal(100)
    if currency == _USD:
        return min(_money(raw, _USD), _money(cap_usd, _USD)), _USD
    if currency in {_TOMAN, _EUR}:
        if rate is None or Decimal(rate) <= 0:
            raise RateMissing()
        cap = Decimal(cap_usd) * Decimal(rate)
        if currency == _TOMAN:
            cap *= _RIAL_PER_TOMAN
        return min(_money(raw, currency), _money(cap, currency)), currency
    raise CurrencyUnsupported(currency)


def _new_code():
    return "".join(secrets.choice(_CODE_DIGITS) for _index in range(_CODE_LENGTH))


def ensure_code(user):
    existing = AffiliateCode.objects.filter(user=user).first()
    if existing and existing.code.isdigit():
        return existing
    for _attempt in range(8):
        code = _new_code()
        try:
            if existing:
                existing.code = code
                existing.save(update_fields=["code"])
                return existing
            return AffiliateCode.objects.create(user=user, code=code)
        except IntegrityError:
            existing = AffiliateCode.objects.filter(user=user).first()
            if existing and existing.code.isdigit():
                return existing
    raise IntegrityError("کد معرفی ساخته نشد.")


def _tell_affiliate(user, title, body, event_key):
    from therapy.access import is_therapist
    from therapy.services import notify

    link = reverse("therapist_affiliate") if is_therapist(user) else reverse("client_affiliate")
    notify(user, title, body, link=link, event_key=event_key)


def _notice_commission(row):
    if row.status == AffiliateCommission.Status.AVAILABLE:
        title, body = "پاداش همکاری ثبت شد", "برای یک جلسهٔ معرفی‌شده پاداش ثبت شد. جزئیات در گزارش همکاری است."
    elif row.status == AffiliateCommission.Status.REVERSED:
        title, body = "پاداش همکاری برگشت", "پاداش یک جلسهٔ معرفی‌شده برگشت خورد."
    elif row.status == AffiliateCommission.Status.PAID:
        title, body = "پاداش همکاری پرداخت شد", "پرداخت این پاداش ثبت شد. این پرداخت جدا از کیف پول است."
    elif row.awaiting_rate:
        title, body = "پاداش همکاری منتظر نرخ است", "پاداش یک جلسه ثبت شد و تا ثبت نرخ تبدیل، مبلغش خالی می‌ماند."
    else:
        return
    _tell_affiliate(row.affiliate, title, body, f"commission-{row.pk}")


def attribute_referral(user, code, source=""):
    code = (code or "").strip().upper()
    if not code or not get_config("AFFILIATE_ENABLED"):
        return None
    current = AffiliateReferral.objects.filter(referred_client=user).first()
    if current:
        return current
    owner = AffiliateCode.objects.filter(code=code).select_related("user").first()
    if owner is None or owner.user_id == user.id:
        return None
    try:
        created = AffiliateReferral.objects.create(
            affiliate=owner.user,
            referred_client=user,
            referral_code_used=owner.code,
            attribution_source=source,
        )
        _tell_affiliate(owner.user, "ثبت‌نام با کد شما", "یک نفر با کد معرفی شما ثبت‌نام کرد.", f"referral-{created.pk}")
        return created
    except IntegrityError:
        return AffiliateReferral.objects.filter(referred_client=user).first()


def _settings():
    return {
        "percent": get_config("AFFILIATE_COMMISSION_PERCENT"),
        "cap": get_config("AFFILIATE_MAX_COMMISSION_USD"),
    }


def _eligible_receipt(booking):
    receipt = Receipt.objects.filter(booking=booking).first()
    if receipt is None or receipt.status != Receipt.Status.ACCEPTED:
        return None
    return receipt


def _apply_quote(row, amount, rate):
    try:
        quoted, currency = quote_commission(
            amount,
            row.session_currency,
            row.commission_percentage_snapshot,
            row.max_commission_usd_snapshot,
            rate,
        )
    except (RateMissing, CurrencyUnsupported):
        previous = row.status
        row.eligible_session_amount = amount
        row.awaiting_rate = True
        row.status = AffiliateCommission.Status.PENDING
        row.commission_amount = Decimal(0)
        row.save(update_fields=["eligible_session_amount", "awaiting_rate", "status", "commission_amount", "updated_at"])
        if previous != AffiliateCommission.Status.PENDING:
            _notice_commission(row)
        return row
    previous = row.status
    row.eligible_session_amount = amount
    row.commission_amount = quoted
    row.commission_currency = currency
    row.exchange_rate_snapshot = None if row.session_currency == _USD else rate
    row.awaiting_rate = False
    if row.status == AffiliateCommission.Status.PENDING:
        row.status = AffiliateCommission.Status.AVAILABLE
        row.available_at = timezone.now()
    row.save()
    if row.status != previous:
        _notice_commission(row)
    return row


def retry_pending_commissions():
    pending_ids = list(AffiliateCommission.objects.filter(awaiting_rate=True).values_list("pk", flat=True))
    for pk in pending_ids:
        with transaction.atomic():
            row = AffiliateCommission.objects.select_for_update().filter(pk=pk, awaiting_rate=True).first()
            if row is None or row.status in {AffiliateCommission.Status.PAID, AffiliateCommission.Status.REVERSED}:
                continue
            _apply_quote(row, row.eligible_session_amount, rate_for_currency(row.session_currency))


def earn_commission(booking):
    if not get_config("AFFILIATE_ENABLED"):
        return None
    if not get_config("AFFILIATE_COMMISSION_PER_SESSION"):
        return None
    if get_config("AFFILIATE_REWARD_TRIGGER") != REWARD_TRIGGER:
        return None
    retry_pending_commissions()
    with transaction.atomic():
        booking = Booking.objects.select_for_update().get(pk=booking.pk)
        existing = AffiliateCommission.objects.select_for_update().filter(session=booking).first()
        if existing and not existing.awaiting_rate:
            return existing
        if booking.status != Booking.Status.COMPLETED:
            return existing
        receipt = _eligible_receipt(booking)
        referral = AffiliateReferral.objects.filter(referred_client_id=booking.client_id).first()
        if receipt is None or referral is None:
            return existing
        settings = _settings()
        created_now = False
        if existing is None:
            try:
                existing = AffiliateCommission.objects.create(
                    affiliate_id=referral.affiliate_id,
                    client_id=booking.client_id,
                    session=booking,
                    payment=receipt,
                    eligible_session_amount=receipt.amount,
                    session_currency=booking.currency,
                    commission_percentage_snapshot=settings["percent"],
                    max_commission_usd_snapshot=settings["cap"],
                    commission_amount=Decimal(0),
                    commission_currency=booking.currency,
                    status=AffiliateCommission.Status.PENDING,
                    awaiting_rate=True,
                )
                created_now = True
            except IntegrityError:
                existing = AffiliateCommission.objects.select_for_update().get(session=booking)
                if not existing.awaiting_rate:
                    return existing
        row = _apply_quote(existing, receipt.amount, rate_for_currency(booking.currency))
        if created_now and row.awaiting_rate:
            _notice_commission(row)
        return row


def reverse_commission(booking, reason=""):
    with transaction.atomic():
        row = AffiliateCommission.objects.select_for_update().filter(session=booking).first()
        if row is None or row.status == AffiliateCommission.Status.REVERSED:
            return row
        row.status = AffiliateCommission.Status.REVERSED
        row.awaiting_rate = False
        if reason:
            row.reversal_reason = reason
        row.save(update_fields=["status", "awaiting_rate", "reversal_reason", "updated_at"])
        _notice_commission(row)
        return row


def apply_partial_refund(booking, remaining):
    remaining = Decimal(remaining)
    with transaction.atomic():
        booking = Booking.objects.select_for_update().get(pk=booking.pk)
        receipt = Receipt.objects.select_for_update().filter(booking=booking).first()
        row = AffiliateCommission.objects.select_for_update().filter(session=booking).first()
        if receipt is None:
            return row
        if remaining <= 0:
            if receipt.status != Receipt.Status.REFUNDED:
                receipt.status = Receipt.Status.REFUNDED
                receipt.amount = Decimal(0)
                receipt.save(update_fields=["status", "amount"])
            if booking.status == Booking.Status.COMPLETED:
                booking.status = Booking.Status.REFUNDED
                booking.save(update_fields=["status"])
            return reverse_commission(booking)
        receipt.amount = remaining
        if receipt.status != Receipt.Status.ACCEPTED:
            receipt.status = Receipt.Status.ACCEPTED
        receipt.save(update_fields=["amount", "status"])
        if row is None or row.status == AffiliateCommission.Status.REVERSED:
            return row
        if row.awaiting_rate or row.exchange_rate_snapshot is None and row.session_currency != _USD:
            row.eligible_session_amount = remaining
            row.save(update_fields=["eligible_session_amount", "updated_at"])
            return row
        return _apply_quote(row, remaining, row.exchange_rate_snapshot)


def mark_commission_paid(commission, actor, reference=""):
    if actor is None or not getattr(actor, "is_superuser", False):
        return commission
    with transaction.atomic():
        row = AffiliateCommission.objects.select_for_update().get(pk=commission.pk)
        if row.status != AffiliateCommission.Status.AVAILABLE:
            return row
        row.status = AffiliateCommission.Status.PAID
        row.paid_at = timezone.now()
        row.paid_by = actor
        row.payout_reference = reference or ""
        row.save(update_fields=["status", "paid_at", "paid_by", "payout_reference", "updated_at"])
        _notice_commission(row)
        return row


_TEHRAN = ZoneInfo("Asia/Tehran")
_PAGE_SIZE = 20
_REPORT_STATUS = {
    "registered": "ثبت‌نام‌شده",
    "idle": "بدون جلسه",
    "sessions": "دارای جلسات",
    "earning": "دارای درآمد",
}
_KEPT = {
    AffiliateCommission.Status.PENDING,
    AffiliateCommission.Status.AVAILABLE,
    AffiliateCommission.Status.PAID,
}
_EARNED = {AffiliateCommission.Status.AVAILABLE, AffiliateCommission.Status.PAID}


def period_bounds(period, now=None):
    if period not in {"month", "last"}:
        return None, None
    local = timezone.localtime(now or timezone.now(), _TEHRAN)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "last":
        end = start
        start = (start - timedelta(days=1)).replace(day=1)
        return start, end
    return start, local


def _plain(currency, amount):
    quantum = Decimal("1") if currency == "IRR" else Decimal("0.01")
    return str(Decimal(amount or 0).quantize(quantum))


def display_money(currency, amount):
    amount = Decimal(amount or 0)
    if currency == "IRR":
        shown = (amount / Decimal("10")).quantize(Decimal("1"))
        return str(shown), "تومان"
    unit = "دلار" if currency == "USD" else "یورو" if currency == "EUR" else currency
    return _plain(currency, amount), unit


def _money_bucket(grouped):
    totals = {}
    for row in grouped:
        bucket = totals.setdefault(
            row["commission_currency"],
            {"pending": Decimal(0), "available": Decimal(0), "paid": Decimal(0), "reversed": Decimal(0), "earned": Decimal(0)},
        )
        bucket[row["status"].lower()] = bucket.get(row["status"].lower(), Decimal(0)) + row["total"]
    payload = []
    for currency, bucket in sorted(totals.items()):
        bucket["earned"] = bucket["available"] + bucket["paid"]
        shown, unit = display_money(currency, bucket["earned"])
        payload.append({
            "currency": currency,
            "pending": _plain(currency, bucket["pending"]),
            "available": _plain(currency, bucket["available"]),
            "paid": _plain(currency, bucket["paid"]),
            "reversed": _plain(currency, bucket["reversed"]),
            "earned": _plain(currency, bucket["earned"]),
            "display_pending": display_money(currency, bucket["pending"])[0],
            "display_available": display_money(currency, bucket["available"])[0],
            "display_paid": display_money(currency, bucket["paid"])[0],
            "display_reversed": display_money(currency, bucket["reversed"])[0],
            "display_earned": shown,
            "display_unit": unit,
        })
    return payload


def performance_for(user, period="all", status="", page=1, now=None):
    start, end = period_bounds(period, now)
    referrals = AffiliateReferral.objects.filter(affiliate=user)
    if start:
        created = referrals.filter(created_at__gte=start, created_at__lt=end)
    else:
        created = referrals
    bookings = Booking.objects.filter(
        client_id__in=referrals.values("referred_client_id"),
        status=Booking.Status.COMPLETED,
    )
    commissions = AffiliateCommission.objects.filter(affiliate=user)
    if start:
        bookings = bookings.filter(starts_at__gte=start, starts_at__lt=end)
        commissions = commissions.filter(created_at__gte=start, created_at__lt=end)
    grouped = commissions.values("commission_currency", "status").annotate(total=Sum("commission_amount"))
    completed_filter = Q(referred_client__client_bookings__status=Booking.Status.COMPLETED)
    booking_filter = Q(referred_client__client_bookings__isnull=False)
    eligible_filter = Q(
        referred_client__referred_commissions__affiliate=user,
        referred_client__referred_commissions__status__in=_KEPT,
    )
    earning_filter = Q(
        referred_client__referred_commissions__affiliate=user,
        referred_client__referred_commissions__status__in=_EARNED,
        referred_client__referred_commissions__commission_amount__gt=0,
    )
    if start:
        completed_filter &= Q(
            referred_client__client_bookings__starts_at__gte=start,
            referred_client__client_bookings__starts_at__lt=end,
        )
        booking_filter &= Q(
            referred_client__client_bookings__starts_at__gte=start,
            referred_client__client_bookings__starts_at__lt=end,
        )
        eligible_filter &= Q(
            referred_client__referred_commissions__created_at__gte=start,
            referred_client__referred_commissions__created_at__lt=end,
        )
        earning_filter &= Q(
            referred_client__referred_commissions__created_at__gte=start,
            referred_client__referred_commissions__created_at__lt=end,
        )
    rows = referrals.annotate(
        completed_sessions=Count("referred_client__client_bookings", filter=completed_filter, distinct=True),
        booking_count=Count("referred_client__client_bookings", filter=booking_filter, distinct=True),
        eligible_sessions=Count("referred_client__referred_commissions", filter=eligible_filter, distinct=True),
        earning_rows=Count("referred_client__referred_commissions", filter=earning_filter, distinct=True),
    ).order_by("-created_at")
    if status == "earning":
        rows = rows.filter(earning_rows__gt=0)
    elif status == "sessions":
        rows = rows.filter(completed_sessions__gt=0, earning_rows=0)
    elif status == "idle":
        rows = rows.filter(completed_sessions=0, booking_count__gt=0)
    elif status == "registered":
        rows = rows.filter(completed_sessions=0, booking_count=0)
    pager = Paginator(rows, _PAGE_SIZE)
    current = pager.get_page(page)
    client_ids = [row.referred_client_id for row in current.object_list]
    earned_rows = AffiliateCommission.objects.filter(
        affiliate=user,
        client_id__in=client_ids,
        status__in=_EARNED,
    )
    if start:
        earned_rows = earned_rows.filter(created_at__gte=start, created_at__lt=end)
    by_client = {}
    for item in earned_rows.values("client_id", "commission_currency").annotate(total=Sum("commission_amount")):
        shown, unit = display_money(item["commission_currency"], item["total"])
        by_client.setdefault(item["client_id"], []).append({
            "currency": item["commission_currency"],
            "amount": _plain(item["commission_currency"], item["total"]),
            "display_amount": shown,
            "display_unit": unit,
        })
    results = []
    for row in current.object_list:
        if row.earning_rows:
            key = "earning"
        elif row.completed_sessions:
            key = "sessions"
        elif row.booking_count:
            key = "idle"
        else:
            key = "registered"
        results.append({
            "id": row.pk,
            "registered_at": row.created_at.isoformat(),
            "completed_sessions": row.completed_sessions,
            "eligible_sessions": row.eligible_sessions,
            "earnings": by_client.get(row.referred_client_id, []),
            "status": key,
            "status_label": _REPORT_STATUS[key],
        })
    return {
        "period": period if period in {"month", "last"} else "all",
        "total_referrals": created.count(),
        "completed_sessions": bookings.count(),
        "confirmed_sessions": commissions.filter(status__in=_KEPT).count(),
        "earnings": _money_bucket(grouped),
        "referrals": {
            "page": current.number,
            "pages": pager.num_pages,
            "page_size": _PAGE_SIZE,
            "count": pager.count,
            "results": results,
        },
    }


def balances_for(user):
    totals = {}
    rows = AffiliateCommission.objects.filter(affiliate=user)
    for row in rows:
        bucket = totals.setdefault(
            row.commission_currency,
            {
                "pending": Decimal(0),
                "available": Decimal(0),
                "paid": Decimal(0),
                "reversed": Decimal(0),
                "earned": Decimal(0),
            },
        )
        if row.status == AffiliateCommission.Status.PENDING:
            bucket["pending"] += row.commission_amount
        if row.status == AffiliateCommission.Status.REVERSED:
            bucket["reversed"] += row.commission_amount
        if row.status in {AffiliateCommission.Status.AVAILABLE, AffiliateCommission.Status.PAID}:
            bucket["earned"] += row.commission_amount
        if row.status == AffiliateCommission.Status.AVAILABLE:
            bucket["available"] += row.commission_amount
        if row.status == AffiliateCommission.Status.PAID:
            bucket["paid"] += row.commission_amount
    return totals
