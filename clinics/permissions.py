from clinics.models import Clinic, ClinicMembership

CLINIC_ADMIN_GROUP = "Clinic Admin"
VIEW_PERMISSIONS = (
    ("clinics", "view_clinic"),
    ("therapy", "view_therapistprofile"),
    ("therapy", "view_booking"),
    ("therapy", "view_availabilitycell"),
    ("therapy", "view_availabilityclosure"),
    ("therapy", "view_slot"),
)


def scope_ids(user):
    """None means this user is not a clinic admin. An empty list means deny."""
    if not user.is_authenticated or user.is_superuser:
        return None
    if not user.groups.filter(name=CLINIC_ADMIN_GROUP).exists():
        return None
    return list(
        ClinicMembership.objects.filter(
            user=user,
            is_active=True,
            clinic__is_active=True,
            clinic__is_system=False,
            clinic__clinic_type=Clinic.Type.STANDARD,
        ).values_list("clinic_id", flat=True)
    )
