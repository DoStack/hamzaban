from datetime import date, datetime

from django.db import models
from django.utils import timezone
from django.utils.html import format_html

from therapy.calendar import format_jalali


def dual_date(value):
    if not value:
        return ""
    if isinstance(value, datetime):
        local = timezone.localtime(value) if timezone.is_aware(value) else value
        shown = f"{format_jalali(local)}، {local.strftime('%H:%M')}"
        tip = local.strftime("%Y-%m-%d %H:%M")
    elif isinstance(value, date):
        shown = format_jalali(value)
        tip = value.isoformat()
    else:
        return ""
    return format_html('<span title="{}">{}</span>', tip, shown)


def install_admin_dates():
    from django.contrib.admin import helpers as admin_helpers
    from django.contrib.admin import utils as admin_utils
    from django.contrib.admin.templatetags import admin_list
    from unfold import fields as unfold_fields
    from unfold import utils as unfold_utils
    from unfold.templatetags import unfold_list

    if getattr(unfold_utils, "_hamzaban_dates", False):
        return

    def wrap_field(original):
        def display_for_field(value, field, empty_value_display):
            if value not in (None, "") and isinstance(field, models.DateTimeField | models.DateField):
                return dual_date(value)
            return original(value, field, empty_value_display)

        return display_for_field

    def wrap_value(original):
        def display_for_value(value, empty_value_display, boolean=False):
            if isinstance(value, datetime | date):
                return dual_date(value)
            return original(value, empty_value_display, boolean)

        return display_for_value

    unfold_field = wrap_field(unfold_utils.display_for_field)
    unfold_value = wrap_value(unfold_utils.display_for_value)
    admin_field = wrap_field(admin_utils.display_for_field)
    admin_value = wrap_value(admin_utils.display_for_value)
    unfold_utils.display_for_field = unfold_list.display_for_field = unfold_fields.display_for_field = unfold_field
    unfold_utils.display_for_value = unfold_list.display_for_value = unfold_value
    admin_utils.display_for_field = admin_list.display_for_field = admin_helpers.display_for_field = admin_field
    admin_utils.display_for_value = admin_list.display_for_value = admin_value
    unfold_utils._hamzaban_dates = True
