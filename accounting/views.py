from decimal import Decimal
from pathlib import Path

from django.db.models import Sum
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_http_methods

from accounting.models import BankAccount, DepositRequest, Wallet, WithdrawalRequest
from accounting.permissions import owns_wallet
from accounting.providers import PaymentUnavailable, ipg_is_on, start_ipg
from accounting.selectors import wallet_snapshot
from accounting.services import (
    AccountingError,
    add_bank_account,
    available_balance,
    ensure_wallet,
    request_deposit,
    request_withdrawal,
    retire_bank_account,
    reserved_amount,
)
from constants.services import get_config
from therapy.calendar import format_jalali
from therapy.choices import MAX_UPLOAD_BYTES, UPLOAD_EXTENSIONS
from therapy.models import TherapistProfile

LABELS = {
    "DEPOSIT": "واریز",
    "WITHDRAWAL": "برداشت",
    "TRANSFER": "انتقال داخلی",
    "REVERSAL": "برگشت",
    "SESSION_PAYMENT": "پرداخت جلسه",
    "REFUND": "بازپرداخت",
    "AFFILIATE": "درآمد معرفی",
    "ADJUSTMENT": "اصلاح",
}


def _json(data, status=200):
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})


def _fail(message, status=400):
    return _json({"ok": False, "message": message, "errors": {}}, status=status)


def _auth(request):
    if not request.user.is_authenticated:
        return _fail("برای دیدن کیف پول وارد شوید.", 401)
    return None


def _role(request):
    role = (request.POST.get("role") or request.GET.get("role") or "client").lower()
    if role == "therapist":
        if not TherapistProfile.objects.filter(user=request.user).exists():
            raise AccountingError("کیف درمانگر برای این حساب نیست.")
        return Wallet.Owner.THERAPIST
    return Wallet.Owner.CLIENT


def _currency(request):
    currency = (request.POST.get("currency") or request.GET.get("currency") or get_config("WALLET_DEFAULT_CURRENCY") or "IRR").upper()
    if currency not in {"IRR", "USD", "EUR"}:
        raise AccountingError("این ارز پشتیبانی نمی‌شود.")
    return currency


def _wallet(request):
    return ensure_wallet(_role(request), user=request.user, currency=_currency(request))


def _file(upload):
    if not upload:
        raise AccountingError("فایل لازم است.")
    if upload.size > MAX_UPLOAD_BYTES:
        raise AccountingError("حجم فایل باید کمتر از ۵ مگابایت باشد.")
    if Path(upload.name).suffix.lower() not in UPLOAD_EXTENSIONS:
        raise AccountingError("فقط تصویر یا PDF مجاز است.")
    return upload


def _tx(line):
    entry = line.journal_entry
    positive = (line.wallet.normal == Wallet.Normal.CREDIT and line.direction == "CREDIT") or (
        line.wallet.normal == Wallet.Normal.DEBIT and line.direction == "DEBIT"
    )
    return {
        "id": f"line-{line.pk}",
        "at": line.created_at,
        "date": format_jalali(line.created_at),
        "date_gregorian": line.created_at.isoformat(),
        "type": entry.transaction_type,
        "type_label": LABELS.get(entry.transaction_type, entry.transaction_type),
        "amount": str(line.amount),
        "currency": line.currency,
        "status": entry.status,
        "status_label": entry.get_status_display(),
        "reference": entry.reference,
        "effect": "in" if positive else "out",
    }


def _request_tx(row, kind, when):
    posted = row.status in {DepositRequest.Status.APPROVED, WithdrawalRequest.Status.PAID}
    reference = ""
    if row.journal_entry_id:
        reference = row.journal_entry.reference
    elif kind == "DEPOSIT":
        reference = row.bank_reference
    else:
        reference = row.payment_reference
    return {
        "id": f"{kind.lower()}-{row.pk}",
        "at": when,
        "date": format_jalali(when),
        "date_gregorian": when.isoformat(),
        "type": kind,
        "type_label": LABELS[kind],
        "amount": str(row.amount),
        "currency": row.currency,
        "status": row.status,
        "status_label": row.get_status_display(),
        "reference": reference or "—",
        "effect": ("in" if kind == "DEPOSIT" else "out") if posted else "hold",
    }


def wallet_transactions(wallet, limit):
    linked = set(wallet.deposits.exclude(journal_entry=None).values_list("journal_entry_id", flat=True))
    linked.update(wallet.withdrawals.exclude(journal_entry=None).values_list("journal_entry_id", flat=True))
    rows = [_request_tx(row, "DEPOSIT", row.created_at) for row in wallet.deposits.select_related("journal_entry").order_by("-created_at")[:limit]]
    rows.extend(_request_tx(row, "WITHDRAWAL", row.created_at) for row in wallet.withdrawals.select_related("journal_entry").order_by("-created_at")[:limit])
    rows.extend(_tx(line) for line in wallet.lines.select_related("journal_entry").exclude(journal_entry_id__in=linked or [0]).order_by("-id")[:limit])
    rows.sort(key=lambda row: row["at"], reverse=True)
    return [{key: value for key, value in row.items() if key != "at"} for row in rows[:limit]]


