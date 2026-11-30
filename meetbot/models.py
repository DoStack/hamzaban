from django.conf import settings
from django.db import models
from django.utils import timezone


class BotSession(models.Model):
    """One visit of the recording bot to one Google Meet call.

    Each invite creates a new row, so removing the bot and inviting it again
    leaves a clear trail of separate recordings.
    """

    class Status(models.TextChoices):
        QUEUED = "QUEUED", "در صف"
        JOINING = "JOINING", "در حال ورود"
        WAITING = "WAITING", "منتظر پذیرش"
        RECORDING = "RECORDING", "در حال ضبط"
        COMPLETED = "COMPLETED", "پایان‌یافته"
        REMOVED = "REMOVED", "بیرون‌شده"
        DENIED = "DENIED", "پذیرفته‌نشده"
        BLOCKED = "BLOCKED", "ردشده توسط گوگل"
        FAILED = "FAILED", "ناموفق"
        CANCELLED = "CANCELLED", "لغوشده"

    ACTIVE = (Status.QUEUED, Status.JOINING, Status.WAITING, Status.RECORDING)
    FINAL = (
        Status.COMPLETED,
        Status.REMOVED,
        Status.DENIED,
        Status.BLOCKED,
        Status.FAILED,
        Status.CANCELLED,
    )

    class Language(models.TextChoices):
        FA = "fa", "فارسی"
        EN = "en", "English"

    booking = models.ForeignKey(
        "therapy.Booking",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bot_sessions",
        verbose_name="رزرو",
    )
    meet_url = models.URLField("پیوند جلسه")
    bot_name = models.CharField("نام ربات در جلسه", max_length=60, default="Hamzaban Recorder")
    language = models.CharField("زبان جلسه", max_length=8, choices=Language.choices, default=Language.FA)
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.QUEUED)
    stop_requested = models.BooleanField("درخواست خروج", default=False)
    stop_requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="درخواست خروج توسط",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="requested_bot_sessions",
        verbose_name="درخواست‌دهنده",
    )
    worker = models.CharField("سرور ربات", max_length=80, blank=True)
    created_at = models.DateTimeField("ایجاد", auto_now_add=True)
    claimed_at = models.DateTimeField("شروع کار ربات", null=True, blank=True)
    admitted_at = models.DateTimeField("پذیرش در جلسه", null=True, blank=True)
    ended_at = models.DateTimeField("پایان", null=True, blank=True)
    last_seen_at = models.DateTimeField("آخرین گزارش ربات", null=True, blank=True)
    end_reason = models.CharField("علت پایان", max_length=255, blank=True)
    audio = models.FileField("فایل صدا", upload_to="meetbot/audio/%Y/%m/", blank=True)
    audio_seconds = models.PositiveIntegerField("طول صدا (ثانیه)", default=0)

    class Meta:
        verbose_name = "حضور ربات ضبط"
        verbose_name_plural = "حضورهای ربات ضبط"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return f"#{self.pk} {self.meet_url}"

    @property
    def is_active(self):
        return self.status in self.ACTIVE

    def log(self, kind, detail=""):
        return BotEvent.objects.create(session=self, kind=kind, detail=str(detail)[:2000])

    def transcript_text(self):
        return "\n".join(f"{line.speaker}: {line.text}" for line in self.captions.all())


