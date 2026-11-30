import json
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from meetbot.access import can_view_records, end_care, hamyar_admin_menu, visible_records
from meetbot.models import BotSession, CalendarSetter, CaptionLine, RecordingPolicy, SessionRecord
from meetbot.services import (
    BotError,
    claim_next,
    dispatch_due,
    get_policy,
    report_status,
    request_bot,
    request_stop,
    set_consent,
)
from therapy.factories import make_client, make_profile
from therapy.google_calendar import drop_booking_event, publish_booking
from therapy.models import Booking, ClientLink, Slot, TherapistProfile
from therapy.services import ensure_link

URL = "https://meet.google.com/abc-defg-hij"
TOKEN = "test-token"
GOOGLE = {"GOOGLE_CLIENT_ID": "test-client", "GOOGLE_CLIENT_SECRET": "test-secret"}
MEDIA = tempfile.mkdtemp(prefix="meetbot-test-media-")


def tearDownModule():
    shutil.rmtree(MEDIA, ignore_errors=True)


def make_booking(client, profile, meet_url=URL, start=None, status=Booking.Status.CONFIRMED):
    start = start or timezone.now() + timedelta(days=1)
    return Booking.objects.create(
        client=client,
        therapist=profile,
        starts_at=start,
        ends_at=start + timedelta(minutes=50),
        status=status,
        price=Decimal("10"),
        currency="CAD",
        meet_url=meet_url,
    )


def agree(booking):
    policy = get_policy(booking)
    policy.client_consent = True
    policy.therapist_consent = True
    policy.save()
    return policy


def finish_visit(session, final="COMPLETED", caption=True):
    """Drive one bot visit to a final status, optionally leaving a caption line."""
    claim_next("w1")
    session.refresh_from_db()
    report_status(session, "RECORDING")
    if caption:
        CaptionLine.objects.create(session=session, speaker="A", text="سلام")
    report_status(session, final, "done")
    session.refresh_from_db()
    return session


class FakeGoogle:
    """Stands in for urllib.request.urlopen; records every call."""

    def __init__(self):
        self.calls = []

    def __call__(self, request, timeout=20):
        body = (request.data or b"").decode()
        self.calls.append((request.get_method(), request.full_url, body))
        url = request.full_url
        if url.startswith("https://oauth2.googleapis.com/token"):
            payload = {"access_token": "access-token", "refresh_token": "setter-refresh"}
        elif "userinfo" in url:
            payload = {"email": "Setter@Example.com"}
        elif request.get_method() == "POST":
            payload = {"id": "evt-9", "hangoutLink": URL}
        else:
            payload = {}

        class Response:
            def read(self):
                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        return Response()

    def token_bodies(self):
        return [parse_qs(body) for method, url, body in self.calls if url.startswith("https://oauth2.googleapis.com/token")]


class ServiceTests(TestCase):
    def test_one_active_bot_per_meeting(self):
        request_bot(URL)
        with self.assertRaises(BotError):
            request_bot(URL)

    def test_rejects_non_meet_links(self):
        with self.assertRaises(BotError):
            request_bot("https://example.com/room")

    def test_claim_is_exclusive(self):
        session = request_bot(URL)
        self.assertEqual(claim_next("w1").pk, session.pk)
        self.assertIsNone(claim_next("w2"))

    def test_stop_before_join_cancels(self):
        session = request_stop(request_bot(URL))
        self.assertEqual(session.status, BotSession.Status.CANCELLED)

    def test_stop_while_recording_sets_flag(self):
        session = request_bot(URL)
        claim_next("w1")
        session.refresh_from_db()
        report_status(session, "RECORDING", "in")
        self.assertIsNotNone(session.admitted_at)
        request_stop(session)
        self.assertTrue(report_status(session, "", ""))

    def test_invalid_transition_refused(self):
        session = request_bot(URL)
        with self.assertRaises(BotError):
            report_status(session, "RECORDING")

    def test_reinvite_after_removal_creates_new_visit(self):
        first = request_bot(URL)
        claim_next("w1")
        first.refresh_from_db()
        report_status(first, "RECORDING")
        report_status(first, "REMOVED", "kicked")
        second = request_bot(URL)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(BotSession.objects.get(pk=first.pk).status, "REMOVED")


