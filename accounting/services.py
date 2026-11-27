import re
from decimal import Decimal
from secrets import token_hex

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from accounting.models import BankAccount, DepositRequest, JournalEntry, JournalLine, RejectionReason, Wallet, WithdrawalRequest
from clinics.models import Clinic
from constants.services import get_config

MONEY = Decimal("0.01")
RESERVING = WithdrawalRequest.RESERVING


class AccountingError(Exception):
    pass


def _wallet_href(wallet):
    if wallet.owner_type == Wallet.Owner.THERAPIST:
        return reverse("therapist_wallet")
    return reverse("client_wallet")


def _tell(user, title, body, link, event_key):
    if user is None:
        return
    from therapy.services import notify

    notify(user, title, body, link=link, event_key=event_key)


def _tell_wallet(wallet, title, body, event_key):
    _tell(wallet.owner_user, title, body, _wallet_href(wallet), event_key)


def _amount_text(amount, currency):
    from therapy.choices import format_money

    return format_money(amount, currency)


def notify_bank_status(account):
    if account.owner_user_id is None:
        return
    if account.status == BankAccount.Status.VERIFIED:
        title, body = "حساب بانکی تأیید شد", f"حساب {account.bank_name} برای برداشت قابل استفاده است."
    elif account.status == BankAccount.Status.REJECTED:
        title, body = "حساب بانکی رد شد", f"حساب {account.bank_name} رد شد. یک حساب دیگر ذخیره کنید."
    else:
        return
    from therapy.access import is_therapist

    link = reverse("therapist_bank") if is_therapist(account.owner_user) else reverse("client_bank")
    _tell(account.owner_user, title, body, link, f"bank-{account.pk}")


def money(amount, currency):
    from therapy.money import strip_money

    quantum = Decimal("1") if currency == "IRR" else MONEY
    value = Decimal(strip_money(amount)).quantize(quantum)
    if value <= 0:
        raise AccountingError("مبلغ باید بیشتر از صفر باشد.")
    return value


def valid_sheba(value):
    text = re.sub(r"\s+", "", str(value or "")).upper()
    if not re.fullmatch(r"IR\d{24}", text):
        return False
    moved = text[4:] + text[:4]
    digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in moved)
    return int(digits) % 97 == 1


def _normal_for(owner_type, wallet_type):
    if owner_type == Wallet.Owner.SYSTEM and wallet_type in {Wallet.Kind.CLEARING, Wallet.Kind.SETTLEMENT}:
        return Wallet.Normal.DEBIT
    return Wallet.Normal.CREDIT


def ensure_wallet(owner_type, *, user=None, clinic=None, wallet_type=Wallet.Kind.MAIN, currency="IRR"):
    if owner_type == Wallet.Owner.CLINIC and clinic and (clinic.is_system or clinic.clinic_type == Clinic.Type.INDEPENDENT):
        raise AccountingError("درمانگران مستقل کیف مشترک ندارند.")
    currency = currency or "IRR"
    lookup = {
        "owner_type": owner_type,
        "wallet_type": wallet_type,
        "currency": currency,
        "status": Wallet.Status.ACTIVE,
    }
    if owner_type in {Wallet.Owner.CLIENT, Wallet.Owner.THERAPIST}:
        lookup["owner_user"] = user
    elif owner_type == Wallet.Owner.CLINIC:
        lookup["owner_clinic"] = clinic
    wallet = Wallet.objects.filter(**lookup).first()
    if wallet:
        return wallet
    try:
        return Wallet.objects.create(
            owner_type=owner_type,
            owner_user=user if owner_type in {Wallet.Owner.CLIENT, Wallet.Owner.THERAPIST} else None,
            owner_clinic=clinic if owner_type == Wallet.Owner.CLINIC else None,
            wallet_type=wallet_type,
            currency=currency,
            normal=_normal_for(owner_type, wallet_type),
        )
    except IntegrityError:
        return Wallet.objects.get(**lookup)


