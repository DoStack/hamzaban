from django.core.management.base import BaseCommand, CommandError

from meetbot.services import BotError, request_bot


class Command(BaseCommand):
    help = "Queue the recording bot for a Google Meet link (for testing and operations)."

    def add_arguments(self, parser):
        parser.add_argument("meet_url")
        parser.add_argument("--booking", type=int, default=None)
        parser.add_argument("--language", default="fa", choices=["fa", "en"])
        parser.add_argument("--name", default=None, help="Bot display name in the meeting")

    def handle(self, meet_url, booking=None, language="fa", name=None, **options):
        from therapy.models import Booking

        booking_obj = Booking.objects.filter(pk=booking).first() if booking else None
        if booking and not booking_obj:
            raise CommandError(f"Booking {booking} not found.")
        try:
            session = request_bot(meet_url, booking=booking_obj, language=language, bot_name=name)
        except BotError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f"Queued bot session #{session.pk} for {session.meet_url}"))
