from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from accounting.banks import bank_choices
from therapy.choices import CURRENCIES


class Wallet(models.Model):
    class Owner(models.TextChoices):
        CLIENT = "CLIENT", "مراجع"
        THERAPIST = "THERAPIST", "درمانگر"
        CLINIC = "CLINIC", "کلینیک"
        PLATFORM = "PLATFORM", "هم‌زبان"
        SYSTEM = "SYSTEM", "سامانه"

    class Kind(models.TextChoices):
        MAIN = "MAIN", "اصلی"
        CLEARING = "CLEARING", "تسویه نشده"
        REVENUE = "REVENUE", "درآمد"
        SETTLEMENT = "SETTLEMENT", "پرداخت"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "فعال"
        FROZEN = "FROZEN", "مسدود"
        CLOSED = "CLOSED", "بسته‌شده"

    class Normal(models.TextChoices):
        CREDIT = "CREDIT", "بستانکار"
        DEBIT = "DEBIT", "بدهکار"

    owner_type = models.CharField("نوع مالک", max_length=16, choices=Owner.choices)
    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="wallets",
        verbose_name="کاربر",
    )
    owner_clinic = models.ForeignKey(
        "clinics.Clinic",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="wallets",
        verbose_name="کلینیک",
    )
    wallet_type = models.CharField("نوع کیف", max_length=16, choices=Kind.choices, default=Kind.MAIN)
    currency = models.CharField("ارز", max_length=8, choices=CURRENCIES)
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.ACTIVE)
    normal = models.CharField("ماهیت", max_length=8, choices=Normal.choices, default=Normal.CREDIT)
    credit_total = models.DecimalField("جمع بستانکار", max_digits=14, decimal_places=2, default=0)
    debit_total = models.DecimalField("جمع بدهکار", max_digits=14, decimal_places=2, default=0)
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("به‌روزرسانی", auto_now=True)

    class Meta:
        verbose_name = "کیف پول"
        verbose_name_plural = "کیف‌های پول"
        constraints = [
            models.UniqueConstraint(
                fields=["owner_type", "owner_user", "wallet_type", "currency"],
                condition=models.Q(status="ACTIVE", owner_user__isnull=False),
                name="one_active_user_wallet",
            ),
            models.UniqueConstraint(
                fields=["owner_clinic", "wallet_type", "currency"],
                condition=models.Q(status="ACTIVE", owner_clinic__isnull=False),
                name="one_active_clinic_wallet",
            ),
            models.UniqueConstraint(
                fields=["owner_type", "wallet_type", "currency"],
                condition=models.Q(status="ACTIVE", owner_user__isnull=True, owner_clinic__isnull=True),
                name="one_active_system_wallet",
            ),
            models.CheckConstraint(
                name="wallet_owner_matches_type",
                check=(
                    models.Q(owner_type__in=["CLIENT", "THERAPIST"], owner_user__isnull=False, owner_clinic__isnull=True)
                    | models.Q(owner_type="CLINIC", owner_clinic__isnull=False, owner_user__isnull=True)
                    | models.Q(owner_type__in=["PLATFORM", "SYSTEM"], owner_user__isnull=True, owner_clinic__isnull=True)
                ),
            ),
        ]

    def clean(self):
        user_set = bool(self.owner_user_id)
        clinic_set = bool(self.owner_clinic_id)
        if self.owner_type in {self.Owner.CLIENT, self.Owner.THERAPIST}:
            if not user_set or clinic_set:
                raise ValidationError("کیف کاربر فقط به همان کاربر وصل می‌شود.")
        elif self.owner_type == self.Owner.CLINIC:
            if not clinic_set or user_set:
                raise ValidationError("کیف کلینیک فقط به همان کلینیک وصل می‌شود.")
            clinic = self.owner_clinic
            if clinic.is_system or clinic.clinic_type == clinic.Type.INDEPENDENT:
                raise ValidationError("درمانگران مستقل کیف مشترک ندارند.")
        elif self.owner_type in {self.Owner.PLATFORM, self.Owner.SYSTEM}:
            if user_set or clinic_set:
                raise ValidationError("حساب سامانه مالک جدا ندارد.")
        else:
            raise ValidationError("نوع مالک کیف شناخته‌شده نیست.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_owner_type_display()} {self.get_wallet_type_display()} {self.currency}"


class JournalEntry(models.Model):
    class Status(models.TextChoices):
        POSTED = "POSTED", "ثبت‌شده"

    reference = models.CharField("شماره", max_length=40, unique=True)
    transaction_type = models.CharField("نوع", max_length=32)
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.POSTED)
    source_type = models.CharField("منبع", max_length=40, blank=True)
    source_id = models.CharField("شناسه منبع", max_length=40, blank=True)
    idempotency_key = models.CharField("کلید تکرار", max_length=80, unique=True)
    description = models.CharField("شرح", max_length=200, blank=True)
    reverses = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reversals",
        verbose_name="سند معکوس‌شده",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="journal_entries",
        verbose_name="ثبت‌کننده",
    )
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    posted_at = models.DateTimeField("ثبت")

    class Meta:
        verbose_name = "سند حسابداری"
        verbose_name_plural = "اسناد حسابداری"
        ordering = ["-posted_at"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("سند ثبت‌شده قابل تغییر نیست.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("سند ثبت‌شده حذف نمی‌شود.")

    def __str__(self):
        return self.reference


class JournalLine(models.Model):
    class Direction(models.TextChoices):
        DEBIT = "DEBIT", "بدهکار"
        CREDIT = "CREDIT", "بستانکار"

    journal_entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines", verbose_name="سند")
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="lines", verbose_name="کیف")
    direction = models.CharField("جهت", max_length=8, choices=Direction.choices)
    amount = models.DecimalField("مبلغ", max_digits=14, decimal_places=2)
    currency = models.CharField("ارز", max_length=8, choices=CURRENCIES)
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)

    class Meta:
        verbose_name = "ردیف سند"
        verbose_name_plural = "ردیف‌های سند"
        constraints = [
            models.CheckConstraint(name="journal_line_amount_positive", check=models.Q(amount__gt=0)),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("ردیف سند ثبت‌شده قابل تغییر نیست.")
        if self.amount is None or self.amount <= 0:
            raise ValidationError("مبلغ سند باید مثبت باشد.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("ردیف سند حذف نمی‌شود.")


class BankAccount(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار"
        VERIFIED = "VERIFIED", "تأییدشده"
        REJECTED = "REJECTED", "ردشده"

    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="bank_accounts",
        verbose_name="کاربر",
    )
    owner_clinic = models.ForeignKey(
        "clinics.Clinic",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="bank_accounts",
        verbose_name="کلینیک",
    )
    bank = models.CharField("بانک", max_length=32, blank=True, choices=bank_choices)
    bank_name = models.CharField("نام بانک", max_length=80, blank=True)
    account_holder_name = models.CharField("صاحب حساب", max_length=80)
    iban = models.CharField("شبا", max_length=34)
    account_number = models.CharField("شماره حساب", max_length=40, blank=True)
    card_number = models.CharField("شماره کارت", max_length=24, blank=True)
    is_default = models.BooleanField("پیش‌فرض", default=False)
    is_active = models.BooleanField("فعال", default=True)
    is_verified = models.BooleanField("تأییدشده", default=False)
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)

    class Meta:
        verbose_name = "حساب بانکی"
        verbose_name_plural = "حساب‌های بانکی"

    def clean(self):
        from accounting.banks import BankAccountError, normalize_bank_account

        if bool(self.owner_user_id) == bool(self.owner_clinic_id):
            raise ValidationError("حساب بانکی دقیقاً یک مالک دارد.")
        try:
            cleaned = normalize_bank_account(
                bank=self.bank,
                holder=self.account_holder_name,
                iban=self.iban,
                account_number=self.account_number,
                card_number=self.card_number,
            )
        except BankAccountError as exc:
            raise ValidationError(str(exc)) from exc
        self.bank = cleaned["bank"]
        self.bank_name = cleaned["bank_name"]
        self.account_holder_name = cleaned["holder"]
        self.iban = cleaned["iban"]
        self.account_number = cleaned["account_number"]
        self.card_number = cleaned["card_number"]
        self.is_verified = self.status == self.Status.VERIFIED

    def save(self, *args, **kwargs):
        from accounting.banks import _digits, _iban

        self.card_number = _digits(self.card_number)
        self.account_number = _digits(self.account_number)
        self.iban = _iban(self.iban)
        self.full_clean()
        super().save(*args, **kwargs)

    def masked_iban(self):
        text = self.iban or ""
        if len(text) < 8:
            return "—"
        return f"{text[:4]}…{text[-4:]}"

    def masked_card(self):
        text = self.card_number or ""
        if len(text) != 16:
            return "—"
        return f"{text[:6]}…{text[-4:]}"

    def __str__(self):
        return f"{self.bank_name} {self.masked_iban()}"


class RejectionReason(models.TextChoices):
    UNREADABLE = "unreadable", "رسید ناخوانا"
    AMOUNT_MISMATCH = "amount_mismatch", "مبلغ با رسید یکی نیست"
    DUPLICATE = "duplicate", "درخواست تکراری"
    INVALID_ACCOUNT = "invalid_account", "حساب بانکی نامعتبر"
    OTHER = "other", "سایر"


class DepositRequest(models.Model):
    class Method(models.TextChoices):
        OFFLINE_BANK_TRANSFER = "OFFLINE_BANK_TRANSFER", "کارت‌به‌کارت / واریز بانکی"
        IPG = "IPG", "درگاه پرداخت"

    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار"
        APPROVED = "APPROVED", "تأییدشده"
        REJECTED = "REJECTED", "ردشده"
        CANCELLED = "CANCELLED", "لغوشده"

    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="deposits", verbose_name="کیف")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="deposit_requests", verbose_name="کاربر")
    amount = models.DecimalField("مبلغ", max_digits=14, decimal_places=2)
    currency = models.CharField("ارز", max_length=8, choices=CURRENCIES)
    payment_method = models.CharField("روش", max_length=32, choices=Method.choices)
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.PENDING)
    receipt_attachment = models.FileField("رسید", upload_to="accounting/deposits/", blank=True)
    bank_reference = models.CharField("پیگیری بانکی", max_length=80, blank=True)
    description = models.CharField("شرح", max_length=200, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_deposits",
        verbose_name="بررسی‌کننده",
    )
    reviewed_at = models.DateTimeField("زمان بررسی", null=True, blank=True)
    rejection_reason = models.CharField("علت رد", max_length=200, blank=True, choices=RejectionReason.choices)
    journal_entry = models.OneToOneField(
        JournalEntry,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="deposit",
        verbose_name="سند",
    )
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)

    class Meta:
        verbose_name = "درخواست واریز"
        verbose_name_plural = "درخواست‌های واریز"
        ordering = ["-created_at"]


