---
name: reply-handler
description: Classify host replies and act on them. Check Spam too; good replies often land there.
---
Classify each reply, then act:
- FORM: the host asks the guest to fill in an application ("fill out this form", a link to a guest/partner page). No reply email is needed: apply through it with the **bulk-apply** rules (Chrome, guest/ facts only, no guessed answers), confirm the thank-you page, log it with `python3 engine.py applied`, and tell the user it is done.
- CALENDAR: the host sends a booking link. Do not book. Tell the user: "<host> wants him on: <link>". The guest picks his own time.
- PAID: the host asks for a fee or a sponsored package. Do not pay or reply. Tell the user the amount.
- YES: thank them; the guest's own times come from the user, never invent them. `set FEED booked` once confirmed.
- QUESTION: answer from the Guest Brain only.
- NO: one gracious line, then `set FEED declined`.
- AUTO (welcome mails, confirmations, newsletters): no action; mention only real bookings.
Drafted emails are shown and sent only on a yes. Form applications the host asked for need no extra yes.
