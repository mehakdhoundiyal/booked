// Booked: desktop shell. Claude Code runs inside the user's workspace (~/Documents/Booked); the engine is Python stdlib.
const { app, BrowserWindow, ipcMain, dialog, shell, Notification, net, powerMonitor } = require("electron");
const { spawn, execFile, execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const os = require("os");

const WS = process.env.BOOKED_WS || path.join(os.homedir(), "Documents", "Booked");  // BOOKED_WS: test workspaces
const TEMPLATE = app.isPackaged ? path.join(process.resourcesPath, "workspace") : path.join(__dirname, "..", "workspace");
const KEY = { service: "booked", account: "smtp" };
let win, chatProc = null, busy = 0;

// GUI apps on macOS don't get the shell PATH, so ask a login shell once.
let PATHENV = process.env.PATH;
try { PATHENV = execFileSync("/bin/zsh", ["-ilc", "echo $PATH"], { timeout: 5000 }).toString().trim().split("\n").pop(); } catch {}
// Claude Code's installer uses ~/.local/bin, which apps opened from the Dock don't see; add the usual places explicitly.
PATHENV = [path.join(os.homedir(), ".local", "bin"), path.join(os.homedir(), ".claude", "local"), "/opt/homebrew/bin", "/usr/local/bin", PATHENV].join(":");
// A long-lived Claude token (from `claude setup-token`, saved in the keychain) beats the short-lived login that expires.
// Chrome tools only work under the normal claude.ai login, not the long-lived token, so chat prefers that login when it is live.
const loginLive = () => { try { return JSON.parse(execFileSync("claude", ["auth", "status"], { env: { ...process.env, PATH: PATHENV }, timeout: 15000 }).toString()).authMethod === "claude.ai"; } catch { return false; } };
const env = (extra = {}, preferLogin = false) => { const t = preferLogin && loginLive() ? "" : keychainGet("claude-token"); return { ...process.env, PATH: PATHENV, ...(t ? { CLAUDE_CODE_OAUTH_TOKEN: t } : {}), ...extra }; };

function copyMissing(src, dst) {  // first run installs the workspace; later runs only add new template files, never overwrite the user's
  fs.mkdirSync(dst, { recursive: true });
  for (const f of fs.readdirSync(src)) {
    if (f === "engine.db") continue;
    const s = path.join(src, f), d = path.join(dst, f);
    if (fs.statSync(s).isDirectory()) copyMissing(s, d);
    else if (!fs.existsSync(d) || f === "engine.py" || f === "requests_reader.py" || (s.includes(`${path.sep}.claude${path.sep}`))) fs.copyFileSync(s, d);
  }
}

function keychainGet(account = KEY.account) {
  try { return execFileSync("security", ["find-generic-password", "-s", KEY.service, "-a", account, "-w"]).toString().trim(); }
  catch { return ""; }
}

function run(cmd, args, input) {
  return new Promise((resolve) => {
    const p = spawn(cmd, args, { cwd: WS, env: env({ SMTP_PASSWORD: keychainGet() }) }); busy++;
    let out = "", err = "";
    p.stdout.on("data", (d) => (out += d)); p.stderr.on("data", (d) => (err += d));
    p.on("error", (e) => resolve({ ok: false, out: "", err: String(e) }));
    p.on("close", (code) => { busy--; resolve({ ok: code === 0, out, err }); });
    if (input) { p.stdin.write(input); } p.stdin.end();
  });
}
const engine = (...a) => run("python3", ["engine.py", ...a]);
const reqs = (...a) => run("python3", ["requests_reader.py", ...a]);
const safe = (rel) => { const p = path.resolve(WS, rel); if (p !== WS && !p.startsWith(WS + path.sep)) throw new Error("outside workspace"); return p; };

ipcMain.handle("ws:path", () => WS);
ipcMain.handle("requests:list", async () => { const r = await reqs("export"); try { return JSON.parse(r.out); } catch { return []; } });
ipcMain.handle("requests:set", (_, id, status) => reqs("set", id, status));
ipcMain.handle("requests:run", () => hourly());
ipcMain.handle("shows:list", async () => { const r = await engine("export"); try { return JSON.parse(r.out); } catch { return []; } });
ipcMain.handle("mails:list", async () => { const r = await engine("mails"); try { return JSON.parse(r.out); } catch { return { checked: null, mails: [] }; } });
ipcMain.handle("mails:host", (_, id) => engine("host", id));
ipcMain.handle("mails:done", (_, id, on) => engine("done", id, on ? "1" : "0"));
ipcMain.handle("shows:set", (_, feed, status) => engine("set", feed, status));
// A copy for the guest: one file with results only (engine.py share), opened on their side with "Open a copy".
ipcMain.handle("copy:make", async () => {
  const cfg = JSON.parse(fs.readFileSync(path.join(WS, "config.json"), "utf8"));
  const name = `Booked copy for ${(cfg.guest?.name || "guest").replace(/[\/:]/g, "-")}.json`;
  const { filePath } = await dialog.showSaveDialog(win, { defaultPath: path.join(app.getPath("documents"), name) });
  if (!filePath) return { ok: false };
  const r = await engine("share", filePath); if (r.ok) shell.showItemInFolder(filePath); return r;
});
ipcMain.handle("copy:open", async () => {
  const { filePaths } = await dialog.showOpenDialog(win, { filters: [{ name: "Booked copy", extensions: ["json"] }], properties: ["openFile"] });
  return filePaths[0] ? engine("open-copy", filePaths[0]) : { ok: false };
});
ipcMain.handle("shows:edit", (_, feed, subject, body) => run("python3", ["engine.py", "edit", feed], JSON.stringify({ subject, body })));
ipcMain.handle("shows:send", async (_, feed) => { await engine("set", feed, "approved"); return engine("send", feed); });
ipcMain.handle("engine", (_, cmd) => { if (!["status", "on", "off", "discover", "run", "poll"].includes(cmd)) return { ok: false }; return engine(cmd); });

ipcMain.handle("file:read", (_, rel) => { try { return fs.readFileSync(safe(rel), "utf8"); } catch { return null; } });
ipcMain.handle("file:write", (_, rel, text) => { const p = safe(rel); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, text); return true; });
ipcMain.handle("dir:list", (_, rel) => { try { return fs.readdirSync(safe(rel)).filter((f) => !f.startsWith(".")); } catch { return []; } });
ipcMain.handle("config:get", () => JSON.parse(fs.readFileSync(path.join(WS, "config.json"), "utf8")));
ipcMain.handle("config:set", (_, cfg) => { fs.writeFileSync(path.join(WS, "config.json"), JSON.stringify(cfg, null, 2)); return true; });
ipcMain.handle("key:set", (_, pw) => {
  try { execFileSync("security", ["add-generic-password", "-U", "-s", KEY.service, "-a", KEY.account, "-w", pw]); return true; } catch { return false; }
});
ipcMain.handle("key:has", () => !!keychainGet());
ipcMain.handle("claude:token", (_, t) => {
  t = (t || "").trim(); if (!/^sk-ant-/.test(t)) return false;
  try { execFileSync("security", ["add-generic-password", "-U", "-s", KEY.service, "-a", "claude-token", "-w", t]); return true; } catch { return false; }
});
ipcMain.handle("claude:hasToken", () => !!keychainGet("claude-token"));
// Opens Terminal on `claude setup-token` and records its output; Booked watches the recording and saves the token itself,
// so the user only approves in the browser (no copy-paste). Wide columns keep the token on one line.
let loginWatch = null;
ipcMain.handle("claude:login", (e) => {
  const rec = path.join(app.getPath("userData"), "claude-login.txt");
  try { fs.unlinkSync(rec); } catch {}
  const sh = `export PATH=${JSON.stringify(PATHENV)}; clear; echo 'Approve Booked in your browser. Booked saves your sign-in by itself; you can close this window after.'; script -q ${JSON.stringify(rec)} /bin/zsh -c 'stty cols 1000; claude setup-token'`;
  spawn("osascript", ["-e", `tell application "Terminal" to do script ${JSON.stringify(sh)}`, "-e", 'tell application "Terminal" to activate']);
  clearInterval(loginWatch);
  const started = Date.now();
  loginWatch = setInterval(() => {
    let txt = ""; try { txt = fs.readFileSync(rec, "utf8").replace(/\x1b\[[0-9;?]*[A-Za-z]/g, ""); } catch {}
    const m = txt.match(/sk-ant-[A-Za-z0-9_-]{40,}/);
    if (m) {
      try { execFileSync("security", ["add-generic-password", "-U", "-s", KEY.service, "-a", "claude-token", "-w", m[0]]); } catch {}
      try { fs.unlinkSync(rec); } catch {}
      clearInterval(loginWatch); e.sender.send("chat:event", { type: "login-ok", text: "" });
    } else if (Date.now() - started > 15 * 60 * 1000) { clearInterval(loginWatch); try { fs.unlinkSync(rec); } catch {} }
  }, 1500);
  return true;
});
const AUTH = /401|authenticat|expired|\/login|not logged in|invalid api key/i;
ipcMain.handle("claude:check", async () => { const r = await run("claude", ["--version"]); return r.ok ? r.out.trim() : ""; });
ipcMain.handle("open", (_, target) => { if (/^(https?:\/\/|mailto:)/.test(target)) shell.openExternal(target); else shell.openPath(safe(target)); });

// Chat: one Claude Code turn per message, continuing the workspace conversation. Streams text and tool activity.
// Saved chats: one JSON file per conversation in <workspace>/chats, resumed with claude --resume <session id>.
const CHATS = path.join(WS, "chats");
const chatFile = (id) => path.join(CHATS, path.basename(id) + ".json");
const loadChat = (id) => { try { return JSON.parse(fs.readFileSync(chatFile(id), "utf8")); } catch { return null; } };
const saveChat = (c) => { fs.mkdirSync(CHATS, { recursive: true }); c.updated = Date.now(); fs.writeFileSync(chatFile(c.id), JSON.stringify(c)); };
ipcMain.handle("chats:list", () => { try { return fs.readdirSync(CHATS).filter((f) => f.endsWith(".json")).map((f) => loadChat(f.slice(0, -5))).filter(Boolean).map(({ id, title, updated }) => ({ id, title, updated })).sort((a, b) => b.updated - a.updated); } catch { return []; } });
ipcMain.handle("chats:get", (_, id) => loadChat(id));
ipcMain.handle("chat:send", (e, msg, chatId) => {
  if (chatProc) return { ok: false, err: "Still working on the last message." };
  const chat = (chatId && loadChat(chatId)) || { id: String(Date.now()), title: msg.slice(0, 60), sid: null, msgs: [] };
  chat.msgs.push(["me", msg]); saveChat(chat);
  const args = ["-p", msg, "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits",
    "--chrome", "--allowedTools", "Bash,Read,Edit,Write,Glob,Grep,WebFetch,WebSearch,Task,mcp__claude-in-chrome__*",
    "--append-system-prompt", "You are running inside the Booked desktop app. The user can only talk to you here. Never send an email, submit a form or sign up anywhere until the user says yes in this chat; one yes covers a whole batch of applications they approved. You have the user's Chrome: fill and submit guest application forms with the bulk-apply skill, using ix-browser (~/.ix-browser/browser.sh). Never book a calendar slot for the guest, never tick a captcha, never pay. \"Apply me to N shows\" means: run the bulk-apply skill for N shows: list the batch, ask \"Submit all N?\" and submit nothing until the user says yes (this is the one question you always ask). Everything else: do it at once with your tools, then report what you did. Do not explain why something might not work, and do not ask the user anything already in config.json, guest/ or memory/. The on/off switch and practice mode only gate sending, never reading. To check replies run `python3 engine.py replies` every time the user asks, even if you ran it earlier in this chat: older results are out of date. It reads the inbox and Spam of the connected email and takes a few seconds; you do not need Gmail access. Start with what is new and since when, then what is still open and what each one needs. Say plainly when nothing is new. The labels are keyword guesses: read each message yourself, and never call it a no unless the host actually declined. Look through the OTHER list too, and if any of it could be a host, say so and run `python3 engine.py host MAIL_ID`. Never tell the user a reply does not exist without having run the command. Run `python3 engine.py done MAIL_ID` only when the user tells you an email is dealt with, never on your own, not even for a no. If it prints NO_EMAIL, say only: \"Connect your email once on the Connections page and I will check replies by myself.\""];
  if (chat.sid) args.unshift("--resume", chat.sid);
  chatProc = spawn("claude", args, { cwd: WS, env: env({ SMTP_PASSWORD: keychainGet() }, true) });
  let buf = "", authFail = false;
  const emit = (type, text) => e.sender.send("chat:event", { type, text });
  chatProc.stdout.on("data", (d) => {
    buf += d; let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i); buf = buf.slice(i + 1);
      try {
        const ev = JSON.parse(line);
        if (ev.session_id && ev.session_id !== chat.sid) { chat.sid = ev.session_id; saveChat(chat); }
        if (ev.type === "assistant") for (const c of ev.message.content || []) {
          if (c.type === "text") { if (AUTH.test(c.text) && /API Error|Failed to authenticate/.test(c.text)) { authFail = true; continue; } emit("text", c.text); chat.msgs.push(["bot", c.text]); saveChat(chat); }
          if (c.type === "tool_use") emit("tool", c.name + (c.input?.command ? ": " + c.input.command.slice(0, 80) : c.input?.file_path ? ": " + path.basename(c.input.file_path) : ""));
        }
        if (ev.type === "result" && ev.is_error) { if (AUTH.test(ev.result || "")) authFail = true; else emit("error", ev.result || "error"); }
      } catch {}
    }
  });
  let err = "";
  chatProc.stderr.on("data", (d) => (err += d));
  chatProc.on("error", () => emit("error", "Claude Code isn't installed. Install it from https://claude.com/claude-code, then sign in."));
  chatProc.on("close", () => {
    if (authFail || AUTH.test(err)) emit("login", "Booked needs you to sign in to Claude. It takes a minute and lasts a year.");
    chatProc = null; emit("done", "");
  });
  return { ok: true, chatId: chat.id };
});
ipcMain.handle("chat:stop", () => { if (chatProc) chatProc.kill(); return true; });

