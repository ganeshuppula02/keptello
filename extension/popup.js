"use strict";

const $ = (id) => document.getElementById(id);
const ask = (type, data = {}) => chrome.runtime.sendMessage({ type, ...data });
const appName = keptelloAppName;
const fmtDate = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
let settings = null;
let agreed = false;

async function loadSettings() {
  const r = await ask("getSettings");
  settings = r.result.settings;
  agreed = r.result.agreed;
  $("agree").hidden = agreed;
  $("settings").hidden = !agreed;
  $("paused").checked = settings.paused;
  $("saveReplies").checked = settings.saveReplies;
  $("suggest").checked = settings.suggest;
  $("check").checked = settings.check;
  // The three it starts with, the ones you added, and below them those you could add.
  const shown = [...Object.keys(KEPTELLO_SITES).filter((s) => !KEPTELLO_SITES[s].extra || settings.sites[s]), ...r.result.on.filter((s) => !KEPTELLO_SITES[s])];
  $("sites").replaceChildren(...shown.map((site) => {
    const cb = Object.assign(document.createElement("input"), { type: "checkbox", checked: !!settings.sites[site] });
    cb.dataset.site = site;
    // A site you added gave its permission back when you turned it off, so the browser asks again.
    const origins = r.result.origins[site] || [];
    cb.addEventListener("change", () => (cb.checked && origins.length ? add({ site, origins }) : save({ sites: { ...settings.sites, [site]: cb.checked } })));
    const label = document.createElement("label");
    label.append(cb, ` ${KEPTELLO_SITES[site]?.name || site}`);
    return label;
  }));
  $("extra").replaceChildren(...Object.keys(KEPTELLO_SITES).filter((s) => !shown.includes(s)).map((site) => {
    const b = Object.assign(document.createElement("button"), { type: "button", className: "ghost", textContent: `+ ${KEPTELLO_SITES[site].name}` });
    b.addEventListener("click", () => add({ site, origins: KEPTELLO_SITES[site].hosts.map((h) => `https://${h}/*`) }));
    return b;
  }));
  await hereToo();
}

/** You opened this on a page of an AI that Keptello isn't on for. */
async function hereToo() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  let u = null;
  try { u = new URL(tab.url); } catch {} // the browser tells the address only of the page you clicked the icon on
  const site = u && keptelloSiteOf(u.hostname);
  const show = agreed && /^https?:$/.test(u?.protocol || "") && !settings.sites[site || u.host] && (site || u.protocol === "https:" || /^(localhost|127\.0\.0\.1)$/.test(u.hostname));
  $("here").hidden = !show;
  if (!show) return;
  const name = KEPTELLO_SITES[site]?.name || u.host;
  $("here-title").textContent = site ? `Keptello is off on ${name}.` : `Is ${name} an AI chat?`;
  $("here-text").textContent = site ? "" : "Keptello can learn to read it: turn it on, then send one message. Only do this on AI chat sites.";
  $("add-here").textContent = `Turn on for ${name}`;
  $("add-here").onclick = () => (site && !KEPTELLO_SITES[site].extra ? save({ sites: { ...settings.sites, [site]: true } }).then(loadSettings)
    : add({ site, url: u.href, tab: tab.id, origins: site ? KEPTELLO_SITES[site].hosts.map((h) => `https://${h}/*`) : [`${u.origin}/*`] }));
}

/** The browser's own question comes up. This popup may close under it, so the background finishes the work. */
async function add({ site, url, tab, origins }) {
  $("add-error").textContent = "";
  const ready = ask("addSite", { site, url, tab });
  const yes = await chrome.permissions.request({ origins }).catch((e) => { $("add-error").textContent = e.message; return false; });
  const r = await ready;
  if (!r.ok) $("add-error").textContent = r.error;
  if (yes) await ask("turnOn");
  await loadSettings();
}

async function save(patch) {
  const r = await ask("setSettings", { settings: patch });
  settings = r.result;
  showState(lastStatus);
}

