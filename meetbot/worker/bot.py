"""Avina Google Meet recording bot (worker).

Runs apart from the Django site. It polls the site for queued visits, opens the
Meet link in Chrome, waits until a host admits it, records the call audio,
reads Meet's live captions, and sends everything back to the site. It leaves
when someone asks for it in Avina, when it is removed in Meet, or when the
call ends.

Needs only Python 3.12+ and Playwright (`pip install playwright`).

Environment:
  HAMZABAN_URL      base URL of the site, e.g. http://127.0.0.1:8000
  MEETBOT_TOKEN     shared secret; must match the site's MEETBOT_TOKEN
  BOT_PROFILE_DIR   optional Chrome profile folder of a signed-in Google account
                    (see `python bot.py login`). Without it the bot joins as a
                    signed-out guest, which Google currently refuses for
                    automated browsers.
  CHROME_CHANNEL    Playwright browser channel (default "chrome")
  HEADLESS          1 to hide the browser window (default 0)
  LOBBY_TIMEOUT     seconds to wait for admission (default 900)
  MAX_MINUTES       hard stop for one visit (default 150)
  ALONE_TIMEOUT     leave after this many seconds alone in the call once others
                    have left (default 300; 0 turns it off). If nobody else
                    shows up at all, the bot waits LOBBY_TIMEOUT instead.
  WORK_DIR          where audio and screenshots are kept (default ./meetbot-data)

Usage:
  python bot.py run [--once]     poll the site and handle visits
  python bot.py login            open Chrome with BOT_PROFILE_DIR to sign in once
"""

import argparse
import base64
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = os.environ.get("HAMZABAN_URL", "http://127.0.0.1:8000").rstrip("/")
TOKEN = os.environ.get("MEETBOT_TOKEN", "")
PROFILE = os.environ.get("BOT_PROFILE_DIR", "")
CHANNEL = os.environ.get("CHROME_CHANNEL", "chrome")
HEADLESS = os.environ.get("HEADLESS", "0") == "1"
LOBBY_TIMEOUT = int(os.environ.get("LOBBY_TIMEOUT", "900"))
MAX_SECONDS = int(os.environ.get("MAX_MINUTES", "150")) * 60
ALONE_TIMEOUT = int(os.environ.get("ALONE_TIMEOUT", "300"))
WORK_DIR = Path(os.environ.get("WORK_DIR", "meetbot-data")).resolve()
WORKER_NAME = os.environ.get("WORKER_NAME", socket.gethostname())

BLOCKED_TEXT = ("You can't join this video call",)
DENIED_TEXT = (
    "Someone in the call denied your request",
    "denied your request to join",
    "No one responded to your request",
    "You can't join this call",
)
REMOVED_TEXT = ("You've been removed from the meeting", "removed you from the meeting", "You have been removed")
ENDED_TEXT = ("You left the meeting", "The call has ended", "This call has ended", "Return to home screen", "Rejoin")
LOBBY_TEXT = ("Asking to be let in", "Asking to join", "someone lets you in", "host brings you into the call", "Please wait")


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


# --- Site API --------------------------------------------------------------


def api(path, payload=None, *, files=None):
    url = f"{SITE}/api/meetbot/{path}"
    # Cloudflare in front of avinatalk.com rejects urllib's default "Python-urllib"
    # agent (error 1010), so the worker names itself.
    headers = {"Authorization": f"Bearer {TOKEN}", "User-Agent": "AvinaHamyarWorker/1.0 (+https://avinatalk.com)"}
    if files:
        boundary = uuid.uuid4().hex
        body = bytearray()
        for key, value in (payload or {}).items():
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
        for key, (filename, data, ctype) in files.items():
            body += (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"; filename="{filename}"\r\n'
                f"Content-Type: {ctype}\r\n\r\n"
            ).encode()
            body += data + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        data = bytes(body)
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    else:
        data = json.dumps(payload or {}).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")[:300]
        log("API error", error.code, path, detail)
        return {"ok": False, "status_code": error.code, "message": detail}
    except urllib.error.URLError as error:
        log("API unreachable", path, error.reason)
        return {"ok": False, "message": str(error.reason)}


