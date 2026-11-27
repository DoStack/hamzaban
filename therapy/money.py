from decimal import Decimal, InvalidOperation

from django import forms
from django.db import models

MONEY_NAMES = {
    "amount",
    "price",
    "session_price",
    "credit_total",
    "debit_total",
    "commission_amount",
    "eligible_session_amount",
    "max_commission_usd_snapshot",
}

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def strip_money(value):
    if value is None or isinstance(value, Decimal):
        return value
    return str(value).translate(_DIGITS).replace(",", "").replace("٬", "").replace(" ", "").strip()


def comma_amount(value):
    number = Decimal(strip_money(value))
    if number == number.to_integral_value():
        return f"{number:,.0f}"
    return f"{number:,.2f}"


class MoneyInput(forms.TextInput):
    def format_value(self, value):
        if value in (None, ""):
            return ""
        try:
            return comma_amount(value)
        except (InvalidOperation, ValueError):
            return value

    def build_attrs(self, base_attrs, extra_attrs=None):
        attrs = super().build_attrs(base_attrs, extra_attrs)
        classes = attrs.get("class", "").split()
        if "money-input" not in classes:
            classes.append("money-input")
        attrs["class"] = " ".join(classes)
        attrs["inputmode"] = "decimal"
        attrs["dir"] = "ltr"
        return attrs


class MoneyFormField(forms.DecimalField):
    widget = MoneyInput

    def to_python(self, value):
        return super().to_python(strip_money(value))


def install_admin_money():
    if getattr(models.DecimalField, "_hamzaban_money", False):
        return
    original = models.DecimalField.formfield

    def formfield(self, **kwargs):
        if self.name in MONEY_NAMES:
            kwargs["form_class"] = MoneyFormField
            kwargs["widget"] = MoneyInput
        return original(self, **kwargs)

    models.DecimalField.formfield = formfield
    models.DecimalField._hamzaban_money = True

    from django.contrib.admin import helpers as admin_helpers
    from django.contrib.admin import utils as admin_utils
    from django.contrib.admin.templatetags import admin_list
    from unfold import fields as unfold_fields
    from unfold import utils as unfold_utils
    from unfold.templatetags import unfold_list

    from django.utils.html import format_html

    def wrap(display):
        def display_for_field(value, field, empty_value_display):
            if value not in (None, "") and isinstance(field, models.DecimalField) and field.name in MONEY_NAMES:
                return format_html('<span class="ltr">{}</span>', comma_amount(value))
            return display(value, field, empty_value_display)

        return display_for_field

    wrapped = wrap(unfold_utils.display_for_field)
    unfold_utils.display_for_field = unfold_list.display_for_field = unfold_fields.display_for_field = wrapped
    admin_utils.display_for_field = admin_list.display_for_field = admin_helpers.display_for_field = wrap(admin_utils.display_for_field)
