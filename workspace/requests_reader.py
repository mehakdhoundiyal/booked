#!/usr/bin/env python3
"""Journalist-request reader. Pulls HARO / MentionMatch / Qwoted / Featured emails,
splits each into individual requests, scores every request against the guest's
expertise, and drafts an answer for the strong ones. Nothing is sent.

  python3 requests_reader.py fetch          # IMAP pull into inbox/ (needs SMTP_PASSWORD = Gmail app password)
  python3 requests_reader.py process        # read inbox/*.txt, score + draft
  python3 requests_reader.py queue          # show drafted answers, best first
"""
import os, sys, json, re, glob, imaplib, email, sqlite3, hashlib
from email.header import decode_header
from engine import CFG, llm, HERE, DB, smtp_send
import time

INBOX = os.path.join(HERE, "inbox"); os.makedirs(INBOX, exist_ok=True)
SENDERS = ["helpareporter.com", "mentionmatch.com", "qwoted.com", "featured.com", "podcastguests.com", "podmatch.com", "matchmaker.fm"]
DB.execute("""create table if not exists requests(id text primary key, source text, outlet text, journalist text,
  reply_to text, deadline text, query text, score int, reason text, answer text, status text default 'new', file text)""")

def text_of(msg):
    parts = msg.walk() if msg.is_multipart() else [msg]
    plain = [p for p in parts if p.get_content_type() == "text/plain"]
    p = plain[0] if plain else next(m for m in (msg.walk() if msg.is_multipart() else [msg]) if m.get_content_type() == "text/html")
    t = p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
    return re.sub(r"<[^>]+>", " ", t) if p.get_content_type() == "text/html" else t

def fetch():
    s = CFG["sender"]
    m = imaplib.IMAP4_SSL(s.get("imap_host", "imap.gmail.com")); m.login(s["email"], os.environ["SMTP_PASSWORD"]); m.select("INBOX")
    n = 0
    for dom in SENDERS:
        _, ids = m.search(None, f'(FROM "{dom}" SINCE "{time.strftime("%d-%b-%Y", time.gmtime(time.time() - 3*86400))}")')
        for i in ids[0].split():
            _, d = m.fetch(i, "(RFC822)"); msg = email.message_from_bytes(d[0][1])
            subj = "".join(x.decode(c or "utf-8") if isinstance(x, bytes) else x for x, c in decode_header(msg["Subject"] or ""))
            body = f"FROM: {msg['From']}\nSUBJECT: {subj}\n\n{text_of(msg)}"
            path = os.path.join(INBOX, hashlib.sha1(body.encode()).hexdigest()[:12] + ".txt")
            if not os.path.exists(path): open(path, "w").write(body); n += 1
    print(f"fetch: {n} new emails")

PROMPT = """You read emails from request services: journalist requests (HARO, MentionMatch, Qwoted, Featured) and
podcast hosts looking for guests (Podcast Guests newsletter, PodMatch, MatchMaker, Qwoted podcast requests).
Split this email into the individual requests it contains (a podcast host seeking guests counts as a request). Ignore welcome, verification, ads and
account emails (return []). For each request decide how well this expert can answer it.

Expert: {name}
Facts (the ONLY claims you may use, never invent numbers, clients or results): {facts}
Angles: {angles}

Score 0-10: 10 = the request is squarely his expertise and he has a specific fact to offer; 6 = relevant but
generic; below 5 = not his field. Only for score >= 7, write the answer the journalist asked for: lead with the
direct answer in one line, then 2-4 short specific points built only from the facts, under 170 words, plain words,
then a one-line credential with his name and title. It is sent by his booker {booker}, so write it as the
booker introducing him in the third person ("{name} can speak to..."), never as him. If the request asks for something he doesn't have
(a statistic, a client story, a specific credential), score it below 7.
Strict sourcing: every factual sentence must restate a fact above word for word in meaning. Opinions may only
restate the Angles above. Never add reasons, margins, valuations, revenue ranges or descriptions that are not
written there, and never move a fact from one company to another (one company's facts stay with that company).

Return JSON only: [{{"outlet":"","journalist":"","reply_to":"email, response link or the show's guest application link","deadline":"",
"query":"the request in one or two sentences","score":0,"reason":"one line","answer":""}}]

EMAIL:
{email}"""