def ensure_platform_wallets(currency="IRR"):
    specs = (
        (Wallet.Owner.PLATFORM, Wallet.Kind.REVENUE),
        (Wallet.Owner.PLATFORM, Wallet.Kind.CLEARING),
        (Wallet.Owner.SYSTEM, Wallet.Kind.CLEARING),
        (Wallet.Owner.SYSTEM, Wallet.Kind.SETTLEMENT),
    )
    return [ensure_wallet(owner, wallet_type=kind, currency=currency) for owner, kind in specs]


def held_balance(wallet):
    if wallet.pk:
        wallet.refresh_from_db(fields=["credit_total", "debit_total", "normal"])
    if wallet.normal == Wallet.Normal.DEBIT:
        return wallet.debit_total - wallet.credit_total
    return wallet.credit_total - wallet.debit_total


def reserved_amount(wallet):
    total = wallet.withdrawals.filter(status__in=RESERVING).aggregate(total=Sum("amount"))["total"]
    return total or Decimal("0")


def available_balance(wallet):
    return held_balance(wallet) - reserved_amount(wallet)


def ledger_held(wallet):
    rows = wallet.lines.values("direction").annotate(total=Sum("amount"))
    credits = debits = Decimal("0")
    for row in rows:
        if row["direction"] == JournalLine.Direction.CREDIT:
            credits = row["total"]
        else:
            debits = row["total"]
    if wallet.normal == Wallet.Normal.DEBIT:
        return debits - credits
    return credits - debits


def reconciliation():
    mismatches = []
    for wallet in Wallet.objects.all():
        if ledger_held(wallet) != held_balance(wallet):
            mismatches.append(wallet.pk)
    return mismatches


def _reference():
    return f"HZ-{timezone.now():%Y%m%d}-{token_hex(4).upper()}"


def post_entry(*, transaction_type, lines, idempotency_key, description="", source_type="", source_id="", actor=None, reverses=None, consume_reserved=False):
    if not lines or len(lines) < 2:
        raise AccountingError("سند حداقل دو ردیف دارد.")
    existing = JournalEntry.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing
    grouped = {}
    prepared = []
    for wallet, direction, amount in lines:
        amount = money(amount, wallet.currency)
        if direction not in {JournalLine.Direction.DEBIT, JournalLine.Direction.CREDIT}:
            raise AccountingError("جهت سند شناخته‌شده نیست.")
        grouped.setdefault(wallet.currency, {"DEBIT": Decimal("0"), "CREDIT": Decimal("0")})
        grouped[wallet.currency][direction] += amount
        prepared.append((wallet, direction, amount))
    for totals in grouped.values():
        if totals["DEBIT"] != totals["CREDIT"] or totals["DEBIT"] <= 0:
            raise AccountingError("سند باید متوازن باشد.")
    with transaction.atomic():
        again = JournalEntry.objects.filter(idempotency_key=idempotency_key).first()
        if again:
            return again
        locked = []
        for wallet, direction, amount in prepared:
            row = Wallet.objects.select_for_update().get(pk=wallet.pk)
            if row.status != Wallet.Status.ACTIVE:
                raise AccountingError("این کیف برای تراکنش باز نیست.")
            locked.append((row, direction, amount))
            floor = held_balance(row) if consume_reserved else available_balance(row)
            if _reduces(row, direction) and floor < amount:
                raise AccountingError("موجودی قابل استفاده کافی نیست.")
        try:
            entry = JournalEntry(
                reference=_reference(),
                transaction_type=transaction_type,
                source_type=source_type,
                source_id=str(source_id or ""),
                idempotency_key=idempotency_key,
                description=description[:200],
                reverses=reverses,
                created_by=actor,
                posted_at=timezone.now(),
            )
            entry.save()
        except IntegrityError as error:
            found = JournalEntry.objects.filter(idempotency_key=idempotency_key).first()
            if found:
                return found
            raise AccountingError("ثبت سند تکرار شد.") from error
        for row, direction, amount in locked:
            JournalLine.objects.create(
                journal_entry=entry,
                wallet=row,
                direction=direction,
                amount=amount,
                currency=row.currency,
            )
            if direction == JournalLine.Direction.DEBIT:
                row.debit_total += amount
            else:
                row.credit_total += amount
            row.save(update_fields=["debit_total", "credit_total", "updated_at"])
        return entry


