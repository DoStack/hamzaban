from django.core.management.base import BaseCommand

from constants.services import ensure_defaults


class Command(BaseCommand):
    help = "Create missing system configurations without changing existing values."

    def handle(self, *args, **options):
        created = ensure_defaults()
        if created:
            self.stdout.write("created: " + ", ".join(created))
        else:
            self.stdout.write("unchanged")
