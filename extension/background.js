// Talks to the memlayer helper on this computer (native messaging) for the chat pages and the popup.
"use strict";

const HOST = "com.memlayer.host";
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
      p.reject(new Error(msg.error || "memlayer error"));
    }
  });
  port.onDisconnect.addListener(() => {
    lastError = chrome.runtime.lastError?.message || "The memlayer helper stopped.";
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
      if (pending.delete(id)) reject(new Error("The memlayer helper did not answer in time."));
    }, timeoutMs);
    pending.set(id, { resolve, reject, timer });
    try {
      port.postMessage({ id, method, params });
    } catch (e) {
      pending.delete(id);
      clearTimeout(timer);
      reject(e);
    }
  });
}

async function settings() {
  const { settings: s } = await chrome.storage.local.get("settings");
  return { ...DEFAULTS, ...(s || {}), sites: { ...DEFAULTS.sites, ...(s?.sites || {}) } };
}

// Nothing is read or saved before you agree on the welcome page.
async function agreed() {
  return !!(await chrome.storage.local.get("agreed")).agreed;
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
      await call("remember", item);
    } catch {
      if (!port) break; // the helper is gone: keep the rest for later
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
  const content = String(msg.content || "").trim();
  if (content.length < 2) return { skipped: "empty" };
  if (await seenRecently(await hashText(`${msg.site}|${msg.chatId || ""}|${msg.role}|${content}`))) return { skipped: "duplicate" };
  const item = { site: msg.site, role: msg.role, content, scope: s.scope, chat: msg.chatId || null,
                 title: msg.title || null, message_id: crypto.randomUUID(), at: new Date().toISOString() };
  try {
    const r = await call("remember", item);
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
  await chrome.action.setBadgeBackgroundColor({ color: s.paused ? "#6b7280" : "#c2410c" });
}

// --- requests from chat pages and the popup

const handlers = {
  remember,
  async recall(msg) {
    const s = await settings();
    if (!(await agreed()) || s.paused || !s.sites[msg.site]) return { facts: [], evidence: [], off: true };
    return call("recall", { query: msg.query, site: msg.site, limit: 6, max_tokens: 1200, draft: true });
  },
  async search(msg) {
    return call("recall", { query: msg.query, site: "popup", limit: 12, max_tokens: 3000 });
  },
  async why(msg) {
    return call("why", { fact_id: msg.fact_id });
  },
  async status() {
    try {
      const st = await call("status", {}, 20000);
      const sent = await flushQueue();
      return { connected: true, ...st, flushed: sent };
    } catch (e) {
      const { queue: q = [], dropped = 0 } = await chrome.storage.local.get(["queue", "dropped"]);
      return { connected: false, error: e.message || lastError, queued: q.length, dropped };
    }
  },
  async openInbox() {
    const r = await call("inbox", {}, 30000);
    await chrome.tabs.create({ url: r.url });
    return { opened: true };
  },
  async feedback(msg) {
    const s = await settings();
    if (s.paused) return { skipped: "paused" };
    return call("feedback", { site: msg.site, recall_id: msg.recall_id, items: msg.items });
  },
  async forget(msg) {
    return call("forget", { ids: msg.ids, confirm: !!msg.confirm });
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
    await chrome.storage.local.set({ agreed: new Date().toISOString() });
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
  h(msg)
    .then((result) => reply({ ok: true, result }))
    .catch((e) => reply({ ok: false, error: String(e.message || e) }));
  return true; // reply asynchronously
});

chrome.alarms.create("flush", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "flush") flushQueue().catch(() => {});
});
chrome.runtime.onInstalled.addListener(async () => {
  await updateBadge();
  if (!(await agreed())) await handlers.openWelcome();
});
chrome.runtime.onStartup.addListener(() => updateBadge());
