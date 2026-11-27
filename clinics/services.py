from django.contrib.auth.models import Group, Permission
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from clinics.models import INDEPENDENT_SLUG, Clinic, ClinicTransfer
from clinics.permissions import CLINIC_ADMIN_GROUP, VIEW_PERMISSIONS


class TransferError(Exception):
    pass


def independent_clinic():
    clinic = Clinic.objects.filter(slug=INDEPENDENT_SLUG).first()
    if clinic:
        return clinic
    return Clinic.objects.create(
        name="درمانگران مستقل",
        slug=INDEPENDENT_SLUG,
        description="Independent Practitioners",
        clinic_type=Clinic.Type.INDEPENDENT,
        is_system=True,
        is_active=True,
    )


def ensure_clinic_admin_group():
    group, _created = Group.objects.get_or_create(name=CLINIC_ADMIN_GROUP)
    permissions = []
    for app_label, codename in VIEW_PERMISSIONS:
        permission = Permission.objects.filter(content_type__app_label=app_label, codename=codename).first()
        if permission:
            permissions.append(permission)
    if permissions:
        group.permissions.add(*permissions)
    return group


def assign_default_clinic(profile):
    if profile.clinic_id:
        return False
    profile.clinic = independent_clinic()
    return True


def guard_clinic_change(profile):
    if getattr(profile, "_clinic_transfer_ok", False):
        return
    if not profile.pk:
        if profile.clinic_id and profile.clinic.slug != INDEPENDENT_SLUG:
            raise ValidationError("درمانگر جدید فقط در درمانگران مستقل ساخته می‌شود.")
        return
    previous = profile.__class__.objects.filter(pk=profile.pk).values_list("clinic_id", flat=True).first()
    if previous and previous != profile.clinic_id:
        raise ValidationError("انتقال کلینیک فقط از مسیر انتقال انجام می‌شود.")


def transfer_therapist(profile, clinic, actor, resolve_future=False):
    if actor is None or not actor.is_superuser:
        raise PermissionError("فقط مدیر ارشد می‌تواند درمانگر را منتقل کند.")
    if not clinic.is_active:
        raise TransferError("کلینیک مقصد فعال نیست.")
    if profile.clinic_id == clinic.pk:
        return profile
    from therapy.models import Booking

    future = profile.bookings.filter(
        status__in=[Booking.Status.AWAITING, Booking.Status.CONFIRMED],
        starts_at__gte=timezone.now(),
    )
    if future.exists() and not resolve_future:
        raise TransferError("این درمانگر رزرو فعال آینده دارد. بدون تأیید صریح منتقل نمی‌شود.")
    with transaction.atomic():
        ClinicTransfer.objects.create(
            therapist=profile,
            from_clinic_id=profile.clinic_id,
            to_clinic=clinic,
            actor=actor,
            resolved_future=bool(future.exists() and resolve_future),
        )
        profile.clinic = clinic
        profile._clinic_transfer_ok = True
        profile.save(update_fields=["clinic"])
    return profile
