from django.conf import settings
from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action, display

from meetbot.models import BotEvent, BotSession, CalendarSetter, CaptionLine, RecordingPolicy, SessionRecord
from meetbot.services import BotError, request_bot, request_stop
from therapy.admin import STATUS_CHIPS, BookingAdmin, choice_chip
from therapy.models import Booking

BOT_CHIPS = {
    **STATUS_CHIPS,
    "QUEUED": "warning",
    "JOINING": "warning",
    "WAITING": "warning",
    "RECORDING": "success",
    "COMPLETED": "muted",
    "REMOVED": "danger",
    "DENIED": "danger",
    "BLOCKED": "danger",
    "FAILED": "danger",
    "CANCELLED": "danger",
    "PENDING": "warning",
    "PROCESSING": "warning",
    "READY": "success",
}


class BotEventInline(TabularInline):
    model = BotEvent
    extra = 0
    can_delete = False
    fields = ("created_at", "kind", "detail")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class CaptionLineInline(TabularInline):
    model = CaptionLine
    extra = 0
    can_delete = False
    fields = ("offset_ms", "speaker", "text")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(BotSession)
class BotSessionAdmin(ModelAdmin):
    list_display = ("id", "meet_url", "booking", "status_badge", "stop_requested", "admitted_at", "ended_at", "audio_link")
    list_filter = ("status", "language")
    search_fields = ("meet_url", "bot_name")
    raw_id_fields = ("booking",)
    inlines = [BotEventInline, CaptionLineInline]
    actions = ["ask_to_leave"]
    actions_detail = ["ask_to_leave_detail"]
    readonly_fields = (
        "status",
        "stop_requested",
        "stop_requested_by",
        "requested_by",
        "worker",
        "created_at",
        "claimed_at",
        "admitted_at",
        "ended_at",
        "last_seen_at",
        "end_reason",
        "audio_link",
        "audio_seconds",
        "transcript",
    )

    def get_fields(self, request, obj=None):
        editable = ["meet_url", "booking", "language", "bot_name"]
        if obj is None:
            return editable
        return editable + list(self.readonly_fields)

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        return ("meet_url", "booking", "language", "bot_name") + self.readonly_fields

    def save_model(self, request, obj, form, change):
        if change:
            return super().save_model(request, obj, form, change)
        try:
            created = request_bot(
                obj.meet_url, booking=obj.booking, user=request.user, language=obj.language, bot_name=obj.bot_name
            )
        except BotError as error:
            self.message_user(request, str(error), messages.ERROR)
            raise
        obj.pk = created.pk
        obj.refresh_from_db()

    @display(description="وضعیت", ordering="status", label=BOT_CHIPS)
    def status_badge(self, obj):
        return choice_chip(obj)

    @admin.display(description="صدا")
    def audio_link(self, obj):
        if not obj.audio:
            return "—"
        url = reverse("meetbot_session_audio", args=[obj.pk])
        return format_html('<a href="{}">دریافت ({} ثانیه)</a>', url, obj.audio_seconds)

    @admin.display(description="متن زیرنویس")
    def transcript(self, obj):
        text = obj.transcript_text()
        return format_html('<pre style="white-space:pre-wrap">{}</pre>', text) if text else "—"

    @admin.action(description="درخواست خروج ربات")
    def ask_to_leave(self, request, queryset):
        count = 0
        for session in queryset.filter(status__in=BotSession.ACTIVE):
            request_stop(session, request.user)
            count += 1
        self.message_user(request, f"برای {count} حضور فعال درخواست خروج ثبت شد.")

    @action(description="درخواست خروج ربات")
    def ask_to_leave_detail(self, request, object_id):
        from django.shortcuts import redirect

        session = BotSession.objects.get(pk=object_id)
        request_stop(session, request.user)
        self.message_user(request, "درخواست خروج ثبت شد. ربات تا چند ثانیه دیگر جلسه را ترک می‌کند.")
        return redirect(reverse("admin:meetbot_botsession_change", args=[object_id]))


@admin.register(RecordingPolicy)
class RecordingPolicyAdmin(ModelAdmin):
    list_display = ("booking", "client_consent", "therapist_consent", "auto_dispatched_at", "updated_at")
    list_filter = ("client_consent", "therapist_consent")
    search_fields = ("booking__client__username", "booking__therapist__display_name")
    raw_id_fields = ("booking",)
    readonly_fields = ("client_consent_at", "therapist_consent_at", "auto_dispatched_at", "updated_at")


@admin.register(SessionRecord)
class SessionRecordAdmin(ModelAdmin):
    list_display = ("id", "booking", "status_badge", "transcript_source", "attempts", "processed_at", "updated_at")
    list_filter = ("status", "transcript_source")
    search_fields = ("booking__client__username", "booking__therapist__display_name")
    raw_id_fields = ("booking",)
    readonly_fields = ("transcript_source", "attempts", "processed_at", "created_at", "updated_at", "error")
    actions = ["reprocess"]

    @display(description="وضعیت", ordering="status", label=BOT_CHIPS)
    def status_badge(self, obj):
        return choice_chip(obj)

    @admin.action(description="پردازش دوباره")
    def reprocess(self, request, queryset):
        count = queryset.exclude(status=SessionRecord.Status.PROCESSING).update(
            status=SessionRecord.Status.PENDING, attempts=0, error=""
        )
        self.message_user(request, f"{count} خروجی دوباره در صف پردازش قرار گرفت.")