@require_GET
def wallet_api(request):
    denied = _auth(request)
    if denied:
        return denied
    try:
        if not get_config("WALLET_ENABLED"):
            return _fail("کیف پول فعلاً خاموش است.", 403)
        wallet = _wallet(request)
    except AccountingError as error:
        return _fail(str(error))
    owner = wallet.owner_type
    siblings = Wallet.objects.filter(owner_type=owner, owner_user=request.user, wallet_type=Wallet.Kind.MAIN)
    lines = wallet_transactions(wallet, 20)
    bank = None
    try:
        name = get_config("HAMZABAN_BANK_NAME") or ""
        iban = get_config("HAMZABAN_BANK_IBAN") or ""
        if name or iban:
            bank = {"bank_name": name, "iban": iban}
    except Exception:
        bank = None
    snapshot = wallet_snapshot(wallet)
    pending = wallet.deposits.filter(status=DepositRequest.Status.PENDING).aggregate(total=Sum("amount"))["total"] or Decimal("0")
    quantum = Decimal("1") if wallet.currency == "IRR" else Decimal("0.01")
    snapshot["pending"] = str(Decimal(pending).quantize(quantum))
    return _json({
        "ok": True,
        "wallet": snapshot,
        "balances": [wallet_snapshot(item) for item in siblings],
        "transactions": lines,
        "bank_details": bank,
        "ipg_available": ipg_is_on(),
        "methods": {"offline_deposit": bool(get_config("WALLET_OFFLINE_DEPOSIT_ENABLED")), "offline_withdrawal": bool(get_config("WALLET_OFFLINE_WITHDRAWAL_ENABLED"))},
    })


@require_GET
def transactions_api(request):
    denied = _auth(request)
    if denied:
        return denied
    try:
        wallet = _wallet(request)
    except AccountingError as error:
        return _fail(str(error))
    return _json({"ok": True, "transactions": wallet_transactions(wallet, 100)})


@require_http_methods(["GET", "POST"])
def deposits_api(request):
    denied = _auth(request)
    if denied:
        return denied
    try:
        wallet = _wallet(request)
        if request.method == "POST":
            if request.POST.get("payment_method") == DepositRequest.Method.IPG:
                try:
                    start_ipg()
                except PaymentUnavailable as exc:
                    return _fail(str(exc))
            row = request_deposit(
                wallet=wallet,
                user=request.user,
                amount=request.POST.get("amount"),
                currency=wallet.currency,
                receipt=_file(request.FILES.get("receipt")),
                description=request.POST.get("description", ""),
                bank_reference=request.POST.get("bank_reference", ""),
            )
            return _json({"ok": True, "id": row.pk, "status": row.status})
    except AccountingError as error:
        return _fail(str(error))
    rows = wallet.deposits.order_by("-id")[:50]
    return _json({"ok": True, "deposits": [_deposit(row) for row in rows]})


def _deposit(row):
    return {
        "id": row.pk,
        "amount": str(row.amount),
        "currency": row.currency,
        "status": row.status,
        "status_label": row.get_status_display(),
        "created_at": format_jalali(row.created_at),
    }


@require_GET
def deposit_file(request, pk):
    denied = _auth(request)
    if denied:
        return denied
    row = get_object_or_404(DepositRequest, pk=pk)
    if not owns_wallet(request.user, row.wallet) and not request.user.is_superuser:
        return _fail("این رسید در دسترس شما نیست.", 403)
    if not row.receipt_attachment:
        return _fail("رسیدی ثبت نشده است.", 404)
    return FileResponse(row.receipt_attachment.open("rb"), as_attachment=True, filename=Path(row.receipt_attachment.name).name)


@require_http_methods(["GET", "POST"])
def withdrawals_api(request):
    denied = _auth(request)
    if denied:
        return denied
    try:
        wallet = _wallet(request)
        if request.method == "POST":
            account = get_object_or_404(BankAccount, pk=request.POST.get("bank_account") or request.GET.get("bank_account"))
            row = request_withdrawal(
                wallet=wallet,
                user=request.user,
                amount=request.POST.get("amount"),
                currency=wallet.currency,
                bank_account=account,
            )
            return _json({"ok": True, "id": row.pk, "status": row.status, "reserved": str(reserved_amount(wallet))})
    except AccountingError as error:
        return _fail(str(error))
    rows = wallet.withdrawals.select_related("destination_bank_account").order_by("-id")[:50]
    return _json({
        "ok": True,
        "available": str(available_balance(wallet)),
        "withdrawals": [
            {
                "id": row.pk,
                "amount": str(row.amount),
                "currency": row.currency,
                "status": row.status,
                "status_label": row.get_status_display(),
                "iban": row.destination_bank_account.masked_iban(),
                "created_at": format_jalali(row.created_at),
            }
            for row in rows
        ],
    })


@require_http_methods(["GET", "POST"])
def bank_accounts_api(request):
    denied = _auth(request)
    if denied:
        return denied
    try:
        _role(request)
        if request.method == "POST" and request.POST.get("action") == "delete":
            retire_bank_account(owner_user=request.user, account_id=request.POST.get("id"))
            return _json({"ok": True})
        if request.method == "POST":
            row = add_bank_account(
                owner_user=request.user,
                bank=request.POST.get("bank", ""),
                holder=request.POST.get("account_holder_name", ""),
                iban=request.POST.get("iban", ""),
                account_number=request.POST.get("account_number", ""),
                card_number=request.POST.get("card_number", ""),
                is_active=True,
            )
            return _json({"ok": True, "id": row.pk, "iban": row.masked_iban()})
    except AccountingError as error:
        return _fail(str(error))
    from accounting.banks import bank_options

    rows = BankAccount.objects.filter(owner_user=request.user, owner_clinic__isnull=True, is_active=True)
    return _json({
        "ok": True,
        "banks": bank_options(),
        "accounts": [
            {
                "id": row.pk,
                "bank": row.bank,
                "bank_name": row.bank_name,
                "holder": row.account_holder_name,
                "account_number": row.account_number,
                "card_number": row.masked_card(),
                "iban": row.masked_iban(),
                "is_active": row.is_active,
                "is_default": row.is_default,
                "status": row.status,
                "status_label": row.get_status_display(),
            }
            for row in rows
        ],
    })