def _reduces(wallet, direction):
    if wallet.normal == Wallet.Normal.CREDIT:
        return direction == JournalLine.Direction.DEBIT
    return direction == JournalLine.Direction.CREDIT


def hold_session_payment(client, booking):
    """Move the session price from the client wallet into unearned clearing.

    The booking stays unconfirmed and the amount is not split yet.
    """
    if not _enabled("WALLET_ENABLED"):
        raise AccountingError("کیف پول فعلاً خاموش است.")
    currency = booking.currency
    wallet = ensure_wallet(Wallet.Owner.CLIENT, user=client, currency=currency)
    clearing = next(
        item
        for item in ensure_platform_wallets(currency)
        if item.owner_type == Wallet.Owner.PLATFORM and item.wallet_type == Wallet.Kind.CLEARING
    )
    return post_entry(
        transaction_type="SESSION_PAYMENT",
        lines=[
            (wallet, JournalLine.Direction.DEBIT, booking.receipt.amount),
            (clearing, JournalLine.Direction.CREDIT, booking.receipt.amount),
        ],
        idempotency_key=f"session-hold:{booking.pk}",
        description="پرداخت کامل جلسه به کیف هم‌زبان",
        source_type="booking",
        source_id=booking.pk,
        actor=client,
    )


def release_session_payment(booking, actor=None):
    entry = JournalEntry.objects.filter(idempotency_key=f"session-hold:{booking.pk}").first()
    if entry is None:
        return None
    return reverse_entry(
        entry,
        actor=actor,
        idempotency_key=f"session-hold-release:{booking.pk}",
        description="بازگشت پرداخت جلسه",
    )


def transfer_funds(source, destination, amount, currency, *, reference, idempotency_key, actor=None, description=""):
    if source.currency != destination.currency or source.currency != currency:
        raise AccountingError("انتقال بین دو ارز مجاز نیست.")
    if source.pk == destination.pk:
        raise AccountingError("مبدأ و مقصد یکی است.")
    amount = money(amount, currency)
    return post_entry(
        transaction_type="TRANSFER",
        lines=[
            (source, JournalLine.Direction.DEBIT, amount),
            (destination, JournalLine.Direction.CREDIT, amount),
        ],
        idempotency_key=idempotency_key,
        description=description or reference,
        source_type="transfer",
        source_id=reference,
        actor=actor,
    )


def reverse_entry(entry, *, actor, idempotency_key, description=""):
    if entry.reversals.exists():
        return entry.reversals.first()
    swapped = []
    for line in entry.lines.select_related("wallet"):
        opposite = JournalLine.Direction.CREDIT if line.direction == JournalLine.Direction.DEBIT else JournalLine.Direction.DEBIT
        swapped.append((line.wallet, opposite, line.amount))
    return post_entry(
        transaction_type="REVERSAL",
        lines=swapped,
        idempotency_key=idempotency_key,
        description=description or f"برگشت {entry.reference}",
        source_type="journal",
        source_id=entry.pk,
        actor=actor,
        reverses=entry,
    )


def _cash_wallet(currency):
    wallets = ensure_platform_wallets(currency)
    return next(item for item in wallets if item.owner_type == Wallet.Owner.SYSTEM and item.wallet_type == Wallet.Kind.CLEARING)


def _enabled(key):
    try:
        return bool(get_config(key))
    except Exception as error:
        raise AccountingError("تنظیم کیف پول در دسترس نیست.") from error