class RecordingPolicy(models.Model):
    """Recording consent for one booking. Hamyar records only when both sides agree."""

    booking = models.OneToOneField(
        "therapy.Booking", on_delete=models.CASCADE, related_name="recording_policy", verbose_name="رزرو"
    )
    client_consent = models.BooleanField("رضایت مراجع", default=False)
    client_consent_at = models.DateTimeField("زمان رضایت مراجع", null=True, blank=True)
    therapist_consent = models.BooleanField("رضایت درمانگر", default=False)
    therapist_consent_at = models.DateTimeField("زمان رضایت درمانگر", null=True, blank=True)
    auto_dispatched_at = models.DateTimeField("ارسال خودکار همیار", null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "رضایت ضبط"
        verbose_name_plural = "رضایت‌های ضبط"

    def __str__(self):
        return f"booking {self.booking_id}"

    @property
    def both_agree(self):
        return self.client_consent and self.therapist_consent


class SessionRecord(models.Model):
    """What a booking leaves behind: transcript and summary built from Hamyar's recordings."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "در انتظار پردازش"
        PROCESSING = "PROCESSING", "در حال پردازش"
        READY = "READY", "آماده"
        FAILED = "FAILED", "ناموفق"

    class Source(models.TextChoices):
        NONE = "", "—"
        GEMINI = "gemini", "تبدیل صدا به متن"
        CAPTIONS = "captions", "زیرنویس گوگل"

    booking = models.OneToOneField(
        "therapy.Booking", on_delete=models.CASCADE, related_name="session_record", verbose_name="رزرو"
    )
    status = models.CharField("وضعیت", max_length=16, choices=Status.choices, default=Status.PENDING)
    transcript = models.TextField("متن جلسه", blank=True)
    transcript_source = models.CharField("منبع متن", max_length=16, choices=Source.choices, blank=True)
    summary = models.TextField("خلاصهٔ جلسه", blank=True)
    error = models.TextField("خطا", blank=True)
    attempts = models.PositiveSmallIntegerField("تلاش‌ها", default=0)
    processed_at = models.DateTimeField("زمان پردازش", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "خروجی جلسه"
        verbose_name_plural = "خروجی‌های جلسه"
        ordering = ["-created_at"]

    def __str__(self):
        return f"record for booking {self.booking_id}"


class CalendarSetter(models.Model):
    """The one Google account that creates every session event and Meet link. Never joins calls."""

    google_email = models.EmailField("ایمیل گوگل", blank=True)
    refresh_token = models.TextField("توکن", blank=True)
    connected_at = models.DateTimeField("زمان اتصال", null=True, blank=True)
    connected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="متصل‌شده توسط",
    )
    script_url = models.URLField(
        "نشانی اسکریپت همیار",
        blank=True,
        help_text="نشانی Web app اسکریپت Google Apps Script که در حساب همیار منتشر شده است (…/exec).",
    )
    script_secret = models.CharField("کلید اسکریپت", max_length=128, blank=True)
    script_checked_at = models.DateTimeField("آخرین آزمون اسکریپت", null=True, blank=True)

    class Meta:
        verbose_name = "تنظیم‌کنندهٔ تقویم"
        verbose_name_plural = "تنظیم‌کنندهٔ تقویم"

    def __str__(self):
        return self.google_email or "وصل نشده"

    @classmethod
    def current(cls):
        """The setter connected through Google OAuth, or None."""
        setter = cls.objects.filter(pk=1).first()
        return setter if setter and setter.refresh_token else None

    @classmethod
    def script(cls):
        """The setter that creates events through Hamyar's Apps Script, or None."""
        setter = cls.objects.filter(pk=1).first()
        return setter if setter and setter.script_url and setter.script_secret else None


class BotEvent(models.Model):
    session = models.ForeignKey(BotSession, on_delete=models.CASCADE, related_name="events", verbose_name="حضور")
    kind = models.CharField("رویداد", max_length=40)
    detail = models.TextField("جزئیات", blank=True)
    created_at = models.DateTimeField("زمان", default=timezone.now)

    class Meta:
        verbose_name = "رویداد ربات"
        verbose_name_plural = "رویدادهای ربات"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.kind} @ {self.created_at:%H:%M:%S}"


class CaptionLine(models.Model):
    session = models.ForeignKey(BotSession, on_delete=models.CASCADE, related_name="captions", verbose_name="حضور")
    speaker = models.CharField("گوینده", max_length=120, blank=True)
    text = models.TextField("متن")
    offset_ms = models.PositiveIntegerField("زمان از شروع ضبط (میلی‌ثانیه)", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "خط زیرنویس"
        verbose_name_plural = "زیرنویس‌ها"
        ordering = ["offset_ms", "id"]

    def __str__(self):
        return f"{self.speaker}: {self.text[:40]}"
