import hmac
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from meetbot.access import can_view_records, end_care, hamyar_staff, visible_records
from meetbot.models import BotSession, RecordingPolicy, SessionRecord
from meetbot.services import (
    CONSENT_MISSING,
    BotError,
    add_captions,
    attach_audio,
    booking_participant,
    claim_next,
    dispatch_due,
    participant_side,
    report_status,
    request_bot,
    request_stop,
    set_consent,
)
from therapy.calendar import format_jalali

MAX_AUDIO_BYTES = 300 * 1024 * 1024
INVITE_LEAD = timedelta(minutes=15)


def _json(data, status=200):
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})


def _fail(message, status=400):
    return _json({"ok": False, "message": message}, status=status)


def _body(request):
    try:
        return json.loads(request.body.decode() or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def worker_only(view):
    """Only the bot worker, holding MEETBOT_TOKEN, may call these endpoints."""

    def wrapped(request, *args, **kwargs):
        expected = getattr(settings, "MEETBOT_TOKEN", "")
        header = request.headers.get("Authorization", "")
        given = header[7:] if header.startswith("Bearer ") else ""
        if not expected or not given or not hmac.compare_digest(given, expected):
            return _fail("توکن ربات نامعتبر است.", 401)
        return view(request, *args, **kwargs)

    return csrf_exempt(wrapped)


def session_payload(session):
    return {
        "id": session.pk,
        "meet_url": session.meet_url,
        "bot_name": session.bot_name,
        "language": session.language,
        "status": session.status,
        "status_label": session.get_status_display(),
        "stop_requested": session.stop_requested,
        "booking_id": session.booking_id,
        "created_at": session.created_at.isoformat(),
        "admitted_at": session.admitted_at.isoformat() if session.admitted_at else None,
        "ended_at": session.ended_at.isoformat() if session.ended_at else None,
        "end_reason": session.end_reason,
        "has_audio": bool(session.audio),
        "audio_seconds": session.audio_seconds,
        "caption_count": session.captions.count(),
    }


# --- Worker endpoints -------------------------------------------------------


@worker_only
@require_POST
def claim(request):
    body = _body(request) or {}
    dispatch_due()
    session = claim_next(str(body.get("worker") or "worker"))
    return _json({"ok": True, "job": session_payload(session) if session else None})


@worker_only
@require_POST
def status(request, pk):
    session = get_object_or_404(BotSession, pk=pk)
    body = _body(request)
    if body is None:
        return _fail("بدنهٔ درخواست JSON نیست.")
    try:
        stop = report_status(session, body.get("status") or "", body.get("detail") or "")
    except BotError as error:
        return _fail(str(error), 409)
    return _json({"ok": True, "stop": stop, "status": session.status})


@worker_only
@require_POST
def captions(request, pk):
    session = get_object_or_404(BotSession, pk=pk)
    body = _body(request)
    if body is None or not isinstance(body.get("lines"), list):
        return _fail("فهرست خطوط زیرنویس لازم است.")
    saved = add_captions(session, body["lines"])
    return _json({"ok": True, "saved": saved, "stop": session.stop_requested})


@worker_only
@require_POST
def audio(request, pk):
    session = get_object_or_404(BotSession, pk=pk)
    upload = request.FILES.get("audio")
    if not upload:
        return _fail("فایل صدا ارسال نشده است.")
    if upload.size > MAX_AUDIO_BYTES:
        return _fail("فایل صدا بیش از حد بزرگ است.", 413)
    attach_audio(session, upload, request.POST.get("seconds") or 0)
    return _json({"ok": True})


# --- Recording payloads -------------------------------------------------------


def hamyar_available():
    return bool(getattr(settings, "MEETBOT_TOKEN", ""))


def _cached_policy(booking):
    try:
        return booking.recording_policy
    except RecordingPolicy.DoesNotExist:
        return None


def _cached_record(booking):
    try:
        return booking.session_record
    except SessionRecord.DoesNotExist:
        return None


def _bot_sessions(booking):
    """Newest first. Uses prefetched rows when the caller prefetched bot_sessions."""
    return sorted(booking.bot_sessions.all(), key=lambda item: (item.created_at, item.pk), reverse=True)


def _in_invite_window(booking, now):
    return booking.starts_at - INVITE_LEAD <= now < booking.ends_at


def record_summary(record, sessions):
    return {
        "id": record.pk,
        "status": record.status,
        "status_label": record.get_status_display(),
        "has_audio": any(bool(item.audio) for item in sessions),
        "summary": record.summary,
        "transcript_ready": record.status == SessionRecord.Status.READY and bool(record.transcript),
        "url": reverse("meetbot_record", args=[record.pk]),
    }


def recording_payload(booking, user, now=None, active_care=None):
    """The `recording` object for one booking, as this user sees it (see PLAN.md).

    For lists, select recording_policy/session_record, prefetch bot_sessions, and pass
    active_care from meetbot.access.active_care_pairs so no query runs per booking.
    """
    from therapy.models import Booking

    now = now or timezone.now()
    policy = _cached_policy(booking)
    client_consent = bool(policy and policy.client_consent)
    therapist_consent = bool(policy and policy.therapist_consent)
    side = participant_side(booking, user)
    sessions = _bot_sessions(booking)
    latest = sessions[0] if sessions else None
    active = any(item.is_active for item in sessions)
    confirmed = booking.status == Booking.Status.CONFIRMED
    may_get_link = bool(booking.meet_url) or booking.status in {Booking.Status.AWAITING, Booking.Status.CONFIRMED}
    visible = can_view_records(user, booking, active_care)
    record = _cached_record(booking) if visible else None
    return {
        "available": hamyar_available() and may_get_link,
        "client_consent": client_consent,
        "therapist_consent": therapist_consent,
        "my_consent": {"client": client_consent, "therapist": therapist_consent}.get(side, False),
        "bot": None
        if latest is None
        else {"session_id": latest.pk, "status": latest.status, "status_label": latest.get_status_display()},
        "can_invite": hamyar_available()
        and confirmed
        and bool(booking.meet_url)
        and client_consent
        and therapist_consent
        and not active
        and _in_invite_window(booking, now),
        "can_remove": active,
        "visible": visible,
        "record": record_summary(record, sessions) if record is not None else None,
    }


def _viewer_zone(user, booking):
    if booking.therapist.user_id == user.pk:
        return booking.therapist.timezone
    return settings.TIME_ZONE


def _when(moment, zone_name):
    local = timezone.localtime(moment, ZoneInfo(zone_name))
    return format_jalali(local), local.strftime("%H:%M")


def _person(user):
    return user.get_full_name() or user.get_username()


def _record_booking_fields(record, user):
    booking = record.booking
    date_label, clock = _when(booking.starts_at, _viewer_zone(user, booking))
    return {
        "booking_id": booking.pk,
        "therapist": booking.therapist.display_name,
        "client": _person(booking.client),
        "date": date_label,
        "time": clock,
    }


# --- Participant endpoints (client or therapist of the booking) -------------


def _booking_for(request, booking_id):
    from therapy.models import Booking

    booking = get_object_or_404(Booking.objects.select_related("therapist", "client"), pk=booking_id)
    if not (hamyar_staff(request.user) or booking_participant(booking, request.user)):
        raise Http404
    return booking


def _participant_booking(request, booking_id):
    """Only the booking's client or therapist; everyone else gets 404."""
    booking = _booking_for(request, booking_id)
    if participant_side(booking, request.user) is None:
        raise Http404
    return booking


def _fresh_payload(booking, user):
    from therapy.models import Booking

    booking = (
        Booking.objects.select_related("therapist", "client", "recording_policy", "session_record")
        .prefetch_related("bot_sessions")
        .get(pk=booking.pk)
    )
    return recording_payload(booking, user)


@login_required
@require_GET
def booking_bot(request, booking_id):
    booking = _booking_for(request, booking_id)
    sessions = booking.bot_sessions.order_by("-created_at")[:20]
    return _json({"ok": True, "sessions": [session_payload(item) for item in sessions]})


@login_required
@require_POST
def booking_consent(request, booking_id):
    booking = _participant_booking(request, booking_id)
    body = _body(request)
    if body is None or "consent" not in body:
        return _fail("مقدار رضایت ارسال نشده است.")
    value = body.get("consent")
    if isinstance(value, str):
        value = value.strip().lower() in {"1", "true", "on", "yes"}
    try:
        set_consent(booking, request.user, bool(value))
    except BotError as error:
        return _fail(str(error), 409)
    return _json({"ok": True, "recording": _fresh_payload(booking, request.user)})


@login_required
@require_POST
def booking_bot_start(request, booking_id):
    from therapy.models import Booking

    booking = _booking_for(request, booking_id)
    if not booking.meet_url:
        return _fail("این رزرو هنوز پیوند جلسه ندارد.")
    if booking.status != Booking.Status.CONFIRMED:
        return _fail("همیار فقط به جلسه‌های تأییدشده فرستاده می‌شود.", 409)
    policy = _cached_policy(booking)
    if policy is None or not policy.both_agree:
        return _fail(CONSENT_MISSING, 409)
    if not _in_invite_window(booking, timezone.now()):
        return _fail("همیار را از ۱۵ دقیقه پیش از شروع تا پایان جلسه می‌توان فرستاد.", 409)
    body = _body(request) or {}
    try:
        session = request_bot(booking.meet_url, booking=booking, user=request.user, language=body.get("language") or "fa")
    except BotError as error:
        return _fail(str(error), 409)
    return _json({"ok": True, "session": session_payload(session)}, status=201)


@login_required
@require_POST
def booking_bot_stop(request, booking_id):
    booking = _booking_for(request, booking_id)
    active = list(booking.bot_sessions.filter(status__in=BotSession.ACTIVE))
    for session in active:
        request_stop(session, request.user)
    return _json({"ok": True, "stopped": [item.pk for item in active]})


def _record_queryset():
    return SessionRecord.objects.select_related("booking__therapist", "booking__client").prefetch_related(
        "booking__bot_sessions"
    )


@login_required
@require_GET
def records(request):
    rows = visible_records(request.user, _record_queryset()).order_by("-booking__starts_at")[:100]
    items = []
    for record in rows:
        sessions = _bot_sessions(record.booking)
        items.append({**record_summary(record, sessions), **_record_booking_fields(record, request.user)})
    return _json({"ok": True, "records": items})


@login_required
@require_GET
def record_detail(request, pk):
    record = get_object_or_404(_record_queryset(), pk=pk)
    if not can_view_records(request.user, record.booking):
        raise Http404
    sessions = sorted(_bot_sessions(record.booking), key=lambda item: (item.created_at, item.pk))
    captions = [text for text in (item.transcript_text() for item in sessions) if text]
    segments = [
        {
            "id": item.pk,
            "status": item.status,
            "status_label": item.get_status_display(),
            "admitted_at": item.admitted_at.isoformat() if item.admitted_at else None,
            "ended_at": item.ended_at.isoformat() if item.ended_at else None,
            "seconds": item.audio_seconds,
            "audio_url": reverse("meetbot_session_audio", args=[item.pk]) if item.audio else "",
        }
        for item in sessions
    ]
    payload = {
        "id": record.pk,
        **_record_booking_fields(record, request.user),
        "status": record.status,
        "status_label": record.get_status_display(),
        "summary": record.summary,
        "transcript": record.transcript,
        "transcript_source": record.transcript_source,
        "segments": segments,
        "captions": "\n".join(captions),
    }
    return _json({"ok": True, "record": payload})


@login_required
@require_GET
def session_audio(request, pk):
    session = get_object_or_404(BotSession.objects.select_related("booking__therapist"), pk=pk)
    if not session.audio:
        raise Http404
    if session.booking is None:
        allowed = hamyar_staff(request.user)
    else:
        allowed = can_view_records(request.user, session.booking)
    if not allowed:
        raise Http404
    return FileResponse(session.audio.open("rb"), content_type="audio/webm", filename=session.audio.name.rsplit("/", 1)[-1])


@login_required
@require_POST
def care_end(request):
    from therapy.access import is_therapist
    from therapy.models import ClientLink

    body = _body(request) or {}
    try:
        if is_therapist(request.user):
            link = ClientLink.objects.filter(therapist__user=request.user, client_id=int(body.get("client") or 0)).first()
        else:
            link = ClientLink.objects.filter(client=request.user, therapist_id=int(body.get("therapist") or 0)).first()
    except (TypeError, ValueError):
        return _fail("شناسهٔ ارسال‌شده معتبر نیست.")
    if link is None:
        return _fail("این همکاری پیدا نشد.", 404)
    end_care(link)
    return _json({"ok": True})