// Every hour, without anyone asking: read new host/journalist requests and draft answers (read-only),
// then let the engine check replies and send pitches the user already approved (only if its switch is on).
let lastStrong = -1;
async function hourly() {
  await reqs("run"); await engine("run");
  const list = await reqs("export"); let n = 0; try { n = JSON.parse(list.out).filter((r) => r.status === "new").length; } catch {}
  if (n > lastStrong && lastStrong >= 0) new Notification({ title: "Booked", body: `${n} host request${n > 1 ? "s" : ""} ready to answer` }).show();
  lastStrong = n; if (win) win.webContents.send("requests:changed");
  return { ok: true, n };
}

// One-click updates without Apple signing: check GitHub's latest release, and on "Update now" download the zip,
// swap the app in place and reopen it.
const REPO = "mehakdhoundiyal/booked";
let update = null;
const newer = (a, b) => { const x = a.split(".").map(Number), y = b.split(".").map(Number); for (let i = 0; i < 3; i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; };
async function checkUpdate() {
  try {
    const r = await (await net.fetch(`https://api.github.com/repos/${REPO}/releases/latest`)).json();
    const v = (r.tag_name || "").replace(/^v/, ""), zip = (r.assets || []).find((a) => a.name.endsWith(".zip"));
    if (zip && newer(v, app.getVersion())) { if (!update || update.version !== v) update = { version: v, url: zip.browser_download_url }; if (win) win.webContents.send("update:available", v); }
  } catch {}
}
ipcMain.handle("update:get", () => update && update.version);
async function installUpdate(quiet) {
  if (!update || !app.isPackaged) return false;
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "booked-up-")), zip = path.join(dir, "u.zip");
  if (!update.fresh) {
    const r = await net.fetch(update.url); if (!r.ok) return false;
    fs.writeFileSync(zip, Buffer.from(await r.arrayBuffer()));
    execFileSync("ditto", ["-x", "-k", zip, dir]);
    if (!fs.existsSync(path.join(dir, "Booked.app"))) return false;
    update.fresh = path.join(dir, "Booked.app");
  }
  if (quiet && !(await canRestart())) return false;  // downloaded; the next check tries again
  const cur = path.resolve(process.execPath, "../../..");
  const sh = `while kill -0 ${process.pid} 2>/dev/null; do sleep 0.3; done; mv "${cur}" "${dir}/old.app" && { mv "${update.fresh}" "${cur}" || mv "${dir}/old.app" "${cur}"; }; xattr -cr "${cur}"; open ${quiet ? "-g " : ""}"${cur}"`;
  spawn("/bin/sh", ["-c", sh], { detached: true, stdio: "ignore" }).unref();
  app.quit(); return true;
}
// Updates install by themselves, but never while the user is working in the window, has unsent text, or Booked is busy.
async function canRestart() {
  if (chatProc || busy || !win || win.isDestroyed()) return false;
  if (win.isFocused() && powerMonitor.getSystemIdleTime() < 60) return false;
  return !(await win.webContents.executeJavaScript(`[...document.querySelectorAll("textarea,input")].some((e) => e.dataset.dirty) || !!box.value`).catch(() => true));
}
async function autoUpdate() { if (update) await installUpdate(true).catch((e) => console.error("update failed", e)); }
ipcMain.handle("update:install", () => installUpdate(false));

