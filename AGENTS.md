# Avina project guide

These instructions apply to work in this repository. Follow the current request and the repository's actual files; roadmap items are context, not authorization to build every planned feature.

## Brand: Avina (آوینا) — read before any change

As of 2026-11-28 the product is **Avina** (Persian: **آوینا**). The old name Hamzaban / همزبان / هم‌زبان is retired.

- Use "Avina" in English and "آوینا" in Persian in every user-facing string: templates, React components, emails, notifications, Telegram/SMS text, admin labels, PWA manifest, meta tags, docs, and commit or PR text. Never add new "Hamzaban" or "همزبان" text.
- Main domain: `https://avinatalk.com` (also `www.avinatalk.com`). `hamzaban.bigde.li` still serves the same app as a legacy alias; do not use it in new links, redirects, OAuth redirect URIs, or emails. `avinatalk.ca`, `.icu`, and `.info` redirect to `avinatalk.com` at Cloudflare.
- Production sits behind Cloudflare (proxied, SSL Full strict, Cloudflare Origin certificate). `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` on the server already include `avinatalk.com` and `www.avinatalk.com`. Any new host-dependent setting (Google OAuth redirect, webhook URL, email links) should use `avinatalk.com`.
- Internal identifiers that still say "hamzaban" are kept on purpose because renaming them breaks data or infrastructure: the GitHub repo name, the PostgreSQL database and user names, the R2 bucket, config keys `HAMZABAN_BANK_NAME` / `HAMZABAN_BANK_IBAN`, the `hamzaban_referral_code` session key, the Google Calendar `requestId` prefix, and `@imported.hamzaban.invalid` placeholder emails. Do not rename them without a migration plan. New identifiers should use `avina`.
- If you find leftover user-visible "Hamzaban" / "همزبان" text, replace it with Avina / آوینا in the same change.

## Project status and direction

- The GitHub repository is `https://github.com/DoStack/hamzaban`. This local checkout is connected to it on `main`; keep commits and pushes separate from local setup unless requested.
- Avina (آوینا, main domain avinatalk.com) uses Django, PostgreSQL, Django templates, and React JavaScript bundled locally for interactive client experiences.
- The first customer-facing area is the client profile. The admin experience uses Django Unfold.
- Vercel Hobby is a planned deployment target. Deployment access will be provided later; do not deploy or add credentials before then. Recheck the runtime, database, static-file, and background-job requirements when deployment work is requested.
- The current starter establishes the shared project shell and profile layout only. Do not implement roadmap features until asked.

## Product context

The supplied roadmap describes one website with a client PWA, a therapist PWA, and an admin panel. Therapy is the first course; guitar and coaching are later possibilities. The MVP roadmap includes client and therapist accounts and profiles, therapist discovery, availability and booking, offline receipt review, sessions, cancellation or rescheduling, reviews, notifications, therapist verification and service management, and a basic admin dashboard. Sessions are planned for Google Meet and the appointment calendar currently points to zeeg.me. The live-session assistant and its advanced capabilities are later work.

Use **client** and **therapist** for shared product roles. Treat coaching, guitar, and other professions as future scope unless a task explicitly asks for them. The roadmap is product context; confirm the requested slice before implementing it.

## Start and scope a task

1. Read the relevant issue or product brief when one exists. State a testable outcome and clarify decisions that change that outcome.
2. Inspect the current repository, its manifests, scripts, and existing GitHub changes before choosing commands or changing shared behavior. Do not assume Service45 commands or layouts are already installed here.
3. Keep each change focused. Check callers, related templates, and existing patterns before replacing shared behavior. Coordinate overlapping work when other contributors or pull requests exist.

## Reuse Service45 as the starting reference

Use `/Users/khodro45/Desktop/codexProject/Service45` as the source for the Django setup, template and static-file patterns, color palette, Unfold admin design, and customer-profile page structure. Preserve the useful structure and visual language while using Avina-specific names and behavior.

Useful reference areas in Service45 include:

- `config/settings.py` and `config/admin_setup.py` for Django and Unfold setup.
- `services/templates/services/profile/` for the profile page structure.
- `services/static/services/admin/unfold-custom.css` and `services/static/services/` for admin styling, local assets, and frontend patterns.
- The existing primary teal accent is `#3AA58C`; reuse the Service45 palette and design tokens as the starting point. The current Avina admin theme uses the same Unfold primary scale.

Do not copy Service45 wholesale. Keep its car-service models, migrations, business rules, production configuration, database dumps, uploaded media, `.env` files, and credentials out of Avina. Rebuild domain models, permissions, URLs, and admin registrations for Avina. Never point Avina at a Service45 database.

## Stack and implementation rules

