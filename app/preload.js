const { contextBridge, ipcRenderer } = require("electron");
const call = (ch) => (...a) => ipcRenderer.invoke(ch, ...a);
contextBridge.exposeInMainWorld("booked", {
  wsPath: call("ws:path"),
  shows: { list: call("shows:list"), set: call("shows:set"), edit: call("shows:edit"), send: call("shows:send") },
  mails: { list: call("mails:list"), done: call("mails:done"), host: call("mails:host") },
  engine: call("engine"),
  copy: { make: call("copy:make"), open: call("copy:open") },
  update: { get: call("update:get"), install: call("update:install"), on: (fn) => ipcRenderer.on("update:available", (_, v) => fn(v)) },
  requests: { list: call("requests:list"), set: call("requests:set"), run: call("requests:run"), onChange: (fn) => ipcRenderer.on("requests:changed", fn) },
  file: { read: call("file:read"), write: call("file:write"), list: call("dir:list") },
  config: { get: call("config:get"), set: call("config:set") },
  key: { set: call("key:set"), has: call("key:has") },
  claudeCheck: call("claude:check"),
  claude: { login: call("claude:login"), token: call("claude:token"), hasToken: call("claude:hasToken") },
  open: call("open"),
  chats: { list: call("chats:list"), get: call("chats:get") },
  chat: { send: call("chat:send"), stop: call("chat:stop"), on: (fn) => ipcRenderer.on("chat:event", (_, ev) => fn(ev)) },
});
