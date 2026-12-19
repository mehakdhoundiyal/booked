---
name: booking-guide
description: Onboard a new guest: ask the questions in guide/questions.json one at a time and build the Guest Brain. Use on first run or 'set me up'.
---
1. Read `guide/questions.json`. Say the intro. Ask one question at a time, in step order, and use the followUps when an answer is vague; for numbers, always push for the exact figure and its time period.
2. Accept 'skip' only where canDefer is true. Track what's deferred in `guest/_todo.md`.
3. After each step, write the answers into the listed files in clean third person (proof.md keeps the guest's own figures verbatim).
4. At the end, rank proof.md into **Tier 1** (the biggest, most surprising gains), **Tier 2** (solid results) and **Tier 3** (supporting detail). Fill `config.json`: guest.name, guest.facts (verifiable facts only), guest.angles, search_terms (12–16 phrases where their listener listens) and fit_keywords (15–20).
5. Show the tier-1 numbers and 3 sample subject lines. Ask what feels wrong and save any rejection to the memory bank as [avoid].
