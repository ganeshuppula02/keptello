// Answers the chat pages, the popup and the memory page. Memory lives in one of two places on this computer:
// in the Keptello program (reached over native messaging) or, without it, in this browser (local.js).
"use strict";
importScripts("markdown.js", "local.js");

const HOST = "com.keptello.host";
const DEFAULTS = {
  paused: false,
  sites: { chatgpt: true, claude: true, gemini: true },
  saveReplies: true,
  suggest: true,
  scope: "personal",
};
const QUEUE_MAX = 5000;
const QUEUE_BYTES = 8_000_000; // the browser gives extensions about 10 MB of storage

let port = null;
let nextId = 1;
let lastError = null;
const pending = new Map();

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener((msg) => {
    const p = pending.get(msg.id);
    if (!p) return;
    pending.delete(msg.id);
    clearTimeout(p.timer);
    if (msg.ok) {
      lastError = null;
      p.resolve(msg.result);
    } else {
      p.reject(new Error(msg.error || "Keptello error"));
    }
  });
  port.onDisconnect.addListener(() => {
    lastError = chrome.runtime.lastError?.message || "The Keptello helper stopped.";
    for (const p of pending.values()) {
      clearTimeout(p.timer);
      p.reject(new Error(lastError));
    }
    pending.clear();
    port = null;
  });
}

function call(method, params = {}, timeoutMs = 60000) {
  return new Promise((resolve, reject) => {
    try {
      if (!port) connect();
    } catch (e) {
      lastError = String(e.message || e);
      reject(new Error(lastError));
      return;
    }
    const id = nextId++;
    const timer = setTimeout(() => {
      if (pending.delete(id)) reject(new Error("The Keptello helper did not answer in time."));
    }, timeoutMs);
    pending.set(id, { resolve, reject, timer });
    try {
      port.postMessage({ id, method, params: { ...params, extension: chrome.runtime.getManifest().version } });
    } catch (e) {
      pending.delete(id);
      clearTimeout(timer);
      reject(e);
    }
  });
}

// --- the program or this browser

const NOT_THERE = /native messaging host.*(not found|forbidden)/i;
let probing = null;
let probedAt = 0;

/** Is the Keptello program here? Once it has answered, it holds the memory for good, even while it can't be reached. */
async function usesProgram(lookAgain = false) {
  if ((await chrome.storage.local.get("program")).program) return true;
  if (!lookAgain && Date.now() - probedAt < 60000) return false;
  probing ??= call("status", {}, 8000)
    .then(async () => {
      await chrome.storage.local.set({ program: true });
      moveIn();
      return true;
    }, () => false)
    .finally(() => { probing = null; probedAt = Date.now(); });
  return probing;
}

async function ask(method, params = {}, timeoutMs) {
  return (await usesProgram()) ? call(method, params, timeoutMs) : Local[method](params);
}

// The program is here: what this browser kept moves into it, oldest first. Each message leaves the browser only after
// the program has saved it, and the program recognises one it already has, so stopping halfway loses nothing.
let moving = null;
function moveIn() {
  moving ??= (async () => {
    const stuck = new Set();
    for (;;) {
      const batch = await Local.oldest(stuck);
      if (!batch.length) return;
      for (const { id, item } of batch) {
        try {
          await call("remember", item);
        } catch {
          if (!port) return; // the program stopped: go on later
          stuck.add(id);
          continue;
        }
        await Local.handedOver(id);
      }
    }
  })().catch(() => {}).finally(() => { moving = null; });
  return moving;
}

async function settings() {
  const { settings: s } = await chrome.storage.local.get("settings");
  return { ...DEFAULTS, ...(s || {}), sites: { ...DEFAULTS.sites, ...(s?.sites || {}) } };
}

// Nothing is read or saved before you agree on the welcome page.
// "agreedTo" 2 says that memory may stay in this browser. Someone who agreed before that, and has no program, is asked again.
async function agreed() {
  const s = await chrome.storage.local.get(["agreed", "agreedTo"]);
  return !!s.agreed && (s.agreedTo >= 2 || (await usesProgram()));
}

async function ignoredChats() {
  const { ignoredChats: m } = await chrome.storage.local.get("ignoredChats");
  return m || {};
}

// --- saving, with a queue for when the helper isn't reachable

