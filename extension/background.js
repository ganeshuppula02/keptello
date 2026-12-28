// Answers the chat pages, the popup and the memory page. Memory lives in one of two places on this computer:
// in the Keptello program (reached over native messaging) or, without it, in this browser (local.js).
"use strict";
importScripts("sites.js", "markdown.js", "local.js", "projects.js");

const HOST = "com.keptello.host";
const DEFAULTS = {
  paused: false,
  sites: { chatgpt: true, claude: true, gemini: true },
  saveReplies: true,
  suggest: true,
  check: true, // say when a new version of an answer has lost details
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
      p.reject(new Error(/unknown method/.test(msg.error || "") ? "The Keptello program on this computer is older than the extension. Update it, then try again." : msg.error || "Keptello error"));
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
/** Where a chat on this site is, or a new one. Null for a site that isn't known, or that you turned off. */
async function addressOf(site, chat, url) {
  if (url && (await settings()).sites[site]) return url;
  const s = KEPTELLO_SITES[site];
  if (s) return !s.extra || (await settings()).sites[site] ? (chat ? (s.home || s.open) + s.chat + chat : s.open) : null;
  const own = ((await chrome.storage.local.get("customSites")).customSites || {})[site];
  if (!own || !(await settings()).sites[site]) return null;
  return chat ? own.chat && own.origin + own.chat + chat : own.open;
}
/** The last answer of the chat that goes along. Too long for the browser's memory, and it is left out. */
const baseOf = (msg) => (typeof msg.base === "string" && msg.base.length <= 100000 ? redact(msg.base) : "");
/** A chat's address on a site you added, where it can't be worked out from its ID. Never one of another site. */
async function chatUrl(site, chat, url) {
  if (!KEPTELLO_SITES[site]?.extra && KEPTELLO_SITES[site]) return null;
  const own = ((await chrome.storage.local.get("customSites")).customSites || {})[site];
  let u;
  try { u = new URL(url); } catch { return null; }
  return chat && u.pathname.endsWith(chat) && patternsOf(site, own).includes(`${u.origin}/*`) ? u.origin + u.pathname : null;
}
// "WEB": a first, short-lived address that was once taken for the chat's.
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

// ---------------------------------------------------------------- sites you add
// ChatGPT, Claude and Gemini are in the manifest. For any other site the browser asks you first, for that site alone. What you
// allowed is kept by the browser; here is only which of them is on. Turned off, Keptello gives the permission back.

const patternsOf = (site, own) => (KEPTELLO_SITES[site] ? KEPTELLO_SITES[site].hosts.map((h) => `https://${h}/*`) : own ? [`${own.origin}/*`] : []);
let syncing = Promise.resolve();
function syncSites() {
  syncing = syncing.catch(() => {}).then(async () => {
    const { sites } = await settings();
    const { customSites = {} } = await chrome.storage.local.get("customSites");
    const there = new Set((await chrome.scripting.getRegisteredContentScripts()).map((s) => s.id));
    for (const site of new Set([...Object.keys(KEPTELLO_SITES).filter((s) => KEPTELLO_SITES[s].extra), ...Object.keys(customSites)])) {
      const id = `site-${site}`, matches = patternsOf(site, customSites[site]);
      const may = await chrome.permissions.contains({ origins: matches });
      if (sites[site] && may) {
        if (!there.has(id)) await chrome.scripting.registerContentScripts([{ id, matches, js: CONTENT, runAt: "document_idle" }]);
      } else {
        if (there.has(id)) await chrome.scripting.unregisterContentScripts({ ids: [id] });
        if (may && sites[site] === false) await chrome.permissions.remove({ origins: matches }).catch(() => {});
      }
    }
  });
  return syncing;
}
const CONTENT = ["sites.js", "adapters.js", "markdown.js", "learn.js", "missing.js", "content.js"];
chrome.runtime.onInstalled.addListener(() => syncSites());
chrome.runtime.onStartup.addListener(() => syncSites());
/** The browser said yes to a site: turn it on, also in the tab you are looking at. The popup may be closed by now. */
async function turnOn() {
  const { adding } = await chrome.storage.session.get("adding");
  if (!adding || Date.now() - adding.at > 3600000) return { on: false };
  const { site, own, tab } = adding;
  if (!(await chrome.permissions.contains({ origins: patternsOf(site, own) }))) return { on: false };
  await chrome.storage.session.remove("adding");
  if (own) {
    const { customSites = {} } = await chrome.storage.local.get("customSites");
    await chrome.storage.local.set({ customSites: { ...customSites, [site]: { ...customSites[site], ...own } } });
  }
  await handlers.setSettings({ settings: { sites: { ...(await settings()).sites, [site]: true } } });
  if (typeof tab === "number") await chrome.scripting.executeScript({ target: { tabId: tab }, files: CONTENT }).catch(() => {});
  return { on: true };
}
chrome.permissions.onAdded.addListener(() => turnOn());
// Taken back in the browser's own settings: then it is off here too.
chrome.permissions.onRemoved.addListener(async () => {
  const { sites } = await settings();
  const { customSites = {} } = await chrome.storage.local.get("customSites");
  const now = { ...sites };
  for (const site of Object.keys(sites)) {
    const p = KEPTELLO_SITES[site] && !KEPTELLO_SITES[site].extra ? [] : patternsOf(site, customSites[site]);
    if (sites[site] && p.length && !(await chrome.permissions.contains({ origins: p }))) now[site] = false;
  }
  if (Object.keys(now).some((k) => now[k] !== sites[k])) await handlers.setSettings({ settings: { sites: now } });
});

// New in 0.8: the privacy page promises to ask before text goes anywhere new.
async function mayCarry(agree) {
  if ((await chrome.storage.local.get("agreedCarry")).agreedCarry) return true;
  if (agree) await chrome.storage.local.set({ agreedCarry: new Date().toISOString() });
  return !!agree;
}
/** A new tab of another AI, with text waiting for its message box: in the browser's memory, for that tab alone. */
async function openWith(url, carry) {
  const tab = await chrome.tabs.create({ url: "about:blank" });
  await chrome.storage.session.set({ [`carry-${tab.id}`]: { ...carry, at: Date.now() } });
  await chrome.tabs.update(tab.id, { url });
}

/** A project with what its chats hold now. */
async function openProject(id) {
  const p = (await Projects.all()).find((x) => x.id === id);
  if (!p) throw new Error("That project isn't there any more.");
  const no = await ignoredChats();
  const chats = [];
  for (const c of p.chats) {
    const secret = !!no[chatKeyOf(c)]; // "Don't remember this chat" came later: nothing of it is shown or passed on
    const x = secret ? { count: 0, asked: [], answers: [] } : await ask("chat_info", { site: c.site, chat: c.chat });
    chats.push({ ...c, ...x, title: x.title || c.title, ignored: secret, app: keptelloAppName(c.site) });
  }
  chats.sort((a, b) => Date.parse(b.at || 0) - Date.parse(a.at || 0));
  const newest = (a, b) => Date.parse(b.at) - Date.parse(a.at);
  const answers = chats.flatMap((c) => c.answers.map((a) => ({ ...a, site: c.site, chat: c.chat, app: c.app, title: c.title }))).sort(newest);
  // What reads like an order to an AI is never taken by itself. You can read it and choose it.
  let auto = answers.find((a) => a.words >= LATEST_WORDS && !a.flagged) || null, latest = null;
  if (p.latest && !no[chatKeyOf(p.latest)]) {
    const text = (await ask("message", { id: p.latest.message }))?.content;
    const c = chats.find((x) => chatKeyOf(x) === chatKeyOf(p.latest));
    const at = answers.findIndex((a) => a.id === p.latest.message);
    if (text && c) latest = { ...(answers[at] || { id: p.latest.message, site: c.site, chat: c.chat, app: c.app, title: c.title }), text, chosen: true, newer: !!auto && auto.id !== p.latest.message && (at < 0 || answers.indexOf(auto) < at) };
  }
  if (!latest && auto) latest = { ...auto, text: (await ask("message", { id: auto.id }))?.content || "" };
  const maybe = [];
  const known = new Set(p.notes.map((n) => n.text.toLowerCase()));
  for (const said of chats.flatMap((c) => c.asked.map((a) => ({ ...a, app: c.app }))).sort(newest)) {
    for (const text of decisionsIn(said.text)) {
      const key = text.toLowerCase();
      if (maybe.length >= 5 || known.has(key) || p.no.includes(await hashText(key))) continue;
      known.add(key);
      maybe.push({ text, app: said.app, at: said.at });
    }
  }
  return { id: p.id, name: p.name, at: p.at, notes: p.notes, chats, latest, answers: answers.slice(0, 20), maybe };
}

const cutTo = (t, n) => (t.length > n ? `${t.slice(0, n)}…` : t);
/** A project as text for an AI: what you decided, the newest version of the work, and what each chat was about. here: the chat it goes to. */
async function briefOf(id, here = null) {
  const s = await settings();
  if (!(await agreed()) || s.paused) throw new Error("Keptello is off or paused. Click its icon to turn it on.");
  const p = await openProject(id);
  const day = (at) => new Date(at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  const other = p.chats.filter((c) => c.count && !(here && chatKeyOf(c) === chatKeyOf(here)));
  const l = p.latest && !(here && chatKeyOf(p.latest) === chatKeyOf(here)) ? p.latest : null; // what is in this chat already isn't put in again
  if (!p.notes.length && !l && !other.length) throw new Error("There is nothing in this project yet that this chat doesn't have. Add a chat, or write down what you decided.");
  const text = [
    `My project: "${p.name}"`,
    p.notes.length && `What I decided:\n${p.notes.map((n) => `- ${n.text}`).join("\n")}`,
    l && `The latest version, from ${l.app}${l.at ? `, ${day(l.at)}` : ""}:\n${l.text.length > LATEST_MAX ? `${l.text.slice(0, LATEST_MAX)}\n(the rest is left out here)` : l.text}`,
    other.length && `My chats about it so far:\n${other.map((c) => `- ${c.app}${c.title ? `, "${cutTo(oneLine(c.title, 200), 80)}"` : ""}, ${day(c.at)}${c.asked.length ? `. Last I wrote: ${cutTo(oneLine(c.asked.at(-1).text, 400), 200)}` : ""}`).join("\n")}`,
  ].filter(Boolean).join("\n\n").replace(/\[(\/?memory context)/g, "($1");
  return { name: p.name, text: redact(text), from: l?.app || "your project", base: l ? l.text : "", latest: l ? { app: l.app, at: l.at } : null };
}

const handlers = {
  remember,
  // Called right before the browser asks you. url: the page you are on, for a site that Keptello doesn't know by name.
  async addSite(msg) {
    if (!(await agreed())) throw new Error("Keptello is off. Click its icon to turn it on.");
    let site = msg.site, own = null;
    const { customSites = {} } = await chrome.storage.local.get("customSites");
    if (!msg.url && customSites[site]) own = customSites[site]; // on again
    else if (!KEPTELLO_SITES[site]?.extra) {
      const u = new URL(msg.url);
      if (!/^https?:$/.test(u.protocol) || keptelloSiteOf(u.hostname)) throw new Error("This page can't be added.");
      site = u.host;
      own = { name: site.replace(/^www\./, ""), origin: u.origin, open: u.origin + "/" };
    }
    await chrome.storage.session.set({ adding: { site, own, tab: msg.tab ?? null, at: Date.now() } });
    return turnOn(); // it may be allowed already
  },
  turnOn,
  // Where the chats of a site you added are, such as "/chat/": learned when its first chat gets an address.
  async chatPath(msg) {
    const { customSites = {} } = await chrome.storage.local.get("customSites");
    if (!customSites[msg.site] || !/^(?:\/[a-z]{1,13}){0,3}\/$/.test(msg.before || "")) return {};
    customSites[msg.site].chat = msg.before;
    await chrome.storage.local.set({ customSites });
    return {};
  },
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
  // Old info: what changed since, and which of your chats still have it. chatId: only this chat, and not what you said to ignore there.
  async oldInfo(msg) {
    const s = await settings();
    if (!(await agreed()) || s.paused) return [];
    const { changes = [], oldIgnored = {} } = await chrome.storage.local.get(["changes", "oldIgnored"]);
    const projects = await Projects.all();
    if (!msg.chatId) {
      const no = await ignoredChats();
      return (await ask("old_info", { given: changes })).map((c) => {
        // A change you made in a project counts for the chats of that project alone.
        const own = c.own ? changes.filter((x) => x.old === c.old && x.new === c.new) : [];
        const where = own.length && own.every((x) => x.project) ? projects.filter((p) => own.some((x) => x.project === p.id)) : null;
        return { ...c, chats: c.chats.map((x) => ({ ...x, site: x.app.replace(/-web$/, "") })).filter((x) => !no[chatKeyOf(x)] && (!where || Projects.of(where, x))) };
      });
    }
    if (!s.check || !s.sites[msg.site] || (await ignoredChats())[`${msg.site}:${msg.chatId}`]) return [];
    const mine = Projects.of(projects, { site: msg.site, chat: msg.chatId })?.id;
    const found = await ask("old_info", { given: changes.filter((c) => !c.project || c.project === mine), site: msg.site, chat: msg.chatId });
    const left = [];
    for (const { old, new: now } of found) if (!oldIgnored[await hashText(`${msg.site}:${msg.chatId}|${old}|${now}`)]) left.push({ old, new: now });
    return left;
  },
  // Lines from an AI's answer that go into your message as quotes: without secrets, and without what reads like an order to an AI.
  async quotable(msg) {
    return (Array.isArray(msg.lines) ? msg.lines : []).slice(0, 40).map((l) => redact(String(l).slice(0, 300))).filter((l) => !INJECTION.test(l));
  },
  async ignoreOld(msg) {
    const { oldIgnored = {} } = await chrome.storage.local.get("oldIgnored");
    for (const c of msg.items) oldIgnored[await hashText(`${msg.site}:${msg.chatId}|${c.old}|${c.new}`)] = Date.now();
    await chrome.storage.local.set({ oldIgnored: Object.fromEntries(Object.entries(oldIgnored).sort((a, b) => b[1] - a[1]).slice(0, 1000)) });
    return {};
  },
  // "Something changed": you say what it was and what it is now.
  async addChange(msg) {
    if (!(await agreed())) throw new Error("Keptello is off. Click its icon to turn it on.");
    const [old, now] = [msg.old, msg.new].map((x) => String(x || "").trim().replace(/\s+/g, " "));
    if (!old || !now) throw new Error("Write both: what it was, and what it is now.");
    if (redact(old) !== old || redact(now) !== now) throw new Error("This looks like a password or a key. Keptello doesn't keep those.");
    if (!Local.usable(old, now)) throw new Error("Use a few words of at least 3 letters, such as a name, a place, a price or a date, that the new one doesn't contain.");
    const { changes = [] } = await chrome.storage.local.get("changes");
    await chrome.storage.local.set({ changes: [{ old, new: now, at: new Date().toISOString(), ...(msg.project && { project: String(msg.project) }) },
      ...changes.filter((c) => c.old.toLowerCase() !== old.toLowerCase() || (c.project || null) !== (msg.project || null))].slice(0, 50) });
    return {};
  },
  async dropChange(msg) {
    const { changes = [] } = await chrome.storage.local.get("changes");
    await chrome.storage.local.set({ changes: changes.filter((c) => c.old !== msg.old || c.new !== msg.new) });
    return {};
  },
  async openProjects(msg) {
    await chrome.tabs.create({ url: chrome.runtime.getURL("projects.html") + (msg.id ? `#${encodeURIComponent(msg.id)}` : "") });
    return {};
  },
  async openChat(msg) {
    const url = await addressOf(msg.site, chatId(msg.chat), await chatUrl(msg.site, chatId(msg.chat), msg.url));
    if (!url) throw new Error("That AI is turned off in Keptello. Turn it on below to open its chats from here.");
    await chrome.tabs.create({ url });
    return {};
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
    const url = await addressOf(msg.to);
    if (!url || typeof msg.block !== "string") throw new Error("unknown site");
    if (!(await mayCarry(msg.agree))) return { ask: true };
    await openWith(url, { to: msg.to, from: String(msg.from || "").slice(0, 20), block: redact(msg.block), base: baseOf(msg),
      origin: { site: msg.site, chat: chatId(msg.chat), url: await chatUrl(msg.site, msg.chat, msg.url), tab: sender?.tab?.id ?? null, last: String(msg.last || "").slice(0, 20) } });
    return { opened: true };
  },

  // --- projects: see projects.js
  /** Your projects, and the one this chat is in. */
  async projects(msg) {
    const list = await Projects.all();
    return { list: list.map((p) => ({ id: p.id, name: p.name, at: p.at, chats: p.chats.length, sites: [...new Set(p.chats.map((c) => c.site))] })),
             current: msg.chat ? Projects.of(list, { site: msg.site, chat: msg.chat })?.id || null : null };
  },
  async project(msg) {
    return openProject(msg.id);
  },
  async projectDo(msg) {
    const can = ["create", "rename", "remove", "addChat", "dropChat", "note", "editNote", "dropNote", "notADecision", "latest"];
    if (!can.includes(msg.what)) throw new Error("unknown request");
    if (!(await agreed())) throw new Error("Keptello is off. Click its icon to turn it on.");
    const [id, ...rest] = Array.isArray(msg.with) ? msg.with : [];
    if (msg.what === "addChat") {
      const c = rest[0] || {};
      if ((await ignoredChats())[chatKeyOf(c)]) throw new Error("You told Keptello not to remember this chat. Untick “Don't remember this chat” first.");
      rest[0] = { site: c.site, chat: chatId(c.chat), title: c.title, url: await chatUrl(c.site, chatId(c.chat), c.url) };
    }
    const r = await Projects[msg.what](id, ...rest);
    if (msg.what === "editNote") {
      const c = whatChanged(r.before, r.after);
      return { changed: Local.usable(c.old, c.new) && redact(c.old) === c.old ? c : null };
    }
    if (msg.what === "remove") {
      const { changes = [] } = await chrome.storage.local.get("changes");
      await chrome.storage.local.set({ changes: changes.filter((c) => c.project !== id) });
    }
    return r;
  },
  /** All your saved chats, to choose from. */
  async allChats() {
    const no = await ignoredChats(), list = await Projects.all();
    return (await ask("chats")).filter((c) => chatId(c.chat) && !no[chatKeyOf(c)]).map((c) => ({ ...c, project: Projects.of(list, c)?.name || null }));
  },
  /** A project as text for a message box. later: this new chat joins the project once it has its address. */
  async projectBrief(msg, sender) {
    const r = await briefOf(msg.id, { site: msg.site, chat: msg.chat });
    if (msg.later && sender?.tab) await chrome.storage.session.set({ [`origin-${sender.tab.id}`]: { project: msg.id } });
    return r;
  },
  /** "Go on in …" on the project page: a new chat with the project in its message box. Not sent. */
  async projectIn(msg) {
    const url = await addressOf(msg.to);
    if (!url) throw new Error("unknown site");
    const b = await briefOf(msg.id);
    if (!(await mayCarry(msg.agree))) return { ask: true };
    await openWith(url, { to: msg.to, from: b.from, project: b.name, block: `[memory context, from keptello]\n${b.text}\n[/memory context]\n\n`, base: baseOf(b), origin: { project: msg.id } });
    return { opened: true };
  },
  // The new chat has its address now: the two chats know each other, by their IDs alone, so an answer can go back.
  async linkChats(msg, sender) {
    const key = `origin-${sender?.tab?.id}`;
    const from = (await chrome.storage.session.get(key))[key];
    await chrome.storage.session.remove(key);
    const chat = chatId(msg.chat);
    if (!(from?.chat || from?.project) || !chat || !(await addressOf(msg.site))) return { linked: false };
    const url = await chatUrl(msg.site, chat, msg.url);
    // It goes on with the work of a project, so it belongs to that project too.
    const project = from.project || Projects.of(await Projects.all(), from)?.id;
    if (project && !(await ignoredChats())[`${msg.site}:${chat}`]) await Projects.addChat(project, { site: msg.site, chat, url, title: msg.title }).catch(() => {});
    if (!from.chat) return { linked: false };
    await changeLinks((links) => {
      links[`${msg.site}:${chat}`] = { site: from.site, chat: from.chat, url: from.url, tab: from.tab, last: "", at: Date.now() };
      links[`${from.site}:${from.chat}`] = { site: msg.site, chat, url, tab: sender.tab.id, last: from.last, at: Date.now() };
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
    const url = await addressOf(to.site, to.chat, to.url);
    if (!url) throw new Error("That AI is turned off in Keptello now. Click the Keptello icon to turn it on.");
    const open = typeof to.tab === "number" ? await chrome.tabs.sendMessage(to.tab, { type: "whichChat" }).catch(() => null) : null;
    const there = open?.site === to.site && open.chat === to.chat;
    const id = there ? to.tab : (await chrome.tabs.create({ url: "about:blank" })).id;
    await chrome.storage.session.set({ [`carry-${id}`]: { to: to.site, from: String(msg.from || "").slice(0, 20), at: Date.now(), block: redact(msg.block), base: baseOf(msg), back: to.chat } });
    if (there) {
      const tab = await chrome.tabs.update(id, { active: true });
      await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
      await chrome.tabs.sendMessage(id, { type: "carried" });
    } else {
      await chrome.tabs.update(id, { url });
    }
    const back = await chatUrl(msg.site, msg.chat, msg.url);
    await changeLinks((links) => {
      links[here] = { ...links[here], tab: id, last: String(msg.last || "").slice(0, 20), at: Date.now() };
      const other = links[`${to.site}:${to.chat}`];
      if (other?.site === msg.site && other.chat === msg.chat) other.tab = sender?.tab?.id ?? null;
      else links[`${to.site}:${to.chat}`] = { site: msg.site, chat: msg.chat, url: back, tab: sender?.tab?.id ?? null, last: String(open?.last || "").slice(0, 20), at: Date.now() };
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
    return late ? null : msg.look ? { waiting: true, back: c.back || null } : { block: c.block, base: c.base, from: c.from, project: c.project || null, back: c.back || null };
  },
  // "Get the answer": opens the chat your question was asked in. The page there saves itself (fetchAnswer in content.js).
  async getAnswer(msg, sender) {
    const chat = chatId(msg.chat);
    const url = (await addressOf(msg.from, chat)) || (await addressOf(msg.from));
    if (!url) throw new Error("that AI is turned off in Keptello. Click the Keptello icon to turn it on.");
    await chrome.storage.local.set({ fetch: { site: msg.from, chat, said: String(msg.said || "").slice(0, 300), at: Date.now() } });
    await chrome.storage.session.set({ askedFrom: sender?.tab?.id ?? null });
    await chrome.tabs.create({ url });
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
    if (msg.what === "exportAll") result.projects = await Projects.all();
    if (msg.what === "importAll") await Projects.restore(msg.with.projects);
    if (msg.what === "clear") await chrome.storage.local.remove(["links", "projects", "changes", "oldIgnored", ...Object.keys(await chrome.storage.local.get(null)).filter((k) => k.startsWith("learned-"))]);
    if (program && msg.what === "importAll") moveIn(); // an old backup goes where the rest is
    return { program, result };
  },
  async getSettings(msg) {
    const s = await settings();
    const chats = await ignoredChats();
    const on = [...Object.keys(KEPTELLO_SITES), ...Object.keys(s.sites).filter((x) => !KEPTELLO_SITES[x])].filter((x) => s.sites[x]);
    const { customSites = {} } = await chrome.storage.local.get("customSites");
    const origins = Object.fromEntries(Object.keys(s.sites).map((x) => [x, KEPTELLO_SITES[x] && !KEPTELLO_SITES[x].extra ? [] : patternsOf(x, customSites[x])]));
    return { agreed: await agreed(), settings: s, on, origins, chatIgnored: !!(msg.chatKey && chats[msg.chatKey]) };
  },
  async setSettings(msg) {
    const s = { ...(await settings()), ...msg.settings };
    await chrome.storage.local.set({ settings: s });
    await syncSites();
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