@admin.register(CalendarSetter)
class CalendarSetterAdmin(ModelAdmin):
    """One row (pk=1). Hamyar's Apps Script (preferred) or a Google OAuth setter account."""

    fields = (
        "script_url",
        "script_code",
        "script_status",
        "google_email",
        "connected_at",
        "connected_by",
        "connect_link",
    )
    readonly_fields = ("script_code", "script_status", "google_email", "connected_at", "connected_by", "connect_link")
    actions_detail = ["test_script", "make_test_session"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        from django.shortcuts import redirect

        CalendarSetter.objects.get_or_create(pk=1)
        return redirect(reverse("admin:meetbot_calendarsetter_change", args=[1]))

    @admin.display(description="کد اسکریپت همیار")
    def script_code(self, obj):
        from meetbot.apps_script import script_code

        if not obj or not obj.pk:
            return "—"
        return format_html(
            '<p>این کد را در <a href="https://script.google.com/home/projects/create" target="_blank" rel="noopener">'
            "script.google.com</a> با حساب همیار جای‌گذاری کنید. کد کلیدی ندارد؛ «آزمون اسکریپت» سایت را یک بار با آن جفت می‌کند.</p>"
            '<textarea readonly dir="ltr" rows="14" style="width:100%;font-family:monospace;font-size:12px" '
            'onclick="this.select()">{}</textarea>',
            script_code(obj),
        )

    @admin.display(description="وضعیت اسکریپت")
    def script_status(self, obj):
        if not obj or not obj.script_url:
            return "نشانی اسکریپت وارد نشده است."
        if obj.script_checked_at:
            return f"آزموده شد: {obj.script_checked_at:%Y-%m-%d %H:%M} — حساب {obj.google_email or 'نامشخص'}"
        return "هنوز آزموده نشده است. «آزمون اسکریپت» را بزنید."

    @admin.display(description="اتصال گوگل (روش جایگزین)")
    def connect_link(self, obj):
        url = reverse("meetbot_calendar_connect")
        if obj and obj.refresh_token:
            return format_html('<a class="text-primary-600" href="{}">اتصال دوباره</a> (وصل به {})', url, obj.google_email)
        return format_html('<a class="text-primary-600" href="{}">اتصال به گوگل</a>', url)

    @action(description="آزمون اسکریپت همیار")
    def test_script(self, request, object_id):
        from django.shortcuts import redirect

        from meetbot.apps_script import ScriptError, ping

        setter = CalendarSetter.objects.get(pk=object_id)
        if not setter.script_url:
            self.message_user(request, "اول نشانی /exec اسکریپت را وارد و ذخیره کنید.", messages.ERROR)
        else:
            try:
                email = ping(setter)
                self.message_user(request, f"اسکریپت کار می‌کند. حساب برگزارکننده: {email}")
            except ScriptError as error:
                self.message_user(request, str(error), messages.ERROR)
        return redirect(reverse("admin:meetbot_calendarsetter_change", args=[object_id]))

    @action(description="ساخت جلسهٔ آزمایشی (۱۰ دقیقهٔ دیگر)")
    def make_test_session(self, request, object_id):
        from io import StringIO

        from django.core.management import call_command
        from django.shortcuts import redirect

        out = StringIO()
        try:
            call_command(
                "meetbot_demo",
                therapist_email=getattr(settings, "MEETBOT_DEMO_THERAPIST_EMAIL", "mamad.bigdeli@gmail.com"),
                client_email=getattr(settings, "MEETBOT_DEMO_CLIENT_EMAIL", "canadaadteam@gmail.com"),
                start_in=10,
                credentials=str(settings.BASE_DIR / "demo-credentials.txt"),
                stdout=out,
            )
        except Exception as error:  # show the reason to staff instead of a 500 page
            self.message_user(request, f"جلسهٔ آزمایشی ساخته نشد: {error}", messages.ERROR)
            return redirect(reverse("admin:meetbot_calendarsetter_change", args=[object_id]))
        lines = [line for line in out.getvalue().splitlines() if line.startswith(("booking", "calendar owner"))]
        self.message_user(request, " · ".join(lines) or "جلسه ساخته شد.")
        return redirect(reverse("admin:therapy_booking_changelist"))


admin.site.unregister(Booking)


@admin.register(Booking)
class BookingWithHamyarAdmin(BookingAdmin):
    actions = ["send_hamyar"]

    @admin.action(description="ارسال همیار به جلسه")
    def send_hamyar(self, request, queryset):
        sent = 0
        for booking in queryset:
            try:
                request_bot(booking.meet_url, booking=booking, user=request.user)
            except BotError as error:
                self.message_user(request, f"رزرو {booking.pk}: {error}", messages.ERROR)
                continue
            sent += 1
        if sent:
            self.message_user(request, f"همیار برای {sent} جلسه در صف قرار گرفت.")
