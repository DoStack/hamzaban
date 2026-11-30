from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_GET

from meetbot import calendar_setter
from therapy.google_calendar import GoogleCalendarError


def _setter_admin():
    return redirect(reverse("admin:meetbot_calendarsetter_changelist"))


@staff_member_required
@require_GET
def calendar_connect(request):
    if not calendar_setter.configured():
        messages.error(request, "اتصال گوگل روی سرور تنظیم نشده است.")
        return _setter_admin()
    return redirect(calendar_setter.authorization_url(request))


@staff_member_required
@require_GET
def calendar_callback(request):
    if request.GET.get("error"):
        messages.error(request, "اتصال تقویم لغو شد.")
        return _setter_admin()
    try:
        calendar_setter.read_state(request.GET.get("state"), request.user.pk)
        email = calendar_setter.connect(request.GET.get("code", ""), calendar_setter.redirect_uri(request), request.user)
    except GoogleCalendarError as exc:
        messages.error(request, str(exc))
        return _setter_admin()
    messages.success(request, f"تقویم مرکزی وصل شد: {email}")
    return redirect(reverse("admin:meetbot_calendarsetter_change", args=[1]))