- Use Django and PostgreSQL for server behavior and persistence. Enforce authentication, role checks, and object-level access on the server.
- Render pages with Django templates and use React where client-side interaction needs it.
- Keep every file the browser loads inside this project and on this origin. That includes JavaScript, CSS, fonts, icons, images, and Lottie JSON. Peyda (پیدا) is in `static/fonts/`. Do not add a `script`, stylesheet, font, image, or other asset URL that points at another host, including Google Fonts, public CDNs, and `static.cloudflareinsights.com`. If a page needs a new library or font, vendor the file under `static/` and reference it from there.
- `LocalAssetPolicyMiddleware` sends a Content-Security-Policy on HTML so scripts, styles, fonts, images, and connections stay on this site. Keep that policy. Do not add another host to `script-src`, `style-src`, `font-src`, `img-src`, or `connect-src`.
- Cloudflare Web Analytics injects `beacon.min.js` from `static.cloudflareinsights.com` after the response leaves Django. That beacon is not an app asset. Do not copy it into the repo. The content security policy makes the browser refuse it. Removing the tag is a Cloudflare Web Analytics setting: turn off automatic setup for `avinatalk.com`. Server calls such as Google Calendar, Gemini, and R2 stay server-side; they are not page assets.
- Use the existing Service45 palette and component patterns. Keep shared headers, footers, navigation, form controls, and admin patterns consistent.
- Support Persian and RTL layouts. Design mobile-first: turn tables into cards on small screens, put filters in a drawer, show modals as bottom sheets, and keep bottom navigation when it is the primary mobile navigation.
- Check dark and light themes for text and icon contrast, tables, dialogs, filters, forms, dropdowns, borders, and shadows.
- Handle failed requests visibly with short, actionable SweetAlert-style feedback. Cover timeout, validation, unauthorized, forbidden, not found, rate-limit, and server errors; do not fail silently.
- Keep consistent 4xx and 5xx pages, with a light tone, locally served Lottie artwork, and recovery actions such as retry, back, home, or support. Make them usable on mobile and in both themes.
- Ask for logout once, in the app modal. Do not use the browser alert, confirm, or prompt.
- Open every confirmation in that same modal, including a step that used to ask twice. Do not use a browser alert, confirm, or prompt.
- Show every money amount with a thousands comma in the client app, the therapist app, admin lists, and money inputs. Strip commas before saving. Do not add commas to counts, percentages, or exchange rates.
- In a money column, start at the left and show the currency name, then the sign, then the amount: `تومان -1,000,000` or `تومان +1,000,000`. An amount without a sign is `تومان 1,000,000`. Keep that run left-to-right. Do this in the client app, the therapist app, and admin.
- Show every record status as a colored chip in the admin lists, the client app, the therapist app, and list cards. Use the model's Persian label. Confirmed statuses are green (`approved`, `confirmed`, `accepted`, `verified`, `booked`, `open`). In-progress statuses are orange, and each one has its own shade (`pending`, `awaiting`, `submitted`, `held`, `unread`, `processing`). Rejected, failed, suspended, and refunded statuses are red. Cancelled is gray. Finished statuses (`completed`, `read`, `paid`, `posted`) are a quiet blue so they stay separate from cancelled. Add the same chip, in both themes, when a new status is introduced. In admin, render it with Unfold's label chip: green `success`, orange `warning`, red `danger`, gray for cancelled, and blue `info` for finished.
- Give every admin changelist a search box. Add filters for the fields that distinguish rows, such as status, currency, type, clinic, role, and whether a task or notice is done. Skip a filter when the model has no useful dimension. Limit a related-object filter to values that appear in the current list.
- A rejection reason is a fixed dropdown, not free text. Show that field only while the operator is setting the record to rejected, and require one of the choices before saving. Clear the reason when the record is no longer rejected.
- Keep Unfold `show_all_applications` on, and also add every staff-facing model to the matching group in the `UNFOLD` sidebar in `config/settings.py`. A model that is only registered stays out of the main menu. Hide a sidebar item with its `permission` callback when clinic admins must not see it.
- On a parent change page, show each related child collection as a read-only Unfold tabular inline. Clinic-admin booking pages stay free of receipts, commissions, notes, and clinical fields.

## Privacy and correctness

Therapy and account information is sensitive. Store only needed data, enforce ownership and role access on the backend, and use fictional records in tests, previews, and screenshots. Keep credentials and private client details out of source control, logs, and error messages.

For booking work, test simultaneous attempts to reserve one slot. For cancellation or rescheduling, verify what both client and therapist see and whether the original slot becomes available again. For frontend and backend changes, agree on request, success, and failure behavior; test the interface against the real local API when available.

## Verification and completion

- Add or update smoke and unit tests for behavior changes. Keep at least 80% coverage for the changed area where the project's coverage setup supports measuring it.
- Run the relevant project checks and tests, then review the diff for unrelated changes. Report exactly what ran and what remains unverified.
- For UI changes, check narrow mobile layouts, Persian/RTL behavior, and both dark and light themes.
- Record start and verification commands here only after confirming they work in this repository. Do not invent commands based on the Service45 reference.
- Do not commit, push, open a pull request, or deploy unless the user requests that action.
