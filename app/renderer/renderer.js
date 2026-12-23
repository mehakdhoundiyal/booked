// Booked renderer: 9 pages over the workspace, plus Claude chat in the Studio.
const B = window.booked;
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const day = (s) => (s || "").slice(0, 10);
const h = (html) => { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; };

const STAGES = [["found", "Found"], ["queued", "Pitch drafted"], ["approved", "Approved"], ["sent", "Sent"], ["applied", "Applied"], ["followed_up", "Followed up"], ["replied", "Replied"], ["booked", "Booked"], ["recorded", "Recorded"], ["live", "Live"]];
const PAGES = [
  ["studio", "Today"], ["requests", "Requests"], ["pipeline", "Pipeline"], ["shows", "Shows"], ["pitches", "Pitches"], ["inbox", "Inbox"],
  ["platforms", "Platforms"], ["brain", "Guest Brain"], ["results", "Results"], ["connections", "Connections"],
];
document.addEventListener("input", (e) => { if (!chat.contains(e.target)) e.target.dataset.dirty = 1; });  // unsaved typing holds back an automatic update
let page = localStorage.page || "studio", shows = [], requests = [], inbox = { checked: null, mails: [] };
const openMails = () => inbox.mails.filter((x) => !x.done);

// ---------- chat (lives across page switches) ----------
const chat = h(`<div class="chat"><div class="log"></div>
  <div class="quick"></div>
  <div class="composer"><textarea placeholder="Ask Booked… e.g. pitch 4 more shows"></textarea>
  <div style="display:flex;flex-direction:column;gap:6px"><button class="primary">Send</button><button class="stop" hidden>Stop</button></div></div></div>`);
const log = $(".log", chat), box = $("textarea", chat), sendBtn = $(".primary", chat), stopBtn = $(".stop", chat);
let chatId = null, working = false, cur = null;
// Every conversation is listed in the left sidebar, newest first; the one on screen is highlighted.
async function loadHist() {
  const list = await B.chats.list();
  $("#chats").innerHTML = list.map((c) => `<a data-c="${esc(c.id)}" class="${page === "chat" && c.id === chatId ? "on" : ""}" title="${esc(c.title)}"><span>${esc(c.title)}</span><small>${new Date(c.updated).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</small></a>`).join("") || `<p class="small">Your chats appear here.</p>`;
  for (const a of document.querySelectorAll("#chats a")) a.onclick = () => { if (a.dataset.c !== chatId) openChat(a.dataset.c); go("chat"); };
  return list;
}
async function openChat(id) {
  if (working) return;
  const c = id && await B.chats.get(id); log.innerHTML = ""; chatId = c ? c.id : null;
  if (!c) bubble("", "New conversation. What should I do?");
  else for (const [who, t] of c.msgs) { if (who === "me") bubble("me", t); else bubble("", "").innerHTML = md(t); }
  loadHist();
}
$(".newchat").onclick = () => { openChat(null); go("chat"); box.focus(); };
loadHist().then((l) => l.length && openChat(l[0].id));
const QUICK = ["/continue", "Set me up", "Find shows", "Apply me to 10 shows", "Draft 4 pitches", "Check replies", "Follow-ups due", "Write my platform profiles", "/done"];
for (const q of QUICK) { const b = h(`<button>${q}</button>`); b.onclick = () => ask(q === "Set me up" ? "/start" : q); $(".quick", chat).append(b); }
// shortcut: tiny markdown (bold, bullets, numbered, headings, links); swap for a library if replies get richer
function md(text) {
  const inl = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank">$1</a>').replace(/(^|[\s(])(https?:\/\/[^\s)<]+)/g, '$1<a href="$2" target="_blank">$2</a>');
  let out = "", list = null;
  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*\|/.test(line)) { // markdown table
      if (list) { out += `</${list}>`; list = null; }
      const rows = []; while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(lines[i++]); i--;
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const body = rows.filter((r) => !/^\s*\|[\s:|-]+\|\s*$/.test(r));
      out += "<table>" + body.map((r, k) => "<tr>" + cells(r).map((c) => k ? `<td>${inl(c)}</td>` : `<th>${inl(c)}</th>`).join("") + "</tr>").join("") + "</table>";
      continue;
    }
    const b = line.match(/^\s*[-*]\s+(.*)/), n = line.match(/^\s*\d+\.\s+(.*)/), hd = line.match(/^#{1,4}\s+(.*)/);
    const want = b ? "ul" : n ? "ol" : null;
    if (list && list !== want) { out += `</${list}>`; list = null; }
    if (want) { if (!list) { out += `<${want}>`; list = want; } out += `<li>${inl((b || n)[1])}</li>`; }
    else if (hd) out += `<h4>${inl(hd[1])}</h4>`;
    else if (line.trim()) out += `<p>${inl(line)}</p>`;
  }
  return out + (list ? `</${list}>` : "");
}
const friendly = (t) => /chrome/i.test(t) ? "Working in Chrome…" : /Bash|engine/i.test(t) ? "Checking your data…" : /Read|Grep|Glob/i.test(t) ? "Reading your notes…" : "Working…";
function bubble(cls, text) { const d = h(`<div class="msg ${cls}"></div>`); d.textContent = text; log.append(d); log.scrollTop = 1e9; return d; }
B.claude.hasToken().then((t) => { if (!t) log.append(signIn("First, connect Booked to your Claude account.")); });
bubble("", "Hi, I'm Booked, your podcast booking department. New here? Press “Set me up” and I'll ask you about 17 questions to learn what makes you worth booking. Nothing is ever sent without your yes.");
async function ask(text) {
  if (!text.trim() || working) return;
  if (page !== "chat") go("chat");
  bubble("me", text); box.value = ""; working = true; sendBtn.disabled = true; stopBtn.hidden = false; cur = null;
  const thinking = bubble("tool", "Working…");
  const r = await B.chat.send(text, chatId); if (r.chatId && r.chatId !== chatId) { chatId = r.chatId; loadHist(); }
  if (!r.ok) { thinking.textContent = r.err; done(); }
}
function done() { working = false; sendBtn.disabled = false; stopBtn.hidden = true; refresh(); }
B.chat.on((ev) => {
  const t = log.lastElementChild; if (t && t.textContent === "Working…") t.remove();
  if (ev.type === "text") { cur = bubble("", ""); cur.innerHTML = md(ev.text); }
  else if (ev.type === "tool") { const l = log.lastElementChild; const f = friendly(ev.text); if (l && l.classList.contains("tool")) l.textContent = f; else bubble("tool", f); }
  else if (ev.type === "error") bubble("err", ev.text);
  else if (ev.type === "login") { log.append(signIn(ev.text)); log.scrollTop = 1e9; }
  else if (ev.type === "login-ok") { for (const c of document.querySelectorAll(".signin")) c.remove(); bubble("", "✓ You're signed in to Claude for a year. Ask me anything."); foot(); if (page === "connections") render(); }
  else if (ev.type === "replies") { if (!$("#main [data-dirty]")) refresh(); }  // never wipe what the user is typing
  else if (ev.type === "done") done();
});
sendBtn.onclick = () => ask(box.value);
stopBtn.onclick = () => B.chat.stop();
box.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(box.value); } };

