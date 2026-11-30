"""Create demo therapist/client accounts and, optionally, a confirmed session for testing Hamyar.

Only for test sites. Passwords are random and written to a file (never printed).
"""

import secrets
from datetime import time, timedelta
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from clients.forms import THERAPIST_GROUP_NAME
from therapy.models import AvailabilityCell, Booking, TherapistProfile
from therapy.services import ensure_link, rebuild_slots


class Command(BaseCommand):
    help = "Seed demo accounts for Hamyar tests and optionally book a confirmed session soon."

    def add_arguments(self, parser):
        parser.add_argument("--therapist-email", default="mamad.bigdeli@gmail.com")
        parser.add_argument("--client-email", default="canadaadteam@gmail.com")
        parser.add_argument("--start-in", type=int, default=None, help="Book a confirmed session starting in N minutes")
        parser.add_argument("--duration", type=int, default=50)
        parser.add_argument("--no-consent", action="store_true", help="Leave recording consent off")
        parser.add_argument("--credentials", default="demo-credentials.txt", help="Where to write the demo passwords")
        parser.add_argument("--reset-passwords", action="store_true")

    def handle(self, *args, **options):
        therapist_user, therapist_pw = self._user("demo_therapist", "درمانگر", "نمونه", options["therapist_email"], options)
        client_user, client_pw = self._user("demo_client", "مراجع", "نمونه", options["client_email"], options)
        group, _ = Group.objects.get_or_create(name=THERAPIST_GROUP_NAME)
        therapist_user.groups.add(group)
        profile = self._profile(therapist_user, options["therapist_email"])
        ensure_link(profile, client_user)
        self._write_credentials(options["credentials"], therapist_pw, client_pw)
        self.stdout.write(f"therapist: demo_therapist <{therapist_user.email}> profile #{profile.pk} /therapists/{profile.slug}/")
        self.stdout.write(f"client: demo_client <{client_user.email}>")

        if options["start_in"] is not None:
            booking = self._booking(profile, client_user, options)
            self.stdout.write(self.style.SUCCESS(f"booking #{booking.pk} starts {booking.starts_at:%Y-%m-%d %H:%M %Z}"))
            self.stdout.write(f"calendar owner: {booking.calendar_owner or '-'}; meet: {booking.meet_url or '(none - setter not connected?)'}")

    def _user(self, username, first, last, email, options):
        user = User.objects.filter(username=username).first()
        password = None
        if user is None:
            password = secrets.token_urlsafe(12)
            user = User.objects.create_user(username=username, email=email, password=password, first_name=first, last_name=last)
        else:
            user.email = email
            user.first_name, user.last_name = first, last
            if options["reset_passwords"]:
                password = secrets.token_urlsafe(12)
                user.set_password(password)
            user.save()
        return user, password

    def _profile(self, user, google_email):
        profile = TherapistProfile.objects.filter(user=user).first()
        if profile is None:
            profile = TherapistProfile.objects.create(
                user=user,
                display_name="درمانگر نمونه (آزمایشی)",
                slug="demo-therapist",
                gender="female",
                languages=["فارسی", "English"],
                years_experience=8,
                license_type="psychology",
                license_number="DEMO-0001",
                license_country="کانادا",
                license_file=SimpleUploadedFile("demo-license.pdf", b"%PDF-1.4 demo", content_type="application/pdf"),
                specialties=["اضطراب", "مهاجرت"],
                approach="cbt",
                introduction="حساب آزمایشی برای تست همیار. اطلاعات واقعی نیست.",
                currency="CAD",
                session_price=80,
                timezone="America/Toronto",
                min_notice_hours=0,
                google_email=google_email,
            )
            for weekday in range(7):
                for hour in range(9, 22):
                    AvailabilityCell.objects.get_or_create(profile=profile, weekday=weekday, start=time(hour, 0))
        profile.google_email = google_email
        profile.status = TherapistProfile.Status.APPROVED
        profile.save()
        rebuild_slots(profile)
        return profile

    def _booking(self, profile, client, options):
        from meetbot.models import RecordingPolicy
        from therapy.services import _sync_calendar

        starts = timezone.now() + timedelta(minutes=options["start_in"])
        starts = starts.replace(second=0, microsecond=0)
        booking = Booking.objects.create(
            client=client,
            therapist=profile,
            starts_at=starts,
            ends_at=starts + timedelta(minutes=options["duration"]),
            status=Booking.Status.CONFIRMED,
            price=profile.session_price,
            currency=profile.currency,
            client_note="جلسهٔ آزمایشی همیار",
        )
        consent = not options["no_consent"]
        now = timezone.now()
        RecordingPolicy.objects.create(
            booking=booking,
            client_consent=consent,
            client_consent_at=now if consent else None,
            therapist_consent=consent,
            therapist_consent_at=now if consent else None,
        )
        _sync_calendar(booking.pk, True)
        booking.refresh_from_db()
        return booking

    def _write_credentials(self, path, therapist_pw, client_pw):
        if not therapist_pw and not client_pw:
            return
        target = Path(path)
        lines = [line for line in (target.read_text(encoding="utf-8").splitlines() if target.exists() else [])]
        keep = [line for line in lines if not (
            (therapist_pw and line.startswith("demo_therapist")) or (client_pw and line.startswith("demo_client"))
        )]
        if therapist_pw:
            keep.append(f"demo_therapist {therapist_pw}")
        if client_pw:
            keep.append(f"demo_client {client_pw}")
        target.write_text("\n".join(keep) + "\n", encoding="utf-8")
        try:
            target.chmod(0o600)
        except OSError:
            pass
        self.stdout.write(f"passwords written to {target.resolve()}")
        if not target.exists():
            raise CommandError("could not write credentials")