class Visit:
    """Reports to the site for one bot session and remembers the stop flag."""

    def __init__(self, job):
        self.job = job
        self.id = job["id"]
        self.status = "JOINING"
        self.stop = bool(job.get("stop_requested"))

    def report(self, status=None, detail=""):
        result = api(f"worker/sessions/{self.id}/status/", {"status": status or "", "detail": detail})
        if result.get("ok"):
            if status:
                self.status = status
            self.stop = self.stop or bool(result.get("stop"))
        return result

    def captions(self, lines):
        if not lines:
            return
        result = api(f"worker/sessions/{self.id}/captions/", {"lines": lines})
        self.stop = self.stop or bool(result.get("stop"))

    def upload(self, path, seconds):
        data = path.read_bytes()
        if not data:
            return
        result = api(
            f"worker/sessions/{self.id}/audio/",
            {"seconds": seconds},
            files={"audio": (path.name, data, "audio/webm")},
        )
        log("audio upload", "ok" if result.get("ok") else result)


# --- Meet page helpers -----------------------------------------------------


def page_text(page):
    try:
        return page.evaluate("document.body ? document.body.innerText : ''") or ""
    except Exception:
        return ""


def has_any(text, needles):
    return any(needle.lower() in text.lower() for needle in needles)


def click_first(page, selectors, timeout=1500):
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.count() and locator.is_visible():
                locator.click(timeout=timeout)
                return selector
        except Exception:
            continue
    return None


def in_call(page):
    """In the call proper: the Leave button shows, and the lobby's waiting text does not.

    The lobby screen also has a Leave button, so the button alone is not enough.
    Chat and caption text are left out, so "please wait" typed or spoken in the
    call does not look like the lobby.
    """
    try:
        if page.locator('button[aria-label*="Leave call" i]').count() == 0:
            return False
    except Exception:
        return False
    try:
        text = page.evaluate(
            "window.__hzChat ? window.__hzChat.callText() : (document.body ? document.body.innerText : '')"
        ) or ""
    except Exception:
        text = page_text(page)
    return not has_any(text, LOBBY_TEXT)


def prepare_and_ask(page, name):
    """On the pre-join screen: no mic or camera, set the name, ask to join."""
    if not click_first(page, ['button:has-text("Continue without microphone")', 'text="Continue without microphone and camera"']):
        # Signed-in accounts get a "Do you want people to hear you" dialog with only a close button.
        if page.locator('[role="dialog"]').count():
            if not click_first(page, ['[role="dialog"] button[aria-label="Close"]', '[role="dialog"] button[aria-label*="close" i]', '[role="dialog"] button[aria-label*="dismiss" i]']):
                page.keyboard.press("Escape")
    time.sleep(1)
    try:
        field = page.locator('input[aria-label="Your name"], input[placeholder="Your name"], input[type="text"]').first
        if field.count() and field.is_visible() and field.is_editable():
            field.fill(name)
    except Exception:
        pass
    for label in ("Turn off microphone", "Turn off camera"):
        click_first(page, [f'[role="button"][aria-label*="{label}" i]', f'button[aria-label*="{label}" i]'])
    return click_first(page, ['button:has-text("Ask to join")', 'button:has-text("Join now")', 'button:has-text("Join anyway")'], timeout=5000)


def turn_on_captions(page):
    if click_first(page, ['button[aria-label*="Turn on captions" i]']):
        return True
    try:
        page.keyboard.press("c")
        return True
    except Exception:
        return False


# Meet's "Meeting language" listbox options carry a locale in data-value (checked 2026-11-28).
LANGUAGE_CODES = {"fa": "fa-IR", "en": "en-US"}


# Words the combobox shows when a language is already selected (lowercase).
LANGUAGE_NAMES = {"fa-IR": ("persian", "fa-ir", "فارسی"), "en-US": ("english (united states)", "english (us)", "en-us")}