// One sign-in card, used in chat and on Connections: opens Terminal on `claude setup-token`, then takes the pasted token.
function signIn(note) {
  const c = h(`<div class="card signin" style="max-width:520px"><b>Sign in to Claude</b><p class="small">${esc(note || "")} Press the button and approve in your browser. Booked saves the sign-in by itself (in your Mac's keychain) and it lasts a year.</p>
    <div class="row"><button class="primary go">Sign in to Claude</button></div>
    <details style="margin-top:8px"><summary class="small">Didn't work? Paste the code instead</summary><div class="row" style="margin-top:6px"><input class="tok" type="password" placeholder="Paste token (sk-ant-…)" style="flex:1"><button class="save">Save</button></div></details><span class="small out"></span></div>`);
  $(".go", c).onclick = () => B.claude.login();
  $(".save", c).onclick = async () => {
    const ok = await B.claude.token($(".tok", c).value); $(".tok", c).value = "";
    $(".out", c).textContent = ok ? "Signed in. You can chat now." : "That doesn't look like a Claude token. It starts with sk-ant-.";
    if (ok) foot();
  };
  return c;
}

// ---------- shell ----------
function counts() { const c = {}; for (const s of shows) c[s.status] = (c[s.status] || 0) + 1; return c; }
function nav() {
  const c = counts(), badge = { requests: requests.filter((r) => r.status === "new").length, pitches: (c.queued || 0) + (c.approved || 0), inbox: openMails().length };
  $("#nav").innerHTML = PAGES.map(([id, label]) => `<a data-p="${id}" class="${id === page ? "on" : ""}">${label}${badge[id] ? `<span class="n">${badge[id]}</span>` : ""}</a>`).join("");
  for (const a of document.querySelectorAll("#nav a")) a.onclick = () => go(a.dataset.p);
}
async function foot() {
  const [cfg, claude, key, tok] = await Promise.all([B.config.get(), B.claudeCheck(), B.key.has(), B.claude.hasToken()]);
  $("#foot").innerHTML = `<div><span class="dot ${claude && tok ? "on" : ""}"></span>Claude ${!claude ? "not installed" : tok ? "signed in" : "installed"}</div>
   <div><span class="dot ${key && cfg.sender?.email ? "on" : ""}"></span>${esc(cfg.sender?.email || "No sender yet")}</div>
   <div><span class="dot ${cfg.dry_run ? "" : "on"}"></span>${cfg.dry_run ? "Practice mode (nothing sends)" : "Live sending"}</div>`;
}
async function refresh() { [shows, requests, inbox] = await Promise.all([B.shows.list(), B.requests.list(), B.mails.list()]); nav(); render(); foot(); }
function go(p) { page = localStorage.page = p; nav(); render(); loadHist(); }

