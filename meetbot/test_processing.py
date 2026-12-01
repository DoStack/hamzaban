import io
import json
from datetime import timedelta
from decimal import Decimal
from email.message import Message
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from meetbot import processing
from meetbot.models import BotSession, CaptionLine, SessionRecord
from therapy.factories import make_client, make_profile
from therapy.models import Booking

KEY = "test-gemini-key-not-real"
UPLOAD_START = "https://generativelanguage.googleapis.com/upload/v1beta/files"


class FakeResponse:
    def __init__(self, body=b"{}", headers=None):
        self._body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.headers = Message()
        for name, value in (headers or {}).items():
            self.headers[name] = value

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(url, code):
    import urllib.error

    return urllib.error.HTTPError(url, code, "err", Message(), io.BytesIO(b'{"error": "secret body"}'))


class FakeGemini:
    """Routes urlopen calls like the Gemini REST API. `fail` maps a step name to a list of HTTP codes."""

    def __init__(self, fail=None):
        self.calls = []
        self.fail = {k: list(v) for k, v in (fail or {}).items()}
        self.uploads = 0
        self.transcripts = 0

    def _maybe_fail(self, step, url):
        codes = self.fail.get(step)
        if codes:
            raise http_error(url, codes.pop(0))

    def __call__(self, request, timeout=None):
        url, method = request.full_url, request.get_method()
        headers = {k.lower(): v for k, v in request.header_items()}
        self.calls.append({"url": url, "method": method, "headers": headers, "timeout": timeout, "data": request.data})
        assert timeout, "every call needs a timeout"
        if method == "POST" and url == UPLOAD_START:
            self.uploads += 1
            return FakeResponse(headers={"X-Goog-Upload-URL": f"{UPLOAD_START}?upload_id=u{self.uploads}"})
        if method == "POST" and "upload_id=" in url:
            n = url.rsplit("u", 1)[-1]
            return FakeResponse(
                {"file": {"name": f"files/f{n}", "uri": f"https://x/files/f{n}", "mimeType": "audio/ogg", "state": "ACTIVE"}}
            )
        if method == "POST" and url.endswith(":generateContent"):
            payload = json.loads(request.data)
            parts = payload["contents"][0]["parts"]
            if any("file_data" in part for part in parts):
                self._maybe_fail("transcribe", url)
                self.transcripts += 1
                text = f"سارا: سلام، بخش {self.transcripts} جلسه.\nلیلا: سلام، خوبم."
            else:
                self._maybe_fail("summary", url)
                text = "موضوعات اصلی\nگفت‌وگو دربارهٔ هفتهٔ گذشته."
            return FakeResponse({"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": text}]}}]})
        if method == "DELETE":
            return FakeResponse({})
        raise AssertionError(f"unexpected call {method} {url}")


def fake_ffmpeg(args, **kwargs):
    Path(args[-1]).write_bytes(b"OggS-converted")
    return mock.Mock(returncode=0)


class Fixtures:
    def setUp(self):
        self.client_user = make_client("proc_client")
        self.profile = make_profile(username="proc_ther")
        start = timezone.now() - timedelta(hours=2)
        self.booking = Booking.objects.create(
            client=self.client_user,
            therapist=self.profile,
            starts_at=start,
            ends_at=start + timedelta(minutes=50),
            status=Booking.Status.CONFIRMED,
            price=Decimal("10"),
            currency="CAD",
            meet_url="https://meet.google.com/abc-defg-hij",
        )

    def visit(self, booking=None, minutes_ago=30, ended_ago=10, audio=True, captions=("سلام",), status="COMPLETED"):
        now = timezone.now()
        session = BotSession.objects.create(
            booking=booking or self.booking,
            meet_url="https://meet.google.com/abc-defg-hij",
            status=status,
            admitted_at=now - timedelta(minutes=minutes_ago),
            ended_at=None if status in BotSession.ACTIVE else now - timedelta(minutes=ended_ago),
        )
        if audio:
            session.audio.save(f"t-{session.pk}.webm", ContentFile(b"\x1aE\xdf\xa3webm"), save=True)
        for i, text in enumerate(captions):
            CaptionLine.objects.create(session=session, speaker="سارا", text=text, offset_ms=i * 1000)
        return session

    def record(self, booking=None, **fields):
        return SessionRecord.objects.create(booking=booking or self.booking, **fields)


