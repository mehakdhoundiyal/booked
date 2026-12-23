#!/usr/bin/env python3
"""Podcast Booking Engine: finds podcasts that book guests like you, writes a
personal pitch for each, sends on a daily cap, follows up once, and stops when
a host replies. One switch turns it on or off.

  python3 engine.py on | off | status
  python3 engine.py run          # one cycle (cron calls this hourly)
  python3 engine.py discover     # find + score shows only
  python3 engine.py queue        # list pitches waiting for approval
  python3 engine.py approve ID|all
  python3 engine.py dashboard    # writes dashboard.html
Standard library only. Uses curl for HTTP and the `claude` CLI (or ANTHROPIC_API_KEY) to write pitches.
"""
import email.header, json, os, re, shutil, unicodedata, sqlite3, subprocess, sys, time, smtplib, imaplib, email.utils, email, html
from email.message import EmailMessage
from datetime import datetime, timezone, timedelta
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT = os.environ.get("CLIENT", "")  # empty = config.json / engine.db in this workspace
CFG = json.load(open(os.path.join(HERE, "clients", CLIENT + ".json") if CLIENT else os.path.join(HERE, "config.json")))
DB = sqlite3.connect(os.path.join(HERE, f"engine-{CLIENT}.db" if CLIENT else "engine.db"))
DB.executescript("""
create table if not exists kv(k text primary key, v text);
create table if not exists shows(feed text primary key, name text, host text, email text, apple_url text,
  last_ep text, recent json, guest_ratio real, fit real, score real, status text default 'found',
  pitch_subject text, pitch_body text, sent_at text, followup_at text, replied_at text, note text);
create table if not exists mails(id text primary key, feed text, sender text, subject text, body text, date text, folder text, kind text, seen int default 0, done int default 0);
""")
IT = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
now = lambda: datetime.now(timezone.utc)

def kv(k, v=None):
    if v is None:
        r = DB.execute("select v from kv where k=?", (k,)).fetchone(); return r[0] if r else None
    DB.execute("insert or replace into kv values(?,?)", (k, v)); DB.commit()