def language_is_set(shown, value):
    """True when the combobox text `shown` already names the locale `value`."""
    shown = (shown or "").lower()
    return any(name in shown for name in LANGUAGE_NAMES.get(value, (value.lower(),)))


def set_caption_language(page, code, budget=10.0):
    """Set Meet's "Meeting language" (the spoken language captions listen for).

    Reads the current value first and returns "<locale> (already set)" when it
    already matches. Tries twice; never spends more than `budget` seconds.
    """
    value = LANGUAGE_CODES.get(code)
    if not value:
        return None
    deadline = time.time() + budget

    def ms(cap):
        return int(max(200, min(cap, (deadline - time.time()) * 1000)))

    combo = page.locator('[role="combobox"][aria-label="Meeting language"], [role="combobox"]:has-text("Meeting language")').first
    result = None
    for attempt in range(2):
        if attempt:
            time.sleep(min(1.5, max(0, deadline - time.time() - 1)))
        if deadline - time.time() < 1:
            break
        try:
            if not combo.count():
                continue
            shown = " ".join(
                part or ""
                for part in (
                    combo.inner_text(timeout=ms(1500)),
                    combo.get_attribute("aria-valuetext", timeout=ms(1000)),
                    combo.get_attribute("data-value", timeout=ms(1000)),
                )
            )
            selected = page.locator(f'[role="option"][data-value="{value}"][aria-selected="true"]').count()
            if language_is_set(shown, value) or selected:
                return f"{value} (already set)"
            combo.click(timeout=ms(3000))
            time.sleep(1)
            option = page.locator(f'[role="listbox"][aria-label="Meeting language"] [role="option"][data-value="{value}"]').first
            if not option.count():
                option = page.locator(f'[role="option"][data-value="{value}"]').first
            option.click(timeout=ms(3000))
            time.sleep(1)
            # A confirmation dialog may follow ("Change meeting language?").
            if deadline - time.time() > 1:
                click_first(page, ['[role="dialog"] button:has-text("Change")', '[role="alertdialog"] button:has-text("Change")'], timeout=ms(1500))
            return value
        except Exception as error:
            result = f"failed: {type(error).__name__}"
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
    return result


def dump_controls(page, path):
    """Write visible control labels to a file, to adjust selectors after Meet changes its markup."""
    try:
        labels = page.evaluate(
            "[...document.querySelectorAll('button,[role=button],[role=combobox],[role=region],textarea,[role=textbox]')]"
            ".map(e => (e.getAttribute('role')||e.tagName)+' | '+(e.getAttribute('aria-label')||'')+' | '+(e.innerText||'').trim().slice(0,60))"
            ".filter(t => t.replace(/[ |]/g,'').length)"
        )
        Path(path).write_text("\n".join(labels), encoding="utf-8")
    except Exception as error:
        log("dump failed", error)


def leave(page):
    click_first(page, ['button[aria-label*="Leave call" i]'], timeout=3000)


# --- Meet chat -------------------------------------------------------------

CHAT_BUTTON = ['button[aria-label*="Chat with everyone" i]', '[role="button"][aria-label*="Chat with everyone" i]']
CHAT_INPUT = 'textarea[aria-label*="Send a message" i]'

GREETING = (
    "سلام، من همیار هستم، منشی ضبط جلسه. این جلسه فقط با رضایت درمانگر و مراجع ضبط می‌شود. "
    "برای بیرون کردن من بنویسید: همیار برو بیرون — راهنما: همیار راهنما"
)
GOODBYE = "خداحافظ، ضبط متوقف شد."
LEFT_NOTE = "همیار جلسه را ترک کرد."
HELP_TEXT = (
    "دستورهای همیار: «همیار برو بیرون» یا «همیار خروج»: ضبط را متوقف می‌کند و از جلسه بیرون می‌رود؛ "
    "«همیار وضعیت»: مدت ضبط تا این لحظه؛ «همیار راهنما»: همین راهنما."
)