let lastStatus = null;
function showState(st) {
  const pill = $("state");
  if (!st) return;
  if (!agreed) {
    pill.textContent = "Off";
    pill.className = "pill";
  } else if (!st.connected) {
    pill.textContent = "Not connected";
    pill.className = "pill bad";
  } else if (settings?.paused) {
    pill.textContent = "Paused";
    pill.className = "pill paused";
  } else {
    pill.textContent = "On";
    pill.className = "pill ok";
  }
}

async function status() {
  const r = await ask("status");
  const st = r.ok ? r.result : { connected: false, error: r.error };
  lastStatus = st;
  showState(st);
  $("connect").hidden = st.connected;
  $("stats").hidden = !st.connected;
  $("meta").hidden = !st.connected;
  $("search").hidden = !st.connected;
  $("pages").hidden = !st.connected;
  $("open-projects").hidden = !agreed;
  $("gone").hidden = !st.gone;
  $("changed").hidden = !st.connected || !agreed;
  $("review").hidden = $("where").hidden = !!st.browser;
  $("where-browser").hidden = !st.browser;
  if (!st.connected) {
    $("err").textContent = st.queued ? `${st.queued} message(s) waiting to be saved. ` : "";
    if (st.dropped) $("err").textContent += `${st.dropped} of the oldest could not be kept: too many were waiting. `;
    if (st.error && !/not found/i.test(st.error)) $("err").textContent += st.error;
    return;
  }
  const s = st.stats;
  $("n-msgs").textContent = s.episodes.toLocaleString();
  $("n-facts").textContent = s.facts_active.toLocaleString();
  $("n-review").textContent = s.awaiting_review.toLocaleString();
  const devices = st.sync?.devices?.length || 1;
  if (st.browser) {
    $("meta").textContent = s.episodes ? "" : "Send a message in one of your AI chats and it appears here.";
    return;
  }
  const meaning = s.search.startsWith("keyword + meaning") ? "Search by meaning is on" : "Search by meaning is off";
  const waiting = s.awaiting_extraction
    ? `${s.awaiting_extraction.toLocaleString()} message${s.awaiting_extraction === 1 ? "" : "s"} waiting for facts to be extracted`
    : null;
  $("meta").textContent = [meaning, devices > 1 ? `synced across ${devices} devices` : null, waiting].filter(Boolean).join(" · ");
  $("enc").textContent = s.encrypted_at_rest ? ", encrypted" : "";
}

async function search(q) {
  const box = $("results");
  box.replaceChildren();
  if (!q.trim()) return;
  const r = await ask("search", { query: q });
  if (!r.ok) {
    box.append(Object.assign(document.createElement("div"), { className: "none", textContent: r.error }));
    return;
  }
  const { facts = [], evidence = [] } = r.result;
  const rows = [
    ...facts.map((f) => [f.text, [f.source && appName(f.source.app), f.since && `since ${fmtDate(f.since)}`].filter(Boolean).join(" · "), f.fact_id]),
    ...evidence.map((e) => [unmark(e.excerpt), [e.said_by === "assistant" ? "AI reply" : "You", appName(e.app), fmtDate(e.at)].filter(Boolean).join(" · ")]),
  ];
  if (!rows.length) {
    box.append(Object.assign(document.createElement("div"), { className: "none", textContent: "Nothing matches yet." }));
    return;
  }
  for (const [t, m, factId] of rows) {
    const d = Object.assign(document.createElement("div"), { className: "res" });
    d.append(Object.assign(document.createElement("div"), { className: "t", textContent: t }),
             Object.assign(document.createElement("div"), { className: "m", textContent: m }));
    if (factId) d.append(...whyButton(factId, t));
    box.append(d);
  }
}