def get(url, timeout=30):
    r = subprocess.run(["curl", "-sL", "-m", str(timeout), "-A", "Mozilla/5.0 PodcastEngine", url],
                       capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""

# ---------- discover ----------
GUEST_HINT = re.compile(r"\b(with|feat\.?|ft\.?|interview|guest|joins|w/)\b|\|| [-–—] [A-Z][a-z]+ [A-Z][a-z]+|^[A-Z][a-z]+ [A-Z][a-z]+:", re.I)

def parse_feed(feed):
    x = get(feed)
    try: ch = ET.fromstring(x.encode()).find("channel")
    except Exception: return None
    if ch is None: return None
    owner = ch.find(IT + "owner")
    mail = (owner.findtext(IT + "email") if owner is not None else None) or ch.findtext("managingEditor") or ""
    mail = (re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", mail) or [""])[0].lower()
    items = []
    for it in ch.findall("item")[:15]:
        d = it.findtext("pubDate") or ""
        try:
            dt = email.utils.parsedate_to_datetime(d)
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
        except Exception: dt = None
        desc = re.sub("<[^>]+>", " ", it.findtext("description") or "")[:400]
        items.append({"t": (it.findtext("title") or "").strip(), "d": dt.isoformat() if dt else "", "x": desc})
    return {"name": (ch.findtext("title") or "").strip(), "host": (ch.findtext(IT + "author") or "").strip(),
            "email": mail, "items": items}

def discover():
    kw = [k.lower() for k in CFG["fit_keywords"]]
    seen = {r[0] for r in DB.execute("select feed from shows")}
    found = 0
    for term in CFG["search_terms"]:
        res = json.loads(get("https://itunes.apple.com/search?" + "media=podcast&limit=50&term=" + term.replace(" ", "+")) or "{}")
        for p in res.get("results", []):
            feed = p.get("feedUrl")
            if not feed or feed in seen: continue
            seen.add(feed)
            f = parse_feed(feed)
            if not f or not f["items"]: continue
            dates = [i["d"] for i in f["items"] if i["d"]]
            last = max(dates) if dates else ""
            active = last and datetime.fromisoformat(last) > now() - timedelta(days=CFG["active_within_days"])
            gr = sum(bool(GUEST_HINT.search(i["t"])) for i in f["items"]) / len(f["items"])
            text = " ".join(i["t"] + " " + i["x"] for i in f["items"]).lower()
            fit = sum(text.count(k) for k in kw) / len(f["items"])
            score = (gr * 50 + min(fit, 5) * 10) if active else 0
            status = "found" if (active and f["email"] and gr >= CFG["min_guest_ratio"]) else "skipped"
            note = "" if status == "found" else ("inactive" if not active else "no public email" if not f["email"] else "few guests")
            if f["email"] and f["email"] in {r[0] for r in DB.execute("select email from shows")}:
                status, note = "skipped", "duplicate email"
            DB.execute("insert or replace into shows(feed,name,host,email,apple_url,last_ep,recent,guest_ratio,fit,score,status,note) values(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (feed, f["name"], f["host"], f["email"], p.get("collectionViewUrl", ""), last, json.dumps(f["items"][:6]), gr, fit, score, status, note))
            found += status == "found"
        DB.commit()
    print(f"discover: {found} new qualifying shows")

# ---------- pitch ----------
def llm(prompt):
    if os.environ.get("ANTHROPIC_API_KEY"):
        body = json.dumps({"model": CFG.get("model", "claude-sonnet-5-5"), "max_tokens": 900,
                           "messages": [{"role": "user", "content": prompt}]})
        r = subprocess.run(["curl", "-s", "https://api.anthropic.com/v1/messages", "-H", "content-type: application/json",
                            "-H", "anthropic-version: 2023-06-01", "-H", "x-api-key: " + os.environ["ANTHROPIC_API_KEY"], "-d", body],
                           capture_output=True, text=True)
        return json.loads(r.stdout)["content"][0]["text"]
    return subprocess.run(["claude", "-p", prompt], capture_output=True, text=True, timeout=300).stdout

def write_pitch(row):
    g = CFG["guest"]
    prompt = f"""You write podcast guest pitches that hosts actually answer. Reply with JSON only:
{{"fit": true|false, "reason": "...", "subject": "...", "body": "..."}}

Show: {row['name']} (host: {row['host']})
Recent episodes: {row['recent']}

Guest: {g['name']}
Facts (use ONLY these, never invent numbers or claims): {g['facts']}
Angles he can speak to: {g['angles']}
Sender: {CFG['sender']['name']}, {CFG['sender']['role']}

Rules: set fit=false if this show's audience would not care about this guest. Otherwise:
- First line names one specific recent episode and why it connects (no flattery).
- 3 short bullet topics tailored to THIS show's audience.
- Under 150 words, plain words, no hype, no emojis, no "I hope this finds you well".
- Numbers and claims must match the facts word for word: never add "per year", growth rates, availability, dates or anything not in the facts.
- Never say the guest is available or has agreed to anything.
- End by offering to coordinate a time. Sign off with the sender's name only.
- Subject under 70 characters, specific to the show."""
    out = llm(prompt)
    m = re.search(r"\{.*\}", out, re.S)
    if not m: raise RuntimeError("no pitch output: " + out[:200])  # keep the show 'found' instead of skipping it
    return json.loads(m.group(0))

def make_pitches(n):
    rows = DB.execute("select feed,name,host,recent from shows where status='found' order by score desc limit ?", (n,)).fetchall()
    for feed, name, host, recent in rows:
        try: p = write_pitch({"name": name, "host": host, "recent": recent})
        except Exception as e: print("pitch failed", name, e); continue
        if not p.get("fit"):
            DB.execute("update shows set status='skipped', note=? where feed=?", ("not a fit: " + p.get("reason", ""), feed))
        else:
            DB.execute("update shows set status='queued', pitch_subject=?, pitch_body=? where feed=?", (p["subject"], p["body"], feed))
            if CFG["mode"] == "auto": DB.execute("update shows set status='approved' where feed=?", (feed,))
        DB.commit(); print("pitched:", name, "->", "fit" if p.get("fit") else "skip")

# ---------- send / track ----------
def smtp_send(to, subject, body, reply_to_subject=False):
    s = CFG["sender"]
    msg = EmailMessage(); msg["From"] = f"{s['name']} <{s['email']}>"; msg["To"] = to
    msg["Subject"] = ("Re: " + subject) if reply_to_subject else subject; msg.set_content(body)
    if CFG.get("dry_run", True): print(f"[dry run] would send to {to}: {msg['Subject']}"); return
    with smtplib.SMTP(s["smtp_host"], s.get("smtp_port", 587)) as c:
        c.starttls(); c.login(s["email"], os.environ["SMTP_PASSWORD"]); c.send_message(msg)

def sent_today():
    day = now().date().isoformat()
    return DB.execute("select count(*) from shows where substr(sent_at,1,10)=?", (day,)).fetchone()[0]

GENERIC = re.compile(r"^(info|hello|contact|podcast|podcasts|team|admin|support|office|media|letstalk|septic)@", re.I)

def send_approved():
    left = CFG["daily_cap"] - sent_today()
    for feed, mail, subj, body in DB.execute("select feed,email,pitch_subject,pitch_body from shows where status='approved' order by score desc limit ?", (max(left, 0),)).fetchall():
        if GENERIC.match(mail):  # shared inboxes (info@, podcasts@...) almost never answer a cold pitch
            DB.execute("update shows set status='found', note=coalesce(note,'')||' | generic inbox: find host email' where feed=?", (feed,)); DB.commit(); continue
        smtp_send(mail, subj, body)
        DB.execute("update shows set status='sent', sent_at=? where feed=?", (now().isoformat(), feed)); DB.commit()

FREEMAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "mac.com", "me.com", "aol.com", "proton.me"}
ROBOT = re.compile(r"no-?reply|mailer-daemon|postmaster|podmatch\.com|podcastguests\.com|helpareporter|featured\.com|mentionmatch|fathom\.video", re.I)
plain = lambda t: "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c)).lower()

def mail_text(msg):
    """The host's own words: plain text (or HTML with tags removed), without our quoted pitch underneath."""
    parts = [p for p in msg.walk() if p.get_content_type() == "text/plain"] or [p for p in msg.walk() if p.get_content_type() == "text/html"]
    if not parts: return ""
    raw = parts[0].get_payload(decode=True) or b""
    try: t = raw.decode(parts[0].get_content_charset() or "utf-8", "replace")
    except LookupError: t = raw.decode("utf-8", "replace")
    if parts[0].get_content_type() == "text/html": t = html.unescape(re.sub(r"<(style|script).*?</\1>|<[^>]+>", " ", t, flags=re.S | re.I))
    t = re.split(r"\n\s*On [^\n]{8,120}(?:\n[^\n]{0,120})?wrote:|\n_{10,}\s*\n(?=[\s_]*From:)|\n\s*From: [^\n]+\n\s*(?:Date|Sent):", t.replace("\r", ""))[0]
    return re.sub(r"\n\s*\n\s*", "\n\n", t).strip()[:4000]

def mail_kind(subject, body):
    """A rough label for the Inbox page, by keyword. The full message is always shown next to it."""
    t = plain(subject + "\n" + body)
    if re.search(r"\b(going to|have to|will|need to) pass\b|not (looking|a fit|accepting)|aren.?t looking|decided not", t): return "no"
    if re.search(r"have what (i|we) need|(reach out|be in touch) if|keep you in mind", t): return "later"
    if "read your pitch" in t: return "read"
    if re.search(r"^(updated )?invitation:|you.?re booked", t): return "calendar"
    if re.search(r"\$\s?\d[\d,]*", t) and re.search(r"\bfee\b|sponsored|sponsorship|package", t): return "paid"
    if re.search(r"book (a|your|in)\b|pick (a|the) (time|slot)|calendly\.com|calendar\.app|grab a (recording )?time", t): return "pick a time"
    if re.search(r"complete (this|the) (form|application)|application found here|short application|fill (out|in)", t): return "form"
    return "message"

def names_of(name, host):
    """What a host's emails call themselves: the full host name, and the show title without 'The' and 'Show/Podcast'."""
    who = re.sub(r"\(.*?\)", "", plain(host)).strip(); title = re.sub(r"^the | (show|podcast)$", "", plain(name).strip()).strip()
    return (who if len(who.split()) > 1 else None), (title if len(title) > 8 else None)

def match_show(rows, addr, sender, subject, body):
    """Which show an email belongs to: pitched address, then the show's own domain, then host or show name."""
    dom = addr.split("@")[-1]
    for feed, name, host, mail in rows:
        if mail and mail.lower() == addr: return feed
    for feed, name, host, mail in rows:
        if mail and dom not in FREEMAIL and mail.lower().split("@")[-1] == dom: return feed
    head = plain(sender + " " + subject); text = head + " " + plain(body)
    for feed, name, host, mail in rows:
        who, title = names_of(name, host)
        if (who and who in head) or (title and title in text): return feed
    return ""

def is_host(rows, guest, subjects, addr, frm, subj):
    """True when an email looks like it is from a host. Anything else is still listed as "other", never dropped."""
    ps, pf, dom = plain(subj), plain(frm), addr.split("@")[-1]
    if dom == "qwoted.com" and re.search(r"messaged you|read your pitch", ps): return True
    if ROBOT.search(addr): return False
    if any(r[3] and (r[3].lower() == addr or dom not in FREEMAIL and r[3].lower().split("@")[-1] == dom) for r in rows): return True
    if any((w and w in pf) or (t and t in pf + " " + ps) for w, t in (names_of(r[1], r[2]) for r in rows)): return True
    return bool(guest and guest in ps) or "podcast guest" in ps or (ps.startswith("re:") and re.sub(r"^((re|fwd?):\s*)+", "", ps) in subjects)

def rescue(m, folder, uids):
    """Moves host emails out of Spam into the main inbox: copy first, and delete the Spam copy only if the copy worked."""
    if m.select(f'"{folder}"')[0] != "OK": return
    for u in uids:
        if m.uid("COPY", u, "INBOX")[0] != "OK": continue
        m.uid("STORE", u, "+FLAGS", "(\\Deleted)")
        if "UIDPLUS" in m.capabilities: m.uid("EXPUNGE", u)  # removes this one message only

def check_replies(force=None):
    """Reads INBOX and Spam in one pass. Host emails are stored in full; every other email is stored as sender + subject, so nothing is ever dropped silently.
    Never sends. force = id of an "other" email the user says is from a host. Returns the number of new host emails, or None without an email login."""
    s = CFG["sender"]
    if not (s.get("email") and os.environ.get("SMTP_PASSWORD")):
        print("NO_EMAIL: connect your email on the Connections page once; Booked then checks replies by itself."); return None
    rows = DB.execute("select feed,name,coalesce(host,''),coalesce(email,'') from shows where status not in ('found','skipped','queued','approved')").fetchall()
    known = {r[0] for r in DB.execute("select id from mails where kind!='other'")}
    subjects = {plain(r[0]) for r in DB.execute("select distinct pitch_subject from shows where pitch_subject is not null and sent_at is not null")}
    guest = plain(CFG["guest"].get("name", "")); own = s["email"].lower()
    since = (now() - timedelta(days=45)).strftime("%d-%b-%Y"); fresh, other, spam = [], [], {}
    m = imaplib.IMAP4_SSL(s.get("imap_host") or "imap.gmail.com", timeout=30); m.login(own, os.environ["SMTP_PASSWORD"])
    dec = lambda v: re.sub(r"\s+", " ", str(email.header.make_header(email.header.decode_header(v or ""))))
    for folder in ("INBOX", "Spam", "Junk", "[Gmail]/Spam"):  # host replies often land in Spam
        if m.select(f'"{folder}"', readonly=True)[0] != "OK": continue
        ids = m.search(None, f"(SINCE {since})")[1][0].split()
        if not ids: continue
        for part in m.fetch(b",".join(ids), "(UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)])")[1]:
            if not isinstance(part, tuple): continue
            hd = email.message_from_bytes(part[1]); frm, subj = dec(hd["From"]), dec(hd["Subject"])
            addr = email.utils.parseaddr(frm)[1].lower(); mid = (hd["Message-ID"] or f"{addr}|{hd['Date']}|{subj}").strip()
            if not addr or addr == own: continue
            host = mid in known or mid == force or is_host(rows, guest, subjects, addr, frm, subj)
            if host and folder != "INBOX": spam.setdefault(folder, []).append(re.search(rb"UID (\d+)", part[0]).group(1).decode())
            if mid in known: continue
            try: when = email.utils.parsedate_to_datetime(hd["Date"]).astimezone(timezone.utc).isoformat()
            except Exception: when = now().isoformat()
            if not host:
                other.append((mid, "", frm, subj, "", when, folder, "other", 1, 1)); continue
            msg = email.message_from_bytes(m.fetch(part[0].split()[0], "(BODY.PEEK[])")[1][0][1]); body = mail_text(msg); known.add(mid)
            fresh.append((mid, match_show(rows, addr, frm, subj, body), frm, subj, body, when, folder, mail_kind(subj, body)))
    for folder, uids in spam.items(): rescue(m, folder, uids)
    m.logout()
    DB.executemany("insert or ignore into mails(id,feed,sender,subject,body,date,folder,kind,seen,done) values(?,?,?,?,?,?,?,?,?,?)", other)
    for r in fresh:  # the "no" label is only a guess, so it never files an email away or changes a show to declined
        DB.execute("insert or replace into mails(id,feed,sender,subject,body,date,folder,kind) values(?,?,?,?,?,?,?,?)", r)
        if r[1]: DB.execute("update shows set status='replied', replied_at=? where feed=? and status in ('sent','applied','followed_up','replied')", (r[5], r[1]))
    DB.commit(); kv("replies_checked", now().isoformat()); return len(fresh)

def print_replies():
    """New emails first, then everything still open, newest first. Asking again never hides an open reply."""
    q = "select m.id,coalesce(s.name,''),m.sender,m.subject,m.body,m.date,m.folder,m.kind,m.seen from mails m left join shows s on s.feed=m.feed where {} order by m.date desc"
    new, still = DB.execute(q.format("m.seen=0")).fetchall(), DB.execute(q.format("m.seen=1 and m.done=0")).fetchall()
    print(f"Checked the inbox and spam just now. {len(new)} new since the last time you asked, {len(still)} older still open.")
    for title, rows, size in (("NEW", new, 2500), ("STILL OPEN", still, 2500)):
        for i, name, frm, subj, body, when, folder, kind, _ in rows:
            print(f"\n=== {title} | {when[:16]} UTC | {name or 'show not matched'} | from {frm} | looks like: {kind}{'' if folder == 'INBOX' else ' | was in Spam'}\nid: {i}\nSubject: {subj}\n{body[:size]}")
    rest = DB.execute("select id,sender,subject from mails where kind='other' and date>? order by date desc", ((now() - timedelta(days=7)).isoformat(),)).fetchall()
    print(f"\n=== OTHER | {len(rest)} emails in the last 7 days that do not look like a host. If one is, run: python3 engine.py host MAIL_ID")
    for i, frm, subj in rest: print(f"{frm} | {subj} | id: {i}")
    DB.execute("update mails set seen=1"); DB.commit()

SHARED = ("found", "sent", "followed_up", "applied", "replied", "booked", "recorded", "live", "declined", "bounced")
SHOW_COLS = ("feed", "name", "host", "email", "apple_url", "last_ep", "recent", "guest_ratio", "fit", "score", "status", "pitch_subject", "pitch_body", "sent_at", "replied_at", "note")
WANTS = {"paid": "Wants a fee", "pick a time": "Interested: pick a time", "form": "Wants a form filled in", "calendar": "Sent a calendar invite", "later": "Has the pitch, may reach out"}

def share(path):
    """Writes the results as one file for the guest: shows, dates and pitches. Never emails, chats, unsent drafts, passwords or the sender's details."""
    me = [x.lower() for x in (CFG["sender"].get("email"), CFG["sender"].get("name"), (CFG["sender"].get("name") or "").split(" ")[0]) if x]
    shows = []
    for r in DB.execute(f"select {','.join(SHOW_COLS)} from shows where status in ({','.join('?' * len(SHARED))})", SHARED):
        s = dict(zip(SHOW_COLS, r))
        if s["status"] == "replied":
            k = DB.execute("select kind from mails where feed=? and kind not in ('read','other','message') order by date desc limit 1", (s["feed"],)).fetchone()
            s["note"] = WANTS.get(k[0] if k else "", "Replied")
        elif s["status"] not in ("booked", "recorded", "live"): s["note"] = ""  # working notes stay private
        shows.append(s)
    guest = {}
    for f in ("profile.md", "proof.md", "audience.md", "topics.md", "voice.md"):  # not boundaries, goals or rules: those are the booker's own notes
        p = os.path.join(HERE, "guest", f)
        if os.path.exists(p): guest[f] = "\n".join(l for l in open(p).read().splitlines() if not any(x in l.lower() for x in me))
    json.dump({"booked_copy": 1, "made": now().isoformat(), "config": {k: CFG[k] for k in ("guest", "search_terms", "fit_keywords") if k in CFG}, "shows": shows, "guest": guest}, open(path, "w"), ensure_ascii=False, indent=1)
    print(len(shows))

def open_copy(path):
    """Adds a shared copy to this workspace. Keeps the old files in before-copy-<time>, and turns practice mode on so nothing sends by itself."""
    d = json.load(open(path))
    if d.get("booked_copy") != 1: sys.exit("not a Booked copy")
    old = os.path.join(HERE, "before-copy-" + now().strftime("%Y%m%d-%H%M%S")); os.makedirs(old)
    DB.execute("vacuum into ?", (os.path.join(old, "engine.db"),))
    shutil.copy(os.path.join(HERE, "config.json"), old)
    if os.path.isdir(os.path.join(HERE, "guest")): shutil.copytree(os.path.join(HERE, "guest"), os.path.join(old, "guest"))
    rows = [[s.get(c) for c in SHOW_COLS] for s in d["shows"] if s.get("status") in SHARED]
    DB.executemany(f"insert or replace into shows({','.join(SHOW_COLS)}) values({','.join('?' * len(SHOW_COLS))})", rows); DB.commit()
    os.makedirs(os.path.join(HERE, "guest"), exist_ok=True)
    for f, text in d["guest"].items():
        if re.fullmatch(r"[a-z]+\.md", f): open(os.path.join(HERE, "guest", f), "w").write(text)
    cfg = {**CFG, **{k: v for k, v in d["config"].items() if k in ("guest", "search_terms", "fit_keywords")}, "dry_run": True}
    json.dump(cfg, open(os.path.join(HERE, "config.json"), "w"), indent=2)
    print(len(rows))

def follow_up():
    cutoff = (now() - timedelta(days=CFG["followup_after_days"])).isoformat()
    for feed, mail, subj, host in DB.execute("select feed,email,pitch_subject,host from shows where status='sent' and sent_at<?", (cutoff,)).fetchall():
        first = (host or "there").split()[0]
        smtp_send(mail, subj, CFG["followup_text"].replace("{first}", first), reply_to_subject=True)
        DB.execute("update shows set status='followed_up', followup_at=? where feed=?", (now().isoformat(), feed)); DB.commit()

def run():
    if kv("switch") != "on": print("engine is OFF. Nothing sent."); return
    check_replies(); follow_up()
    if DB.execute("select count(*) from shows where status='found'").fetchone()[0] < 5: discover()
    if DB.execute("select count(*) from shows where status in ('queued','approved')").fetchone()[0] < CFG["daily_cap"]:
        make_pitches(CFG["daily_cap"])
    send_approved(); status()

def status():
    c = dict(DB.execute("select status,count(*) from shows group by status").fetchall())
    print(f"switch: {kv('switch') or 'off'} | mode: {CFG['mode']} | dry_run: {CFG.get('dry_run', True)} | sent today: {sent_today()}/{CFG['daily_cap']}")
    print("pipeline:", ", ".join(f"{k} {v}" for k, v in sorted(c.items())))

def dashboard():
    rows = DB.execute("select name,host,email,last_ep,round(score),status,pitch_subject,note,apple_url from shows where status!='skipped' order by score desc").fetchall()
    tr = "".join(f"<tr><td><a href='{html.escape(r[8])}'>{html.escape(r[0])}</a><br><small>{html.escape(r[1])}</small></td><td>{r[3][:10]}</td><td>{r[4]}</td><td><b>{r[5]}</b></td><td>{html.escape(r[6] or r[7] or '')}</td></tr>" for r in rows)
    open(os.path.join(HERE, "dashboard.html"), "w").write(f"<meta charset=utf-8><title>Podcast Engine</title><style>body{{font:14px system-ui;margin:24px}}td,th{{padding:6px 10px;border-bottom:1px solid #ddd;text-align:left;vertical-align:top}}</style><h2>Podcast Engine: {kv('switch') or 'off'}</h2><table><tr><th>Show</th><th>Last ep</th><th>Score</th><th>Status</th><th>Pitch / note</th></tr>{tr}</table>")
    print("wrote dashboard.html")

if __name__ == "__main__":
    a = sys.argv[1:] or ["status"]
    if a[0] in ("on", "off"): kv("switch", a[0]); status()
    elif a[0] == "queue":
        for i, (n, s, b) in enumerate(DB.execute("select name,pitch_subject,pitch_body from shows where status='queued' order by score desc")):
            print(f"\n[{i}] {n}\nSubject: {s}\n{b}")
    elif a[0] == "approve":
        q = DB.execute("select feed from shows where status='queued' order by score desc").fetchall()
        pick = q if a[1] == "all" else [q[int(a[1])]]
        for (f,) in pick: DB.execute("update shows set status='approved' where feed=?", (f,))
        DB.commit(); print(f"approved {len(pick)}")
    elif a[0] == "export":  # JSON for the app
        cols = ["feed","name","host","email","apple_url","last_ep","recent","guest_ratio","fit","score","status","pitch_subject","pitch_body","sent_at","followup_at","replied_at","note"]
        print(json.dumps([dict(zip(cols, r)) for r in DB.execute(f"select {','.join(cols)} from shows where status!='skipped' order by score desc")]))
    elif a[0] == "set":  # set FEED STATUS  (approved, queued, booked, recorded, live, declined)
        assert a[2] in ("approved", "queued", "applied", "booked", "recorded", "live", "declined", "replied"), "unknown status"
        DB.execute("update shows set status=? where feed=?", (a[2], a[1])); DB.commit(); print("ok")
    elif a[0] == "applied":  # applied NAME URL [NOTE]  - logs a submitted guest application (or a calendar link left for the guest)
        DB.execute("insert or ignore into shows(feed,name,status) values(?,?,?)", ("form:" + a[2], a[1], "applied"))
        DB.execute("update shows set status='applied', name=?, note=?, sent_at=coalesce(sent_at,?) where feed=?", (a[1], a[3] if len(a) > 3 else a[2], now().isoformat(), "form:" + a[2])); DB.commit(); print("ok")
    elif a[0] == "applied-list":  # every application already made, so nothing is applied to twice
        for r in DB.execute("select name, feed, status, note from shows where feed like 'form:%' or feed like 'manual:%'"): print(" | ".join(str(x) for x in r))
    elif a[0] == "edit":  # edit FEED < {"subject":..,"body":..}
        d = json.load(sys.stdin)
        DB.execute("update shows set pitch_subject=?, pitch_body=? where feed=?", (d["subject"], d["body"], a[1])); DB.commit(); print("ok")
    elif a[0] == "send":  # send FEED now (must be approved; counts toward daily_cap)
        r = DB.execute("select email,pitch_subject,pitch_body from shows where feed=? and status='approved'", (a[1],)).fetchone()
        if not r: sys.exit("not approved")
        if sent_today() >= CFG["daily_cap"]: sys.exit("daily cap reached")
        smtp_send(*r)
        if not CFG.get("dry_run", True):
            DB.execute("update shows set status='sent', sent_at=?, followup_at=? where feed=?", (now().isoformat(), (now() + timedelta(days=CFG["followup_after_days"])).isoformat(), a[1])); DB.commit()
        print("sent" if not CFG.get("dry_run", True) else "dry run: nothing sent")
    elif a[0] == "replies":  # check the inbox now and print every host reply in full
        if check_replies() is None: sys.exit(2)
        print_replies()
    elif a[0] == "poll":  # the app's quiet background check: stores new replies, prints how many
        n = check_replies()
        if n is None: sys.exit(2)
        print(n)
    elif a[0] == "host":  # host MAIL_ID  - the user says this "other" email is from a host: read it in full and open it
        if check_replies(force=a[1]) is None: sys.exit(2)
        print("ok")
    elif a[0] == "mails":  # JSON for the app
        cols = ["id", "feed", "sender", "subject", "body", "date", "folder", "kind", "seen", "done"]
        print(json.dumps({"checked": kv("replies_checked"), "mails": [dict(zip(cols + ["show"], r)) for r in DB.execute(f"select {','.join('m.' + c for c in cols)}, s.name from mails m left join shows s on s.feed=m.feed order by m.date desc")]}))
    elif a[0] == "share": share(a[1])
    elif a[0] == "open-copy": open_copy(a[1])
    elif a[0] == "done":  # done MAIL_ID [0]  - dealt with, take it off the open list (0 puts it back)
        DB.execute("update mails set done=?, seen=1 where id=?", (0 if a[2:] == ["0"] else 1, a[1])); DB.commit(); print("ok")
    else: {"run": run, "discover": discover, "status": status, "dashboard": dashboard}[a[0]]()