_INVISIBLE = re.compile("[​‌‍‎‏؜⁦-⁩﻿ـ]")
_DIACRITICS = re.compile("[ً-ٰٟۖ-ۭ]")
_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ئ": "ی", "ك": "ک", "ھ": "ه", "ۀ": "ه", "ة": "ه"})
_PUNCTUATION = re.compile(r"[.,!?:;،؛؟«»\"'()\[\]{}…\-–—_@/\\*]+")
_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_TO_LATIN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_fa(text):
    """Normalise Persian text for comparing: Arabic letters to Persian, no ZWNJ,
    tatweel or diacritics, single spaces, lowercase Latin."""
    text = (text or "").translate(_LETTERS)
    text = _INVISIBLE.sub("", text)
    text = _DIACRITICS.sub("", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _command_key(text):
    return _PUNCTUATION.sub(" ", normalize_fa(text)).replace(" ", "")


COMMANDS = {
    _command_key("همیار برو بیرون"): "leave",
    _command_key("همیار خروج"): "leave",
    _command_key("همیار وضعیت"): "status",
    _command_key("همیار راهنما"): "help",
}


def parse_command(text):
    """"leave", "status", "help" or None. The whole message must be the command
    (punctuation and spacing aside), so a sentence that only mentions it is ignored."""
    return COMMANDS.get(_command_key(text))


def status_reply(seconds):
    minutes = int(seconds // 60)
    if minutes < 1:
        return "همیار در حال ضبط است؛ هنوز کمتر از یک دقیقه ضبط شده."
    return f"همیار در حال ضبط است؛ تا این لحظه {str(minutes).translate(_FA_DIGITS)} دقیقه ضبط شده."


_TIME_LINE = re.compile(r"^\d{1,2}:\d{2}(?:\s?[ap]\.?m\.?)?$", re.IGNORECASE)


def parse_chat_lines(lines):
    """Turn the chat panel's visible lines into [{"sender", "time", "text"}].

    Meet shows a header of two lines (sender, then a time like "10:32 AM") above
    one or more messages from that sender. Lines before the first header are kept
    with an empty sender, so commands still work if the header layout changes.
    """
    lines = [(line or "").strip() for line in lines or []]
    lines = [line for line in lines if line]
    messages, sender, at = [], "", ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if i + 1 < len(lines) and _TIME_LINE.match(lines[i + 1]) and not _TIME_LINE.match(line):
            sender, at = line, lines[i + 1]
            i += 2
            continue
        if not _TIME_LINE.match(line):
            messages.append({"sender": sender, "time": at, "text": line})
        i += 1
    return messages


class ChatWatcher:
    """Remembers which chat messages were already handled and drops the bot's own.

    Everything on screen during the first SETTLE seconds after the first read
    counts as old (with continuous chat on, earlier messages, even an old "leave"
    command from a previous visit, can load late).
    """

    SETTLE = 6.0

    def __init__(self, own_names=(), clock=time.time):
        self.clock = clock
        self.own_names = {normalize_fa(name) for name in (*own_names, "You") if name}
        self.own_texts = set()
        self.seen = set()
        self.started = None

    def sent(self, text):
        self.own_texts.add(normalize_fa(text))

    def is_own(self, message):
        sender = normalize_fa(message["sender"])
        if sender.endswith("(you)"):
            return True
        if sender and any(sender == name or sender.startswith(name + " ") or sender.startswith(name + "(") for name in self.own_names):
            return True
        return normalize_fa(message["text"]) in self.own_texts

    def feed(self, lines):
        """New messages from other people since the last call."""
        now = self.clock()
        if self.started is None:
            self.started = now
        fresh, counts = [], {}
        for message in parse_chat_lines(lines):
            base = (message["sender"], message["time"], message["text"])
            counts[base] = counts.get(base, 0) + 1
            key = (*base, counts[base])
            if key in self.seen:
                continue
            self.seen.add(key)
            fresh.append(message)
        if now - self.started < self.SETTLE:
            return []
        return [message for message in fresh if not self.is_own(message)]


_COUNT_PATTERNS = (
    re.compile(r"\b(?:people|participants?|show everyone|everyone)\b\D{0,20}?(\d+)", re.IGNORECASE),
    re.compile(r"(\d+)\s*(?:people|participants?|persons?)\b", re.IGNORECASE),
)


def parse_participant_count(label):
    """Participant count from a People button label ("People 2", "2 people"), or None."""
    label = (label or "").translate(_TO_LATIN_DIGITS)
    if re.search(r"chat with", label, re.IGNORECASE):
        return None
    for pattern in _COUNT_PATTERNS:
        match = pattern.search(label)
        if match:
            return int(match.group(1))
    return None


class AloneTimer:
    """Says when the bot has been the only one in the call for long enough.

    `timeout` applies once someone else has been seen; `first_timeout` while
    nobody else has joined yet. An unknown count (None) resets the timer, so the
    bot never leaves on a guess. A timeout of 0 or None turns that case off.
    """

    def __init__(self, timeout, first_timeout=None, clock=time.time):
        self.timeout = timeout
        self.first_timeout = first_timeout
        self.clock = clock
        self.since = None
        self.seen_others = False

    @property
    def reason(self):
        return "everyone left" if self.seen_others else "nobody else joined the call"

    def update(self, count):
        now = self.clock()
        if count is None:
            self.since = None
            return False
        if count > 1:
            self.seen_others = True
            self.since = None
            return False
        if self.since is None:
            self.since = now
        limit = self.timeout if self.seen_others else self.first_timeout
        return bool(limit) and limit > 0 and now - self.since >= limit


def chat_input(page):
    try:
        box = page.locator(CHAT_INPUT).first
        return box if box.count() and box.is_visible() else None
    except Exception:
        return None


def open_chat(page, wait=4.0):
    """Make sure the chat panel is open. Does not toggle it closed when already open."""
    if chat_input(page):
        return True
    if not click_first(page, CHAT_BUTTON):
        return False
    end = time.time() + wait
    while time.time() < end:
        if chat_input(page):
            return True
        time.sleep(0.3)
    return False


def send_chat(page, text):
    if not open_chat(page):
        return False
    box = chat_input(page)
    try:
        if not box or not box.is_enabled():
            return False
        box.fill(text, timeout=2000)
        box.press("Enter", timeout=2000)
        return True
    except Exception as error:
        log("chat send failed", type(error).__name__)
        return False


def read_chat(page):
    try:
        return page.evaluate("window.__hzChat ? window.__hzChat.lines() : null")
    except Exception:
        return None


def participant_count(page):
    try:
        labels = page.evaluate("window.__hzChat ? window.__hzChat.people() : []") or []
    except Exception:
        return None
    for label in labels:
        count = parse_participant_count(label)
        if count is not None:
            return count
    return None


class CaptionTracker:
    """Turns Meet's rolling caption blocks into finished lines, each said once.

    Meet keeps one growing block per speaker. We remember how much of that block
    was already saved and only save the part that came after it, once the
    speaker pauses (no change for PAUSE seconds) or the block disappears.
    """

    PAUSE = 3.0

    def __init__(self, clock=time.time):
        self.clock = clock
        self.saved = {}  # speaker -> block text already saved
        self.pending = {}  # speaker -> {"full", "new", "offset", "changed"}
        self.done = []

    def update(self, blocks, offset_ms):
        now = self.clock()
        current = {}
        for block in blocks or []:
            text = (block.get("text") or "").strip()
            if text:
                current[block.get("speaker", "")] = text
        for speaker, full in current.items():
            entry = self.pending.get(speaker)
            if entry and not full.startswith(entry["full"][: max(1, len(entry["full"]) // 2)]):
                self.finish(speaker)  # Meet replaced the block; keep what was said before
                self.saved[speaker] = ""
            saved = self.saved.get(speaker, "")
            if saved and full.startswith(saved):
                new = full[len(saved):].strip()
            else:
                if saved:  # a different block: Meet started a fresh caption for this speaker
                    self.saved[speaker] = ""
                new = full
            if not new:
                continue
            entry = self.pending.get(speaker)
            if entry is None:
                self.pending[speaker] = {"full": full, "new": new, "offset": offset_ms, "changed": now}
            elif full != entry["full"]:
                entry.update(full=full, new=new, changed=now)
        for speaker in list(self.pending):
            if speaker not in current or now - self.pending[speaker]["changed"] >= self.PAUSE:
                self.finish(speaker)

    def finish(self, speaker):
        entry = self.pending.pop(speaker, None)
        if entry and entry["new"]:
            self.done.append({"speaker": speaker, "text": entry["new"], "offset_ms": entry["offset"]})
            self.saved[speaker] = entry["full"]

    def flush(self, final=False):
        if final:
            for speaker in list(self.pending):
                self.finish(speaker)
        lines, self.done = self.done, []
        return lines


# --- One visit -------------------------------------------------------------


def run_visit(playwright, job):
    visit = Visit(job)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    audio_path = WORK_DIR / f"session-{visit.id}.webm"
    audio_path.write_bytes(b"")
    shot = WORK_DIR / f"session-{visit.id}"
    log(f"visit #{visit.id}: {job['meet_url']} ({'signed-in profile' if PROFILE else 'guest'})")

    args = [
        "--autoplay-policy=no-user-gesture-required",
        "--disable-notifications",
        "--auto-accept-this-tab-capture",
    ]
    if PROFILE:
        context = playwright.chromium.launch_persistent_context(
            PROFILE, channel=CHANNEL, headless=HEADLESS, args=args, locale="en-US"
        )
        browser = None
    else:
        browser = playwright.chromium.launch(channel=CHANNEL, headless=HEADLESS, args=args)
        context = browser.new_context(locale="en-US")

    chunks = {"bytes": 0}

    def on_chunk(_source, b64):
        data = base64.b64decode(b64)
        with audio_path.open("ab") as handle:
            handle.write(data)
        chunks["bytes"] += len(data)

    context.expose_binding("__hzChunk", on_chunk)
    context.add_init_script(path=str(HERE / "recorder.js"))
    context.add_init_script(path=str(HERE / "chat.js"))
    captions_js = (HERE / "captions.js").read_text(encoding="utf-8")
    page = context.pages[0] if context.pages else context.new_page()

    final_status, reason = "FAILED", ""
    recording_started = None
    try:
        page.goto(job["meet_url"], wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)
        text = page_text(page)
        if has_any(text, BLOCKED_TEXT):
            click_first(page, ['text="Continue without microphone and camera"'])
            time.sleep(1)
            page.screenshot(path=f"{shot}-blocked.png")
            final_status, reason = "BLOCKED", "Google showed: You can't join this video call"
            return
        asked = prepare_and_ask(page, job["bot_name"])
        visit.report(None, f"pre-join clicked: {asked}")
        page.screenshot(path=f"{shot}-asked.png")

        deadline = time.time() + LOBBY_TIMEOUT
        reported_wait = False
        while True:
            time.sleep(2)
            text = page_text(page)
            if in_call(page):
                break
            if has_any(text, BLOCKED_TEXT):
                page.screenshot(path=f"{shot}-blocked.png")
                final_status, reason = "BLOCKED", "Google showed: You can't join this video call"
                return
            if has_any(text, DENIED_TEXT):
                final_status, reason = "DENIED", "the host did not admit the bot"
                return
            if not reported_wait and has_any(text, LOBBY_TEXT):
                visit.report("WAITING", "asked to join, waiting in the lobby")
                reported_wait = True
            if not reported_wait and time.time() > deadline - LOBBY_TIMEOUT + 15:
                visit.report("WAITING", "waiting (lobby text not recognised)")
                reported_wait = True
            if not asked:
                asked = prepare_and_ask(page, job["bot_name"])
                if asked:
                    visit.report(None, f"pre-join clicked on retry: {asked}")
            if reported_wait:
                visit.report()
            if visit.stop:
                final_status, reason = "CANCELLED", "asked to leave before being admitted"
                return
            if time.time() > deadline:
                final_status, reason = "DENIED", f"not admitted within {LOBBY_TIMEOUT}s"
                return

        page.evaluate("window.__hz.start()")
        recording_started = time.time()
        # Tab capture needs a user activation; a real key press through Playwright gives one.
        try:
            page.keyboard.press("Shift")
            tab = page.evaluate(
                "Promise.race([window.__hz.startTab(), new Promise(r => setTimeout(() => r('tab capture timed out'), 8000))])"
            )
        except Exception as error:
            tab = f"tab capture failed: {type(error).__name__}: {str(error)[:120]}"
        log("tab capture:", tab)
        visit.report("RECORDING", f"admitted; recording started ({tab})")
        time.sleep(2)
        captions_on = turn_on_captions(page)
        time.sleep(2)
        language = set_caption_language(page, job.get("language", "fa"))
        visit.report(None, f"captions on: {captions_on}; language: {language or 'not set'}")
        dump_controls(page, f"{shot}-controls.txt")
        page.screenshot(path=f"{shot}-incall.png")
        caption_log = Path(f"{shot}-captions-raw.txt")

        # Chat: say who Hamyar is and how to send it away. Failure here never stops the recording.
        chat = ChatWatcher(own_names=(job.get("bot_name"), "Hamyar", "همیار"))
        chat_log = Path(f"{shot}-chat-raw.txt")
        chat_dumped = False

        def say(text):
            ok = send_chat(page, text)
            if ok:
                chat.sent(text)
            return ok

        def chat_unreachable(why):
            nonlocal chat_dumped
            if not chat_dumped:
                dump_controls(page, f"{shot}-chat-controls.txt")
                visit.report(None, f"chat: {why}; recording continues (controls saved)")
                chat_dumped = True

        chat.sent(GREETING)
        if say(GREETING):
            visit.report(None, "chat: greeting posted")
        else:
            chat_unreachable("could not post the greeting")

        alone = AloneTimer(ALONE_TIMEOUT, first_timeout=max(ALONE_TIMEOUT, LOBBY_TIMEOUT) if ALONE_TIMEOUT > 0 else 0)
        people = None
        last_chat = last_chat_open = last_people = time.time()
        last_chat_lines = None

        tracker = CaptionTracker()
        last_sent = time.time()
        last_health = time.time()
        while True:
            time.sleep(1.5)
            offset = int((time.time() - recording_started) * 1000)
            try:
                blocks = page.evaluate(captions_js)
            except Exception:
                blocks = None
            if blocks:
                with caption_log.open("a", encoding="utf-8") as handle:
                    handle.write(f"{offset}\t{json.dumps(blocks, ensure_ascii=False)}\n")
            tracker.update(blocks, offset)
            if time.time() - last_sent > 5:
                visit.captions(tracker.flush())
                visit.report()
                last_sent = time.time()
            if time.time() - last_health > 20:
                try:
                    health = page.evaluate("window.__hz.health()")
                    log("audio", health, f"{chunks['bytes']} bytes so far; people={people}")
                    visit.report(None, f"audio {json.dumps(health)} bytes={chunks['bytes']} people={people}")
                except Exception:
                    pass
                last_health = time.time()

            if time.time() - last_chat >= 2:
                last_chat = time.time()
                lines = read_chat(page)
                if lines is None:
                    if time.time() - last_chat_open > 30:
                        last_chat_open = time.time()
                        if not open_chat(page):
                            chat_unreachable("chat panel not found")
                else:
                    if lines != last_chat_lines:
                        last_chat_lines = lines
                        with chat_log.open("a", encoding="utf-8") as handle:
                            handle.write(f"{offset}\t{json.dumps(lines[-30:], ensure_ascii=False)}\n")
                    command = None
                    for message in chat.feed(lines):
                        kind = parse_command(message["text"])
                        if not kind:
                            continue
                        sender = message["sender"] or "unknown"
                        log("chat command", kind, "from", sender)
                        visit.report(None, f"chat command '{kind}' from {sender}: {message['text'][:80]}")
                        if kind == "help":
                            say(HELP_TEXT)
                        elif kind == "status":
                            say(status_reply(time.time() - recording_started))
                        elif kind == "leave":
                            say(GOODBYE)
                            command = sender
                            break
                    if command:
                        final_status, reason = "COMPLETED", f"left on chat command by {command}"
                        break

            if time.time() - last_people >= 5:
                last_people = time.time()
                count = participant_count(page)
                if count != people:
                    log("participants:", count)
                    people = count
                if alone.update(count):
                    final_status, reason = "COMPLETED", alone.reason
                    break

            if visit.stop:
                final_status, reason = "COMPLETED", "left on request from Avina"
                break
            if not in_call(page):
                text = page_text(page)
                if has_any(text, REMOVED_TEXT):
                    final_status, reason = "REMOVED", "removed from the meeting by a participant"
                elif has_any(text, ENDED_TEXT):
                    final_status, reason = "COMPLETED", "the call ended"
                else:
                    final_status, reason = "COMPLETED", "no longer in the call"
                page.screenshot(path=f"{shot}-left.png")
                break
            if time.time() - recording_started > MAX_SECONDS:
                final_status, reason = "COMPLETED", "reached the maximum visit length"
                break
        visit.captions(tracker.flush(final=True))
    except Exception as error:  # keep the site informed whatever happens
        if type(error).__name__ == "TargetClosedError" and recording_started:
            # The browser window or tab went away mid-call (closed by hand, or the call ended
            # and Meet closed the page). The recording so far is still uploaded below.
            final_status, reason = "COMPLETED", "Hamyar's browser window was closed"
        else:
            final_status, reason = "FAILED", f"{type(error).__name__}: {error}"[:250]
        try:
            page.screenshot(path=f"{shot}-error.png")
        except Exception:
            pass
    finally:
        seconds = 0
        if recording_started:
            still_in = final_status != "REMOVED" and in_call(page)
            if still_in:
                # Tell the room before going, whatever the reason (not after a removal).
                try:
                    if send_chat(page, LEFT_NOTE):
                        time.sleep(1)
                except Exception:
                    pass
            try:
                page.evaluate("window.__hz.stop()")
            except Exception:
                pass
            seconds = int(time.time() - recording_started)
            if still_in or (final_status == "COMPLETED" and visit.stop):
                leave(page)
        try:
            context.close()
            if browser:
                browser.close()
        except Exception:
            pass
        if recording_started and audio_path.stat().st_size:
            visit.upload(audio_path, seconds)
        visit.report(final_status, reason)
        log(f"visit #{visit.id} ended: {final_status} — {reason}; audio {chunks['bytes']} bytes")


# --- Entry points ----------------------------------------------------------


def run(once=False):
    from playwright.sync_api import sync_playwright

    if not TOKEN:
        sys.exit("Set MEETBOT_TOKEN.")
    log(f"worker {WORKER_NAME} polling {SITE}")
    with sync_playwright() as playwright:
        while True:
            result = api("worker/claim/", {"worker": WORKER_NAME})
            job = result.get("job")
            if job:
                run_visit(playwright, job)
                if once:
                    return
            elif once:
                log("no queued visit")
                return
            else:
                time.sleep(3)


def login():
    """Open a normal (not automated) Chrome with the bot profile so a person can sign in once."""
    if not PROFILE:
        sys.exit("Set BOT_PROFILE_DIR to the folder that should hold the bot's Chrome profile.")
    candidates = [
        os.environ.get("CHROME_PATH", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
    ]
    chrome = next((path for path in candidates if path and Path(path).exists()), None)
    if not chrome:
        sys.exit("Chrome not found; set CHROME_PATH.")
    Path(PROFILE).mkdir(parents=True, exist_ok=True)
    subprocess.Popen([chrome, f"--user-data-dir={PROFILE}", "https://accounts.google.com/"])
    print("Sign in to the bot's Google account in the window that opened, then close Chrome.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["run", "login"])
    parser.add_argument("--once", action="store_true", help="handle one queued visit and exit")
    options = parser.parse_args()
    if options.command == "login":
        login()
    else:
        run(once=options.once)
