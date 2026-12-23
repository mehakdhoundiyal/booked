"""Run: python3 tests/test_replies.py  - reply matching and labels, no network."""
import os, shutil, sys, tempfile
from email.message import EmailMessage
t = tempfile.mkdtemp(); w = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "workspace")
for f in ("engine.py", "config.json"): shutil.copy(os.path.join(w, f), t)
sys.path.insert(0, t); import engine as e
rows = [("a", "The Sunny Side Show", "Ann & Bo Lee", ""), ("b", "Big Deal", "Cy Fox", "cy@dealtalk.fm"), ("c", "Marketing Every Day", "", "")]
assert e.match_show(rows, "cy@dealtalk.fm", "Cy", "hi", "") == "b"
assert e.match_show(rows, "producer@dealtalk.fm", "Kim", "hi", "") == "b"
assert e.match_show(rows, "team@mail.x.com", "Ann // Sunny Side", "Did you get it?", "") == "a"
assert e.match_show(rows, "z@x.com", "Zed", "big deal today", "") == ""      # short titles never match on their own
assert e.match_show(rows, "z@example.com", "Zed", "Re: application", "a good fit for Marketing Every Day.") == "c"
assert e.match_show(rows, "z@example.com", "Zed", "hello", "nothing") == ""
assert e.mail_kind("Re: x", "We're going to pass.") == "no"
assert e.mail_kind("x", "We have what I need for now and will reach out if I need any more.") == "later"
assert e.mail_kind("x", "Not looking for guests, but we will keep you in mind") == "no"
assert e.mail_kind("Re: x", "We have a $75 sponsored interview option") == "paid"
assert e.mail_kind("x", "please book a 15-minute call") == "pick a time"
assert e.mail_kind("x", "Please complete this form") == "form"
assert e.mail_kind("Updated invitation: x", "") == "calendar"
H = lambda a, f, sub: e.is_host(rows, "kim guest", {"guest idea: x"}, a, f, sub)
assert H("n@qwoted.com", "Ann via Qwoted", "Ann just messaged you") and H("n@qwoted.com", "Qwoted", "Ann from Show read your pitch!")
assert H("new@elsewhere.com", "Jo", "Re: Guest idea: x") and H("new@elsewhere.com", "Jo", "About Kim Guest")
assert not H("n@qwoted.com", "Qwoted", "Forbes: new requests") and not H("news@shop.com", "Shop", "Sale")
m = EmailMessage(); m.set_content("Yes please.\n\nOn Fri, Dec 18, 2026 at 3:42 PM Me <\nme@x.com> wrote:\n> $5 fee")
assert e.mail_text(m) == "Yes please."
class Box:  # a mailbox whose second copy fails
    capabilities = ("UIDPLUS",); log = []
    def select(self, f): return ("OK", [])
    def uid(self, *a): self.log.append(a[:2]); return ("NO" if a[:2] == ("COPY", "2") else "OK", [])
e.rescue(Box(), "Spam", ["1", "2"])
assert Box.log == [("COPY", "1"), ("STORE", "1"), ("EXPUNGE", "1"), ("COPY", "2")]  # a failed copy never deletes
print("ok")
