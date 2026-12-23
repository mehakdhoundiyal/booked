"""Run: python3 tests/test_copy.py  - a shared copy carries results and nothing private, and opening one loses nothing."""
import glob, json, os, shutil, subprocess, sys, tempfile
w = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "workspace")
def ws(cfg):
    d = tempfile.mkdtemp(); shutil.copy(os.path.join(w, "engine.py"), d); os.makedirs(d + "/guest")
    json.dump({**json.load(open(os.path.join(w, "config.json"))), **cfg}, open(d + "/config.json", "w")); return d
def run(d, *a): return subprocess.run([sys.executable, "engine.py", *a], cwd=d, capture_output=True, text=True)
a = ws({"guest": {"name": "Kim Guest"}, "sender": {"name": "Pat Booker", "email": "pat@example.com"}, "dry_run": False}); run(a, "status")
import sqlite3
db = sqlite3.connect(a + "/engine.db")
db.executemany("insert into shows(feed,name,status,note,pitch_body) values(?,?,?,?,?)", [("1", "Yes Show", "booked", "Fri 10am", ""), ("2", "Reply Show", "replied", "secret note", "hi"), ("3", "Draft Show", "approved", "", "unsent"), ("4", "Sent Show", "sent", "secret note", "hi")])
db.execute("insert into mails(id,feed,sender,body,kind,date) values('m','2','host@example.com','secret mail','paid','2026')"); db.commit(); db.close()
open(a + "/guest/profile.md", "w").write("Kim builds robots\nContact: Pat, pat@example.com"); open(a + "/guest/boundaries.md", "w").write("secret boundary")
f = a + "/copy.json"; assert run(a, "share", f).stdout.strip() == "3"
t = open(f).read(); assert "Kim builds robots" in t and "Fri 10am" in t and "Wants a fee" in t
assert not any(x in t for x in ("secret", "pat@", "Pat", "unsent", "Draft Show", "host@"))
b = ws({"guest": {"name": ""}, "sender": {"email": "kim@example.com"}, "dry_run": False}); run(b, "status")
db = sqlite3.connect(b + "/engine.db"); db.execute("insert into shows(feed,name,status) values('9','Mine','sent')"); db.commit(); db.close()
r = run(b, "open-copy", f); assert r.stdout.strip() == "3", r.stderr
c = json.load(open(b + "/config.json")); assert c["dry_run"] and c["sender"]["email"] == "kim@example.com" and c["guest"]["name"] == "Kim Guest"
assert sqlite3.connect(b + "/engine.db").execute("select count(*) from shows").fetchone()[0] == 4 and glob.glob(b + "/before-copy-*/engine.db")
open(f, "w").write("{}"); assert run(b, "open-copy", f).returncode
print("ok")