def request_deposit(*, wallet, user, amount, currency, receipt, description="", bank_reference=""):
    if not _enabled("WALLET_ENABLED") or not _enabled("WALLET_DEPOSIT_ENABLED") or not _enabled("WALLET_OFFLINE_DEPOSIT_ENABLED"):
        raise AccountingError("واریز آفلاین فعلاً بسته است.")
    if wallet.currency != currency or wallet.status != Wallet.Status.ACTIVE:
        raise AccountingError("این کیف برای واریز باز نیست.")
    amount = money(amount, currency)
    if currency == "IRR":
        minimum = get_config("WALLET_MIN_DEPOSIT_IRR") or Decimal("0")
        if amount < minimum:
            raise AccountingError("مبلغ از حداقل واریز کمتر است.")
    if not receipt:
        raise AccountingError("تصویر رسید لازم است. رسید به‌تنهایی موجودی را زیاد نمی‌کند.")
    deposit = DepositRequest.objects.create(
        wallet=wallet,
        user=user,
        amount=amount,
        currency=currency,
        payment_method=DepositRequest.Method.OFFLINE_BANK_TRANSFER,
        receipt_attachment=receipt,
        bank_reference=bank_reference[:80],
        description=description[:200],
    )
    _tell_wallet(
        wallet,
        "درخواست واریز ثبت شد",
        f"رسید {_amount_text(amount, currency)} ثبت شد و تا تأیید، موجودی تغییر نمی‌کند.",
        f"deposit-{deposit.pk}",
    )
    return deposit


def approve_deposit(deposit, actor):
    if not actor or not actor.is_superuser:
        raise AccountingError("تأیید واریز فقط برای مدیر کل است.")
    with transaction.atomic():
        row = DepositRequest.objects.select_for_update().get(pk=deposit.pk)
        if row.status == DepositRequest.Status.APPROVED:
            return row
        if row.status != DepositRequest.Status.PENDING:
            raise AccountingError("این درخواست دیگر قابل تأیید نیست.")
        if row.journal_entry_id:
            raise AccountingError("این واریز قبلاً سند خورده است.")
        entry = post_entry(
            transaction_type="DEPOSIT",
            lines=[
                (_cash_wallet(row.currency), JournalLine.Direction.DEBIT, row.amount),
                (row.wallet, JournalLine.Direction.CREDIT, row.amount),
            ],
            idempotency_key=f"deposit:{row.pk}",
            description=row.description or "واریز تأییدشده",
            source_type="deposit",
            source_id=row.pk,
            actor=actor,
        )
        row.status = DepositRequest.Status.APPROVED
        row.reviewed_by = actor
        row.reviewed_at = timezone.now()
        row.journal_entry = entry
        row.save(update_fields=["status", "reviewed_by", "reviewed_at", "journal_entry"])
        _tell_wallet(
            row.wallet,
            "واریز تأیید شد",
            f"مبلغ {_amount_text(row.amount, row.currency)} به موجودی اضافه شد.",
            f"deposit-{row.pk}",
        )
        return row


def _rejection_code(reason):
    if reason not in RejectionReason.values:
        raise AccountingError("برای رد، یک علت را انتخاب کنید.")
    return reason


def reject_deposit(deposit, actor, reason):
    if not actor or not actor.is_superuser:
        raise AccountingError("رد واریز فقط برای مدیر کل است.")
    with transaction.atomic():
        row = DepositRequest.objects.select_for_update().get(pk=deposit.pk)
        if row.status != DepositRequest.Status.PENDING:
            raise AccountingError("این درخواست قابل رد نیست.")
        row.status = DepositRequest.Status.REJECTED
        row.rejection_reason = _rejection_code(reason)
        row.reviewed_by = actor
        row.reviewed_at = timezone.now()
        row.save(update_fields=["status", "rejection_reason", "reviewed_by", "reviewed_at"])
        _tell_wallet(
            row.wallet,
            "واریز رد شد",
            f"علت: {row.get_rejection_reason_display()}.",
            f"deposit-{row.pk}",
        )
        return row