async function hashText(s) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return Array.from(new Uint8Array(buf.slice(0, 12)), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function seenRecently(key) {
  const { seen = [] } = await chrome.storage.session.get("seen");
  if (seen.includes(key)) return true;
  seen.push(key);
  await chrome.storage.session.set({ seen: seen.slice(-300) });
  return false;
}

// Every read-change-write of the stored queue goes through here, one at a time, so none can undo another.
let queueLock = Promise.resolve();
function changeQueue(change) {
  const run = queueLock.then(async () => {
    const { queue: q = [], dropped = 0 } = await chrome.storage.local.get(["queue", "dropped"]);
    const next = change(q);
    let size = next.reduce((n, x) => n + x.content.length, 0);
    let lost = 0;
    while (next.length > QUEUE_MAX || (size > QUEUE_BYTES && next.length > 1)) {
      size -= next.shift().content.length;
      lost++;
    }
    await chrome.storage.local.set({ queue: next, dropped: dropped + lost });
  });
  queueLock = run.catch(() => {});
  return run;
}

async function queue(item) {
  await changeQueue((q) => [...q, item]);
  await updateBadge();
}

let flushing = null;
function flushQueue() {
  flushing ??= flushOnce().finally(() => { flushing = null; });
  return flushing;
}

async function flushOnce() {
  const { queue: q = [] } = await chrome.storage.local.get("queue");
  let sent = 0;
  for (const item of q) {
    try {
      await ask("remember", item);
    } catch {
      if (!port && (await usesProgram())) break; // the helper is gone: keep the rest for later
      continue;
    }
    sent++;
    // Taken out one by one: a message queued meanwhile stays, and a crash repeats at most one save,
    // which the helper recognises by its message_id.
    await changeQueue((now) => now.filter((x) => (item.message_id ? x.message_id !== item.message_id
      : !(x.content === item.content && x.role === item.role && x.chat === item.chat))));
  }
  if (sent) await updateBadge();
  return sent;
}

async function remember(msg) {
  if (!(await agreed())) return { skipped: "not agreed" };
  const s = await settings();
  if (s.paused || !s.sites[msg.site]) return { skipped: "off" };
  if (msg.role === "assistant" && !s.saveReplies) return { skipped: "replies off" };
  if (msg.chatId && (await ignoredChats())[`${msg.site}:${msg.chatId}`]) return { skipped: "chat not remembered" };
  const content = String(msg.content || "").trim().slice(0, 250000); // the browser passes on about 1 MB at most
  if (content.length < 2) return { skipped: "empty" };
  if (!msg.once && await seenRecently(await hashText(`${msg.site}|${msg.chatId || ""}|${msg.role}|${msg.role === "user" ? msg.at || "" : ""}|${content}`))) return { skipped: "duplicate" };
  const item = { site: msg.site, role: msg.role, content, scope: s.scope, chat: msg.chatId || null,
                 title: msg.title || null, message_id: crypto.randomUUID(), at: msg.at || new Date().toISOString() };
  if (msg.once) { // "Save this chat": leave out what is here already
    item.once = true;
    if (typeof msg.plain === "string" && content.length + msg.plain.length <= 250000) item.plain = msg.plain; // how versions before 0.9 saved an answer
    if (msg.message && msg.chatId) item.message_id = `${msg.chatId}:${msg.message}`;
  }
  if (!msg.once) await chrome.storage.session.set({ asked: item.role === "user" ? Date.now() : 0 });
  try {
    const r = await ask("remember", item);
    flushQueue();
    return r;
  } catch (e) {
    await queue(item);
    return { queued: true, error: e.message };
  }
}

async function updateBadge() {
  const s = await settings();
  const { queue: q = [] } = await chrome.storage.local.get("queue");
  const text = !(await agreed()) ? "!" : s.paused ? "off" : q.length ? String(Math.min(q.length, 999)) : "";
  await chrome.action.setBadgeText({ text });
  await chrome.action.setBadgeBackgroundColor({ color: s.paused ? "#6b7280" : "#6d02df" });
}

// --- requests from chat pages and the popup

let claimed = 0;
// Chats that an answer can go back to: "claude:<chat>" -> the chat it came from. IDs only, no words and no titles.
const SITE_URL = { chatgpt: ["https://chatgpt.com/", "c/"], claude: ["https://claude.ai/", "chat/"], gemini: ["https://gemini.google.com/app", "/"] };
const chatId = (c) => (/^[\w-]{1,100}$/.test(c || "") && c !== "WEB" ? c : null);
let changing = Promise.resolve();
function changeLinks(change) {
  changing = changing.catch(() => {}).then(async () => {
    const { links = {} } = await chrome.storage.local.get("links");
    change(links);
    await chrome.storage.local.set({ links: Object.fromEntries(Object.entries(links).sort((a, b) => b[1].at - a[1].at).slice(0, 200)) });
  });
  return changing;
}

const handlers = {
  remember,
  async recall(msg) {
    const s = await settings();
    if (!(await agreed()) || s.paused || !s.sites[msg.site]) return { facts: [], evidence: [], off: true };
    return ask("recall", { query: msg.query, site: msg.site, chat: msg.chatId || null, limit: 6, max_tokens: 1200, draft: true, latest: !!msg.latest });
  },
  async search(msg) {
    return ask("recall", { query: msg.query, site: "popup", limit: 12, max_tokens: 3000 });
  },
  async message(msg) {
    const s = await settings();
    if (!(await agreed()) || s.paused) return null;
    return ask("message", { id: msg.id });
  },
  async why(msg) {
    return ask("why", { fact_id: msg.fact_id });
  },
  async status() {
    try {
      const program = await usesProgram(true);
      const st = program ? await call("status", {}, 20000) : await Local.status();
      const sent = await flushQueue();
      if (program) moveIn();
      return { connected: true, ...st, flushed: sent };
    } catch (e) {
      const { queue: q = [], dropped = 0 } = await chrome.storage.local.get(["queue", "dropped"]);
      const error = e.message || lastError;
      return { connected: false, gone: NOT_THERE.test(error), error, queued: q.length, dropped };
    }
  },
  async openInbox(msg) {
    if (!(await usesProgram())) {
      await chrome.tabs.create({ url: chrome.runtime.getURL("memory.html") + (msg.bring ? "#bring" : "") });
      return { opened: true };
    }
    const r = await call("inbox", {}, 30000);
    await chrome.tabs.create({ url: r.url });
    return { opened: true };
  },
  // "Continue in …": the chat you are in goes to the message box of another AI, in a new tab. It is held in memory for that tab
  // alone, never on disk, and for ten minutes at most. Nothing is sent: you read it there and send it yourself.
  async continueIn(msg, sender) {
    if (!(await agreed())) throw new Error("Keptello is off. Click its icon to turn it on.");
    const url = { chatgpt: "https://chatgpt.com/", claude: "https://claude.ai/new", gemini: "https://gemini.google.com/app" }[msg.to];
    if (!url || typeof msg.block !== "string") throw new Error("unknown site");
    // New in 0.8: the privacy page promises to ask before text goes anywhere new.
    if (!(await chrome.storage.local.get("agreedCarry")).agreedCarry) {
      if (!msg.agree) return { ask: true };
      await chrome.storage.local.set({ agreedCarry: new Date().toISOString() });
    }
    const tab = await chrome.tabs.create({ url: "about:blank" });
    await chrome.storage.session.set({ [`carry-${tab.id}`]: { to: msg.to, from: String(msg.from || "").slice(0, 20), at: Date.now(), block: redact(msg.block),
      origin: { site: msg.site, chat: chatId(msg.chat), tab: sender?.tab?.id ?? null, last: String(msg.last || "").slice(0, 20) } } });
    await chrome.tabs.update(tab.id, { url });
    return { opened: true };
  },
  // The new chat has its address now: the two chats know each other, by their IDs alone, so an answer can go back.
  async linkChats(msg, sender) {
    const key = `origin-${sender?.tab?.id}`;
    const from = (await chrome.storage.session.get(key))[key];
    await chrome.storage.session.remove(key);
    const chat = chatId(msg.chat);
    if (!from?.chat || !chat || !SITE_URL[msg.site]) return { linked: false };
    await changeLinks((links) => {
      links[`${msg.site}:${chat}`] = { site: from.site, chat: from.chat, tab: from.tab, last: "", at: Date.now() };
      links[`${from.site}:${from.chat}`] = { site: msg.site, chat, tab: sender.tab.id, last: from.last, at: Date.now() };
    });
    return { linked: true };
  },
  // "Back to …": the answer goes to the message box of the chat this one is linked with. Like above, nothing is sent.
  async bringBack(msg, sender) {
    if (!(await agreed())) throw new Error("Keptello is off. Click its icon to turn it on.");
    const here = `${msg.site}:${msg.chat}`;
    const to = ((await chrome.storage.local.get("links")).links || {})[here];
    if (!to || typeof msg.block !== "string") throw new Error("Keptello doesn't know which chat this one came from.");
    // New in 0.10: an answer goes the other way, so it asks before the first time.
    if (!(await chrome.storage.local.get("agreedBack")).agreedBack) {
      if (!msg.agree) return { ask: true };
      await chrome.storage.local.set({ agreedBack: new Date().toISOString() });
    }
    // The tab it is open in, if it still shows that chat. Otherwise a new one.
    const open = typeof to.tab === "number" ? await chrome.tabs.sendMessage(to.tab, { type: "whichChat" }).catch(() => null) : null;
    const there = open?.site === to.site && open.chat === to.chat;
    const id = there ? to.tab : (await chrome.tabs.create({ url: "about:blank" })).id;
    await chrome.storage.session.set({ [`carry-${id}`]: { to: to.site, from: String(msg.from || "").slice(0, 20), at: Date.now(), block: redact(msg.block), back: to.chat } });
    if (there) {
      const tab = await chrome.tabs.update(id, { active: true });
      await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
      await chrome.tabs.sendMessage(id, { type: "carried" });
    } else {
      const [base, path] = SITE_URL[to.site];
      await chrome.tabs.update(id, { url: base + path + to.chat });
    }
    await changeLinks((links) => {
      links[here] = { ...links[here], tab: id, last: String(msg.last || "").slice(0, 20), at: Date.now() };
      const other = links[`${to.site}:${to.chat}`];
      if (other?.site === msg.site && other.chat === msg.chat) other.tab = sender?.tab?.id ?? null;
      else links[`${to.site}:${to.chat}`] = { site: msg.site, chat: msg.chat, tab: sender?.tab?.id ?? null, last: String(open?.last || "").slice(0, 20), at: Date.now() };
    });
    return { opened: true };
  },
  // look: only ask whether there is something for this tab.
  async takeCarried(msg, sender) {
    const key = `carry-${sender?.tab?.id}`;
    const c = (await chrome.storage.session.get(key))[key];
    if (!c || c.to !== msg.site) return null;
    const late = Date.now() - c.at > 600000;
    if (late || !msg.look) await chrome.storage.session.remove(key);
    if (!late && !msg.look && c.origin) await chrome.storage.session.set({ [`origin-${sender.tab.id}`]: c.origin });
    return late ? null : msg.look ? { waiting: true, back: c.back || null } : { block: c.block, from: c.from, back: c.back || null };
  },
  // "Get the answer": opens the chat your question was asked in. The page there saves itself (fetchAnswer in content.js).
  async getAnswer(msg, sender) {
    const at = { ChatGPT: ["chatgpt", "https://chatgpt.com/", "c/"], Claude: ["claude", "https://claude.ai/", "chat/"], Gemini: ["gemini", "https://gemini.google.com/app", "/"] }[msg.from];
    if (!at) throw new Error("unknown site");
    const chat = /^[\w-]{1,100}$/.test(msg.chat || "") && msg.chat !== "WEB" ? msg.chat : null; // "WEB": a first, short-lived address that was once taken for the chat's
    await chrome.storage.local.set({ fetch: { site: at[0], chat, said: String(msg.said || "").slice(0, 300), at: Date.now() } });
    await chrome.storage.session.set({ askedFrom: sender?.tab?.id ?? null });
    await chrome.tabs.create({ url: at[1] + (chat ? at[2] + chat : "") });
    return { opened: true };
  },
  // It is saved: back to the chat you asked for it in, which shows it.
  async answerSaved() {
    const { askedFrom } = await chrome.storage.session.get("askedFrom");
    await chrome.storage.session.remove("askedFrom");
    if (typeof askedFrom !== "number") return { back: false };
    const tab = await chrome.tabs.update(askedFrom, { active: true }).catch(() => null); // it may be closed by now
    if (!tab) return { back: false };
    await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
    await chrome.tabs.sendMessage(askedFrom, { type: "answerSaved" }).catch(() => {});
    return { back: true };
  },
  // One tab saves it, also when two show the chat at the same time.
  async claimAnswer(msg) {
    if (claimed === msg.at) return { yours: false };
    claimed = msg.at;
    const { fetch } = await chrome.storage.local.get("fetch");
    if (fetch?.at !== msg.at) return { yours: false };
    await chrome.storage.local.remove("fetch");
    return { yours: true };
  },
  async feedback(msg) {
    const s = await settings();
    if (s.paused) return { skipped: "paused" };
    return ask("feedback", { site: msg.site, recall_id: msg.recall_id, items: msg.items });
  },
  async forget(msg) {
    return ask("forget", { ids: msg.ids, confirm: !!msg.confirm });
  },
  // The program was removed, and its owner wants to go on without it.
  async useBrowser() {
    await chrome.storage.local.remove("program");
    if (!(await agreed())) await handlers.openWelcome();
    else await flushQueue();
    await updateBadge();
    return { browser: !(await usesProgram()) };
  },
  // For the memory page. It shows what this browser keeps; the program has its own inbox.
  async memory(msg) {
    const program = await usesProgram();
    const can = ["listFacts", "listMessages", "recall", "correct", "add", "forget", "exportAll", "importAll", "clear", "status", "saveMany", "savedLive"];
    if (!can.includes(msg.what)) throw new Error("unknown request");
    if (["add", "saveMany"].includes(msg.what) && !(await agreed())) throw new Error("Keptello is off. Click its icon to turn it on.");
    if (msg.what === "saveMany" && program) throw new Error("Your memory is in the Keptello program now. Open it there and use “Start here” to bring in chats.");
    const result = await Local[msg.what](msg.with || {});
    if (msg.what === "clear") await chrome.storage.local.remove("links");
    if (program && msg.what === "importAll") moveIn(); // an old backup goes where the rest is
    return { program, result };
  },
  async getSettings(msg) {
    const s = await settings();
    const chats = await ignoredChats();
    return { agreed: await agreed(), settings: s, chatIgnored: !!(msg.chatKey && chats[msg.chatKey]) };
  },
  async setSettings(msg) {
    const s = { ...(await settings()), ...msg.settings };
    await chrome.storage.local.set({ settings: s });
    await updateBadge();
    return s;
  },
  async agree(msg) {
    await handlers.setSettings({ settings: msg.settings || {} });
    await chrome.storage.local.set({ agreed: new Date().toISOString(), agreedTo: 2 });
    await updateBadge();
    return { agreed: true };
  },
  async openWelcome() {
    await chrome.tabs.create({ url: chrome.runtime.getURL("welcome.html") });
    return { opened: true };
  },
  async ignoreChat(msg) {
    const chats = await ignoredChats();
    if (msg.ignored) chats[msg.chatKey] = Date.now();
    else delete chats[msg.chatKey];
    await chrome.storage.local.set({ ignoredChats: chats });
    return { ignored: !!msg.ignored };
  },
};

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  const h = handlers[msg?.type];
  if (!h || sender.id !== chrome.runtime.id) return false;
  h(msg, sender)
    .then((result) => reply({ ok: true, result }))
    .catch((e) => reply({ ok: false, error: String(e.message || e) }));
  return true; // reply asynchronously
});