@override_settings(GEMINI_API_KEY=KEY, GEMINI_MODEL="gemini-3.5-flash", MEETBOT_AUDIO_TRANSCRIPTION=True)
@mock.patch("meetbot.processing.time.sleep", lambda s: None)
@mock.patch("meetbot.processing.shutil.which", lambda name: "/usr/bin/ffmpeg")
class ProcessTests(Fixtures, TestCase):
    def run_with(self, gemini, record):
        with mock.patch("meetbot.processing.urllib.request.urlopen", side_effect=gemini), mock.patch(
            "meetbot.processing.subprocess.run", side_effect=fake_ffmpeg
        ) as ffmpeg:
            result = processing.process_record(record)
        return result, ffmpeg

    def test_happy_path_two_segments(self):
        self.visit(minutes_ago=50, ended_ago=40, captions=("اول",))
        self.visit(minutes_ago=30, ended_ago=10, captions=("دوم",))
        gemini = FakeGemini()
        record, ffmpeg = self.run_with(gemini, self.record())
        self.assertEqual(record.status, SessionRecord.Status.READY)
        self.assertEqual(record.transcript_source, "gemini")
        self.assertEqual(record.attempts, 1)
        self.assertEqual(record.error, "")
        self.assertIsNotNone(record.processed_at)
        self.assertIn("بخش 1", record.transcript)
        self.assertLess(record.transcript.index("بخش 1 جلسه"), record.transcript.index("بخش 2 جلسه"))
        self.assertEqual(record.transcript.count("── بخش"), 2)
        self.assertTrue(record.summary.startswith("موضوعات اصلی"))
        self.assertEqual(ffmpeg.call_count, 2)
        cmd = ffmpeg.call_args.args[0]
        self.assertEqual(cmd[1:3], ["-y", "-i"])
        self.assertEqual(cmd[4:-1], ["-ac", "1", "-c:a", "libopus", "-b:a", "24k"])
        self.assertTrue(cmd[-1].endswith("out.ogg"))
        # Key only in the header, never in a URL; uploaded files are deleted; ogg is uploaded.
        for call in gemini.calls:
            self.assertNotIn(KEY, call["url"])
            self.assertEqual(call["headers"]["x-goog-api-key"], KEY)
        self.assertEqual(sum(c["method"] == "DELETE" for c in gemini.calls), 2)
        starts = [c for c in gemini.calls if c["url"] == UPLOAD_START]
        self.assertEqual(starts[0]["headers"]["x-goog-upload-header-content-type"], "audio/ogg")
        self.assertIn("models/gemini-3.5-flash:generateContent", [c for c in gemini.calls if "generate" in c["url"]][0]["url"])
        self.assertEqual([c["timeout"] for c in gemini.calls if "generate" in c["url"]], [600, 600, 600])
        self.assertIn(300, [c["timeout"] for c in gemini.calls])

    def test_rate_limit_is_retried(self):
        self.visit()
        gemini = FakeGemini(fail={"transcribe": [429, 503]})
        record, _ = self.run_with(gemini, self.record())
        self.assertEqual(record.status, SessionRecord.Status.READY)
        self.assertEqual(record.transcript_source, "gemini")

    def test_gemini_error_fails_then_retry_succeeds(self):
        self.visit()
        gemini = FakeGemini(fail={"transcribe": [400]})
        record, _ = self.run_with(gemini, self.record())
        self.assertEqual(record.status, SessionRecord.Status.FAILED)
        self.assertEqual(record.attempts, 1)
        self.assertIn("400", record.error)
        self.assertNotIn(KEY, record.error)
        self.assertNotIn("secret body", record.error)
        record, _ = self.run_with(gemini, record)
        self.assertEqual(record.status, SessionRecord.Status.READY)
        self.assertEqual(record.attempts, 2)
        self.assertEqual(record.error, "")

    def test_summary_error_fails(self):
        self.visit()
        record, _ = self.run_with(FakeGemini(fail={"summary": [400]}), self.record())
        self.assertEqual(record.status, SessionRecord.Status.FAILED)

    def test_last_attempt_falls_back_to_captions(self):
        self.visit(captions=("زیرنویس آخر",))
        record = self.record(status=SessionRecord.Status.FAILED, attempts=2)
        record, _ = self.run_with(FakeGemini(fail={"transcribe": [400]}), record)
        self.assertEqual(record.status, SessionRecord.Status.READY)
        self.assertEqual(record.transcript_source, "captions")
        self.assertIn("سارا: زیرنویس آخر", record.transcript)

    def test_exhausted_record_is_not_claimed(self):
        self.visit()
        record = self.record(status=SessionRecord.Status.FAILED, attempts=3)
        self.assertIsNone(processing.process_record(record))

    def test_without_ffmpeg_uploads_webm(self):
        self.visit()
        gemini = FakeGemini()
        with mock.patch("meetbot.processing.shutil.which", lambda name: None):
            record, ffmpeg = self.run_with(gemini, self.record())
        self.assertEqual(record.status, SessionRecord.Status.READY)
        ffmpeg.assert_not_called()
        start = [c for c in gemini.calls if c["url"] == UPLOAD_START][0]
        self.assertEqual(start["headers"]["x-goog-upload-header-content-type"], "audio/webm")

    def test_claim_is_exclusive(self):
        record = self.record()
        stale = SessionRecord.objects.get(pk=record.pk)
        self.assertTrue(processing.claim(record))
        self.assertFalse(processing.claim(stale))
        self.assertEqual(SessionRecord.objects.get(pk=record.pk).attempts, 1)

    def test_reset_during_processing_is_not_overwritten(self):
        self.visit()
        record = self.record()

        def reset_midway(request, timeout=None):
            if request.get_method() == "DELETE":
                SessionRecord.objects.filter(pk=record.pk).update(status=SessionRecord.Status.PENDING)
            return gemini(request, timeout)

        gemini = FakeGemini()
        result, _ = self.run_with(reset_midway, record)
        self.assertEqual(result.status, SessionRecord.Status.PENDING)