// shortcut: plain file copy of engine.db can catch a mid-write; fine for a daily safety copy, use sqlite backup API if it ever matters.
// Daily copy of the workspace into a cloud-synced folder: config "backup_dir", else iCloud Drive, else the first Google Drive/Dropbox/OneDrive folder. Keeps every day.
function backupDir() {
  try { const d = JSON.parse(fs.readFileSync(path.join(WS, "config.json"), "utf8")).backup_dir; if (d) return d; } catch {}
  const icloud = path.join(os.homedir(), "Library", "Mobile Documents", "com~apple~CloudDocs");
  if (fs.existsSync(icloud)) return path.join(icloud, "Booked backups");
  const cs = path.join(os.homedir(), "Library", "CloudStorage");
  const first = fs.existsSync(cs) && fs.readdirSync(cs).find((d) => !d.startsWith("."));
  if (!first) return null;
  const root = path.join(cs, first), my = path.join(root, "My Drive");
  return path.join(fs.existsSync(my) ? my : root, "Booked backups");
}
// Primary backup: the workspace is a git repo pushed daily to the user's own PRIVATE GitHub repo "booked-backup" (free, permanent, full history).
// Needs the GitHub CLI signed in; otherwise falls back to the cloud folder above.
function backup() {
  const sh = `set -e; export PATH=${JSON.stringify(PATHENV)}; cd ${JSON.stringify(WS)}
gh auth status >/dev/null 2>&1 || exit 3
[ -d .git ] || { git init -q -b main; printf '__pycache__/\\nnode_modules/\\n*.log\\n' > .gitignore; }
u=$(gh api user -q .login); gh repo view "$u/booked-backup" >/dev/null 2>&1 || gh repo create booked-backup --private -d "Booked workspace backup" >/dev/null
[ "$(gh repo view "$u/booked-backup" --json visibility -q .visibility)" = PRIVATE ] || exit 4
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$u/booked-backup.git"
gh auth setup-git >/dev/null 2>&1; git add -A; git -c user.name=Booked -c user.email=backup@booked.local commit -qm "backup $(date +%F)" --no-verify || true
git push -q -u origin main`;
  execFile("bash", ["-c", sh], { timeout: 300000 }, (err) => {
    if (!err) return;
    try { const dir = backupDir(); if (!dir) return; fs.mkdirSync(dir, { recursive: true });
      fs.cpSync(WS, path.join(dir, "Booked-" + new Date().toISOString().slice(0, 10)), { recursive: true, filter: (f) => !/node_modules|__pycache__|\/\.git(\/|$)/.test(f) });
    } catch (e) { console.error("backup failed", e); }
  });
}
app.whenReady().then(() => {
  checkUpdate(); setInterval(checkUpdate, 10 * 60 * 1000); setInterval(autoUpdate, 60 * 1000);
  copyMissing(TEMPLATE, WS);
  backup(); setInterval(backup, 24 * 60 * 60 * 1000);
  hourly(); setInterval(hourly, 60 * 60 * 1000);
  win = new BrowserWindow({
    width: 1320, height: 860, minWidth: 900, minHeight: 600, titleBarStyle: "hiddenInset", backgroundColor: "#f6f5f1",
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false },
  });
  win.loadFile(path.join(__dirname, "renderer", "index.html"));
  // Once the mailbox password is in the keychain, check host replies every 3 minutes, and when the user comes back to the window, without being asked.
  let polled = 0;
  const poll = async () => { polled = Date.now(); if (keychainGet()) { const r = await engine("poll"), n = r.ok ? parseInt(r.out) || 0 : 0; if (n) new Notification({ title: "Booked", body: `${n} new host email${n > 1 ? "s" : ""}. Open Inbox.` }).show(); if (r.ok) win.webContents.send("chat:event", { type: "replies", text: r.out }); } };
  setTimeout(poll, 5000); setInterval(poll, 3 * 60 * 1000); win.on("focus", () => { if (Date.now() - polled > 30000) poll(); });
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
});
app.on("window-all-closed", () => app.quit());