def review_deposit(deposit, actor, status, reason=""):
    if status == DepositRequest.Status.APPROVED:
        return approve_deposit(deposit, actor)
    if status == DepositRequest.Status.REJECTED:
        return reject_deposit(deposit, actor, reason)
    _superuser(actor)
    with transaction.atomic():
        row = DepositRequest.objects.select_for_update().get(pk=deposit.pk)
        if status == row.status:
            return row
        allowed = {
            DepositRequest.Status.PENDING: {DepositRequest.Status.CANCELLED},
        }
        if status not in allowed.get(row.status, ()):
            raise AccountingError("این تغییر وضعیت مجاز نیست.")
        row.status = status
        row.reviewed_by = actor
        row.reviewed_at = timezone.now()
        row.save(update_fields=["status", "reviewed_by", "reviewed_at"])
        _tell_wallet(row.wallet, "واریز لغو شد", "این درخواست واریز لغو شد.", f"deposit-{row.pk}")
        return row


def add_bank_account(*, owner_user=None, owner_clinic=None, bank, holder, iban, account_number, card_number, is_active=True):
    account = BankAccount(
        owner_user=owner_user,
        owner_clinic=owner_clinic,
        bank=bank,
        account_holder_name=holder,
        iban=iban,
        account_number=account_number,
        card_number=card_number,
        is_active=is_active,
        is_default=not BankAccount.objects.filter(owner_user=owner_user, owner_clinic=owner_clinic).exists(),
    )
    try:
        account.save()
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else "حساب بانکی معتبر نیست."
        raise AccountingError(message) from exc
    return account


def retire_bank_account(*, owner_user, account_id):
    account = BankAccount.objects.filter(pk=account_id, owner_user=owner_user, owner_clinic__isnull=True).first()
    if account is None:
        raise AccountingError("این حساب بانکی پیدا نشد.")
    if not account.is_active:
        return account
    was_default = account.is_default
    account.is_active = False
    account.is_default = False
    account.save(update_fields=["is_active", "is_default"])
    if was_default:
        nxt = BankAccount.objects.filter(owner_user=owner_user, owner_clinic__isnull=True, is_active=True).order_by("id").first()
        if nxt and not nxt.is_default:
            nxt.is_default = True
            nxt.save(update_fields=["is_default"])
    return account


def request_withdrawal(*, wallet, user, amount, currency, bank_account):
    if not _enabled("WALLET_ENABLED") or not _enabled("WALLET_WITHDRAWAL_ENABLED") or not _enabled("WALLET_OFFLINE_WITHDRAWAL_ENABLED"):
        raise AccountingError("برداشت فعلاً بسته است.")
    if wallet.owner_type not in {Wallet.Owner.CLIENT, Wallet.Owner.THERAPIST, Wallet.Owner.CLINIC}:
        raise AccountingError("برداشت از این حساب مجاز نیست.")
    if wallet.currency != currency:
        raise AccountingError("ارز برداشت با کیف یکی نیست.")
    if bank_account.owner_user_id != wallet.owner_user_id or bank_account.owner_clinic_id != wallet.owner_clinic_id:
        raise AccountingError("حساب بانکی متعلق به صاحب کیف نیست.")
    if not bank_account.is_active or bank_account.status == BankAccount.Status.REJECTED:
        raise AccountingError("این حساب بانکی برای برداشت فعال نیست.")
    amount = money(amount, currency)
    if currency == "IRR":
        minimum = get_config("WALLET_MIN_WITHDRAWAL_IRR") or Decimal("0")
        maximum = get_config("WALLET_MAX_WITHDRAWAL_IRR") or Decimal("0")
        if amount < minimum:
            raise AccountingError("مبلغ از حداقل برداشت کمتر است.")
        if maximum > 0 and amount > maximum:
            raise AccountingError("مبلغ از سقف برداشت بیشتر است.")
    with transaction.atomic():
        locked = Wallet.objects.select_for_update().get(pk=wallet.pk)
        if available_balance(locked) < amount:
            raise AccountingError("موجودی قابل استفاده کافی نیست.")
        withdrawal = WithdrawalRequest.objects.create(
            wallet=locked,
            requester=user,
            amount=amount,
            currency=currency,
            destination_bank_account=bank_account,
            payment_method=WithdrawalRequest.Method.OFFLINE_BANK_TRANSFER,
        )
        _tell_wallet(
            locked,
            "درخواست برداشت ثبت شد",
            f"برداشت {_amount_text(amount, currency)} تا تصمیم، از قابل برداشت کنار گذاشته شد.",
            f"withdrawal-{withdrawal.pk}",
        )
        return withdrawal