class WithdrawalRequest(models.Model):
    class Method(models.TextChoices):
        OFFLINE_BANK_TRANSFER = "OFFLINE_BANK_TRANSFER", "واریز بانکی"
        BANK_SERVICE = "BANK_SERVICE", "سرویس بانکی"

    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار"
        APPROVED = "APPROVED", "تأییدشده"
        REJECTED = "REJECTED", "ردشده"
        PROCESSING = "PROCESSING", "در حال پرداخت"
        PAID = "PAID", "پرداخت‌شده"
        FAILED = "FAILED", "ناموفق"
        CANCELLED = "CANCELLED", "لغوشده"

    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="withdrawals", verbose_name="کیف")
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="withdrawal_requests", verbose_name="درخواست‌کننده")
    amount = models.DecimalField("مبلغ", max_digits=14, decimal_places=2)
    currency = models.CharField("ارز", max_length=8, choices=CURRENCIES)
    destination_bank_account = models.ForeignKey(BankAccount, on_delete=models.PROTECT, related_name="withdrawals", verbose_name="حساب مقصد")
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.PENDING)
    payment_method = models.CharField("روش", max_length=32, choices=Method.choices, default=Method.OFFLINE_BANK_TRANSFER)
    requested_at = models.DateTimeField("زمان درخواست", auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reviewed_withdrawals",
        verbose_name="بررسی‌کننده",
    )
    reviewed_at = models.DateTimeField("زمان بررسی", null=True, blank=True)
    rejection_reason = models.CharField("علت رد", max_length=200, blank=True, choices=RejectionReason.choices)
    payment_reference = models.CharField("پیگیری پرداخت", max_length=80, blank=True)
    payment_receipt = models.FileField("مدرک پرداخت", upload_to="accounting/payouts/", blank=True)
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="paid_withdrawals",
        verbose_name="پرداخت‌کننده",
    )
    paid_at = models.DateTimeField("زمان پرداخت", null=True, blank=True)
    journal_entry = models.OneToOneField(
        JournalEntry,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="withdrawal",
        verbose_name="سند",
    )
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("به‌روزرسانی", auto_now=True)

    class Meta:
        verbose_name = "درخواست برداشت"
        verbose_name_plural = "درخواست‌های برداشت"
        ordering = ["-created_at"]

    RESERVING = (Status.PENDING, Status.APPROVED, Status.PROCESSING)
