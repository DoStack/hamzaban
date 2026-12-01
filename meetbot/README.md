# Hamyar: session recording with Google Meet (meetbot)

Hamyar is the "session secretary": a dedicated Google account that:

1. **Creates the session** on its own Google Calendar (organizer), with a Meet link and the therapist and client as guests.
2. At session time it **joins its own meeting as host** (no knocking, nobody has to admit it).
3. Records the audio only if **both the client and the therapist consent**, and sets the Meet captions to Persian.
4. In the Meet chat it says it is present and understands commands: «همیار برو بیرون»، «همیار وضعیت»، «همیار راهنما».
5. After the session the **transcript** is Meet's live Persian captions that Hamyar captured, with speaker names, and Gemini writes the **summary** in Persian.
6. It shows them in the client panel and the therapist panel. The therapist sees them only while the care relationship is active (`ClientLink.ended_at` is empty).

The detailed design and API contract are in [PLAN.md](PLAN.md).

## Parts

| Part | Where | Job |
|---|---|---|
| `meetbot` app | site (Django) | models, consent, dispatch, access, API, admin |
| Hamyar calendar script | `apps_script.py` (`SCRIPT_TEMPLATE`) + Hamyar's Google account | creates and deletes events with Meet; no Google Cloud or OAuth client needed |
| Worker | `worker/bot.py` + JS files | Chrome/Playwright: join, record tab audio, captions, chat |
| Processing | `processing.py`, `manage.py meetbot_process` | transcript from captions, summary with Gemini |

## Setup

### 1. Site settings (env)

```
MEETBOT_TOKEN=<long random value; the same on the site and the worker>
MEETBOT_HAMYAR_EMAIL=<Hamyar's Gmail>
GEMINI_API_KEY=<key>          # only for the summary; the transcript is always Meet's captions
MEETBOT_AUDIO_TRANSCRIPTION=0  # 1 = transcribe the audio with Gemini as well (off by default)
GEMINI_MODEL=gemini-3.5-flash
```

### 2. Hamyar calendar script (one time)

1. Admin → «تنظیم‌کنندهٔ تقویم» → copy the script code (it holds no key).
2. Signed in to Hamyar's account, at script.google.com: new project → paste → Services (+) → Google Calendar API.
3. Deploy → Web app → Execute as: **Me**, Who has access: **Anyone** → Authorize.
4. Put the `/exec` URL into the admin and press «آزمون اسکریپت». On first contact the script makes its own key and hands it to the site once (pairing). To re-pair, delete the `HAMYAR_SECRET` property in the script's Project Settings.

The «ساخت جلسهٔ آزمایشی» button builds a test session 10 minutes ahead.

### 3. Worker (separate server)

Linux + Google Chrome + Xvfb + PulseAudio (null sink). Hamyar's profile must be signed in **in that same server's Chrome** (copying a profile does not work):

```bash
BOT_PROFILE_DIR=/home/hamyar/data/profile python meetbot/worker/bot.py login   # a person signs in; wait for the My Account page
HAMZABAN_URL=https://site MEETBOT_TOKEN=... BOT_PROFILE_DIR=... DISPLAY=:99 python meetbot/worker/bot.py run
```

Important: close the sign-in Chrome gracefully (SIGTERM only to the main process, `KillMode=mixed` in systemd). Killing every Chrome process at once loses the not-yet-saved cookies.

### 4. Processing

```bash
python manage.py meetbot_process --loop --interval 30   # ffmpeg only if MEETBOT_AUDIO_TRANSCRIPTION=1
```

## Test results

| Date | Test | Result |
|---|---|---|
| 2026-11-22 | Signed-out guest from an automated browser | Google refuses ("You can't join this video call"); we do not try to evade detection |
| 2026-11-28 | Signed-in Hamyar: knock, admission, removal, re-invite, leave on the site's order | Passed |
| 2026-11-28 | Live Persian speech | WebRTC tracks were silent → switched to tab capture; Persian captions saved with speaker names |
| 2026-11-29 | Full chain on the experiments VM: booking → event on Hamyar's calendar with invites → joins as host → chat commands → leaves on «همیار برو بیرون» → Persian transcript and summary in the panels | Passed (output in 25 s) |

## Limits and risks

- **60 minutes:** Hamyar's free Gmail is the host; group calls (3 or more people) on a free account are cut off after 60 minutes. Google One/AI Plus with 2 TB removes the limit.
- **Hamyar's Meet chat and captions** are read from the page, so they break if Google changes the Meet layout. Every 20 s the worker logs its audio and participant state as an event.
- **One profile = one session at a time.** Two simultaneous sessions need two workers, each with its own Hamyar profile (a separate Google account).
- **Privacy:** audio goes to Gemini. Production use with real data needs a privacy impact assessment (Law 25) and a suitable data contract.
- Not built yet: sharing an old record with a new therapist, and buttons for re-pairing the script.
