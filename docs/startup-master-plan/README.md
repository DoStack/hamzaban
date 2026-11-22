# Hamzaban startup master plan

The living plan is a single HTML file:

`data/Hamzaban_startup_master_plan.html`

Staff can open it from the admin data page, in the **برنامه استارتاپ** section: `/admin/data/Hamzaban_startup_master_plan.html`. It also opens directly in a browser. No server and no network call are required.

## Edit

Use **ویرایش** for titles, descriptions, and section text. Statuses, owners, financial inputs, tasks, and decisions can be changed without that mode. **کار تازه** and **تصمیم تازه** add rows. Custom subsections can be removed. Built-in subsections stay.

Maturity is manual. A section is not approved just because it has text. Choose **تأییدشده** only after an explicit decision.

Confirmed facts, drafts, assumptions, and open decisions stay labeled. Do not type invented market size, revenue, or founder equity in as if they were known. Do not store client or patient records in this document.

## Save and back up

Edits stay in this browser’s `localStorage`. They do not update the file in git, and they do not sync to the other founders.

- **خروجی JSON** downloads the current document. Send that file when someone else should continue from your edits.
- **ورود JSON** replaces the current browser copy after checking the document shape.
- **خروجی HTML** downloads a snapshot that opens with those edits.
- **بازنشانی** restores the original content in this browser after confirmation.
- **چاپ** uses the browser print dialog, including save as PDF.

Clearing site data deletes the local edits. Keep a JSON export before doing that.

## Add a section

While editing, use **زیربخش تازه** inside a scope. A new top-level scope means adding an object to the `sections` array in the embedded JSON, with the same fields as the others (`id`, `number`, `title`, `description`, `maturity`, `summary`, `subsections`, `related`). Keep overview out of the twelve scopes.

## Later

The page reads and writes one JSON document. A shared server can replace `localStorage` later without redesigning the sections. Until then, JSON files are the way founders exchange updates.
