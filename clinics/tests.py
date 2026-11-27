from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from clinics.models import INDEPENDENT_SLUG, Clinic, ClinicMembership, ClinicTransfer
from clinics.permissions import CLINIC_ADMIN_GROUP
from clinics.services import TransferError, independent_clinic, transfer_therapist
from therapy.factories import make_client, make_profile
from therapy.models import AvailabilityCell, AvailabilityClosure, Booking, Slot
from therapy.services import book_slot, book_slots, book_weekly


def make_booking(profile, client, note="یادداشت خصوصی"):
    starts = timezone.now() + timedelta(days=5)
    return Booking.objects.create(
        client=client,
        therapist=profile,
        starts_at=starts,
        ends_at=starts + timedelta(minutes=30),
        status=Booking.Status.CONFIRMED,
        price=profile.session_price,
        currency=profile.currency,
        client_note=note,
        summary="خلاصه بالینی",
        meet_url="https://meet.example/secret",
    )


class ClinicTests(TestCase):
    def test_independent_clinic_is_created_and_protected(self):
        clinic = independent_clinic()
        self.assertEqual(clinic.slug, INDEPENDENT_SLUG)
        self.assertEqual(clinic.name, "درمانگران مستقل")
        self.assertTrue(clinic.is_system)
        with self.assertRaises(ProtectedError):
            clinic.delete()
        clinic.is_active = False
        with self.assertRaises(ValidationError):
            clinic.save()
        clinic.refresh_from_db()
        clinic.clinic_type = Clinic.Type.STANDARD
        with self.assertRaises(ValidationError):
            clinic.save()
        with self.assertRaises(ValidationError):
            Clinic.objects.create(
                name="دوم",
                slug="second-system",
                clinic_type=Clinic.Type.INDEPENDENT,
                is_system=True,
            )

    def test_new_therapist_lands_in_the_independent_clinic(self):
        profile = make_profile()
        self.assertEqual(profile.clinic.slug, INDEPENDENT_SLUG)
        standard = Clinic.objects.create(name="کلینیک الف", slug="aleph")
        profile.clinic = standard
        with self.assertRaises(ValidationError):
            profile.save()

    def test_membership_cannot_cover_independent_therapists(self):
        staff = get_user_model().objects.create_user(
            username="clinic-staff",
            password="Safe-pass-48",
            is_staff=True,
            email="clinic-staff@example.com",
        )
        with self.assertRaises(ValidationError):
            ClinicMembership.objects.create(clinic=independent_clinic(), user=staff)
        outsider = get_user_model().objects.create_user(username="outsider", password="Safe-pass-48")
        standard = Clinic.objects.create(name="کلینیک ب", slug="beh")
        with self.assertRaises(ValidationError):
            ClinicMembership.objects.create(clinic=standard, user=outsider)
        self.assertTrue(Group.objects.filter(name=CLINIC_ADMIN_GROUP).exists())


