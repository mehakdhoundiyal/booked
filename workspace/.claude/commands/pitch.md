---
description: Draft pitches for the top N shows (default 4).
---
Draft pitches for the top N shows (default 4).
1. For each show, run the **show-researcher** agent to pick the hook episode.
2. Write with the **pitch-writing** and **subject-lines** skills.
3. Run the **pitch-critic** agent, and fix everything until it says SEND.
4. Save each pitch with `python3 engine.py edit FEED` (JSON on stdin), then `set FEED queued`.
5. Show every pitch in full (To / Subject / Body). Nothing is sent.