def process():
    g = CFG["guest"]; new = 0
    done = {r[0] for r in DB.execute("select distinct file from requests")}
    for path in sorted(glob.glob(os.path.join(INBOX, "*.txt"))):
        f = os.path.basename(path)
        if f in done: continue
        raw = llm(PROMPT.format(booker=CFG["sender"].get("name", "his team"), name=g["name"], facts=g["facts"], angles=g["angles"], email=open(path).read()[:30000]))
        m = re.search(r"\[.*\]", raw, re.S)
        items = json.loads(m.group(0), strict=False) if m else []
        src = re.search(r"FROM: .*?@([\w.]+)", open(path).read()); src = src.group(1) if src else ""
        for it in items:
            rid = hashlib.sha1((it.get("query", "") + it.get("reply_to", "")).encode()).hexdigest()[:10]
            DB.execute("insert or ignore into requests(id,source,outlet,journalist,reply_to,deadline,query,score,reason,answer,file) values(?,?,?,?,?,?,?,?,?,?,?)",
                       (rid, src, it.get("outlet"), it.get("journalist"), it.get("reply_to"), it.get("deadline"),
                        it.get("query"), int(it.get("score") or 0), it.get("reason"), it.get("answer") or "", f))
            new += 1
        if not items:  # remember non-request emails so they aren't re-read
            DB.execute("insert or ignore into requests(id,source,query,score,status,file) values(?,?,?,?,?,?)", ("skip-" + f, src, "(no requests)", 0, "skip", f))
        DB.commit()
    print(f"process: {new} requests read")

def auto_answer():
    """If the user switched on auto_answer: email the drafted answer to every strong request that gave an email
    address (form and platform links stay on the Requests page). Capped per day; each request is answered once."""
    if not CFG.get("auto_answer"): return
    s = CFG["sender"]; cap = CFG.get("auto_answer_daily_cap", 10)
    today = DB.execute("select count(*) from requests where status='answered' and reason like '%auto-sent ' || date('now') || '%'").fetchone()[0]
    rows = DB.execute("select id,outlet,journalist,reply_to,answer from requests where status='new' and score>=7 and answer!='' order by score desc").fetchall()
    for rid, outlet, who, to, answer in rows:
        if today >= cap: break
        m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", to or "")
        if not m: continue
        first = (who or "").split()[0] if (who or "").strip() else "there"
        body = f"Hi {first},\n\n{answer.strip()}\n\nBest,\n{s['name']}\n{s.get('role', '')}".strip()
        smtp_send(m.group(0), f"{CFG['guest']['name']} for {outlet or 'your request'}", body)
        if CFG.get("dry_run", True): continue  # practice mode: nothing went out, so keep it open
        DB.execute("update requests set status='answered', reason=coalesce(reason,'')||' | auto-sent '||date('now') where id=?", (rid,)); DB.commit()
        today += 1; print(f"answered {outlet} -> {m.group(0)}")

def run():  # what the app calls every hour: pull new emails, read them, draft answers, send the strong ones
    if not os.environ.get("SMTP_PASSWORD"): print("NO_EMAIL"); return
    fetch(); process(); auto_answer()

def export():
    cols = ["id", "source", "outlet", "journalist", "reply_to", "deadline", "query", "score", "reason", "answer", "status"]
    print(json.dumps([dict(zip(cols, r)) for r in DB.execute(f"select {','.join(cols)} from requests where status in ('new','answered') and score>=7 order by status, score desc")]))

def queue():
    rows = DB.execute("select id,score,outlet,journalist,deadline,reply_to,query,reason,answer from requests where status='new' and score>=7 order by score desc").fetchall()
    for r in rows:
        print(f"\n[{r[0]}] {r[1]}/10  {r[2]} ({r[3]})  deadline: {r[4]}\n  reply: {r[5]}\n  ASK: {r[6]}\n  WHY: {r[7]}\n---\n{r[8]}")
    total = DB.execute("select count(*) from requests where status!='skip'").fetchone()[0]
    print(f"\n{len(rows)} strong matches out of {total} requests read")

if __name__ == "__main__":
    a = sys.argv[1:] or ["queue"]
    if a[0] == "set":  # set ID answered|dismissed
        assert a[2] in ("answered", "dismissed", "new"); DB.execute("update requests set status=? where id=?", (a[2], a[1])); DB.commit(); print("ok")
    else: {"fetch": fetch, "process": process, "queue": queue, "run": run, "export": export}[a[0]]()