class ClinicAccessTests(TestCase):
    def setUp(self):
        self.left = Clinic.objects.create(name="کلینیک چپ", slug="left")
        self.right = Clinic.objects.create(name="کلینیک راست", slug="right")
        self.left_profile = make_profile(username="left-therapist", display_name="درمانگر چپ", status="APPROVED")
        self.right_profile = make_profile(username="right-therapist", display_name="درمانگر راست", status="APPROVED")
        root = get_user_model().objects.create_superuser(username="root", password="Safe-pass-48", email="root@example.com")
        transfer_therapist(self.left_profile, self.left, root)
        transfer_therapist(self.right_profile, self.right, root)
        self.left_profile.refresh_from_db()
        self.right_profile.refresh_from_db()
        self.client_user = make_client(username="visitor")
        self.left_booking = make_booking(self.left_profile, self.client_user, note="یادداشت چپ")
        self.right_booking = make_booking(self.right_profile, self.client_user, note="یادداشت راست")
        AvailabilityCell.objects.create(profile=self.left_profile, weekday=0, start="09:00")
        AvailabilityCell.objects.create(profile=self.right_profile, weekday=0, start="10:00")
        AvailabilityClosure.objects.create(profile=self.right_profile, date=timezone.localdate())
        Slot.objects.create(
            profile=self.right_profile,
            starts_at=timezone.now() + timedelta(days=9),
            ends_at=timezone.now() + timedelta(days=9, minutes=30),
        )
        self.admin = get_user_model().objects.create_user(
            username="clinic-admin",
            password="Safe-pass-48",
            is_staff=True,
            email="clinic-admin@example.com",
        )
        self.admin.groups.add(Group.objects.get(name=CLINIC_ADMIN_GROUP))
        self.membership = ClinicMembership.objects.create(clinic=self.left, user=self.admin)
        self.client.force_login(self.admin)

    def test_clinic_admin_sees_only_the_assigned_clinic(self):
        bookings = self.client.get(reverse("admin:therapy_booking_changelist"))
        self.assertContains(bookings, "درمانگر چپ")
        self.assertNotContains(bookings, "درمانگر راست")
        self.assertNotContains(bookings, "یادداشت چپ")
        therapists = self.client.get(reverse("admin:therapy_therapistprofile_changelist"))
        self.assertContains(therapists, "درمانگر چپ")
        self.assertNotContains(therapists, "درمانگر راست")
        cells = self.client.get(reverse("admin:therapy_availabilitycell_changelist"))
        self.assertContains(cells, "9:00")
        self.assertNotContains(cells, "10:00")
        closures = self.client.get(reverse("admin:therapy_availabilityclosure_changelist"))
        self.assertNotContains(closures, self.right_profile.display_name)
        slots = self.client.get(reverse("admin:therapy_slot_changelist"))
        self.assertNotContains(slots, "درمانگر راست")
        own = self.client.get(reverse("admin:therapy_booking_change", args=[self.left_booking.pk]))
        self.assertNotContains(own, "یادداشت چپ")
        self.assertNotContains(own, "meet.example")
        self.assertContains(own, "درمانگر چپ")
        hidden = self.client.get(reverse("admin:therapy_booking_change", args=[self.right_booking.pk]))
        self.assertEqual(hidden.status_code, 302)
        self.assertNotIn(str(self.right_booking.pk), hidden.url)
        self.assertEqual(self.client.post(reverse("admin:therapy_booking_change", args=[self.left_booking.pk]), {"status": "CANCELLED"}).status_code, 403)
        self.left_booking.refresh_from_db()
        self.assertEqual(self.left_booking.status, Booking.Status.CONFIRMED)
        found = self.client.get(reverse("admin:therapy_therapistprofile_changelist"), {"q": "راست"})
        self.assertNotContains(found, "درمانگر راست")
        history = self.client.get(reverse("admin:therapy_booking_history", args=[self.right_booking.pk]))
        self.assertNotEqual(history.status_code, 200)
        self.assertNotContains(history, "یادداشت راست", status_code=history.status_code)
        self.assertEqual(self.client.get(reverse("admin:auth_group_changelist")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:constants_systemconfig_changelist")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:affiliates_affiliatecommission_changelist")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin:clinics_clinicmembership_add")).status_code, 403)
        profile = self.client.get(reverse("admin:therapy_therapistprofile_change", args=[self.left_profile.pk]))
        self.assertContains(profile, "انتقال‌های کلینیک")
        self.assertContains(profile, "درمانگران مستقل")
        self.assertNotContains(own, "کمیسیون معرفی")

    def test_sidebar_shows_new_models_to_superusers_only(self):
        root = get_user_model().objects.get(username="root")
        self.client.force_login(root)
        page = self.client.get(reverse("admin:index"))
        for label in ("کلینیک‌ها", "عضویت‌ها", "انتقال‌ها", "کدهای معرفی", "معرفی‌ها", "کمیسیون‌ها", "تنظیم‌های سیستم"):
            self.assertContains(page, label)
        booking = self.client.get(reverse("admin:therapy_booking_change", args=[self.left_booking.pk]))
        self.assertContains(booking, "کمیسیون معرفی")
        self.client.force_login(self.admin)
        hidden = self.client.get(reverse("admin:index"))
        self.assertContains(hidden, "کلینیک‌ها")
        self.assertNotContains(hidden, "کمیسیون‌ها")
        self.assertNotContains(hidden, "تنظیم‌های سیستم")

    def test_inactive_membership_loses_access(self):
        self.membership.is_active = False
        self.membership.save()
        self.assertEqual(self.client.get(reverse("admin:therapy_booking_changelist")).status_code, 403)

    def test_superuser_can_filter_every_clinic(self):
        root = get_user_model().objects.get(username="root")
        self.client.force_login(root)
        page = self.client.get(reverse("admin:therapy_booking_changelist"), {"clinic": self.right.pk})
        names = [row.therapist.display_name for row in page.context["cl"].result_list]
        self.assertEqual(names, ["درمانگر راست"])


class BookingClinicTests(TestCase):
    def test_booking_paths_store_the_clinic_and_transfer_keeps_history(self):
        profile = make_profile(username="mover", display_name="درمانگر متحرک", status="APPROVED", with_hours=True)
        client = make_client(username="mover-client")
        slots = list(profile.slots.filter(status="OPEN", starts_at__gt=timezone.now() + timedelta(days=2)).order_by("starts_at"))
        self.assertGreaterEqual(len(slots), 4)
        single = book_slot(slots[0], client, profile.session_price, "single")
        batch = book_slots(slots[1:3], client, profile.session_price * 2, "batch")
        weekly = book_weekly(profile, slots[3], 2, client, profile.session_price * 2, "weekly", None, "", 2)
        self.assertEqual(single.clinic_id, profile.clinic_id)
        self.assertTrue(all(item.clinic_id == profile.clinic_id for item in batch))
        self.assertTrue(all(item.clinic_id == profile.clinic_id for item in weekly))
        destination = Clinic.objects.create(name="کلینیک مقصد", slug="destination")
        root = get_user_model().objects.create_superuser(username="mover-root", password="Safe-pass-48", email="mover-root@example.com")
        with self.assertRaises(PermissionError):
            transfer_therapist(profile, destination, client)
        with self.assertRaises(TransferError):
            transfer_therapist(profile, destination, root)
        transfer_therapist(profile, destination, root, resolve_future=True)
        single.refresh_from_db()
        profile.refresh_from_db()
        self.assertEqual(single.clinic.slug, INDEPENDENT_SLUG)
        self.assertEqual(profile.clinic_id, destination.pk)
        self.assertEqual(ClinicTransfer.objects.filter(therapist=profile, resolved_future=True).count(), 1)
        single.clinic = destination
        with self.assertRaises(ValidationError):
            single.save()