def load_worker():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parent / "worker" / "bot.py"
    spec = importlib.util.spec_from_file_location("meetbot_worker_bot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CaptionTrackerTests(TestCase):
    def test_growing_block_is_saved_once_per_pause(self):
        now = [0.0]
        tracker = load_worker().CaptionTracker(clock=lambda: now[0])
        say = lambda text, at: tracker.update([{"speaker": "A", "text": text}], at)
        say("سلام", 0)
        now[0] = 1
        say("سلام من محمد هستم", 1000)
        now[0] = 5  # pause, same block still on screen
        say("سلام من محمد هستم", 5000)
        now[0] = 6
        say("سلام من محمد هستم امروز خوبم", 6000)
        now[0] = 10
        say("سلام من محمد هستم امروز خوبم", 10000)
        now[0] = 20  # still on screen, nothing new: no repeat
        say("سلام من محمد هستم امروز خوبم", 20000)
        lines = tracker.flush(final=True)
        self.assertEqual([line["text"] for line in lines], ["سلام من محمد هستم", "امروز خوبم"])
        self.assertEqual([line["offset_ms"] for line in lines], [0, 6000])

    def test_new_block_and_two_speakers(self):
        now = [0.0]
        tracker = load_worker().CaptionTracker(clock=lambda: now[0])
        tracker.update([{"speaker": "A", "text": "one"}, {"speaker": "B", "text": "two"}], 0)
        now[0] = 4
        tracker.update([{"speaker": "A", "text": "fresh"}], 4000)
        lines = tracker.flush(final=True)
        self.assertEqual(sorted((line["speaker"], line["text"]) for line in lines), [("A", "fresh"), ("A", "one"), ("B", "two")])


@override_settings(MEETBOT_TOKEN=TOKEN)
class WorkerApiTests(TestCase):
    def post(self, name, payload=None, token=TOKEN, **kwargs):
        return self.client.post(
            reverse(name, kwargs=kwargs),
            data=json.dumps(payload or {}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

    def test_requires_token(self):
        self.assertEqual(self.post("meetbot_claim", token="wrong").status_code, 401)

    @override_settings(MEETBOT_TOKEN="")
    def test_disabled_without_configured_token(self):
        self.assertEqual(self.post("meetbot_claim", token="").status_code, 401)

    @override_settings(MEDIA_ROOT=MEDIA)
    def test_full_visit(self):
        session = request_bot(URL)
        job = self.post("meetbot_claim", {"worker": "pc"}).json()["job"]
        self.assertEqual(job["id"], session.pk)
        self.assertEqual(self.post("meetbot_status", {"status": "WAITING"}, pk=session.pk).json()["stop"], False)
        self.post("meetbot_status", {"status": "RECORDING"}, pk=session.pk)
        response = self.post(
            "meetbot_captions",
            {"lines": [{"speaker": "A", "text": "سلام", "offset_ms": 1200}, {"speaker": "B", "text": ""}]},
            pk=session.pk,
        )
        self.assertEqual(response.json()["saved"], 1)
        upload = SimpleUploadedFile("a.webm", b"\x1aE\xdf\xa3data", content_type="audio/webm")
        response = self.client.post(
            reverse("meetbot_audio", kwargs={"pk": session.pk}),
            {"audio": upload, "seconds": "42"},
            HTTP_AUTHORIZATION=f"Bearer {TOKEN}",
        )
        self.assertEqual(response.status_code, 200)
        self.post("meetbot_status", {"status": "REMOVED", "detail": "kicked"}, pk=session.pk)
        session.refresh_from_db()
        self.assertEqual(session.status, "REMOVED")
        self.assertEqual(session.audio_seconds, 42)
        self.assertTrue(session.audio)
        self.assertEqual(session.transcript_text(), "A: سلام")
        kinds = list(session.events.values_list("kind", flat=True))
        self.assertIn("removed", kinds)
        self.assertIn("audio_saved", kinds)

    def test_bad_transition_is_conflict(self):
        session = request_bot(URL)
        self.assertEqual(self.post("meetbot_status", {"status": "RECORDING"}, pk=session.pk).status_code, 409)

    def test_claim_dispatches_due_sessions(self):
        profile = make_profile(username="claim-ther")
        booking = make_booking(make_client("claim-client"), profile, start=timezone.now() + timedelta(minutes=1))
        agree(booking)
        job = self.post("meetbot_claim", {"worker": "pc"}).json()["job"]
        self.assertEqual(job["booking_id"], booking.pk)
        self.assertEqual(job["status"], "JOINING")
        self.assertIsNone(self.post("meetbot_claim", {"worker": "pc"}).json()["job"])


# --- Calendar setter --------------------------------------------------------


@override_settings(**GOOGLE)
class CalendarSetterTests(TestCase):
    def setUp(self):
        self.profile = make_profile(username="cal-ther", status=TherapistProfile.Status.APPROVED)
        self.profile.google_email = "Therapist@Gmail.com"
        self.profile.save(update_fields=["google_email"])
        self.client_user = make_client("cal-client")
        self.booking = make_booking(self.client_user, self.profile, meet_url="")

    def connect_setter(self):
        return CalendarSetter.objects.create(pk=1, google_email="setter@example.com", refresh_token="setter-refresh")

    @override_settings(MEETBOT_HAMYAR_EMAIL="hamyar@example.com")
    def test_setter_publishes_with_all_guests(self):
        self.connect_setter()
        fake = FakeGoogle()
        with patch("therapy.google_calendar.urllib.request.urlopen", fake):
            self.assertTrue(publish_booking(self.booking))
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.calendar_owner, "setter")
        self.assertEqual(self.booking.google_event_id, "evt-9")
        self.assertEqual(self.booking.meet_url, URL)
        self.assertEqual(fake.token_bodies()[0]["refresh_token"], ["setter-refresh"])
        method, url, body = next(call for call in fake.calls if call[0] == "POST" and "/events" in call[1])
        self.assertIn("sendUpdates=all", url)
        self.assertIn("conferenceDataVersion=1", url)
        payload = json.loads(body)
        self.assertEqual(
            [item["email"] for item in payload["attendees"]],
            ["therapist@gmail.com", self.client_user.email, "hamyar@example.com"],
        )
        self.assertIs(payload["guestsCanInviteOthers"], False)
        self.assertEqual(payload["start"]["timeZone"], "Asia/Tehran")
        self.assertEqual(payload["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"], "hangoutsMeet")
        self.assertIn("همیار", payload["description"])
        self.assertIn("رضایت", payload["description"])

    def test_setter_falls_back_to_therapist_login_email(self):
        self.connect_setter()
        self.profile.google_email = ""
        self.profile.save(update_fields=["google_email"])
        fake = FakeGoogle()
        with patch("therapy.google_calendar.urllib.request.urlopen", fake):
            publish_booking(self.booking)
        body = next(call[2] for call in fake.calls if call[0] == "POST" and "/events" in call[1])
        emails = [item["email"] for item in json.loads(body)["attendees"]]
        self.assertEqual(emails, [self.profile.user.email, self.client_user.email])

    def test_therapist_path_without_setter(self):
        self.profile.google_refresh_token = "therapist-refresh"
        self.profile.save(update_fields=["google_refresh_token"])
        fake = FakeGoogle()
        with patch("therapy.google_calendar.urllib.request.urlopen", fake):
            self.assertTrue(publish_booking(self.booking))
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.calendar_owner, "therapist")
        self.assertEqual(fake.token_bodies()[0]["refresh_token"], ["therapist-refresh"])

    def test_nothing_published_without_any_calendar(self):
        fake = FakeGoogle()
        with patch("therapy.google_calendar.urllib.request.urlopen", fake):
            self.assertFalse(publish_booking(self.booking))
        self.assertEqual(fake.calls, [])

    def test_drop_uses_the_owning_calendar(self):
        self.connect_setter()
        self.profile.google_refresh_token = "therapist-refresh"
        self.profile.save(update_fields=["google_refresh_token"])
        for owner, expected in (("setter", "setter-refresh"), ("therapist", "therapist-refresh"), ("", "therapist-refresh")):
            self.booking.google_event_id = "evt-9"
            self.booking.meet_url = URL
            self.booking.calendar_owner = owner
            self.booking.save()
            fake = FakeGoogle()
            with patch("therapy.google_calendar.urllib.request.urlopen", fake):
                self.assertTrue(drop_booking_event(self.booking))
            self.assertEqual(fake.token_bodies()[0]["refresh_token"], [expected], owner)
            self.assertTrue(any(method == "DELETE" and "evt-9" in url for method, url, _body in fake.calls))
            self.booking.refresh_from_db()
            self.assertEqual((self.booking.google_event_id, self.booking.meet_url, self.booking.calendar_owner), ("", "", ""))

    def test_drop_setter_event_when_setter_gone_does_nothing(self):
        self.booking.google_event_id = "evt-9"
        self.booking.calendar_owner = "setter"
        self.booking.save()
        fake = FakeGoogle()
        with patch("therapy.google_calendar.urllib.request.urlopen", fake):
            self.assertFalse(drop_booking_event(self.booking))
        self.assertEqual(fake.calls, [])

    def test_staff_connects_setter_and_token_stays_hidden(self):
        staff = get_user_model().objects.create_superuser("boss", "boss@example.com", "Safe-pass-48")
        self.client.force_login(staff)
        started = self.client.get(reverse("meetbot_calendar_connect"))
        self.assertEqual(started.status_code, 302)
        query = parse_qs(urlparse(started.url).query)
        self.assertIn("calendar.events", query["scope"][0])
        self.assertEqual(query["access_type"], ["offline"])
        self.assertEqual(query["prompt"], ["consent"])
        fake = FakeGoogle()
        with patch("therapy.google_calendar.urllib.request.urlopen", fake):
            done = self.client.get(reverse("meetbot_calendar_callback"), {"code": "c", "state": query["state"][0]})
        self.assertRedirects(done, reverse("admin:meetbot_calendarsetter_change", args=[1]))
        setter = CalendarSetter.current()
        self.assertEqual(setter.google_email, "setter@example.com")
        self.assertEqual(setter.refresh_token, "setter-refresh")
        self.assertEqual(setter.connected_by, staff)
        page = self.client.get(reverse("admin:meetbot_calendarsetter_change", args=[1]))
        self.assertContains(page, "setter@example.com")
        self.assertContains(page, reverse("meetbot_calendar_connect"))
        self.assertNotContains(page, "setter-refresh")
        listing = self.client.get(reverse("admin:meetbot_calendarsetter_changelist"))
        self.assertRedirects(listing, reverse("admin:meetbot_calendarsetter_change", args=[1]))

    def test_callback_rejects_a_forged_state(self):
        staff = get_user_model().objects.create_superuser("boss", "boss@example.com", "Safe-pass-48")
        self.client.force_login(staff)
        response = self.client.get(reverse("meetbot_calendar_callback"), {"code": "c", "state": "forged"})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(CalendarSetter.current())

    def test_non_staff_cannot_connect(self):
        self.client.force_login(self.client_user)
        response = self.client.get(reverse("meetbot_calendar_connect"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("accounts.google.com", response.url)


# --- Consent, dispatch, records ---------------------------------------------


class ConsentTests(TestCase):
    def setUp(self):
        self.profile = make_profile(username="con-ther")
        self.client_user = make_client("con-client")
        self.booking = make_booking(self.client_user, self.profile)

    def test_each_side_sets_only_its_own_consent(self):
        policy = set_consent(self.booking, self.client_user, True)
        self.assertTrue(policy.client_consent)
        self.assertIsNotNone(policy.client_consent_at)
        self.assertFalse(policy.therapist_consent)
        policy = set_consent(self.booking, self.profile.user, True)
        self.assertTrue(policy.both_agree)
        self.assertEqual(RecordingPolicy.objects.count(), 1)

    def test_stranger_cannot_consent(self):
        with self.assertRaises(BotError):
            set_consent(self.booking, make_client("con-stranger"), True)

    def test_bot_for_booking_needs_both_consents(self):
        with self.assertRaises(BotError) as caught:
            request_bot(URL, booking=self.booking)
        self.assertIn("رضایت", str(caught.exception))
        set_consent(self.booking, self.client_user, True)
        with self.assertRaises(BotError):
            request_bot(URL, booking=self.booking)
        set_consent(self.booking, self.profile.user, True)
        self.assertEqual(request_bot(URL, booking=self.booking).booking, self.booking)

    def test_withdrawing_consent_sends_hamyar_away(self):
        agree(self.booking)
        queued = request_bot(URL, booking=self.booking)
        set_consent(self.booking, self.profile.user, False)
        queued.refresh_from_db()
        self.assertEqual(queued.status, BotSession.Status.CANCELLED)

        recording = request_bot(URL, booking=self.booking) if get_policy(self.booking).both_agree else None
        self.assertIsNone(recording)
        set_consent(self.booking, self.profile.user, True)
        recording = request_bot(URL, booking=self.booking)
        claim_next("w1")
        recording.refresh_from_db()
        report_status(recording, "RECORDING")
        set_consent(self.booking, self.client_user, False)
        recording.refresh_from_db()
        self.assertTrue(recording.stop_requested)


class DispatchTests(TestCase):
    def setUp(self):
        self.profile = make_profile(username="dis-ther")
        self.client_user = make_client("dis-client")
        self.now = timezone.now()

    def booking_at(self, minutes, **kwargs):
        return make_booking(self.client_user, self.profile, start=self.now + timedelta(minutes=minutes), **kwargs)

    def test_due_booking_dispatched_once(self):
        booking = self.booking_at(1)
        agree(booking)
        self.assertEqual(len(dispatch_due(self.now)), 1)
        self.assertEqual(dispatch_due(self.now), [])
        self.assertEqual(dispatch_due(self.now + timedelta(minutes=5)), [])
        self.assertEqual(BotSession.objects.filter(booking=booking).count(), 1)
        self.assertIsNotNone(RecordingPolicy.objects.get(booking=booking).auto_dispatched_at)

    def test_concurrent_caller_that_lost_the_race_queues_nothing(self):
        from django.db.models.query import QuerySet

        booking = self.booking_at(1)
        policy = agree(booking)
        real_iter = QuerySet.__iter__

        def other_dispatcher_wins(queryset):
            # The other caller stamps the row after our SELECT, before our UPDATE.
            rows = list(real_iter(queryset))
            if queryset.model is RecordingPolicy:
                RecordingPolicy.objects.filter(pk=policy.pk).update(auto_dispatched_at=self.now)
            return iter(rows)

        with patch.object(QuerySet, "__iter__", other_dispatcher_wins):
            queued = dispatch_due(self.now)
        self.assertEqual(queued, [])
        self.assertFalse(BotSession.objects.filter(booking=booking).exists())

    def test_not_dispatched_outside_window_or_without_consent(self):
        early = self.booking_at(10)
        agree(early)
        over = self.booking_at(-60)
        agree(over)
        no_consent = self.booking_at(1, meet_url="https://meet.google.com/xyz-abcd-efg")
        set_consent(no_consent, self.client_user, True)
        unconfirmed = self.booking_at(1, meet_url="https://meet.google.com/qqq-abcd-efg", status=Booking.Status.AWAITING)
        agree(unconfirmed)
        no_link = self.booking_at(1, meet_url="")
        agree(no_link)
        self.assertEqual(dispatch_due(self.now), [])

    def test_manual_bot_already_there_is_not_duplicated(self):
        booking = self.booking_at(1)
        agree(booking)
        request_bot(URL, booking=booking)
        self.assertEqual(dispatch_due(self.now), [])
        self.assertEqual(BotSession.objects.count(), 1)


@override_settings(MEDIA_ROOT=MEDIA)
class SessionRecordTests(TestCase):
    def setUp(self):
        self.profile = make_profile(username="rec-ther")
        self.booking = make_booking(make_client("rec-client"), self.profile)
        agree(self.booking)

    def test_final_visit_with_captions_creates_pending_record(self):
        finish_visit(request_bot(URL, booking=self.booking))
        record = SessionRecord.objects.get(booking=self.booking)
        self.assertEqual(record.status, SessionRecord.Status.PENDING)

    def test_new_visit_resets_ready_and_failed_records(self):
        finish_visit(request_bot(URL, booking=self.booking))
        for previous in (SessionRecord.Status.READY, SessionRecord.Status.FAILED):
            SessionRecord.objects.filter(booking=self.booking).update(status=previous, attempts=3, error="x")
            finish_visit(request_bot(URL, booking=self.booking), final="REMOVED")
            record = SessionRecord.objects.get(booking=self.booking)
            self.assertEqual((record.status, record.attempts, record.error), (SessionRecord.Status.PENDING, 0, ""))

    def test_processing_record_is_reset_by_a_new_visit(self):
        finish_visit(request_bot(URL, booking=self.booking))
        SessionRecord.objects.filter(booking=self.booking).update(status=SessionRecord.Status.PROCESSING, attempts=1)
        finish_visit(request_bot(URL, booking=self.booking))
        record = SessionRecord.objects.get(booking=self.booking)
        self.assertEqual((record.status, record.attempts), (SessionRecord.Status.PENDING, 0))

    def test_audio_after_final_status_creates_record(self):
        from meetbot.services import attach_audio

        session = finish_visit(request_bot(URL, booking=self.booking), caption=False)
        self.assertFalse(SessionRecord.objects.exists())
        attach_audio(session, ContentFile(b"\x1aE\xdf\xa3", name="a.webm"), 10)
        self.assertEqual(SessionRecord.objects.get(booking=self.booking).status, SessionRecord.Status.PENDING)

    def test_late_audio_resets_a_ready_record(self):
        from meetbot.services import attach_audio

        session = finish_visit(request_bot(URL, booking=self.booking))
        SessionRecord.objects.filter(booking=self.booking).update(status=SessionRecord.Status.READY, attempts=2)
        attach_audio(session, ContentFile(b"\x1aE\xdf\xa3", name="a.webm"), 10)
        record = SessionRecord.objects.get(booking=self.booking)
        self.assertEqual((record.status, record.attempts), (SessionRecord.Status.PENDING, 0))

    def test_audio_during_visit_waits_for_final_status(self):
        from meetbot.services import attach_audio

        session = request_bot(URL, booking=self.booking)
        claim_next("w1")
        session.refresh_from_db()
        report_status(session, "RECORDING")
        attach_audio(session, ContentFile(b"\x1aE\xdf\xa3", name="a.webm"), 10)
        self.assertFalse(SessionRecord.objects.exists())

    def test_visit_without_booking_or_material_is_ignored(self):
        finish_visit(request_bot("https://meet.google.com/zzz-abcd-efg"))
        finish_visit(request_bot(URL, booking=self.booking), caption=False)
        self.assertFalse(SessionRecord.objects.exists())


# --- Access and participant API ---------------------------------------------


class AccessTests(TestCase):
    def setUp(self):
        self.profile = make_profile(username="acc-ther")
        self.other = make_profile(username="acc-other")
        self.client_user = make_client("acc-client")
        self.stranger = make_client("acc-stranger")
        self.staff = get_user_model().objects.create_user("acc-staff", password="Safe-pass-48", is_staff=True)
        self.booking = make_booking(self.client_user, self.profile)
        self.link = ensure_link(self.profile, self.client_user)

    def test_matrix(self):
        self.assertTrue(can_view_records(self.client_user, self.booking))
        self.assertTrue(can_view_records(self.profile.user, self.booking))
        self.assertFalse(can_view_records(self.other.user, self.booking))
        self.assertFalse(can_view_records(self.stranger, self.booking))
        self.assertTrue(can_view_records(self.staff, self.booking))
        end_care(self.link)
        self.assertIsNotNone(ClientLink.objects.get(pk=self.link.pk).ended_at)
        self.assertFalse(can_view_records(self.profile.user, self.booking))
        self.assertTrue(can_view_records(self.client_user, self.booking))
        self.assertTrue(can_view_records(self.staff, self.booking))

    def test_therapist_without_any_link_cannot_see(self):
        self.link.delete()
        self.assertFalse(can_view_records(self.profile.user, self.booking))

    def test_clinic_admin_never_sees_recordings(self):
        from django.contrib.auth.models import Group

        from clinics.permissions import CLINIC_ADMIN_GROUP

        self.staff.groups.add(Group.objects.get(name=CLINIC_ADMIN_GROUP))
        self.assertFalse(can_view_records(self.staff, self.booking))
        SessionRecord.objects.create(booking=self.booking)
        self.assertFalse(visible_records(self.staff, SessionRecord.objects.all()).exists())


@override_settings(MEETBOT_TOKEN=TOKEN, MEDIA_ROOT=MEDIA)
class ParticipantApiTests(TestCase):
    def setUp(self):
        self.client_user = make_client("client1")
        self.stranger = make_client("stranger")
        profile = make_profile(username="ther1")
        self.profile = profile
        self.other = make_profile(username="ther2")
        self.therapist_user = profile.user
        self.booking = make_booking(self.client_user, profile, start=timezone.now() + timedelta(minutes=5))
        self.link = ensure_link(profile, self.client_user)

    def post(self, name, payload=None, **kwargs):
        return self.client.post(reverse(name, kwargs=kwargs), data=json.dumps(payload or {}), content_type="application/json")

    def make_record(self):
        agree(self.booking)
        session = request_bot(URL, booking=self.booking)
        session.audio.save("a.webm", ContentFile(b"\x1aE\xdf\xa3"), save=True)
        finish_visit(session)
        record = SessionRecord.objects.get(booking=self.booking)
        record.status = SessionRecord.Status.READY
        record.summary = "خلاصهٔ آزمایشی"
        record.transcript = "A: سلام"
        record.transcript_source = "gemini"
        record.save()
        return record, session

    # consent

    def test_consent_endpoint(self):
        self.client.force_login(self.client_user)
        response = self.post("meetbot_booking_consent", {"consent": True}, booking_id=self.booking.pk)
        self.assertEqual(response.status_code, 200)
        recording = response.json()["recording"]
        self.assertTrue(recording["client_consent"])
        self.assertTrue(recording["my_consent"])
        self.assertFalse(recording["therapist_consent"])
        self.assertFalse(recording["can_invite"])
        self.client.force_login(self.therapist_user)
        recording = self.post("meetbot_booking_consent", {"consent": "1"}, booking_id=self.booking.pk).json()["recording"]
        self.assertTrue(recording["therapist_consent"])
        self.assertTrue(recording["can_invite"])
        self.assertEqual(self.post("meetbot_booking_consent", {}, booking_id=self.booking.pk).status_code, 400)

    def test_consent_endpoint_hidden_from_others(self):
        for user in (self.stranger, self.other.user):
            self.client.force_login(user)
            self.assertEqual(self.post("meetbot_booking_consent", {"consent": True}, booking_id=self.booking.pk).status_code, 404)
        self.assertEqual(self.post("meetbot_booking_consent", {"consent": True}, booking_id=999999).status_code, 404)

    # start / stop

    def test_client_can_invite_and_remove_bot(self):
        agree(self.booking)
        self.client.force_login(self.client_user)
        response = self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk]))
        self.assertEqual(response.status_code, 201)
        session_id = response.json()["session"]["id"]
        response = self.client.post(reverse("meetbot_booking_stop", args=[self.booking.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["stopped"], [session_id])
        self.assertEqual(BotSession.objects.get(pk=session_id).status, "CANCELLED")

    def test_therapist_can_invite_once(self):
        agree(self.booking)
        self.client.force_login(self.therapist_user)
        self.assertEqual(self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk])).status_code, 201)
        self.assertEqual(self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk])).status_code, 409)

    def test_start_refused_without_consent(self):
        self.client.force_login(self.client_user)
        set_consent(self.booking, self.client_user, True)
        response = self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk]))
        self.assertEqual(response.status_code, 409)
        self.assertIn("رضایت", response.json()["message"])
        self.assertFalse(BotSession.objects.exists())

    def test_start_refused_outside_window_or_unconfirmed(self):
        agree(self.booking)
        self.client.force_login(self.client_user)
        Booking.objects.filter(pk=self.booking.pk).update(starts_at=timezone.now() + timedelta(days=1), ends_at=timezone.now() + timedelta(days=1, minutes=50))
        self.assertEqual(self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk])).status_code, 409)
        Booking.objects.filter(pk=self.booking.pk).update(starts_at=timezone.now(), status=Booking.Status.AWAITING)
        self.assertEqual(self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk])).status_code, 409)

    def test_stranger_cannot_touch_booking(self):
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("meetbot_booking_stop", args=[self.booking.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("meetbot_booking", args=[self.booking.pk])).status_code, 404)

    def test_anonymous_redirected(self):
        response = self.client.post(reverse("meetbot_booking_start", args=[self.booking.pk]))
        self.assertEqual(response.status_code, 302)

    # records

    def test_records_list_and_detail_for_client_and_therapist(self):
        record, session = self.make_record()
        for user in (self.client_user, self.therapist_user):
            self.client.force_login(user)
            listing = self.client.get(reverse("meetbot_records")).json()["records"]
            self.assertEqual([item["id"] for item in listing], [record.pk])
            self.assertEqual(listing[0]["booking_id"], self.booking.pk)
            self.assertTrue(listing[0]["has_audio"])
            self.assertTrue(listing[0]["transcript_ready"])
            detail = self.client.get(reverse("meetbot_record", args=[record.pk]))
            self.assertEqual(detail.status_code, 200)
            body = detail.json()["record"]
            self.assertEqual(body["summary"], "خلاصهٔ آزمایشی")
            self.assertEqual(body["transcript_source"], "gemini")
            self.assertEqual(body["captions"], "A: سلام")
            self.assertEqual(body["segments"][0]["audio_url"], reverse("meetbot_session_audio", args=[session.pk]))
            audio = self.client.get(reverse("meetbot_session_audio", args=[session.pk]))
            self.assertEqual(audio.status_code, 200)
            self.assertEqual(audio["Content-Type"], "audio/webm")
            audio.close()

    def test_records_hidden_from_other_therapist_stranger_and_ended_care(self):
        record, session = self.make_record()
        for user in (self.other.user, self.stranger):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("meetbot_records")).json()["records"], [])
            self.assertEqual(self.client.get(reverse("meetbot_record", args=[record.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("meetbot_session_audio", args=[session.pk])).status_code, 404)
        end_care(self.link)
        self.client.force_login(self.therapist_user)
        self.assertEqual(self.client.get(reverse("meetbot_records")).json()["records"], [])
        self.assertEqual(self.client.get(reverse("meetbot_record", args=[record.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("meetbot_session_audio", args=[session.pk])).status_code, 404)
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("meetbot_record", args=[record.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("meetbot_record", args=[999999])).status_code, 404)

    def test_audio_without_file_is_404(self):
        agree(self.booking)
        session = request_bot(URL, booking=self.booking)
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("meetbot_session_audio", args=[session.pk])).status_code, 404)

    # care end

    def test_client_ends_care(self):
        self.client.force_login(self.client_user)
        self.assertEqual(self.post("meetbot_care_end", {"therapist": self.other.pk}).status_code, 404)
        self.assertEqual(self.post("meetbot_care_end", {"therapist": "x"}).status_code, 400)
        response = self.post("meetbot_care_end", {"therapist": self.profile.pk})
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(ClientLink.objects.get(pk=self.link.pk).ended_at)

    def test_therapist_ends_care(self):
        self.client.force_login(self.therapist_user)
        self.assertEqual(self.post("meetbot_care_end", {"client": self.stranger.pk}).status_code, 404)
        self.assertEqual(self.post("meetbot_care_end", {"client": self.client_user.pk}).status_code, 200)
        self.assertIsNotNone(ClientLink.objects.get(pk=self.link.pk).ended_at)


# --- Therapy APIs carry the recording object --------------------------------


@override_settings(MEETBOT_TOKEN=TOKEN, MEDIA_ROOT=MEDIA)
class TherapyApiRecordingTests(TestCase):
    def setUp(self):
        self.profile = make_profile(username="tapi-ther", status=TherapistProfile.Status.APPROVED)
        self.client_user = make_client("tapi-client")
        self.booking = make_booking(self.client_user, self.profile, start=timezone.now() + timedelta(minutes=5))
        self.link = ensure_link(self.profile, self.client_user)
        agree(self.booking)
        session = finish_visit(request_bot(URL, booking=self.booking))
        self.record = SessionRecord.objects.get(booking=self.booking)
        self.session = session

    def test_client_sessions(self):
        self.client.force_login(self.client_user)
        item = self.client.get(reverse("api_client_sessions")).json()["bookings"][0]
        self.assertEqual(item["therapist_id"], self.profile.pk)
        self.assertTrue(item["care_active"])
        recording = item["recording"]
        self.assertTrue(recording["available"])
        self.assertTrue(recording["visible"])
        self.assertTrue(recording["can_invite"])
        self.assertFalse(recording["can_remove"])
        self.assertEqual(recording["bot"]["session_id"], self.session.pk)
        self.assertEqual(recording["record"]["id"], self.record.pk)
        self.assertEqual(recording["record"]["url"], reverse("meetbot_record", args=[self.record.pk]))
        end_care(self.link)
        item = self.client.get(reverse("api_client_sessions")).json()["bookings"][0]
        self.assertFalse(item["care_active"])
        self.assertTrue(item["recording"]["visible"])

    def test_therapist_sessions_and_crm(self):
        self.client.force_login(self.profile.user)
        upcoming = self.client.get(reverse("api_therapist_sessions")).json()["upcoming"]
        self.assertEqual(upcoming[0]["recording"]["record"]["id"], self.record.pk)
        self.assertTrue(upcoming[0]["recording"]["my_consent"])
        crm = self.client.get(reverse("api_therapist_crm", args=[self.client_user.pk])).json()
        self.assertTrue(crm["care_active"])
        self.assertTrue(crm["sessions"][0]["recording"]["visible"])
        end_care(self.link)
        upcoming = self.client.get(reverse("api_therapist_sessions")).json()["upcoming"]
        self.assertFalse(upcoming[0]["recording"]["visible"])
        self.assertIsNone(upcoming[0]["recording"]["record"])
        crm = self.client.get(reverse("api_therapist_crm", args=[self.client_user.pk])).json()
        self.assertFalse(crm["care_active"])
        self.assertIsNone(crm["sessions"][0]["recording"]["record"])

    def test_session_lists_do_not_query_per_booking(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def count(user, url):
            self.client.force_login(user)
            with CaptureQueriesContext(connection) as context:
                self.assertEqual(self.client.get(url).status_code, 200)
            return len(context.captured_queries)

        urls = [
            (self.profile.user, reverse("api_therapist_sessions")),
            (self.client_user, reverse("api_client_sessions")),
            (self.profile.user, reverse("api_therapist_crm", args=[self.client_user.pk])),
        ]
        before = [count(user, url) for user, url in urls]
        for day in range(2, 6):
            agree(make_booking(self.client_user, self.profile, start=timezone.now() + timedelta(days=day)))
        after = [count(user, url) for user, url in urls]
        self.assertEqual(before, after)

    @override_settings(MEETBOT_TOKEN="")
    def test_unavailable_without_token(self):
        self.client.force_login(self.client_user)
        recording = self.client.get(reverse("api_client_sessions")).json()["bookings"][0]["recording"]
        self.assertFalse(recording["available"])
        self.assertFalse(recording["can_invite"])

    def test_booking_form_stores_client_consent(self):
        start = (timezone.now() + timedelta(days=6)).replace(minute=0, second=0, microsecond=0)
        slot = Slot.objects.create(profile=self.profile, starts_at=start, ends_at=start + timedelta(minutes=30))
        self.client.force_login(self.client_user)
        response = self.client.post(
            reverse("api_book", args=[self.profile.slug, slot.pk]),
            {
                "amount": "500000",
                "reference": "REC-1",
                "recording_consent": "1",
                "attachment": SimpleUploadedFile("receipt.pdf", b"%PDF-1.4", content_type="application/pdf"),
            },
        )
        self.assertEqual(response.status_code, 200, response.content)
        booking = Booking.objects.get(slot=slot)
        policy = RecordingPolicy.objects.get(booking=booking)
        self.assertTrue(policy.client_consent)
        self.assertFalse(policy.therapist_consent)


class BookingAdminActionTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_superuser("adm", "adm@example.com", "Safe-pass-48")
        self.booking = make_booking(make_client("adm-client"), make_profile(username="adm-ther"))
        self.client.force_login(self.staff)

    def run_action(self):
        return self.client.post(
            reverse("admin:therapy_booking_changelist"),
            {"action": "send_hamyar", "_selected_action": [self.booking.pk]},
            follow=True,
        )

    def test_action_reports_missing_consent(self):
        response = self.run_action()
        self.assertContains(response, "رضایت")
        self.assertFalse(BotSession.objects.exists())

    def test_action_queues_hamyar(self):
        agree(self.booking)
        self.run_action()
        self.assertEqual(BotSession.objects.get().booking, self.booking)

    def test_record_admin_pages_render(self):
        agree(self.booking)
        finish_visit(request_bot(URL, booking=self.booking))
        self.assertEqual(self.client.get(reverse("admin:meetbot_sessionrecord_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:meetbot_recordingpolicy_changelist")).status_code, 200)

    def test_change_pages_list_visits_read_only(self):
        agree(self.booking)
        session = request_bot(URL, booking=self.booking)
        finish_visit(session)
        record = SessionRecord.objects.get(booking=self.booking)
        visit_url = reverse("admin:meetbot_botsession_change", args=[session.pk])
        for page in (
            reverse("admin:meetbot_sessionrecord_change", args=[record.pk]),
            reverse("admin:therapy_booking_change", args=[self.booking.pk]),
        ):
            response = self.client.get(page)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "حضورهای همیار")
            self.assertContains(response, visit_url)
        listing = self.client.get(reverse("admin:meetbot_botsession_changelist"), {"q": "adm-client"})
        self.assertContains(listing, URL)
        self.assertNotContains(self.client.get(reverse("admin:meetbot_botsession_changelist"), {"q": "nobody-here"}), URL)
        self.assertContains(self.client.get(reverse("admin:index")), "/admin/meetbot/sessionrecord/")

    def test_clinic_admin_gets_no_hamyar_admin(self):
        from django.contrib.auth.models import Group
        from django.test import RequestFactory

        from clinics.models import Clinic, ClinicMembership
        from clinics.permissions import CLINIC_ADMIN_GROUP

        clinic = Clinic.objects.create(name="کلینیک آزمون", slug="hamyar-test-clinic")
        admin_user = get_user_model().objects.create_user("clinic-adm", password="Safe-pass-48", is_staff=True)
        admin_user.groups.add(Group.objects.get(name=CLINIC_ADMIN_GROUP))
        ClinicMembership.objects.create(clinic=clinic, user=admin_user)
        agree(self.booking)
        finish_visit(request_bot(URL, booking=self.booking))
        record = SessionRecord.objects.get(booking=self.booking)
        self.client.force_login(admin_user)
        for name, args in (
            ("admin:meetbot_sessionrecord_changelist", []),
            ("admin:meetbot_sessionrecord_change", [record.pk]),
            ("admin:meetbot_botsession_changelist", []),
            ("admin:meetbot_recordingpolicy_changelist", []),
        ):
            self.assertIn(self.client.get(reverse(name, args=args)).status_code, (302, 403))
        request = RequestFactory().get("/admin/")
        request.user = admin_user
        self.assertFalse(hamyar_admin_menu(request))
        request.user = self.staff
        self.assertTrue(hamyar_admin_menu(request))


class CareRestartTests(TestCase):
    def test_new_booking_reopens_ended_care(self):
        from therapy.models import ClientLink
        from therapy.services import ensure_link

        client = make_client("restart_client")
        profile = make_profile(username="restart_ther")
        link = ensure_link(profile, client)
        link.ended_at = timezone.now()
        link.save()
        ensure_link(profile, client)
        self.assertIsNone(ClientLink.objects.get(pk=link.pk).ended_at)


class AppsScriptTests(TestCase):
    """Hamyar creates events on its own calendar through its Apps Script Web app."""

    def setUp(self):
        from meetbot.models import CalendarSetter

        self.setter = CalendarSetter.objects.create(
            pk=1, script_url="https://script.google.com/macros/s/abc/exec", script_secret="s3cret",
            google_email="hamyar@gmail.com",
        )
        self.client_user = make_client("script_client")
        self.client_user.email = "client.person@gmail.com"
        self.client_user.save()
        profile = make_profile(username="script_ther")
        profile.google_email = "ther.person@gmail.com"
        profile.save()
        self.booking = make_booking(self.client_user, profile, meet_url="")

    def fake(self, payload):
        from unittest import mock

        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        return mock.patch("urllib.request.urlopen", return_value=response)

    @override_settings(MEETBOT_HAMYAR_EMAIL="hamyar@gmail.com")
    def test_publish_uses_script_and_skips_organizer(self):
        from therapy.google_calendar import publish_booking

        with self.fake({"ok": True, "event_id": "ev1", "meet_url": "https://meet.google.com/aaa-bbbb-ccc"}) as urlopen:
            self.assertTrue(publish_booking(self.booking))
        sent = json.loads(urlopen.call_args[0][0].data)
        self.assertEqual(sent["action"], "create")
        self.assertEqual(sent["secret"], "s3cret")
        self.assertEqual(sent["guests"], ["ther.person@gmail.com", "client.person@gmail.com"])
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.calendar_owner, "script")
        self.assertEqual(self.booking.meet_url, "https://meet.google.com/aaa-bbbb-ccc")

    def test_drop_deletes_through_script(self):
        from therapy.google_calendar import drop_booking_event

        self.booking.google_event_id, self.booking.calendar_owner = "ev1", "script"
        self.booking.save()
        with self.fake({"ok": True}) as urlopen:
            self.assertTrue(drop_booking_event(self.booking))
        sent = json.loads(urlopen.call_args[0][0].data)
        self.assertEqual((sent["action"], sent["event_id"]), ("delete", "ev1"))
        self.booking.refresh_from_db()
        self.assertEqual((self.booking.google_event_id, self.booking.calendar_owner), ("", ""))

    def test_script_error_is_a_calendar_error(self):
        from meetbot.apps_script import ScriptError
        from therapy.google_calendar import GoogleCalendarError, publish_booking

        with self.fake({"ok": False, "error": "unauthorized"}):
            with self.assertRaises(ScriptError):
                publish_booking(self.booking)
        self.assertTrue(issubclass(ScriptError, GoogleCalendarError))

    def test_ping_stores_organizer_email(self):
        from meetbot.apps_script import ping

        with self.fake({"ok": True, "email": "Hamyar@Gmail.com"}):
            self.assertEqual(ping(self.setter), "hamyar@gmail.com")
        self.setter.refresh_from_db()
        self.assertIsNotNone(self.setter.script_checked_at)

    def test_script_code_holds_no_secret(self):
        from meetbot.apps_script import script_code

        code = script_code(self.setter)
        self.assertNotIn("s3cret", code)
        self.assertIn("action === 'pair'", code)

    def test_ping_pairs_first_when_no_secret(self):
        from unittest import mock

        from meetbot.apps_script import ping

        self.setter.script_secret = ""
        self.setter.save()
        replies = [{"ok": True, "secret": "fresh", "email": "hamyar@gmail.com"}, {"ok": True, "email": "hamyar@gmail.com"}]
        responses = []
        for reply in replies:
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(reply).encode()
            responses.append(response)
        with mock.patch("urllib.request.urlopen", side_effect=responses) as urlopen:
            ping(self.setter)
        self.assertEqual(json.loads(urlopen.call_args_list[0][0][0].data), {"action": "pair"})
        self.assertEqual(json.loads(urlopen.call_args_list[1][0][0].data)["secret"], "fresh")
        self.setter.refresh_from_db()
        self.assertEqual(self.setter.script_secret, "fresh")


class DispatchAfterManualVisitTests(TestCase):
    def test_removed_bot_is_not_sent_back_automatically(self):
        from meetbot.models import RecordingPolicy
        from meetbot.services import dispatch_due

        client = make_client("dispatch_client")
        profile = make_profile(username="dispatch_ther")
        booking = make_booking(client, profile)
        booking.starts_at = timezone.now() + timedelta(minutes=1)
        booking.save()
        RecordingPolicy.objects.create(booking=booking, client_consent=True, therapist_consent=True)
        manual = BotSession.objects.create(booking=booking, meet_url=booking.meet_url, status=BotSession.Status.REMOVED)
        self.assertEqual(dispatch_due(), [])
        self.assertEqual(booking.bot_sessions.count(), 1)
        self.assertEqual(booking.bot_sessions.get().pk, manual.pk)
