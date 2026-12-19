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
import re, email.header, json, os, re, sqlite3, subprocess, sys, time, smtplib, imaplib, email.utils, email, html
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

def check_replies():
    """Reading the inbox is always safe, so it ignores the on/off switch and practice mode. Returns {feed: latest reply text}."""
    s = CFG["sender"]
    if not (s.get("email") and os.environ.get("SMTP_PASSWORD")):
        print("NO_EMAIL: connect your email on the Connections page once; Booked then checks replies by itself."); return None
    m = imaplib.IMAP4_SSL(s.get("imap_host", "imap.gmail.com")); m.login(s["email"], os.environ["SMTP_PASSWORD"])
    # Host replies often land in Spam, so both folders are read.
    folders = ["INBOX"] + [f for f in ("Spam", "Junk", "[Gmail]/Spam") if m.select(f'"{f}"', readonly=True)[0] == "OK"]
    found = {}
    rows = DB.execute("select feed,email,pitch_subject from shows where status in ('sent','followed_up','replied') and email!=''").fetchall()
    for folder in folders:
        m.select(f'"{folder}"', readonly=True)
        for feed, mail, subj in rows:
            if feed in found: continue
            # shortcut: matches the pitched address only; a producer replying from another address is caught by the requests reader.
            typ, ids = m.search(None, f'(FROM "{mail}")')
            ids = [i for i in (ids[0].split() if ids and ids[0] else [])]
            for i in reversed(ids):
                _, data = m.fetch(i, "(BODY.PEEK[])")
                msg = email.message_from_bytes(data[0][1])
                if s["email"].lower() in (msg.get("From", "")).lower(): continue  # our own sent copy
                part = next((p for p in msg.walk() if p.get_content_type() == "text/plain"), msg)
                found[feed] = (msg.get("Subject", "") + (" [in Spam]" if folder != "INBOX" else ""), (part.get_payload(decode=True) or b"").decode(errors="ignore").strip()[:3000])
                DB.execute("update shows set status='replied', replied_at=coalesce(replied_at,?) where feed=? and status in ('sent','followed_up')", (now().isoformat(), feed))
                break
    DB.commit(); m.logout(); return found

def other_replies(seen):
    """Replies to our pitches from an address we did not pitch (a producer or assistant). Printed for the agent; statuses are not changed."""
    s = CFG["sender"]; out = []
    m = imaplib.IMAP4_SSL(s.get("imap_host", "imap.gmail.com")); m.login(s["email"], os.environ["SMTP_PASSWORD"])
    pitched = {e.lower() for (e,) in DB.execute("select email from shows where email!=''")}
    since = (now() - timedelta(days=21)).strftime("%d-%b-%Y")
    for folder in ["INBOX", "Spam", "Junk", "[Gmail]/Spam"]:
        if m.select(f'"{folder}"', readonly=True)[0] != "OK": continue
        _, ids = m.search(None, f'(SINCE {since} SUBJECT "Re:")')
        for i in (ids[0].split() if ids and ids[0] else []):
            msg = email.message_from_bytes(m.fetch(i, "(BODY.PEEK[])")[1][0][1])
            frm = msg.get("From", ""); addr = (re.findall(r"[\w.+-]+@[\w.-]+", frm) or [""])[0].lower()
            if addr in pitched or addr == s["email"].lower(): continue
            subj = str(email.header.make_header(email.header.decode_header(msg.get("Subject", ""))))
            if not any(w in subj.lower() for w in ("guest", "podcast", "episode", "show")): continue
            part = next((p for p in msg.walk() if p.get_content_type() == "text/plain"), msg)
            out.append((frm + (" [in Spam]" if folder != "INBOX" else ""), subj, (part.get_payload(decode=True) or b"").decode(errors="ignore").strip()[:2000]))
    m.logout(); return out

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
        r = check_replies()
        if r is None: sys.exit(2)
        names = dict(DB.execute("select feed,name||' ('||coalesce(host,'')||')' from shows").fetchall())
        pending = DB.execute("select count(*) from shows where status in ('sent','followed_up')").fetchone()[0]
        print(f"{len(r)} replies, {pending} pitches still waiting.")
        for f, (subj, body) in r.items(): print(f"\n=== {names.get(f, f)} | {subj}\n{body}")
        for frm, subj, body in other_replies(set(r)): print(f"\n=== UNMATCHED reply from {frm} | {subj}\n{body}")
    else: {"run": run, "discover": discover, "status": status, "dashboard": dashboard}[a[0]]()