@override_settings(GEMINI_API_KEY="")
class CaptionsFallbackTests(Fixtures, TestCase):
    def test_no_key_uses_captions_and_empty_summary(self):
        self.visit(minutes_ago=50, ended_ago=40, captions=("اول",))
        self.visit(minutes_ago=30, ended_ago=10, audio=False, captions=("دوم",))
        with mock.patch("meetbot.processing.urllib.request.urlopen") as urlopen, mock.patch(
            "meetbot.processing.subprocess.run"
        ) as run:
            record = processing.process_record(self.record())
        urlopen.assert_not_called()
        run.assert_not_called()
        self.assertEqual(record.status, SessionRecord.Status.READY)
        self.assertEqual(record.transcript_source, "captions")
        self.assertEqual(record.summary, "")
        self.assertLess(record.transcript.index("سارا: اول"), record.transcript.index("سارا: دوم"))

    def test_command_logs_without_text(self):
        self.visit(captions=("متن خصوصی",))
        record = self.record()
        out = StringIO()
        call_command("meetbot_process", stdout=out)
        self.assertIn(f"record {record.pk} READY", out.getvalue())
        self.assertNotIn("متن خصوصی", out.getvalue())


class DueRecordsTests(Fixtures, TestCase):
    def other_booking(self):
        start = timezone.now() - timedelta(hours=1)
        return Booking.objects.create(
            client=self.client_user, therapist=self.profile, starts_at=start, ends_at=start + timedelta(minutes=50),
            status=Booking.Status.CONFIRMED, price=Decimal("10"), currency="CAD",
            meet_url="https://meet.google.com/xyz-defg-hij",
        )

    def test_finished_booking_is_due(self):
        self.visit()
        record = self.record()
        self.assertEqual([r.pk for r in processing.due_records()], [record.pk])

    def test_active_visit_excludes_booking(self):
        self.visit()
        self.visit(status="RECORDING", audio=False, captions=())
        self.record()
        self.assertEqual(processing.due_records(), [])

    def test_recently_ended_visit_waits(self):
        self.visit(ended_ago=1)
        self.record()
        self.assertEqual(processing.due_records(), [])
        later = timezone.now() + timedelta(minutes=3)
        self.assertEqual(len(processing.due_records(later)), 1)

    def test_failed_retry_rules(self):
        self.visit()
        record = self.record(status=SessionRecord.Status.FAILED, attempts=1)
        self.assertEqual(processing.due_records(), [])  # too soon after failing
        self.assertEqual(len(processing.due_records(timezone.now() + timedelta(minutes=6))), 1)
        SessionRecord.objects.filter(pk=record.pk).update(attempts=3)
        self.assertEqual(processing.due_records(timezone.now() + timedelta(minutes=6)), [])

    def test_ready_record_not_due(self):
        self.visit()
        self.record(status=SessionRecord.Status.READY)
        self.assertEqual(processing.due_records(), [])

    def test_missing_record_is_created(self):
        self.visit(audio=False, captions=("سلام",))
        other = self.other_booking()
        self.visit(booking=other, status="DENIED", audio=False, captions=())  # nothing to process
        due = processing.due_records()
        self.assertEqual([r.booking_id for r in due], [self.booking.pk])
        self.assertEqual(due[0].status, SessionRecord.Status.PENDING)
        self.assertFalse(SessionRecord.objects.filter(booking=other).exists())

    def test_missing_record_not_created_while_active(self):
        self.visit()
        self.visit(status="RECORDING", audio=False, captions=())
        processing.due_records()
        self.assertFalse(SessionRecord.objects.exists())


@override_settings(GEMINI_API_KEY=KEY, GEMINI_MODEL="gemini-3.5-flash", MEETBOT_AUDIO_TRANSCRIPTION=False)
class CaptionsTranscriptDefaultTests(Fixtures, TestCase):
    """Default: the transcript is Meet's Persian captions; Gemini only writes the summary."""

    def test_captions_are_the_transcript_and_gemini_summarises(self):
        self.visit(captions=("سلام", "حالم خوب است"))
        with mock.patch("meetbot.processing.upload_file") as upload, mock.patch(
            "meetbot.processing.subprocess.run"
        ) as run, mock.patch("meetbot.processing.summarise", return_value="خلاصه") as summarise:
            record = processing.process_record(self.record())
        upload.assert_not_called()
        run.assert_not_called()
        summarise.assert_called_once()
        self.assertEqual(record.status, SessionRecord.Status.READY)
        self.assertEqual(record.transcript_source, "captions")
        self.assertIn("سارا: سلام", record.transcript)
        self.assertEqual(record.summary, "خلاصه")