const view = {};
function render() { const m = $("#main"); if (page === "chat" && chat.isConnected) return; m.innerHTML = ""; view[page](m); }

// ---------- pages ----------
B.requests.onChange(() => refresh());
function showUpdate(v) {
  if (!v || document.getElementById("upd")) return;
  const b = h(`<div id="upd" style="position:fixed;top:12px;right:16px;z-index:9;background:#1f2937;color:#fff;padding:10px 14px;border-radius:10px;display:flex;gap:10px;align-items:center;font-size:13px">Booked ${esc(v)} installs by itself when you step away.<button class="primary">Update now</button></div>`);
  $("button", b).onclick = async () => { $("button", b).textContent = "Updating…"; $("button", b).disabled = true; await B.update.install(); };
  document.body.append(b);
}
B.update.on(showUpdate); B.update.get().then(showUpdate);
view.requests = (m) => {
  const open = requests.filter((r) => r.status === "new");
  m.append(h(`<div><h1>Requests</h1><p class="sub">Hosts and journalists asking for a guest right now. Booked checks every hour and drafts the answer; you send it. Answering within the hour is what gets invites.</p><button id="chk">Check now</button>
    <label style="display:block;margin-top:10px"><input type="checkbox" id="auto"> Send answers automatically when a strong match (7/10 or better) gives an email address</label></div>`));
  B.config.get().then((cfg) => { const a = $("#auto", m); if (!a) return; a.checked = !!cfg.auto_answer; a.onchange = async () => { const c = await B.config.get(); c.auto_answer = a.checked; await B.config.set(c); }; });
  $("#chk", m).onclick = async (e) => { e.target.textContent = "Checking…"; e.target.disabled = true; await B.requests.run(); refresh(); };
  if (!open.length) return m.append(h(`<p class="empty">No open requests. Booked reads Qwoted, Podcast Guests, PodMatch, MatchMaker, HARO and Featured emails in your inbox every hour, so join those (Platforms page) and they arrive here.</p>`));
  for (const r of open) {
    const link = /^https?:/.test(r.reply_to || "") ? r.reply_to : /@/.test(r.reply_to || "") ? `mailto:${r.reply_to}` : "";
    const c = h(`<div class="card" style="margin-top:12px"><b>${esc(r.outlet || r.source)}</b> <span class="small">${esc(r.journalist || "")} · ${r.score}/10${r.deadline ? " · deadline " + esc(r.deadline) : ""}</span>
      <p><b>They want:</b> ${esc(r.query)}</p><p class="small">${esc(r.reason || "")}</p>
      <textarea rows="8" style="width:100%">${esc(r.answer)}</textarea>
      <div class="row"><button class="primary cp">Copy answer${link ? " and open" : ""}</button><button class="ok">Mark answered</button><button class="danger no">Not for us</button></div></div>`);
    $(".cp", c).onclick = () => { navigator.clipboard.writeText($("textarea", c).value); if (link) B.open(link); };
    $(".ok", c).onclick = async () => { await B.requests.set(r.id, "answered"); refresh(); };
    $(".no", c).onclick = async () => { await B.requests.set(r.id, "dismissed"); refresh(); };
    m.append(c);
  }
};
// Front page: who wrote, by name, interested hosts first; then what is booked and when.
function people() {
  const seen = new Set(), rank = (x) => x.kind === "pick a time" ? 0 : 1;
  const rows = openMails().filter((x) => x.kind !== "read").sort((a, b) => rank(a) - rank(b) || (a.date < b.date ? 1 : -1))
    .filter((x) => { const k = x.feed || x.sender; if (seen.has(k)) return false; seen.add(k); return true; });
  const name = (x) => x.sender.replace(/<.*/, "").replace(/ via Qwoted/, "").replace(/"/g, "").trim() || x.sender;
  const booked = shows.filter((s) => s.status === "booked");
  return `<div class="two"><div><h2>Hosts to answer (${rows.length})</h2><ul class="briefing">${rows.map((x) => `<li><b>${esc(name(x))}</b>${x.show ? `, ${esc(x.show.split(" | ")[0])}` : ""}<br><span class="small"><b>${KIND[x.kind] || ""}</b> · ${when(x.date)}</span></li>`).join("") || "<li>Nobody is waiting on you.</li>"}</ul>
   <p class="small">Mailbox last checked ${inbox.checked ? when(inbox.checked) : "never"}. Open Inbox to read and answer.</p></div>
   <div>${booked.length ? `<h2>Booked (${booked.length})</h2><ul class="briefing">${booked.map((s) => `<li><b>${esc(s.name.split(" | ")[0])}</b>${s.host ? `, ${esc(s.host)}` : ""}<br><span class="small">${esc(s.note || "")}</span></li>`).join("")}</ul>` : ""}</div></div>`;
}
view.chat = (m) => { m.append(chat); log.scrollTop = 1e9; };
view.studio = (m) => {
  const c = counts(), due = shows.filter((s) => s.status === "sent" && s.followup_at && s.followup_at <= new Date().toISOString());
  m.append(h(`<div><h1>Today</h1><p class="sub">Who wrote, what is booked and what needs you.</p>
   <div class="cards">${[["Pitched", (c.sent || 0) + (c.applied || 0) + (c.followed_up || 0) + (c.replied || 0) + (c.booked || 0) + (c.recorded || 0) + (c.live || 0)], ["Hosts who wrote", Math.max(new Set(inbox.mails.filter((x) => !["other", "read"].includes(x.kind)).map((x) => x.feed || x.sender)).size, (c.replied || 0) + (c.booked || 0) + (c.declined || 0))], ["Booked", (c.booked || 0) + (c.recorded || 0) + (c.live || 0)], ["Waiting for you", (c.queued || 0)]]
     .map(([k, v]) => `<div class="card stat"><b>${v}</b><span>${k}</span></div>`).join("")}</div>
   ${people()}<h2>Also</h2><ul class="briefing">
     ${requests.filter((r) => r.status === "new").length ? `<li><b>${requests.filter((r) => r.status === "new").length}</b> host request(s) to answer now: open Requests.</li>` : ""}
     ${due.length ? `<li><b>${due.length}</b> follow-up${due.length > 1 ? "s" : ""} due.</li>` : ""}
     ${c.queued ? `<li><b>${c.queued}</b> pitch${c.queued > 1 ? "es" : ""} need your approval.</li>` : ""}
     ${c.found ? `<li><b>${c.found}</b> researched shows ready to pitch.</li>` : ""}
     ${!shows.length ? `<li>No shows yet. Press <b>Set me up</b>, then <b>Find shows</b>.</li>` : ""}
   </ul></div>`));
};

view.pipeline = (m) => {
  m.append(h(`<div><h1>Pipeline</h1><p class="sub">Every show from first find to live episode.</p></div>`));
  const k = h(`<div class="kanban"></div>`);
  for (const [st, label] of STAGES) {
    const list = shows.filter((s) => s.status === st);
    k.append(h(`<div class="col"><h3>${label}<span>${list.length}</span></h3>${list.slice(0, 40).map((s) => `<div class="card"><b>${esc(s.name).slice(0, 60)}</b><span class="small">${esc(s.host).slice(0, 50)}</span>${s.pitch_subject ? `<span class="small">“${esc(s.pitch_subject)}”</span>` : ""}</div>`).join("")}</div>`));
  }
  m.append(k);
};

view.shows = (m) => {
  const list = shows.filter((s) => s.status === "found");
  m.append(h(`<div><h1>Shows</h1><p class="sub">${list.length} active shows that interview guests and publish a contact email, best fit first.</p>
   <div class="row" style="margin-bottom:14px"><button class="primary" id="find">Find more shows</button><button id="pitch4">Draft pitches for the top 4</button></div></div>`));
  $("#find", m).onclick = () => ask("/find-shows");
  $("#pitch4", m).onclick = () => ask("/pitch 4");
  if (!list.length) return m.append(h(`<p class="empty">No shows yet. Press “Find more shows”.</p>`));
  const t = h(`<table><thead><tr><th>Show</th><th>Latest episode</th><th>Guests</th><th>Score</th><th></th></tr></thead><tbody></tbody></table>`);
  for (const s of list) {
    let recent = []; try { recent = JSON.parse(s.recent || "[]"); } catch {}
    const tr = h(`<tr><td><b>${esc(s.name)}</b><small>${esc(s.host)} · ${esc(s.email)}</small></td><td>${esc(recent[0]?.t || "")}<small>${day(s.last_ep)}</small></td><td>${Math.round((s.guest_ratio || 0) * 100)}%</td><td>${Math.round(s.score || 0)}</td><td><button>Pitch</button></td></tr>`);
    $("button", tr).onclick = () => ask(`Research and draft a pitch for the show "${s.name}" (feed ${s.feed}).`);
    $("tbody", t).append(tr);
  }
  m.append(t);
};

view.pitches = (m) => {
  const list = shows.filter((s) => ["queued", "approved"].includes(s.status));
  m.append(h(`<div><h1>Pitches</h1><p class="sub">Edit anything, then approve and send. Each send asks you to confirm first.</p></div>`));
  if (!list.length) return m.append(h(`<p class="empty">No pitches waiting. Go to Shows and press “Draft pitches”.</p>`));
  const grid = h(`<div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(380px,1fr))"></div>`);
  for (const s of list) {
    const c = h(`<div class="card pitch"><div class="row" style="justify-content:space-between"><b>${esc(s.name).slice(0, 70)}</b><span class="pill ${s.status}">${s.status}</span></div>
      <span class="small">To: ${esc(s.email)}</span>
      <label>Subject</label><input class="subj"><label>Email</label><textarea class="body"></textarea>
      <div class="row"><button class="save">Save</button><button class="better">Ask Booked to improve</button><button class="danger skip">Skip show</button><span style="flex:1"></span><button class="primary send">Send…</button></div>
      <div class="confirm" hidden><p>Send this pitch to <b>${esc(s.email)}</b> now?</p><div class="row"><button class="primary yes">Yes, send it</button><button class="no">Cancel</button></div></div>
      <span class="small out"></span></div>`);
    $(".subj", c).value = s.pitch_subject || ""; $(".body", c).value = s.pitch_body || "";
    const save = () => B.shows.edit(s.feed, $(".subj", c).value, $(".body", c).value);
    $(".save", c).onclick = async () => { await save(); $(".out", c).textContent = "Saved."; };
    $(".better", c).onclick = async () => { await save(); ask(`Run the quality gate on the pitch for "${s.name}" (feed ${s.feed}) and improve it. Show me the new version before saving.`); };
    $(".skip", c).onclick = async () => { await B.shows.set(s.feed, "declined"); refresh(); };
    $(".send", c).onclick = () => { $(".confirm", c).hidden = false; };
    $(".no", c).onclick = () => { $(".confirm", c).hidden = true; };
    $(".yes", c).onclick = async () => { await save(); const r = await B.shows.send(s.feed); $(".out", c).textContent = (r.out || r.err).trim(); refresh(); };
    grid.append(c);
  }
  m.append(grid);
};

const KIND = { read: "Opened your pitch", later: "Has your pitch, may reach out", no: "Maybe a no", paid: "Wants a fee", "pick a time": "Interested: pick a time", form: "Wants a form filled in", calendar: "Calendar invite", message: "Read this one" };
const when = (t) => new Date(t).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
view.inbox = (m) => {
  const open = openMails(), other = inbox.mails.filter((x) => x.kind === "other"), old = inbox.mails.filter((x) => x.done && x.kind !== "other");
  m.append(h(`<div><h1>Inbox</h1><p class="sub">Every email from a host. Ones that land in Spam are moved to your main inbox. ${inbox.checked ? `Last checked ${when(inbox.checked)}.` : "Not checked yet."}</p><button id="check">Check for new replies</button> <span class="small" id="found"></span></div>`));
  $("#check", m).onclick = async (e) => {
    e.target.disabled = true; e.target.textContent = "Checking your inbox…";
    const r = await B.engine("poll");
    if (/NO_EMAIL/.test(r.out)) return go("connections");
    await refresh(); const f = $("#found"), n = parseInt(r.out) || 0;
    if (f) f.textContent = !r.ok ? "Couldn't reach your mailbox. Try again in a minute." : n ? `${n} new.` : "Nothing new.";
  };
  if (!inbox.mails.some((x) => x.kind !== "other") && !other.length) return m.append(h(`<p class="empty">No replies yet. Hosts usually answer within 1–2 weeks.</p>`));
  const card = (x) => {
    const c = h(`<div class="card" style="margin-top:12px"><b>${esc(x.show || x.sender)}</b><span class="small"><b>${KIND[x.kind] || ""}</b> · ${esc(x.sender)} · ${when(x.date)}${x.folder === "INBOX" ? "" : " · found in Spam, moved to your inbox"}</span>
      <p class="small">${esc(x.subject)}</p><div class="mailbody"></div>
      <div class="row">${x.done ? `<button class="undo">Move back to open</button>` : `<button class="primary draft">Draft my answer</button><button class="ok">Done</button>`}</div></div>`);
    $(".mailbody", c).innerHTML = x.body.split(/(https?:\/\/[^\s<>\])"]+)/).map((t, i) => i % 2 ? `<a href="${esc(t)}" target="_blank">${esc(t.length > 60 ? t.slice(0, 57) + "…" : t)}</a>` : esc(t)).join("");
    if (x.done) $(".undo", c).onclick = async () => { await B.mails.done(x.id, false); refresh(); };
    else {
      $(".ok", c).onclick = async () => { await B.mails.done(x.id, true); refresh(); };
      $(".draft", c).onclick = () => ask(`Draft an answer to this host email. Show it to me before anything is sent.\nShow: ${x.show || "not matched"}\nFrom: ${x.sender}\nMail id: ${x.id}\nSubject: ${x.subject}\n\n${x.body}`);
    }
    return c;
  };
  m.append(h(`<h2>To deal with (${open.length})</h2>`)); for (const x of open) m.append(card(x));
  if (old.length) { const d = h(`<details style="margin-top:20px"><summary>Dealt with (${old.length})</summary></details>`); for (const x of old) d.append(card(x)); m.append(d); }
  if (other.length) {
    const d = h(`<details style="margin-top:12px"><summary>Other emails, not from a host as far as Booked can tell (${other.length})</summary></details>`);
    for (const x of other) {
      const r = h(`<div class="row small" style="margin-top:8px"><button>This is a host</button><span>${esc(x.sender)} · ${esc(x.subject)} · ${when(x.date)}</span></div>`);
      $("button", r).onclick = async (e) => { e.target.disabled = true; e.target.textContent = "Opening…"; await B.mails.host(x.id); refresh(); };
      d.append(r);
    }
    m.append(d);
  }
};

view.platforms = async (m) => {
  const plats = JSON.parse((await B.file.read("platforms/platforms.json")) || "[]");
  let state = {}; try { state = JSON.parse((await B.file.read("platforms/state.json")) || "{}"); } catch {}
  const profiles = await B.file.read("platforms/profiles.md");
  m.append(h(`<div><h1>Platforms</h1><p class="sub">Guest-booking sites where hosts find you. Booked writes your profile text; you sign up and paste it (sites ban automated sign-ups).</p>
   <button class="primary" id="write">${profiles ? "Rewrite" : "Write"} my profiles</button>${profiles ? ` <button id="openp">Open profile text</button>` : ""}</div>`));
  $("#write", m).onclick = () => ask("/platforms");
  if (profiles) $("#openp", m).onclick = () => B.open("platforms/profiles.md");
  const g = h(`<div class="cards" style="margin-top:16px"></div>`);
  for (const p of plats) {
    const c = h(`<div class="card"><b>${esc(p.name)}</b><p class="small">${esc(p.gets)}</p><p class="small">Invites: ${esc(p.how)}</p>${p.note ? `<p class="small">⚑ ${esc(p.note)}</p>` : ""}
      <div class="row"><button class="go">Open site</button><label class="check"><input type="checkbox"> Profile live</label></div></div>`);
    const cb = $("input", c); cb.checked = !!state[p.id];
    cb.onchange = async () => { state[p.id] = cb.checked; await B.file.write("platforms/state.json", JSON.stringify(state, null, 1)); };
    $(".go", c).onclick = () => B.open(p.url);
    g.append(c);
  }
  m.append(g);
};

view.brain = async (m) => {
  const files = (await B.file.list("guest")).filter((f) => f.endsWith(".md"));
  m.append(h(`<div><h1>Guest Brain</h1><p class="sub">Everything Booked knows about you. Every pitch is built only from these files, so edit them freely.</p>
   <div class="row" style="margin-bottom:14px"><button class="primary" id="guide">${files.length ? "Re-run" : "Start"} the Booking Guide</button><button id="page">Build my guest page</button></div></div>`));
  $("#guide", m).onclick = () => ask("/start");
  $("#page", m).onclick = () => ask("/guest-page");
  if (!files.length) return m.append(h(`<p class="empty">Empty for now. The Booking Guide fills this in.</p>`));
  const sp = h(`<div class="split"><div class="files"></div><div><textarea style="min-height:60vh"></textarea><div class="row" style="margin-top:8px"><button class="primary save">Save</button><span class="small out"></span></div></div></div>`);
  const ta = $("textarea", sp); let curf = null;
  const open = async (f) => { curf = f; ta.value = (await B.file.read("guest/" + f)) || ""; for (const a of sp.querySelectorAll(".files a")) a.classList.toggle("on", a.dataset.f === f); };
  for (const f of files) { const a = h(`<a data-f="${esc(f)}">${esc(f.replace(".md", ""))}</a>`); a.onclick = () => open(f); $(".files", sp).append(a); }
  $(".save", sp).onclick = async () => { await B.file.write("guest/" + curf, ta.value); $(".out", sp).textContent = "Saved."; };
  m.append(sp); open(files.includes("proof.md") ? "proof.md" : files[0]);
};

view.results = (m) => {
  const list = shows.filter((s) => ["booked", "recorded", "live"].includes(s.status));
  const c = counts(), pitched = shows.filter((s) => !["found", "queued", "approved"].includes(s.status)).length;
  m.append(h(`<div><h1>Results</h1><p class="sub">Reply rate ${pitched ? Math.round(((c.replied || 0) + list.length) / pitched * 100) : 0}% across ${pitched} pitches. ${list.length} booked so far.</p><button id="rev">Run weekly review</button> <button id="copy">Make a copy to share</button> <span class="small" id="copied"></span></div>`));
  $("#copy", m).onclick = async () => { const r = await B.copy.make(); if (r.ok) $("#copied").textContent = `Saved with ${r.out.trim()} shows. It has no emails, chats or passwords in it.`; else if (r.err) $("#copied").textContent = "Couldn't make the copy: " + r.err.trim().split("\n").pop(); };
  $("#rev", m).onclick = () => ask("/review");
  const rest = [["Hosts who replied", ["replied"]], ["Pitched, waiting to hear", ["sent", "applied", "followed_up"]], ["Said no", ["declined"]]].map(([t, st]) => [t, shows.filter((s) => st.includes(s.status))]).filter(([, l]) => l.length);
  // What the host wants: from their latest email, or from the note when this workspace is a shared copy without emails.
  const wants = (s) => { const x = inbox.mails.find((y) => y.feed === s.feed && !["read", "other", "message"].includes(y.kind)); return x ? KIND[x.kind] : inbox.mails.length ? "Replied" : s.note || "Replied"; };
  const others = h(`<div>${rest.map(([t, l]) => `<h2>${t} (${l.length})</h2><table><tbody>${l.map((s) => `<tr><td><b>${esc(s.name)}</b><small>${esc(s.host)}</small>${s.status === "replied" ? `<small><b>${esc(wants(s))}</b></small>` : ""}</td><td>${s.sent_at ? day(s.sent_at) : ""}</td></tr>`).join("")}</tbody></table>`).join("")}</div>`);
  if (!list.length) { m.append(h(`<p class="empty">Booked, recorded and live episodes appear here.</p>`)); return m.append(others); }
  const t = h(`<table style="margin-top:14px"><thead><tr><th>Show</th><th>Stage</th><th></th></tr></thead><tbody></tbody></table>`);
  for (const s of list) {
    const next = { booked: "recorded", recorded: "live" }[s.status];
    const tr = h(`<tr><td><b>${esc(s.name)}</b><small>${esc(s.host)}</small><small>${esc(s.note || "")}</small></td><td><span class="pill ${s.status}">${s.status}</span></td>
      <td class="row"><button class="prep">Prep sheet</button><button class="promo">Promo kit</button>${next ? `<button class="adv">Mark ${next}</button>` : ""}</td></tr>`);
    $(".prep", tr).onclick = () => ask(`/prep ${s.name}`);
    $(".promo", tr).onclick = () => ask(`/promo ${s.name}`);
    if (next) $(".adv", tr).onclick = async () => { await B.shows.set(s.feed, next); refresh(); };
    $("tbody", t).append(tr);
  }
  m.append(t, others);
};

view.connections = async (m) => {
  const [cfg, claude, hasKey, ws] = await Promise.all([B.config.get(), B.claudeCheck(), B.key.has(), B.wsPath()]);
  const s = cfg.sender || {};
  const PRESETS = { "Gmail / Google Workspace": ["smtp.gmail.com", "imap.gmail.com"], "Outlook / Microsoft 365": ["smtp.office365.com", "outlook.office365.com"], "GoDaddy": ["smtpout.secureserver.net", "imap.secureserver.net"], "Zoho": ["smtp.zoho.com", "imap.zoho.com"] };
  const f = h(`<div><h1>Connections</h1><p class="sub">Where pitches send from, and the switches.</p>
   <div class="cards" style="grid-template-columns:repeat(auto-fill,minmax(320px,1fr))">
    <div class="card" id="claudecard"><b>Claude</b><p class="small">${claude ? "Claude Code " + esc(claude) + " is installed." : "Claude Code isn't installed. Get it from claude.com/claude-code first."}</p></div>
    <div class="card"><b>Sending email</b>
      <label>Your name</label><input id="nm"><label>Signature line (company or role)</label><input id="rl"><label>Email address</label><input id="em">
      <label>Provider</label><select id="pv"><option value="">Choose…</option>${Object.keys(PRESETS).map((k) => `<option>${k}</option>`).join("")}<option value="custom">Other (enter servers)</option></select>
      <label>SMTP server</label><input id="sh"><label>IMAP server</label><input id="ih">
      <label>Password ${hasKey ? "(saved in your Mac keychain)" : ""}</label><input id="pw" type="password" placeholder="${hasKey ? "•••••••• saved; type to replace" : "Mailbox or app password"}">
      <p class="small">Stored only in this Mac's keychain, never in a file or in chat. Gmail needs an app password.</p>
      <div class="row"><button class="primary" id="save">Save</button><span class="small" id="out"></span></div></div>
    <div class="card"><b>Switches</b>
      <label class="check"><input type="checkbox" id="dry"> Practice mode (nothing is really sent)</label>
      <label>Most emails per day</label><input id="cap" type="number" min="1" max="30">
      <label>Follow up after (days)</label><input id="fu" type="number" min="2" max="21">
      <div class="row" style="margin-top:10px"><button id="save2" class="primary">Save</button><span class="small" id="out2"></span></div>
      <p class="small" style="margin-top:14px">Workspace: ${esc(ws)} <button id="ows">Open</button></p></div>
    <div class="card"><b>Open a copy</b><p class="small">Did someone send you a Booked copy? Open it here to see your shows and results. Your current files are kept in a folder first, and practice mode goes on so nothing sends by itself.</p>
      <div class="row"><button class="primary" id="opencopy">Open a copy…</button><span class="small" id="out3"></span></div></div>
   </div></div>`);
  $("#nm", f).value = s.name || ""; $("#rl", f).value = s.role || ""; $("#em", f).value = s.email || ""; $("#sh", f).value = s.smtp_host || ""; $("#ih", f).value = s.imap_host || "";
  $("#pv", f).onchange = (e) => { const p = PRESETS[e.target.value]; if (p) { $("#sh", f).value = p[0]; $("#ih", f).value = p[1]; } };
  $("#dry", f).checked = cfg.dry_run !== false; $("#cap", f).value = cfg.daily_cap || 8; $("#fu", f).value = cfg.followup_after_days || 6;
  $("#save", f).onclick = async () => {
    const c = await B.config.get(); c.sender = { ...c.sender, name: $("#nm", f).value.trim(), role: $("#rl", f).value.trim(), email: $("#em", f).value.trim(), smtp_host: $("#sh", f).value.trim(), smtp_port: 587, imap_host: $("#ih", f).value.trim() };
    await B.config.set(c); let msg = "Saved.";
    if ($("#pw", f).value) { msg = (await B.key.set($("#pw", f).value)) ? "Saved. Booked now checks your replies every 3 minutes by itself." : "Saved, but the keychain refused the password."; $("#pw", f).value = ""; B.engine("poll"); }
    $("#out", f).textContent = msg; foot();
  };
  $("#save2", f).onclick = async () => { const c = await B.config.get(); c.dry_run = $("#dry", f).checked; c.daily_cap = +$("#cap", f).value; c.followup_after_days = +$("#fu", f).value; await B.config.set(c); $("#out2", f).textContent = "Saved."; foot(); };
  $("#opencopy", f).onclick = async () => { const r = await B.copy.open(); if (r.ok) { await refresh(); go("results"); } else if (r.err) $("#out3", f).textContent = "That file isn't a Booked copy."; };
  $("#ows", f).onclick = () => B.open(".");
  if (claude) $("#claudecard", f).append(await B.claude.hasToken() ? h(`<p class="small">✓ Signed in for a year. <a href="#" id="resign">Sign in again</a></p>`) : signIn(""));
  const rs = $("#resign", f); if (rs) rs.onclick = (e) => { e.preventDefault(); rs.parentElement.replaceWith(signIn("")); };
  m.append(f);
};

refresh();
setInterval(() => { if (!working && ["studio", "pipeline", "inbox", "results"].includes(page)) refresh(); }, 60000);  // never re-render while the user is editing