def _superuser(actor):
    if not actor or not actor.is_superuser:
        raise AccountingError("این تصمیم مالی فقط برای مدیر کل است.")


def approve_withdrawal(withdrawal, actor):
    _superuser(actor)
    with transaction.atomic():
        row = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal.pk)
        if row.status != WithdrawalRequest.Status.PENDING:
            raise AccountingError("فقط درخواست در انتظار تأیید می‌شود.")
        row.status = WithdrawalRequest.Status.APPROVED
        row.reviewed_by = actor
        row.reviewed_at = timezone.now()
        row.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
        _tell_wallet(row.wallet, "برداشت تأیید شد", "پرداخت هنوز انجام نشده است.", f"withdrawal-{row.pk}")
        return row


def reject_withdrawal(withdrawal, actor, reason=""):
    _superuser(actor)
    with transaction.atomic():
        row = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal.pk)
        if row.status not in {WithdrawalRequest.Status.PENDING, WithdrawalRequest.Status.APPROVED}:
            raise AccountingError("این درخواست قابل رد نیست.")
        row.status = WithdrawalRequest.Status.REJECTED
        row.rejection_reason = _rejection_code(reason)
        row.reviewed_by = actor
        row.reviewed_at = timezone.now()
        row.save(update_fields=["status", "rejection_reason", "reviewed_by", "reviewed_at", "updated_at"])
        _tell_wallet(
            row.wallet,
            "برداشت رد شد",
            f"علت: {row.get_rejection_reason_display()}. مبلغ دوباره قابل برداشت است.",
            f"withdrawal-{row.pk}",
        )
        return row


def cancel_withdrawal(withdrawal, actor):
    with transaction.atomic():
        row = WithdrawalRequest.objects.select_for_update().select_related("wallet").get(pk=withdrawal.pk)
        owns = row.requester_id == getattr(actor, "id", None) or getattr(actor, "is_superuser", False)
        if not owns:
            raise AccountingError("لغو این برداشت مجاز نیست.")
        if row.status not in {WithdrawalRequest.Status.PENDING, WithdrawalRequest.Status.APPROVED}:
            raise AccountingError("این برداشت دیگر قابل لغو نیست.")
        row.status = WithdrawalRequest.Status.CANCELLED
        row.save(update_fields=["status", "updated_at"])
        _tell_wallet(row.wallet, "برداشت لغو شد", "مبلغ دوباره قابل برداشت است.", f"withdrawal-{row.pk}")
        return row


def mark_withdrawal_paid(withdrawal, actor, *, reference, receipt=None):
    _superuser(actor)
    if not str(reference or "").strip():
        raise AccountingError("شماره پیگیری پرداخت لازم است.")
    with transaction.atomic():
        row = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal.pk)
        if row.status == WithdrawalRequest.Status.PAID:
            return row
        if row.status not in {WithdrawalRequest.Status.APPROVED, WithdrawalRequest.Status.PROCESSING}:
            raise AccountingError("برداشت هنوز برای پرداخت تأیید نشده است.")
        if row.journal_entry_id:
            raise AccountingError("این برداشت قبلاً سند خورده است.")
        entry = post_entry(
            transaction_type="WITHDRAWAL",
            lines=[
                (row.wallet, JournalLine.Direction.DEBIT, row.amount),
                (_cash_wallet(row.currency), JournalLine.Direction.CREDIT, row.amount),
            ],
            idempotency_key=f"withdrawal:{row.pk}",
            consume_reserved=True,
            description="برداشت پرداخت‌شده",
            source_type="withdrawal",
            source_id=row.pk,
            actor=actor,
        )
        row.status = WithdrawalRequest.Status.PAID
        row.payment_reference = str(reference)[:80]
        if receipt:
            row.payment_receipt = receipt
        row.paid_by = actor
        row.paid_at = timezone.now()
        row.journal_entry = entry
        row.save(update_fields=["status", "payment_reference", "payment_receipt", "paid_by", "paid_at", "journal_entry", "updated_at"])
        _tell_wallet(row.wallet, "برداشت پرداخت شد", f"مبلغ {_amount_text(row.amount, row.currency)} پرداخت شد.", f"withdrawal-{row.pk}")
        return row


