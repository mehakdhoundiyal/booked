---
name: bulk-apply
description: Find podcasts that take guests through a public application form and apply the guest to them in bulk, in the user's Chrome, from the Guest Brain. Use for "apply me to 10 shows", "get me more podcasts", "fill out their forms", or when a host reply asks the guest to fill in a form.
---
# Bulk apply

Goal: real guest applications submitted, fast, without the user doing the work. One yes covers the whole batch.

## 1. Find shows (skip anything already done)
- Run `python3 engine.py applied-list` first and never apply to a show on it twice.
- Search the web and Apple Podcasts for "be a guest" / "guest application" pages of shows matching guest/audience.md and guest/topics.md.
- Keep a show only if ALL hold, checked on the page itself:
  - an episode in the last 30 days;
  - a public form (Google Form without sign-in, Jotform, Typeform, Asana, Formspree, the site's own form);
  - no fee to the guest, not a PR-agency or "sponsored interview" funnel;
  - every stated requirement is TRUE of the guest per guest/ (revenue floors, years in business, location, in-person recording, staff size, "must be a user of our product"). Never stretch a fact to qualify.

## 2. Show the batch, get one yes
List: show, host, last episode, why it fits, form URL, any requirement and how the guest meets it. Ask once: "Submit all N?" Nothing is submitted before that yes.

## 3. Fill and submit (ix-browser, by INFINITX)
Use ix-browser (github.com/infinitx-hq/ix-browser-old, MIT): real Chrome with its own saved profile, driven from Bash.
- If `~/.ix-browser/browser.sh` is missing: `git clone https://github.com/infinitx-hq/ix-browser-old ~/.ix-browser && cd ~/.ix-browser && npm install --silent`.
- `~/.ix-browser/browser.sh start` (safe to repeat), then `navigate URL`, `read`, `click N|"text"`, `type N "value"`, `select N "value"`, `key Enter`, `screenshot`.
- `read` lists fields as [N]; fill by index, re-read, confirm the thank-you text before logging.
- A sign-in the user did once in that Chrome window stays signed in. Captchas: leave the tab open and list it under Needs you.
- Only if ix-browser will not start, fall back to the Chrome tools.
- Contact fields: name = the guest; email, phone and company = config.json sender/booker details exactly; never the guest's own private contact.
- Answers come only from guest/ files. Topic/bio open with a tier-1 number. Say it is submitted by the booker on the guest's behalf when there is a free-text field.
- Questions whose answer is not in guest/ (has he done podcasts, speaking history, funding, a product he uses, travel): do not guess. Skip that show and add the question to the report.
- Revenue/funding fields: use only guest/proof.md. If absent, skip the show.
- Submit, then confirm a thank-you page or message. "Could not save" or no confirmation = failed, say so.
- After each success: `python3 engine.py applied "SHOW NAME" "FORM URL" "submitted <date>"`.

## 4. Never
- Never book a calendar slot, even when the guest page is a Calendly/TidyCal/Cal.com. Log it with `engine.py applied NAME URL "calendar link for the guest to book"` and list it for the user; the guest picks his own time.
- Never tick a CAPTCHA or "I am human" box. Leave that tab open, filled, and tell the user to tick and submit.
- Never sign in with a Google account or upload photos. List those shows for the user.
- Never pay, never accept a paid package.

## 5. Report
Three short lists: Submitted (confirmed), Needs you (captcha, sign-in, photo, calendar to book, unknown fact + the exact question), Skipped (one-word reason). Then the totals.
