// The memory page: everything Keptello keeps in this browser, to search, correct, delete, back up and restore.
"use strict";

const $ = (id) => document.getElementById(id);
const APPS = { "chatgpt-web": "ChatGPT", "claude-web": "Claude", "gemini-web": "Gemini", "keptello-web": "Added by you", "chatgpt-memory": "ChatGPT's saved memory" };
const fmtDate = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
const make = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...kids);
  return el;
};

async function memory(what, params = {}) {
  const r = await chrome.runtime.sendMessage({ type: "memory", what, with: params });
  if (!r?.ok) throw new Error(r?.error || "Keptello didn't answer. Reload this page.");
  $("moved").hidden = !r.result.program;
  $("bring").hidden = r.result.program;
  return r.result.result;
}
function say(text, wrong = false) {
  $("said").textContent = text;
  $("said").className = wrong ? "err" : "";
}
// Do something and say how it went, wherever it was started from.
const run = (work) => async (...args) => {
  try {
    await work(...args);
  } catch (e) {
    say(e.message, true);
  }
};
const button = (textContent, name, work, more = "") => {
  const b = make("button", { type: "button", className: `link ${more}`, textContent });
  b.setAttribute("aria-label", `${textContent}: ${name.slice(0, 80)}`);
  b.addEventListener("click", run(() => work(b)));
  return b;
};
function sure(text) {
  $("sure-text").textContent = text;
  $("sure").returnValue = "no";
  $("sure").showModal();
  return new Promise((done) => $("sure").addEventListener("close", () => done($("sure").returnValue === "yes"), { once: true }));
}

function factRow(f) {
  const text = make("div", { className: "t", textContent: f.text });
  const more = make("div", { className: "whybox", hidden: true });
  const meta = make("div", { className: "m", textContent: [f.previously && `was: ${f.previously}`, APPS[f.source.app] || f.source.app, fmtDate(f.since)].filter(Boolean).join(" · ") + " · " });
  const why = button("Why?", f.text, async () => {
    if (!more.childNodes.length) {
      const r = await chrome.runtime.sendMessage({ type: "why", fact_id: f.fact_id });
      if (!r.ok) throw new Error(r.error);
      more.replaceChildren(...r.result.why.map((l) => make("p", { textContent: l })), ...(r.result.quote ? [make("blockquote", { textContent: r.result.quote })] : []));
    }
    more.hidden = !more.hidden;
    why.setAttribute("aria-expanded", String(!more.hidden));
  });
  why.setAttribute("aria-expanded", "false");
  meta.append(why);
  const body = make("div", {}, text, meta);
  const edit = button("Edit", f.text, () => {
    const box = make("input", { type: "text", value: f.value ?? "", maxLength: 300 });
    box.setAttribute("aria-label", `Correct: ${f.text}`);
    const form = make("form", {}, box, make("button", { type: "submit", className: "ghost", textContent: "Save" }));
    const leave = () => { form.replaceWith(text); edit.focus(); };
    form.addEventListener("submit", run(async (e) => {
      e.preventDefault();
      const r = await memory("correct", { fact_id: f.fact_id, value: box.value });
      await load();
      say(`Saved: ${r.text}`);
    }));
    form.addEventListener("keydown", (e) => e.key === "Escape" && leave());
    text.replaceWith(form);
    box.focus();
  });
  const drop = button("Delete", f.text, async () => {
    await memory("forget", { ids: [f.fact_id], confirm: true });
    await load();
    say("Fact deleted. The message it came from is still in Messages.");
  }, "danger");
  return make("div", { className: "item" }, body, make("div", { className: "does" }, ...(f.value === undefined ? [] : [edit]), drop), more);
}