// Loaded from a folder (not from the store), the browser goes on using the old files after an update of the program.
// When the folder holds another version, start again with it. Once for each version, so it can never go round in circles.
async function useNewFiles() {
  const inFolder = async () => (await (await fetch(chrome.runtime.getURL("manifest.json"), { cache: "no-store" })).json()).version;
  const v = await inFolder();
  if (v === chrome.runtime.getManifest().version || (await chrome.storage.local.get("startedFor")).startedFor === v) return;
  await new Promise((r) => setTimeout(r, 5000)); // the other files may still be being copied
  if ((await inFolder()) !== v) return;
  // A restart cuts open pages off: not while an answer is still being written.
  if (Date.now() - ((await chrome.storage.session.get("asked")).asked || 0) < 600000) return;
  await chrome.storage.local.set({ startedFor: v });
  chrome.runtime.reload();
}

chrome.alarms.create("flush", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name !== "flush") return;
  useNewFiles().catch(() => {});
  flushQueue().catch(() => {});
  agreed().then(async (yes) => yes && (await usesProgram()) && moveIn()).catch(() => {});
});
chrome.runtime.onInstalled.addListener(async () => {
  await updateBadge();
  if (!(await agreed())) await handlers.openWelcome();
});
chrome.runtime.onStartup.addListener(() => updateBadge());
chrome.tabs.onRemoved.addListener((id) => chrome.storage.session.remove([`carry-${id}`, `origin-${id}`]).catch(() => {}));
