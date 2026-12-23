<div align="center">

# 🎙️ Booked

### Your podcast booking department, running on your Mac.

**Tell it who you are once. It finds the shows, researches them, writes a pitch for each one, sends it from your own email and handles the replies.**

[**Download for Mac**](../../releases/latest) · Runs on your own Claude


</div>

---

## How it works

```mermaid
flowchart LR
  A[17-question interview<br/>builds your Guest Brain] --> B[Find active shows<br/>Apple Podcasts + RSS]
  B --> C[Check recent episodes<br/>score the fit]
  C --> D[Write a pitch per show<br/>one real episode, one real number]
  D --> E{Your yes}
  E --> F[Send from your own email<br/>minutes apart]
  F --> G[Read replies + host requests<br/>draft the answer]
  G --> H[Booked → prep sheet → promo kit]
```

- **It never makes things up.** Every pitch uses only facts from your Guest Brain.
- **It works in the background.** Every hour it reads your inbox for host replies and podcast requests (Qwoted, PodMatch, MatchMaker, Podcast Guests) and drafts the answers.
- **It sends like a person.** One pitch at a time, minutes apart, from your own mailbox.
- **Everything is yours.** Data stays in `~/Documents/Booked`; your password stays in the macOS keychain. No server.
- **One-click updates.** A banner appears when a new version is out. Press **Update now**.


## Install

1. Install [Claude Code](https://claude.com/claude-code) and sign in once. In Terminal, run `claude` and type `/login`.
2. Download **Booked.dmg** from [Releases](../../releases), open it and drag Booked into Applications.
   - The first time, right-click Booked and choose **Open**: the app isn't notarised yet.
3. Open Booked and press **Set me up**.

To build from source instead:
```bash
cd app && npm install && npm start      # run
npm run dist                             # build Booked.dmg into app/dist
```

## The app

| Page | What it does |
|---|---|
| **Today** | Who wrote, what is booked, follow-ups due, pitches to approve |
| **Chats** | Every conversation with Booked, listed in the sidebar; click one to pick it up again |
| **Pipeline** | Every show by stage: found → pitch drafted → approved → sent → followed up → replied → booked → recorded → live |
| **Shows** | Active shows that interview guests, with their latest episode, guest ratio and fit score |
| **Pitches** | Edit, improve, approve and send each pitch; every send asks you to confirm |
| **Inbox** | Host replies, with a drafted answer for each and booked/declined buttons |
| **Platforms** | MatchMaker.fm, PodMatch, Podcast Guests, Qwoted, Connectively and MentionMatch, with your profile text ready to paste |
| **Guest Brain** | Everything Booked knows about you; every pitch is built only from it |
| **Results** | Booked, recorded and live episodes, who replied, prep sheets, promo kits and your reply rate. **Make a copy to share** saves the results as one file, without emails, chats or passwords |
| **Connections** | Your sending email (password kept in the macOS keychain), practice mode and daily cap |

## Inside: the workspace (`~/Documents/Booked`)

Booked installs a Claude Code workspace that you own and can open in any editor:

- `CLAUDE.md`: the department's rules and index.
- `guide/questions.json`: the Booking Guide's 17 questions in 6 steps (setup, who you are, proof, story, audience, goals, voice and boundaries). Each question has a purpose, follow-ups, and the file it feeds.
- `guest/`: your Guest Brain (profile, proof ranked into tiers, story, audience, topics, goals, voice, boundaries, approved pitches).
- `.claude/commands/`: `/start /continue /done /find-shows /pitch /send /follow-ups /replies /platforms /form /guest-page /prep /promo /review`.
- `.claude/skills/`: booking-guide, show-finder, show-researcher, pitch-writing, subject-lines, quality-gate, form-filler, platform-profiles, reply-handler, follow-up, guest-page, interview-prep, promo-kit, weekly-review.
- `.claude/agents/`: show-researcher and pitch-critic (an adversarial gate that returns SEND, FIX or REJECT).
- `memory/`: `/continue` and `/done` keep a handover note and a bank of what works, so Booked learns which subject lines get replies.
- `engine.py`: show discovery (Apple Podcasts plus RSS), scoring, sending and reply detection. Python standard library only.

## The pitch rules

1. Use only facts from your Guest Brain. Nothing is invented.
2. Every line carries one exact number. Never "hundreds" or "several".
3. Lead with gains, never with what you spent.
4. The subject line uses your biggest number for that show's audience.
5. Open on a real recent episode and bridge it to you.
6. Nothing leaves without your yes.

© 2026 Mehak Dhoundiyal. All rights reserved. See LICENSE.

## Your data

Everything stays in `~/Documents/Booked` on your Mac. Nothing personal is in this repo or the app download. Every day Booked saves your workspace to a private GitHub repo of your own called `booked-backup` (free, never expires, every version kept). It needs the GitHub CLI signed in (`gh auth login`); without it Booked copies to iCloud Drive or another cloud folder instead.

## Built with

- **[ix-browser](https://github.com/infinitx-hq/ix-browser-old)** by INFINITX: real Chrome with a saved profile, which Booked uses to fill guest application forms.