// "Why?" under a fact: where it came from and what it replaced.
function whyButton(factId, text) {
  const b = Object.assign(document.createElement("button"), { type: "button", className: "why", textContent: "Why?" });
  const more = Object.assign(document.createElement("div"), { className: "whybox", hidden: true });
  b.setAttribute("aria-expanded", "false");
  b.setAttribute("aria-label", `Why? ${text}`);
  b.addEventListener("click", async () => {
    if (!more.childNodes.length) {
      const r = await ask("why", { fact_id: factId });
      const lines = r.ok ? r.result.why : [r.error];
      if (!more.childNodes.length) more.append(...lines.map((l) => Object.assign(document.createElement("p"), { textContent: l })),
        ...(r.ok && r.result.quote ? [Object.assign(document.createElement("blockquote"), { textContent: r.result.quote })] : []));
      if (!r.ok) { more.hidden = false; setTimeout(() => more.replaceChildren(), 4000); return; }
    }
    more.hidden = !more.hidden;
    b.setAttribute("aria-expanded", String(!more.hidden));
  });
  return [b, more];
}

// What changed since, and the chats that still have the old words.
async function showChanges() {
  const el = (tag, className, textContent) => Object.assign(document.createElement(tag), { className, textContent });
  const r = await ask("oldInfo");
  const program = r.ok ? "" : /unknown method/.test(r.error) ? "Update the Keptello program first: it doesn't know this yet." : r.error;
  const rows = (r.ok ? r.result : []).map((c) => {
    const box = el("div", "res", "");
    const head = el("div", "t", `${c.old} → ${c.new}`);
    box.append(head, el("div", "m", c.chats.length ? `${c.chats.length + c.more} chat${c.chats.length + c.more === 1 ? "" : "s"} still ${c.chats.length + c.more === 1 ? "has" : "have"} “${c.old}”. Open one, and Keptello offers a correction there.` : "No saved chat has the old one now."));
    for (const x of c.chats) {
      const b = el("button", "why chat", [appName(x.app), x.title || "Chat", fmtDate(x.at)].join(" · "));
      b.type = "button";
      b.addEventListener("click", async () => {
        const o = await ask("openChat", { site: x.app.replace(/-web$/, ""), chat: x.chat });
        if (!o.ok) $("change-error").textContent = o.error;
      });
      box.append(b);
    }
    if (c.own) {
      const b = el("button", "why", "Forget this change");
      b.type = "button";
      b.addEventListener("click", async () => { await ask("dropChange", { old: c.old, new: c.new }); showChanges(); });
      box.append(b);
    }
    return box;
  });
  $("change-error").textContent = program;
  $("changes").replaceChildren(...rows);
}
$("changed").addEventListener("toggle", () => $("changed").open && showChanges());
$("change").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await ask("addChange", { old: $("old").value, new: $("new").value });
  if (!r.ok) { $("change-error").textContent = r.error; return; }
  $("old").value = $("new").value = "";
  await showChanges();
});

let timer;
$("q").addEventListener("input", (e) => {
  clearTimeout(timer);
  timer = setTimeout(() => search(e.target.value), 300);
});
$("search").addEventListener("submit", (e) => {
  e.preventDefault();
  search($("q").value);
});
$("paused").addEventListener("change", (e) => save({ paused: e.target.checked }));
$("saveReplies").addEventListener("change", (e) => save({ saveReplies: e.target.checked }));
$("suggest").addEventListener("change", (e) => save({ suggest: e.target.checked }));
$("check").addEventListener("change", (e) => save({ check: e.target.checked }));
$("open-projects").addEventListener("click", () => ask("openProjects").then(() => window.close()));
$("open-inbox").addEventListener("click", async () => {
  $("open-inbox").textContent = "Opening…";
  const r = await ask("openInbox");
  if (!r.ok) $("open-inbox").textContent = "Couldn't open it: " + r.error;
  else window.close();
});
$("use-browser").addEventListener("click", async () => {
  await ask("useBrowser");
  await loadSettings();
  await status();
});
$("welcome").addEventListener("click", async () => {
  await ask("openWelcome");
  window.close();
});
$("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText("keptello setup");
    $("copy").textContent = "Copied";
  } catch {
    $("copy").textContent = "Select the text above to copy";
  }
});

loadSettings().then(status);
