"""Create session events on Hamyar's own Google Calendar through a small Apps Script.

Hamyar's Google account runs the script as a Web app ("Execute as: Me"). The site
POSTs JSON with a shared secret; the script creates the Calendar event with a Meet
link and the therapist and client as guests, so Hamyar is the organizer and joins
its own meeting without knocking. No Google Cloud project or OAuth client needed.
"""

import json
import secrets
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone

from meetbot.models import CalendarSetter
from therapy.google_calendar import GoogleCalendarError


class ScriptError(GoogleCalendarError):
    """Raised for every script failure; callers that handle calendar errors handle this too."""


SCRIPT_TEMPLATE = r"""// Hamyar calendar script for Hamzaban. Paste into script.google.com while signed in as Hamyar.
// Services (+) → add "Google Calendar API" (identifier: Calendar). Deploy → Web app,
// Execute as: Me, Who has access: Anyone. Then "Test script" in the Hamzaban admin pairs
// the site once: the script makes its own secret and hands it to the first caller only.
const CALENDAR_ID = 'primary';

function doGet() {
  return out_({ ok: true, service: 'hamyar-calendar' });
}

function doPost(e) {
  let body;
  try {
    body = JSON.parse(e.postData.contents);
  } catch (err) {
    return out_({ ok: false, error: 'bad json' });
  }
  const props = PropertiesService.getScriptProperties();
  if (body && body.action === 'pair') {
    if (props.getProperty('HAMYAR_SECRET')) return out_({ ok: false, error: 'already paired' });
    const secret = Utilities.getUuid() + Utilities.getUuid();
    props.setProperty('HAMYAR_SECRET', secret);
    return out_({ ok: true, secret: secret, email: Session.getEffectiveUser().getEmail() });
  }
  const stored = props.getProperty('HAMYAR_SECRET');
  if (!body || !stored || body.secret !== stored) return out_({ ok: false, error: 'unauthorized' });
  try {
    if (body.action === 'ping') return out_({ ok: true, email: Session.getEffectiveUser().getEmail() });
    if (body.action === 'create') return out_(create_(body));
    if (body.action === 'delete') {
      try {
        Calendar.Events.remove(CALENDAR_ID, body.event_id, { sendUpdates: 'all' });
      } catch (err) {
        if (String(err).indexOf('410') < 0 && String(err).indexOf('404') < 0) throw err;
      }
      return out_({ ok: true });
    }
    return out_({ ok: false, error: 'unknown action' });
  } catch (err) {
    return out_({ ok: false, error: String((err && err.message) || err).slice(0, 300) });
  }
}

function create_(b) {
  const event = {
    summary: b.title,
    description: b.description || '',
    start: { dateTime: b.start, timeZone: b.timezone },
    end: { dateTime: b.end, timeZone: b.timezone },
    attendees: (b.guests || []).map(function (email) { return { email: email }; }),
    guestsCanInviteOthers: false,
    guestsCanModify: false,
    transparency: 'transparent',
    conferenceData: {
      createRequest: {
        requestId: b.request_id || Utilities.getUuid(),
        conferenceSolutionKey: { type: 'hangoutsMeet' },
      },
    },
  };
  let created = Calendar.Events.insert(event, CALENDAR_ID, { conferenceDataVersion: 1, sendUpdates: 'all' });
  for (let i = 0; i < 5 && !meet_(created); i++) {
    Utilities.sleep(1500);
    created = Calendar.Events.get(CALENDAR_ID, created.id);
  }
  return {
    ok: true,
    event_id: created.id,
    meet_url: meet_(created),
    html_link: created.htmlLink,
    organizer: created.organizer ? created.organizer.email : '',
  };
}

function meet_(ev) {
  if (ev.hangoutLink) return ev.hangoutLink;
  const points = (ev.conferenceData && ev.conferenceData.entryPoints) || [];
  for (let i = 0; i < points.length; i++) if (points[i].entryPointType === 'video') return points[i].uri;
  return '';
}

function out_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
"""


def script_code(setter=None):
    """The script source. It holds no secret: the script makes its own when the site pairs."""
    return SCRIPT_TEMPLATE


