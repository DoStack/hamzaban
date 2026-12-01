import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from meetbot.models import BotSession, RecordingPolicy, SessionRecord

S = BotSession.Status
logger = logging.getLogger(__name__)

CONSENT_MISSING = "همیار فقط وقتی جلسه را ضبط می‌کند که مراجع و درمانگر هر دو رضایت داده باشند."
DISPATCH_LEAD = timedelta(minutes=2)

# Status the worker may report next, from each current status.
ALLOWED_NEXT = {
    S.JOINING: {S.WAITING, S.RECORDING, S.BLOCKED, S.DENIED, S.FAILED, S.COMPLETED, S.CANCELLED},
    S.WAITING: {S.RECORDING, S.DENIED, S.FAILED, S.COMPLETED, S.CANCELLED},
    S.RECORDING: {S.COMPLETED, S.REMOVED, S.FAILED},
}


class BotError(Exception):
    pass


def booking_participant(booking, user):
    """True when the user is the booking's client or its therapist."""
    if not user.is_authenticated:
        return False
    if booking.client_id == user.pk:
        return True
    return getattr(booking.therapist, "user_id", None) == user.pk


def participant_side(booking, user):
    """"client", "therapist", or None for anyone else."""
    if not user or not user.is_authenticated:
        return None
    if booking.client_id == user.pk:
        return "client"
    if getattr(booking.therapist, "user_id", None) == user.pk:
        return "therapist"
    return None


def get_policy(booking):
    """The booking's RecordingPolicy, created on first use."""
    policy, _created = RecordingPolicy.objects.get_or_create(booking=booking)
    return policy


def set_consent(booking, user, value):
    """Set the caller's side of the recording consent. Withdrawing it sends Hamyar away."""
    side = participant_side(booking, user)
    if side is None:
        raise BotError("فقط مراجع یا درمانگر این جلسه می‌تواند رضایت ضبط را تغییر دهد.")
    value = bool(value)
    policy = get_policy(booking)
    now = timezone.now()
    setattr(policy, f"{side}_consent", value)
    setattr(policy, f"{side}_consent_at", now)
    policy.save(update_fields=[f"{side}_consent", f"{side}_consent_at", "updated_at"])
    logger.info("recording consent booking=%s side=%s value=%s", booking.pk, side, value)
    if not value:
        for session in booking.bot_sessions.filter(status__in=BotSession.ACTIVE):
            session.log("consent_withdrawn", side)
            request_stop(session, user)
    return policy


def request_bot(meet_url, *, booking=None, user=None, language=BotSession.Language.FA, bot_name=None):
    """Queue a new bot visit. Only one bot may be active per meeting link.

    For a booking, both the client and the therapist must have consented.
    Without a booking (admin or command use) no consent check applies.
    """
    meet_url = (meet_url or "").strip()
    if not meet_url.startswith("https://meet.google.com/"):
        raise BotError("پیوند جلسه باید یک پیوند Google Meet باشد.")
    if booking is not None:
        policy = RecordingPolicy.objects.filter(booking=booking).first()
        if policy is None or not policy.both_agree:
            raise BotError(CONSENT_MISSING)
    with transaction.atomic():
        if BotSession.objects.filter(meet_url=meet_url, status__in=BotSession.ACTIVE).exists():
            raise BotError("ربات همین حالا برای این جلسه فعال است.")
        session = BotSession.objects.create(
            meet_url=meet_url,
            booking=booking,
            requested_by=user if user and user.is_authenticated else None,
            language=language,
            **({"bot_name": bot_name} if bot_name else {}),
        )
        session.log("requested", f"by user {user.pk}" if user and user.is_authenticated else "by system")
    return session


def request_stop(session, user=None):
    """Ask the bot to leave. A queued visit is cancelled right away."""
    if not session.is_active:
        return session
    by = user if user and user.is_authenticated else None
    if session.status == S.QUEUED:
        updated = BotSession.objects.filter(pk=session.pk, status=S.QUEUED).update(
            status=S.CANCELLED, ended_at=timezone.now(), end_reason="cancelled before joining", stop_requested=True,
            stop_requested_by=by,
        )
        if updated:
            session.refresh_from_db()
            session.log("cancelled", f"by user {by.pk}" if by else "")
            return session
    already = session.stop_requested
    BotSession.objects.filter(pk=session.pk).update(stop_requested=True, stop_requested_by=by)
    session.refresh_from_db()
    if not already:  # repeated clicks while Hamyar is leaving add no extra events
        session.log("stop_requested", f"by user {by.pk}" if by else "")
    return session