function messageRow(e) {
  const text = make("div", { className: `t${e.excerpt.length > 300 ? " long" : ""}`, textContent: e.excerpt });
  if (e.excerpt.length > 300) {
    text.title = "Click to show all or less";
    text.addEventListener("click", () => getSelection().isCollapsed && text.classList.toggle("long"));
  }
  const meta = [e.said_by === "assistant" ? "AI reply" : "You", APPS[e.app] || e.app, e.title || e.conversation, fmtDate(e.at)].filter(Boolean).join(" · ");
  const drop = button("Delete", e.excerpt, async () => {
    await memory("forget", { ids: [e.episode_id], confirm: true });
    await load();
    say("Message deleted, with any facts found in it.");
  }, "danger");
  return make("div", { className: "item" }, make("div", {}, text, make("div", { className: "m", textContent: meta })), make("div", { className: "does" }, drop));
}

let last = null;
async function page(first) {
  const rows = await memory("listMessages", { before: first ? null : last });
  if (first) $("msgs").replaceChildren();
  $("msgs").append(...rows.map(messageRow));
  if (rows.length) last = rows.at(-1).at;
  $("more").hidden = rows.length < 50;
  return rows.length;
}
let turn = 0;
async function load() {
  const mine = ++turn;
  const q = $("q").value.trim();
  const st = (await memory("status")).stats;
  const facts = await memory("listFacts");
  const found = q ? await memory("recall", { query: q, limit: 20, max_tokens: 20000 }) : null;
  if (mine !== turn) return; // you typed on: a newer search is coming
  const n = (x, one) => `${x.toLocaleString()} ${one}${x === 1 ? "" : "s"}`;
  $("count").textContent = `${n(st.episodes, "message")} and ${n(st.facts_active, "fact")}, kept in this browser on your computer.`;
  const byId = new Map(facts.map((f) => [f.fact_id, f]));
  const show = found ? found.facts.map((f) => byId.get(f.fact_id) || f) : facts;
  $("facts").replaceChildren(...(show.length ? show.map(factRow) : [make("p", { className: "none", textContent: found ? "No fact matches." : "None yet. Write one above, or tell ChatGPT, Claude or Gemini something about you." })]));
  if (found) {
    $("more").hidden = true;
    $("msgs").replaceChildren(...found.evidence.map(messageRow));
  } else await page(true);
  if (!$("msgs").childNodes.length) $("msgs").append(make("p", { className: "none", textContent: found ? "No message matches." : "None yet." }));
}

// --- old chats, from an export file

