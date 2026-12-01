"""Unit tests for the Hamyar worker's pure helpers (no browser, no database)."""

import importlib.util
from pathlib import Path

from django.test import SimpleTestCase


def load_worker():
    path = Path(__file__).resolve().parent / "worker" / "bot.py"
    spec = importlib.util.spec_from_file_location("meetbot_worker_bot_pure", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bot = load_worker()


class NormalizeTests(SimpleTestCase):
    def test_arabic_letters_become_persian(self):
        self.assertEqual(bot.normalize_fa("هميار كمك"), "همیار کمک")

    def test_removes_zwnj_tatweel_and_diacritics(self):
        self.assertEqual(bot.normalize_fa("می‌شود"), "میشود")
        self.assertEqual(bot.normalize_fa("همـــیار"), "همیار")
        self.assertEqual(bot.normalize_fa("هَمِیار"), "همیار")

    def test_collapses_spaces_and_lowercases_latin(self):
        self.assertEqual(bot.normalize_fa("  Hamyar \t  برو  بیرون \n"), "hamyar برو بیرون")


class CommandTests(SimpleTestCase):
    def test_plain_commands(self):
        self.assertEqual(bot.parse_command("همیار برو بیرون"), "leave")
        self.assertEqual(bot.parse_command("همیار خروج"), "leave")
        self.assertEqual(bot.parse_command("همیار وضعیت"), "status")
        self.assertEqual(bot.parse_command("همیار راهنما"), "help")

    def test_arabic_letters_zwnj_spaces_and_punctuation(self):
        self.assertEqual(bot.parse_command("هميار برو بيرون"), "leave")
        self.assertEqual(bot.parse_command("  همیار    برو   بیرون  "), "leave")
        self.assertEqual(bot.parse_command("همیار‌برو بیرون!"), "leave")
        self.assertEqual(bot.parse_command("همیار، وضعیت؟"), "status")
        self.assertEqual(bot.parse_command("«همیار راهنما»"), "help")
        self.assertEqual(bot.parse_command("همـیار خروج."), "leave")

    def test_other_text_containing_the_words_is_ignored(self):
        for text in (
            "لطفاً همیار برو بیرون رو ننویسید",
            "همیار برو بیرون و برگرد",
            "گفتم همیار وضعیت",
            "همیار",
            "برو بیرون",
            "",
            None,
            bot.GREETING,
        ):
            self.assertIsNone(bot.parse_command(text), text)

    def test_status_reply_uses_persian_digits(self):
        self.assertIn("۱۲ دقیقه", bot.status_reply(12 * 60 + 30))
        self.assertIn("کمتر از یک دقیقه", bot.status_reply(20))


class ChatParsingTests(SimpleTestCase):
    LINES = [
        "In-call messages",
        "Messages can only be seen by people in the call",
        "You",
        "10:32 AM",
        bot.GREETING,
        "Sara",
        "10:33 AM",
        "سلام",
        "همیار وضعیت",
    ]

    def test_headers_split_senders(self):
        messages = bot.parse_chat_lines(self.LINES)
        self.assertEqual(messages[0]["sender"], "")
        self.assertEqual([(m["sender"], m["text"]) for m in messages[2:]], [("You", bot.GREETING), ("Sara", "سلام"), ("Sara", "همیار وضعیت")])

    def test_watcher_skips_old_and_own_messages(self):
        now = [0.0]
        watcher = bot.ChatWatcher(own_names=("Hamyar",), clock=lambda: now[0])
        watcher.sent(bot.GREETING)
        self.assertEqual(watcher.feed(self.LINES), [])  # settling: all old
        now[0] = 10
        self.assertEqual(watcher.feed(self.LINES), [])  # nothing new
        lines = self.LINES + ["همیار برو بیرون", "You", "10:34 AM", "همیار راهنما", "Hamyar (You)", "10:34 AM", "همیار خروج"]
        fresh = watcher.feed(lines)
        self.assertEqual([(m["sender"], m["text"]) for m in fresh], [("Sara", "همیار برو بیرون")])

    def test_same_text_twice_counts_twice(self):
        now = [0.0]
        watcher = bot.ChatWatcher(clock=lambda: now[0])
        watcher.feed(["Sara", "10:33 AM"])
        now[0] = 10
        first = watcher.feed(["Sara", "10:33 AM", "همیار وضعیت"])
        second = watcher.feed(["Sara", "10:33 AM", "همیار وضعیت", "همیار وضعیت"])
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)

    def test_own_text_ignored_without_header(self):
        now = [0.0]
        watcher = bot.ChatWatcher(clock=lambda: now[0])
        watcher.feed([])
        now[0] = 10
        watcher.sent(bot.GOODBYE)
        self.assertEqual(watcher.feed([bot.GOODBYE]), [])


class ParticipantCountTests(SimpleTestCase):
    def test_labels(self):
        cases = {
            "People 2": 2,
            "2 people": 2,
            "People people 3": 3,
            "Show everyone (4)": 4,
            "Participants: 1": 1,
            "People ۲": 2,
            "People": None,
            "Add people": None,
            "Chat with everyone": None,
            "": None,
            None: None,
        }
        for label, expected in cases.items():
            self.assertEqual(bot.parse_participant_count(label), expected, label)


class AloneTimerTests(SimpleTestCase):
    def make(self, timeout=300, first=900):
        now = [0.0]
        timer = bot.AloneTimer(timeout, first_timeout=first, clock=lambda: now[0])
        return timer, now

    def test_leaves_after_everyone_left(self):
        timer, now = self.make()
        self.assertFalse(timer.update(2))
        now[0] = 10
        self.assertFalse(timer.update(1))  # alone from t=10
        now[0] = 309
        self.assertFalse(timer.update(1))
        now[0] = 310
        self.assertTrue(timer.update(1))
        self.assertEqual(timer.reason, "everyone left")

    def test_someone_returning_resets(self):
        timer, now = self.make()
        timer.update(2)
        timer.update(1)
        now[0] = 200
        self.assertFalse(timer.update(2))
        now[0] = 250
        self.assertFalse(timer.update(1))
        now[0] = 500
        self.assertFalse(timer.update(1))
        now[0] = 550
        self.assertTrue(timer.update(1))

    def test_unknown_count_never_leaves(self):
        timer, now = self.make()
        timer.update(2)
        timer.update(1)
        now[0] = 1000
        self.assertFalse(timer.update(None))
        now[0] = 1001
        self.assertFalse(timer.update(1))  # starts again

    def test_waits_longer_when_nobody_joined_yet(self):
        timer, now = self.make()
        self.assertFalse(timer.update(1))
        now[0] = 600
        self.assertFalse(timer.update(1))
        now[0] = 900
        self.assertTrue(timer.update(1))
        self.assertEqual(timer.reason, "nobody else joined the call")

    def test_zero_turns_it_off(self):
        timer, now = self.make(timeout=0, first=0)
        timer.update(2)
        timer.update(1)
        now[0] = 10**6
        self.assertFalse(timer.update(1))


class CaptionLanguageTests(SimpleTestCase):
    def test_already_set(self):
        self.assertTrue(bot.language_is_set("Persian (Iran)\nBETA", "fa-IR"))
        self.assertTrue(bot.language_is_set("fa-IR", "fa-IR"))
        self.assertFalse(bot.language_is_set("English (United States)", "fa-IR"))
        self.assertTrue(bot.language_is_set("English (United States)", "en-US"))
        self.assertFalse(bot.language_is_set("", "fa-IR"))
