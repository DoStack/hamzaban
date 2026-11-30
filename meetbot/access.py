"""Who may see a booking's recordings, transcript and summary."""

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from clinics.permissions import scope_ids
from therapy.models import ClientLink


def hamyar_staff(user):
    """Staff who may see every recording. Clinic admins never see recordings or transcripts."""
    return bool(user and user.is_authenticated and user.is_staff and scope_ids(user) is None)


def hamyar_admin_menu(request):
    """Unfold sidebar callback: show the Hamyar group to staff with meetbot access, never to clinic admins."""
    return hamyar_staff(request.user) and request.user.has_module_perms("meetbot")


def care_active(therapist_id, client_id):
    return ClientLink.objects.filter(therapist_id=therapist_id, client_id=client_id, ended_at__isnull=True).exists()


def can_view_records(user, booking, active_care=None):
    """Client: always. Therapist: own booking while the care link is active. Staff: yes.

    active_care: optional precomputed set of (therapist_id, client_id) pairs with an
    active link, so list endpoints avoid one query per booking.
    """
    if not user or not user.is_authenticated:
        return False
    if booking.client_id == user.pk or hamyar_staff(user):
        return True
    if booking.therapist.user_id != user.pk:
        return False
    if active_care is not None:
        return (booking.therapist_id, booking.client_id) in active_care
    return care_active(booking.therapist_id, booking.client_id)


def active_care_pairs(bookings):
    """(therapist_id, client_id) pairs with an active link among these bookings."""
    pairs = {(item.therapist_id, item.client_id) for item in bookings}
    if not pairs:
        return set()
    therapists = {pair[0] for pair in pairs}
    clients = {pair[1] for pair in pairs}
    rows = ClientLink.objects.filter(
        therapist_id__in=therapists, client_id__in=clients, ended_at__isnull=True
    ).values_list("therapist_id", "client_id")
    return {row for row in rows if row in pairs}


def visible_records(user, queryset):
    """Filter a SessionRecord queryset down to what this user may see."""
    if not user.is_authenticated:
        return queryset.none()
    if hamyar_staff(user):
        return queryset
    active = ClientLink.objects.filter(
        therapist_id=OuterRef("booking__therapist_id"),
        client_id=OuterRef("booking__client_id"),
        ended_at__isnull=True,
    )
    return queryset.annotate(care_open=Exists(active)).filter(
        Q(booking__client=user) | Q(booking__therapist__user=user, care_open=True)
    )


def end_care(link):
    """End the care relationship; the therapist loses access to its recordings."""
    if link.ended_at is None:
        link.ended_at = timezone.now()
        link.save(update_fields=["ended_at"])
    return link