let ready = null; // what was read and is waiting for your yes
let busy = false;
function resetImport() {
  ready = null;
  $("found").hidden = $("bar").hidden = true;
  $("pick").disabled = $("go").disabled = $("with-replies").disabled = false;
  $("decide").hidden = false;
}
async function readFiles(files) {
  if (!files.length || busy) return;
  busy = true;
  resetImport();
  $("pick").disabled = true;
  say("Reading the file… a big one can take a minute.");
  try {
    await new Promise((r) => setTimeout(r, 50)); // let the words above appear
    ready = await readExport(files);
    const mine = ready.items.filter((i) => i.role === "user").length;
    const chats = new Set(ready.items.filter((i) => i.chat && i.chat !== "takeout").map((i) => i.site + i.chat)).size;
    const n = (x, one) => `${x.toLocaleString()} ${one}${x === 1 ? "" : "s"}`;
    $("found-text").textContent = `Found ${n(ready.items.length, "message")}${chats ? ` in ${n(chats, "chat")}` : ""} from ${new Intl.ListFormat("en").format(ready.found)}, ${fmtDate(ready.items[0].at)} to ${fmtDate(ready.items.at(-1).at)}. You wrote ${mine.toLocaleString()} of them. Nothing is saved yet.`;
    $("found").hidden = false;
    say("");
    $("go").focus();
  } finally {
    busy = false;
    $("pick").disabled = false;
  }
}
async function bringIn() {
  if (!ready || busy) return;
  busy = true;
  for (const id of ["pick", "go", "with-replies"]) $(id).disabled = true;
  $("decide").hidden = true;
  $("bar").hidden = false;
  const sum = { added: 0, known: 0, deleted: 0, facts: 0 };
  try {
    // Saved while you chatted, within a day of the export's time: the same message.
    // Page and export differ in spaces and formatting marks, so only letters and digits are compared.
    const key = (site, role, text) => `${site}|${role}|${(unmark(text.slice(0, 1000)).toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).join("").slice(0, 150)}`;
    const live = new Map();
    for (const [site, role, text, at] of await memory("savedLive")) live.set(key(site, role, text), [...(live.get(key(site, role, text)) || []), at]);
    let items = ready.items.filter((i) => $("with-replies").checked || i.role === "user" || i.site === "chatgpt-memory");
    const all = items.length;
    if (live.size) items = items.filter((i) => !live.get(key(i.site, i.role, i.content))?.some((at) => Math.abs(at - Date.parse(i.at)) < 864e5));
    sum.known = all - items.length;
    for (let i = 0; i < items.length; ) {
      let to = i, size = 0;
      while (to < items.length && to - i < 250 && size < 2e6) size += items[to++].content.length;
      const r = await memory("saveMany", { items: items.slice(i, to) });
      for (const k of Object.keys(sum)) sum[k] += r[k];
      i = to;
      $("bar").value = i / items.length;
      say(`${i.toLocaleString()} of ${items.length.toLocaleString()}. Keep this page open.`);
    }
  } finally {
    busy = false;
    resetImport();
    await load();
  }
  const n = (x, one) => `${x.toLocaleString()} ${one}${x === 1 ? "" : "s"}`;
  say(sum.added ? `Done. ${n(sum.added, "message")} brought in and ${n(sum.facts, "fact")} found. Check the facts below and delete any that are wrong.`
    + (sum.known ? ` ${n(sum.known, "message")} were already here.` : "") : "Everything in this file was already here, or you deleted it earlier.");
}
$("pick").addEventListener("click", () => $("export").click());
$("export").addEventListener("change", run(async () => {
  const files = [...$("export").files];
  $("export").value = "";
  await readFiles(files);
}));
$("drop").addEventListener("dragover", (e) => { e.preventDefault(); $("drop").classList.add("over"); });
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", run(async (e) => {
  e.preventDefault();
  $("drop").classList.remove("over");
  await readFiles([...e.dataTransfer.files]);
}));
// A file dropped beside the box would otherwise replace this page.
for (const t of ["dragover", "drop"]) addEventListener(t, (e) => e.preventDefault());
$("go").addEventListener("click", run(bringIn));
$("not-now").addEventListener("click", () => { resetImport(); $("pick").focus(); });
addEventListener("beforeunload", (e) => busy && e.preventDefault());

let typing;
$("q").addEventListener("input", () => {
  clearTimeout(typing);
  typing = setTimeout(run(load), 250);
});
$("more").addEventListener("click", run(() => page(false)));
$("add").addEventListener("submit", run(async (e) => {
  e.preventDefault();
  if (!$("new").value.trim()) return $("new").focus();
  const r = await memory("add", { text: $("new").value });
  $("new").value = "";
  $("q").value = "";
  await load();
  say(`Remembered: ${r.facts.map((f) => f.text).join("; ")}`);
}));
$("inbox").addEventListener("click", () => chrome.runtime.sendMessage({ type: "openInbox" }));
$("backup").addEventListener("click", run(async () => {
  const data = await memory("exportAll");
  const url = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
  make("a", { href: url, download: `keptello-backup-${data.made.slice(0, 10)}.json` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  say(`Backup made: ${data.episodes.length.toLocaleString()} messages and ${data.facts.length.toLocaleString()} facts. Look in your Downloads folder.`);
}));
$("restore").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", run(async () => {
  const [file] = $("file").files;
  $("file").value = "";
  if (!file) return;
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch {
    throw new Error("This file isn't a Keptello backup.");
  }
  const { added } = await memory("importAll", data);
  await load();
  say(added ? `Restored ${added.toLocaleString()} messages with their facts.` : "Everything in this backup was already here.");
}));
$("clear").addEventListener("click", run(async () => {
  if (!(await sure("Delete every message and fact kept in this browser? This can't be undone unless you have a backup."))) return;
  await memory("clear");
  await load();
  say("Everything in this browser was deleted.");
}));

run(async () => {
  await load();
  // A new memory is nearly empty: this is the quickest way to fill it.
  if (location.hash === "#bring" || (await memory("status")).stats.episodes < 20) $("bring").open = true;
})();