def dispatch_due(now=None):
    """Queue Hamyar for confirmed sessions about to start where both sides agreed.

    Each booking is dispatched at most once: the conditional UPDATE on
    auto_dispatched_at lets only one concurrent caller win.
    """
    from therapy.models import Booking

    now = now or timezone.now()
    due = (
        RecordingPolicy.objects.filter(
            client_consent=True,
            therapist_consent=True,
            auto_dispatched_at__isnull=True,
            booking__status=Booking.Status.CONFIRMED,
            booking__starts_at__lte=now + DISPATCH_LEAD,
            booking__ends_at__gt=now,
        )
        .exclude(booking__meet_url="")
        # A booking that already had any Hamyar visit is left alone: if someone invited
        # or removed Hamyar by hand, the automatic dispatch must not bring it back.
        .exclude(booking__bot_sessions__isnull=False)
        .select_related("booking")
        .distinct()
    )
    queued = []
    for policy in due:
        won = RecordingPolicy.objects.filter(pk=policy.pk, auto_dispatched_at__isnull=True).update(auto_dispatched_at=now)
        if not won:
            continue
        try:
            queued.append(request_bot(policy.booking.meet_url, booking=policy.booking))
        except BotError as error:
            logger.info("auto dispatch skipped booking=%s: %s", policy.booking_id, error)
    return queued


def claim_next(worker):
    """Hand the oldest queued visit to a worker. Safe when several workers poll at once."""
    for candidate in BotSession.objects.filter(status=S.QUEUED).order_by("created_at").values_list("pk", flat=True)[:5]:
        now = timezone.now()
        won = BotSession.objects.filter(pk=candidate, status=S.QUEUED).update(
            status=S.JOINING, worker=worker[:80], claimed_at=now, last_seen_at=now
        )
        if won:
            session = BotSession.objects.get(pk=candidate)
            session.log("claimed", worker)
            return session
    return None


def report_status(session, status, detail=""):
    """Apply a status the worker reports. Returns whether the bot should leave now."""
    now = timezone.now()
    fields = {"last_seen_at": now}
    if status and status != session.status:
        if status not in ALLOWED_NEXT.get(session.status, set()):
            raise BotError(f"گذر از {session.status} به {status} مجاز نیست.")
        fields["status"] = status
        if status == S.RECORDING and not session.admitted_at:
            fields["admitted_at"] = now
        if status in BotSession.FINAL:
            fields["ended_at"] = now
            fields["end_reason"] = str(detail)[:255]
    BotSession.objects.filter(pk=session.pk).update(**fields)
    session.refresh_from_db()
    if "status" in fields:
        session.log(status.lower(), detail)
        note_finished_visit(session)
    elif detail:
        session.log("note", detail)
    return session.stop_requested


def note_finished_visit(session):
    """Queue the booking's SessionRecord for processing after a visit that left audio or captions."""
    if not session.booking_id or session.status not in BotSession.FINAL:
        return None
    if not session.audio and not session.captions.exists():
        return None
    # PROCESSING is reset too: the processor re-checks status and attempts before its
    # final write, so a visit that lands mid-processing is picked up on the next run.
    again = (SessionRecord.Status.READY, SessionRecord.Status.FAILED, SessionRecord.Status.PROCESSING)
    record, created = SessionRecord.objects.get_or_create(booking_id=session.booking_id)
    if not created and record.status in again:
        SessionRecord.objects.filter(pk=record.pk, status__in=again).update(
            status=SessionRecord.Status.PENDING, attempts=0, error="", updated_at=timezone.now()
        )
        record.refresh_from_db()
    return record


def add_captions(session, lines):
    from meetbot.models import CaptionLine

    rows = []
    for line in lines[:500]:
        text = str(line.get("text") or "").strip()
        if not text:
            continue
        rows.append(
            CaptionLine(
                session=session,
                speaker=str(line.get("speaker") or "")[:120],
                text=text[:4000],
                offset_ms=max(0, int(line.get("offset_ms") or 0)),
            )
        )
    CaptionLine.objects.bulk_create(rows)
    return len(rows)


def attach_audio(session, upload, seconds=0):
    name = f"session-{session.pk}-{timezone.now():%Y%m%d-%H%M%S}.webm"
    session.audio.save(name, upload, save=False)
    session.audio_seconds = max(0, int(seconds or 0))
    session.save(update_fields=["audio", "audio_seconds"])
    session.log("audio_saved", f"{session.audio_seconds}s, {upload.size} bytes")
    note_finished_visit(session)
    return session