def pair(setter):
    """First contact: the script creates its secret and returns it once; store it."""
    body = json.dumps({"action": "pair"}).encode()
    request = urllib.request.Request(setter.script_url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, json.JSONDecodeError) as error:
        raise ScriptError("جفت شدن با اسکریپت همیار انجام نشد؛ نشانی /exec و دسترسی Anyone را بررسی کنید.") from error
    if not data.get("ok") or not data.get("secret"):
        raise ScriptError(
            "اسکریپت پیش‌تر با سایت دیگری جفت شده است. در Project Settings اسکریپت، ویژگی HAMYAR_SECRET را پاک کنید."
            if data.get("error") == "already paired" else f"اسکریپت همیار خطا داد: {data.get('error') or 'نامشخص'}"
        )
    setter.script_secret = data["secret"]
    setter.google_email = (data.get("email") or "").lower()
    setter.save(update_fields=["script_secret", "google_email"])
    return setter.google_email


def call(setter, action, payload=None, timeout=60):
    body = json.dumps({"secret": setter.script_secret, "action": action, **(payload or {})}).encode()
    request = urllib.request.Request(
        setter.script_url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        # Apps Script answers a POST with a 302 to googleusercontent.com; urllib follows it with GET.
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raise ScriptError(f"اسکریپت همیار پاسخ نداد (HTTP {error.code}).") from error
    except urllib.error.URLError as error:
        raise ScriptError("به اسکریپت همیار وصل نشدیم.") from error
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ScriptError("پاسخ اسکریپت همیار JSON نبود؛ نشانی /exec و دسترسی Anyone را بررسی کنید.") from error
    if not data.get("ok"):
        raise ScriptError(f"اسکریپت همیار خطا داد: {data.get('error') or 'نامشخص'}")
    return data


def ping(setter):
    if not setter.script_secret:
        pair(setter)
    data = call(setter, "ping")
    setter.google_email = (data.get("email") or "").lower()
    setter.script_checked_at = timezone.now()
    setter.save(update_fields=["google_email", "script_checked_at"])
    return setter.google_email


def guests_for(booking, organizer_email):
    profile = booking.therapist
    organizer = (organizer_email or "").strip().lower()
    hamyar = (getattr(settings, "MEETBOT_HAMYAR_EMAIL", "") or "").strip().lower()
    guests = []
    for value in (profile.google_email or profile.user.email, booking.client.email, hamyar):
        email = (value or "").strip().lower()
        if "@" in email and email != organizer and email not in guests and not email.endswith("@example.com"):
            guests.append(email)
    return guests


def publish(booking, setter):
    from therapy.google_calendar import event_copy

    profile = booking.therapist
    zone = ZoneInfo(profile.timezone)
    title, details = event_copy(booking)
    details += "\nهمیار (دستیار ضبط هم‌زبان) فقط وقتی جلسه را ضبط می‌کند که مراجع و درمانگر هر دو رضایت داده باشند."
    data = call(
        setter,
        "create",
        {
            "title": title,
            "description": details,
            "start": timezone.localtime(booking.starts_at, zone).isoformat(),
            "end": timezone.localtime(booking.ends_at, zone).isoformat(),
            "timezone": profile.timezone,
            "guests": guests_for(booking, setter.google_email),
            "request_id": f"hamzaban-{booking.pk}-{secrets.token_hex(4)}",
        },
        timeout=90,
    )
    if not data.get("event_id"):
        raise ScriptError("اسکریپت همیار رویداد را نساخت.")
    booking.google_event_id = data["event_id"]
    booking.meet_url = data.get("meet_url") or ""
    booking.calendar_owner = "script"
    booking.save(update_fields=["google_event_id", "meet_url", "calendar_owner"])
    return True


def drop(booking, setter):
    call(setter, "delete", {"event_id": booking.google_event_id})
    booking.google_event_id = ""
    booking.meet_url = ""
    booking.calendar_owner = ""
    booking.save(update_fields=["google_event_id", "meet_url", "calendar_owner"])
    return True


def script_setter():
    return CalendarSetter.script()
