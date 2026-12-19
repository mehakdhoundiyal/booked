---
name: show-finder
description: Find and score active podcasts that interview guests like this one.
---
Run `python3 engine.py discover`. A show qualifies when it has published within `active_within_days`, has a guest ratio ≥ `min_guest_ratio`, and a public email in its feed. Add dream shows from goals.md by searching Apple Podcasts. Drop anything on the block list. Report the counts: scanned, qualified, and skipped by reason.
