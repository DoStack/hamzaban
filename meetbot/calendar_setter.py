"""The central Google account that creates every session event and Meet link.

OAuth and HTTP go through therapy.google_calendar so both calendar paths share one
token flow. The refresh token is stored only in CalendarSetter and never returned.
"""

from django.core import signing
from django.urls import reverse
from django.utils import timezone

from meetbot.models import CalendarSetter
from therapy import google_calendar

STATE_SALT = "meetbot-calendar-setter"


def configured():
    return google_calendar.configured()


def redirect_uri(request):
    return request.build_absolute_uri(reverse("meetbot_calendar_callback"))


def authorization_url(request):
    state = signing.dumps({"uid": request.user.pk}, salt=STATE_SALT)
    return google_calendar.oauth_url(redirect_uri(request), state)


def read_state(value, user_id):
    return google_calendar.read_state(value, user_id, salt=STATE_SALT)


def connect(code, redirect, user):
    """Store the setter account from an OAuth code. Returns the connected email."""
    existing = CalendarSetter.objects.filter(pk=1).first()
    email, refresh = google_calendar.exchange_code(code, redirect, existing.refresh_token if existing else "")
    CalendarSetter.objects.update_or_create(
        pk=1,
        defaults={
            "google_email": email,
            "refresh_token": refresh,
            "connected_at": timezone.now(),
            "connected_by": user if user and user.is_authenticated else None,
        },
    )
    return email
