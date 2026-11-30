import time

from django.core.management.base import BaseCommand

from meetbot.processing import run_once


class Command(BaseCommand):
    help = "Build transcripts and summaries for finished Hamyar visits (one pass, or --loop)."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--once", action="store_true", help="Run one pass and exit (default).")
        mode.add_argument("--loop", action="store_true", help="Keep running, one pass every --interval seconds.")
        parser.add_argument("--interval", type=int, default=30, help="Seconds between passes with --loop.")

    def handle(self, *args, once=False, loop=False, interval=30, **options):
        if not loop:
            self.run_pass()
            return
        interval = max(5, interval)
        self.stdout.write(f"meetbot_process: looping every {interval}s")
        try:
            while True:
                try:
                    self.run_pass()
                except Exception as error:  # keep the loop alive; details stay out of logs
                    self.stderr.write(f"meetbot_process: pass failed ({type(error).__name__})")
                time.sleep(interval)
        except KeyboardInterrupt:
            self.stdout.write("meetbot_process: stopped")

    def run_pass(self):
        # One line per record: id, status, seconds. Never transcript or summary text.
        def log(record, seconds):
            self.stdout.write(f"record {record.pk} {record.status} {seconds:.1f}s")

        return run_once(log=log)
