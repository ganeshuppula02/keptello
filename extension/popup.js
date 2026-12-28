"use strict";

const $ = (id) => document.getElementById(id);
const ask = (type, data = {}) => chrome.runtime.sendMessage({ type, ...data });
const appName = (a) => ({ "chatgpt-web": "ChatGPT", "claude-web": "Claude", "gemini-web": "Gemini", "keptello-web": "Added by you", "chatgpt-memory": "ChatGPT's saved memory" })[a] || a || "";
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
  for (const cb of document.querySelectorAll("[data-site]")) cb.checked = !!settings.sites[cb.dataset.site];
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
  $("open-inbox").hidden = !st.connected;
  $("gone").hidden = !st.gone;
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
    $("meta").textContent = s.episodes ? "" : "Send a message in ChatGPT, Claude or Gemini and it appears here.";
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
for (const cb of document.querySelectorAll("[data-site]")) {
  cb.addEventListener("change", () => save({ sites: { ...settings.sites, [cb.dataset.site]: cb.checked } }));
}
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
