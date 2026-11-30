# Hamyar — session recording: plan and contract

Approved by Mohammad on 2026-11-28 ("تو کامل بساز از همه جوانب"). This file is the shared contract for everyone working on it.

> **Update 2026-11-29:** the calendar setter is now Hamyar itself. Events are created on Hamyar's own calendar through its Apps Script Web app (`meetbot/apps_script.py`, `Booking.calendar_owner="script"`), so Hamyar is the organizer and joins as host without knocking. The OAuth setter below stays as a fallback.

## Goal

When a client books a session with a therapist and it is confirmed:

1. A central **calendar setter** Google account (never joins calls) creates the Calendar event with a Meet link and invites the **therapist**, the **client**, and **Hamyar** (the recording bot's Google account, `MEETBOT_HAMYAR_EMAIL`).
2. Hamyar records only when **both** the client and the therapist have given recording consent. At session time it joins automatically (it is invited, so no knocking). Either side can remove it or invite it again from the Hamzaban panel, or by typing a command in the Meet chat.
3. After the call, the site builds a **transcript** (Gemini speech-to-text from the audio; Meet's Persian captions as fallback) and a **summary** in Persian.
4. Audio, transcript and summary show in the client's panel and the therapist's panel. The client always sees their own. The therapist sees them only for their own sessions with that client and only while the care relationship is active (`ClientLink.ended_at` is null). Another therapist never sees them.

## Data model (already in code — do not rename)

- `therapy.Booking.calendar_owner`: `""` | `"therapist"` | `"setter"` — whose calendar holds `google_event_id`.
- `therapy.ClientLink.ended_at`: null while the care relationship is active.
- `meetbot.CalendarSetter` (singleton pk=1): `google_email`, `refresh_token`, `connected_at`, `connected_by`. `CalendarSetter.current()` returns it or None.
- `meetbot.RecordingPolicy` (OneToOne booking, related_name `recording_policy`): `client_consent`, `client_consent_at`, `therapist_consent`, `therapist_consent_at`, `auto_dispatched_at`; property `both_agree`.
- `meetbot.SessionRecord` (OneToOne booking, related_name `session_record`): `status` PENDING/PROCESSING/READY/FAILED, `transcript`, `transcript_source` ("gemini"|"captions"|""), `summary`, `error`, `attempts`, `processed_at`.
- `meetbot.BotSession` (FK booking, related_name `bot_sessions`): one per Hamyar visit; has `audio`, `audio_seconds`, `captions` (CaptionLine), `events` (BotEvent).

## Settings (env)

`MEETBOT_TOKEN`, `MEETBOT_HAMYAR_EMAIL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GEMINI_API_KEY`, `GEMINI_MODEL` (default `gemini-3.5-flash`). Missing values disable the matching feature without errors.

## API contract (JSON, `{"ok": true, ...}` / `{"ok": false, "message": "..."}`)

### `recording` object

Added to every booking item returned by `GET /api/client/sessions/` (`bookings[]`), `GET /api/therapist/sessions/` (`upcoming[]`, `earlier[]`) and `GET /api/therapist/students/<id>/` (`sessions[]`):

```json
"recording": {
  "available": true,
  "client_consent": false,
  "therapist_consent": true,
  "my_consent": true,
  "bot": {"session_id": 12, "status": "RECORDING", "status_label": "در حال ضبط"},
  "can_invite": false,
  "can_remove": true,
  "visible": true,
  "record": {
    "id": 5, "status": "READY", "status_label": "آماده",
    "has_audio": true, "summary": "…", "transcript_ready": true,
    "url": "/api/meetbot/records/5/"
  }
}
```

- `available`: Hamyar is configured (token set) and the booking has a Meet link or will get one.
- `bot`: latest BotSession for this booking, or `null`.
- `can_invite`: booking CONFIRMED, has `meet_url`, both consents true, no active bot, now is between 15 min before start and the end.
- `can_remove`: there is an active bot.
- `visible`: the viewer may see recordings (client: always; therapist: own booking and active link). When `visible` is false, `record` is `null`.
- `record`: the SessionRecord, or `null` if none yet.

### Endpoints (login required; client or therapist of the booking; else 404)

| Method | Path | Body | Result |
|---|---|---|---|
| POST | `/api/meetbot/bookings/<id>/consent/` | `{"consent": true}` | `{ok, recording}` — sets the caller's side; turning it off while Hamyar is active asks Hamyar to leave |
| POST | `/api/meetbot/bookings/<id>/start/` | — | `{ok, session}`; 409 with a Persian message if consent missing or already active |
| POST | `/api/meetbot/bookings/<id>/stop/` | — | `{ok, stopped: [ids]}` |
| GET | `/api/meetbot/records/` | — | `{ok, records: [record summary + booking date/time + therapist/client names]}` visible to the caller |
| GET | `/api/meetbot/records/<id>/` | — | `{ok, record: {id, booking_id, therapist, client, date, time, status, status_label, summary, transcript, transcript_source, segments: [{id, status, status_label, admitted_at, ended_at, seconds, audio_url}], captions: "speaker: text\n…"}}` |
| GET | `/api/meetbot/sessions/<bot_session_id>/audio/` | — | audio/webm file (same access rule as the record) |
| POST | `/api/meetbot/care/end/` | client: `{"therapist": <profile id>}`; therapist: `{"client": <user id>}` | `{ok}` — sets `ClientLink.ended_at`; therapist loses access to recordings |

Booking APIs (`/api/book/...`) accept optional `recording_consent` (`"1"`/`true`) and store the client's consent.

Client booking items (`GET /api/client/sessions/` → `bookings[]`) also carry `therapist_id` (TherapistProfile id) and `care_active` (bool) so the client can end the care relationship. Therapist CRM (`GET /api/therapist/students/<id>/`) carries top-level `care_active`.

UI never needs new page routes: record details load inline from `/api/meetbot/records/<id>/` when the user expands a session.

### Worker side (Hamyar ↔ site)

Unchanged endpoints under `/api/meetbot/worker/…`. `claim` also runs `dispatch_due()`: for CONFIRMED bookings with a Meet link, both consents, `auto_dispatched_at` null and `starts_at - 2 min <= now < ends_at`, queue a BotSession and stamp `auto_dispatched_at`.

### Processing

`python manage.py meetbot_process [--loop]`: for each booking whose BotSessions are all finished (none active for 2 minutes) and that has a PENDING record (created when a BotSession ends with audio or captions): convert audio with ffmpeg, transcribe with Gemini (Persian, speaker labels), fall back to captions, summarise with Gemini, set READY or FAILED (retry up to 3 times). A new Hamyar visit after READY sets the record back to PENDING.

## UI (React `frontend/app.jsx`, rebuild `static/build/app.js` with `npm run build`)

- Client "جلسه‌های من": per booking a recording block — consent switch, Hamyar status chip, invite/remove buttons, and after the session: summary, transcript (collapsible), audio players.
- Reserve dialog: "ضبط جلسه با همیار را می‌پذیرم" checkbox → `recording_consent`.
- Therapist "جلسه‌ها" cards: same block. CRM page: each session shows its record (if visible) and an "end care" button.
- Admin: connect calendar setter page; SessionRecord and RecordingPolicy admin; Booking action "send Hamyar now".
- Status chips per AGENTS.md colors, both themes, RTL, mobile first.

## Not in scope now

Client-to-new-therapist sharing of old records; Persian STT other than Gemini; payments; production deploy (test site runs on the experiments VM).
