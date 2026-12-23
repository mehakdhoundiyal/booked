<div align="center">

# 🎙️ Booked

### Get interviewed on podcasts. Your Mac does the pitching.

Booked finds shows that fit you, writes to each host about their own recent episode, and brings you the replies.<br>You press approve, then turn up and talk.

**[Download for Mac](../../releases/latest)** &nbsp;·&nbsp; [See it work](#see-it-work) &nbsp;·&nbsp; [Install](#install)

**One founder's first four weeks**

| 351 | 56 | 15 | 3 |
|:---:|:---:|:---:|:---:|
| shows checked | shows pitched | hosts answered | recording invitations |

<img src="images/today.png" width="860" alt="The Today page: how many shows were pitched, which hosts wrote back and what is booked">

</div>

## What you get

- **A ranked list of shows.** Booked searches Apple Podcasts, then keeps shows that published in the last 60 days, interview guests and list a contact email. Each one gets a fit score.
- **A different pitch for every show.** It opens on one of the host's recent episodes and connects it to your best result, with a number.
- **Your replies in one place.** It checks your mailbox every 3 minutes, moves host emails out of Spam, tells you what each host wants and drafts your answer.
- **Applications filled in.** Type `Apply me to 10 shows`. Booked finds shows with a guest form, shows you the list, and fills in the forms in a Chrome window after your yes.
- **Requests from hosts looking for guests now.** Every hour it reads your emails from Qwoted, PodMatch, MatchMaker, Podcast Guests and others, and drafts an answer to the strong matches.
- **A prep sheet before you record.** The host's background, their last 3 episodes, 3 stories to tell and 5 questions they're likely to ask.
- **Posts for when it's live.** A LinkedIn post, a 3-part thread, a newsletter blurb and a thank-you note to the host.

## See it work

<sub>These are the app's real screens, filled with sample people and shows.</sub>

**1. It finds shows that fit you.** Best match first, with the latest episode and how often they have guests.

<img src="images/shows.png" width="860" alt="The Shows page: podcasts ranked by fit score, each with its latest episode">

**2. It writes a pitch for each host.** Edit it, ask for a better one, or send it.

<img src="images/pitches.png" width="860" alt="The Pitches page: two different pitches, each opening on that host's own episode">

**3. It brings you the replies.** Each one says what the host wants, with your answer one click away.

<img src="images/inbox.png" width="860" alt="The Inbox page: one host wants to pick a time, another wants a form filled in">

## How it works

| | You | Booked |
|---|---|---|
| **Set up** | Answer about 15 minutes of questions | Saves your results, stories, topics and limits as your **Guest Brain** |
| **Find** | Say who you want to reach | Checks shows and scores them |
| **Pitch** | Approve each email | Writes it from your Guest Brain and sends it from your own address |
| **Follow up** | | Writes to quiet hosts once, after 6 days |
| **Reply** | Pick your recording time | Sorts the answers and drafts yours |
| **Record** | Turn up and talk | Prepares you before, writes the posts after |

You can run all of it by typing in the chat: `Find shows`, `Draft 4 pitches`, `Check replies`, `Prep me for Thursday`.

## Install

You need a Mac with Apple silicon, and [Claude Code](https://claude.com/claude-code) with a Claude account. Booked runs on your own Claude.

1. **[Download Booked](../../releases/latest)**, open the `.dmg` and drag it into Applications.
2. The first time, right-click Booked and choose **Open**. It isn't notarised by Apple yet, so macOS asks.
3. Press **Set me up**.

It starts in practice mode, so you can try everything before a real email goes out. New versions install by themselves.

## You stay in control

- **Your approval first.** You confirm each pitch before it goes, and set the most emails it can send in a day (8 to start).
- **Your files.** Your Guest Brain, shows and replies are kept in `~/Documents/Booked`. Claude reads them to do the writing. There is no Booked server.
- **Your password.** It is kept in the macOS keychain.
- **Your backup.** A daily copy goes to a private GitHub repo in your own account, or to iCloud Drive if you don't use GitHub.

<details>
<summary><b>For developers</b></summary>

<br>

Booked is an Electron app over a Claude Code workspace you can open in any editor.

| Path | What it is |
|---|---|
| `app/` | The Mac app |
| `workspace/engine.py` | Finds and scores shows, sends, follows up, reads replies. Python standard library only |
| `workspace/requests_reader.py` | Reads emails from guest-request sites and drafts answers |
| `workspace/.claude/skills/` | 15 skills, including pitch writing, form filling, interview prep and promo kits |
| `workspace/.claude/agents/` | A show researcher, and a critic that marks each pitch SEND, FIX or REJECT |
| `workspace/guide/questions.json` | The setup questions, and which file each answer goes to |
| `tests/` | Checks for reply sorting and shareable copies |

```bash
cd app && npm install && npm start   # run
npm run dist                         # build the .dmg into app/dist
```

</details>

## Credits

Form filling uses [ix-browser](https://github.com/infinitx-hq/ix-browser-old) by [INFINITX](https://infinitxai.com), which gives Booked a real Chrome window with your saved logins.

© 2026 Mehak Dhoundiyal. All rights reserved. See [LICENSE](LICENSE).