def fail_withdrawal(withdrawal, actor, reason=""):
    _superuser(actor)
    with transaction.atomic():
        row = WithdrawalRequest.objects.select_for_update().select_related("journal_entry").get(pk=withdrawal.pk)
        if row.status == WithdrawalRequest.Status.FAILED:
            return row
        if row.status == WithdrawalRequest.Status.PAID and row.journal_entry_id:
            reverse_entry(row.journal_entry, actor=actor, idempotency_key=f"withdrawal-fail:{row.pk}", description=reason or "پرداخت ناموفق")
        elif row.status not in RESERVING:
            raise AccountingError("این برداشت قابل اعلام شکست نیست.")
        row.status = WithdrawalRequest.Status.FAILED
        row.rejection_reason = (reason or "پرداخت ناموفق")[:200]
        row.save(update_fields=["status", "rejection_reason", "updated_at"])
        _tell_wallet(row.wallet, "پرداخت برداشت ناموفق بود", "مبلغ به موجودی قابل برداشت برگشت.", f"withdrawal-{row.pk}")
        return row


def review_withdrawal(withdrawal, actor, status, reason="", reference=""):
    if status == WithdrawalRequest.Status.APPROVED:
        return approve_withdrawal(withdrawal, actor)
    if status == WithdrawalRequest.Status.REJECTED:
        return reject_withdrawal(withdrawal, actor, reason)
    if status == WithdrawalRequest.Status.CANCELLED:
        return cancel_withdrawal(withdrawal, actor)
    if status == WithdrawalRequest.Status.PAID:
        return mark_withdrawal_paid(withdrawal, actor, reference=reference)
    if status == WithdrawalRequest.Status.FAILED:
        return fail_withdrawal(withdrawal, actor, reason)
    _superuser(actor)
    with transaction.atomic():
        row = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal.pk)
        if status == row.status:
            return row
        if status != WithdrawalRequest.Status.PROCESSING or row.status != WithdrawalRequest.Status.APPROVED:
            raise AccountingError("این تغییر وضعیت مجاز نیست.")
        row.status = status
        row.save(update_fields=["status", "updated_at"])
        _tell_wallet(row.wallet, "برداشت در حال پرداخت است", "پرداخت این برداشت شروع شده است.", f"withdrawal-{row.pk}")
        return row


def credit_affiliate_commission(commission, *, actor):
    if not _enabled("WALLET_AFFILIATE_CREDIT_ENABLED"):
        raise AccountingError("واریز کمیسیون به کیف پول هنوز فعال نیست.")
    wallet = ensure_wallet(Wallet.Owner.CLIENT, user=commission.affiliate, currency=commission.commission_currency)
    clearing = next(item for item in ensure_platform_wallets(wallet.currency) if item.owner_type == Wallet.Owner.PLATFORM and item.wallet_type == Wallet.Kind.CLEARING)
    return transfer_funds(
        clearing,
        wallet,
        commission.commission_amount,
        wallet.currency,
        reference=f"affiliate:{commission.pk}",
        idempotency_key=f"affiliate-commission:{commission.pk}",
        actor=actor,
        description="واریز کمیسیون معرفی",
    )


def settle_external_receipt(receipt, *, actor):
    if not _enabled("WALLET_BOOKING_SETTLEMENT_ENABLED"):
        raise AccountingError("تسویه خودکار رسید رزرو هنوز فعال نیست.")
    raise AccountingError("نگاشت رسید به سند بعد از تطبیق موجودی تاریخی فعال می‌شود.")
