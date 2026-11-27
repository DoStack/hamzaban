from django.conf import settings
from django.db import models


class AffiliateCode(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="affiliate_code",
        verbose_name="کاربر",
    )
    code = models.CharField("کد", max_length=12, unique=True)

    class Meta:
        verbose_name = "کد معرفی"
        verbose_name_plural = "کدهای معرفی"

    def __str__(self):
        return self.code


class AffiliateReferral(models.Model):
    affiliate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="referrals_made",
        verbose_name="معرف",
    )
    referred_client = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="affiliate_referral",
        verbose_name="مراجع معرفی‌شده",
    )
    referral_code_used = models.CharField("کد استفاده‌شده", max_length=12)
    attribution_source = models.CharField("منبع", max_length=32, blank=True)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "معرفی"
        verbose_name_plural = "معرفی‌ها"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.affiliate_id} → {self.referred_client_id}"


class AffiliateCommission(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار"
        AVAILABLE = "AVAILABLE", "قابل پرداخت"
        PAID = "PAID", "پرداخت‌شده"
        REVERSED = "REVERSED", "برگشت‌خورده"

    affiliate = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="affiliate_commissions",
        verbose_name="معرف",
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="referred_commissions",
        verbose_name="مراجع",
    )
    session = models.OneToOneField(
        "therapy.Booking",
        on_delete=models.PROTECT,
        related_name="affiliate_commission",
        verbose_name="جلسه",
    )
    payment = models.ForeignKey(
        "therapy.Receipt",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="affiliate_commissions",
        verbose_name="رسید",
    )
    eligible_session_amount = models.DecimalField("مبلغ واجد شرایط", max_digits=12, decimal_places=2)
    session_currency = models.CharField("ارز جلسه", max_length=8)
    commission_percentage_snapshot = models.DecimalField("درصد ثبت‌شده", max_digits=5, decimal_places=2)
    max_commission_usd_snapshot = models.DecimalField("سقف دلاری ثبت‌شده", max_digits=12, decimal_places=2)
    exchange_rate_snapshot = models.DecimalField(
        "نرخ ثبت‌شده",
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
    )
    commission_amount = models.DecimalField("مبلغ کمیسیون", max_digits=12, decimal_places=2)
    commission_currency = models.CharField("ارز کمیسیون", max_length=8)
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    awaiting_rate = models.BooleanField("منتظر نرخ", default=False)
    created_at = models.DateTimeField("ثبت", auto_now_add=True)
    updated_at = models.DateTimeField("به‌روزرسانی", auto_now=True)
    available_at = models.DateTimeField("زمان قابل‌پرداخت", null=True, blank=True)
    paid_at = models.DateTimeField("زمان پرداخت", null=True, blank=True)
    paid_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="affiliate_payouts",
        verbose_name="پرداخت‌کننده",
    )
    payout_reference = models.CharField("شماره پرداخت", max_length=80, blank=True)
    reversal_reason = models.CharField("علت برگشت", max_length=200, blank=True)

    class Meta:
        verbose_name = "کمیسیون معرفی"
        verbose_name_plural = "کمیسیون‌های معرفی"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["affiliate", "status"])]

    def __str__(self):
        return f"{self.session_id} {self.commission_amount} {self.commission_currency}"
