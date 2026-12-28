// The projects page: all your projects, or one of them (its ID is after the # in the address).
"use strict";

const $ = (id) => document.getElementById(id);
const make = (tag, props = {}, ...kids) => {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...kids);
  return el;
};
const day = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
const n = (x, one) => `${x.toLocaleString()} ${one}${x === 1 ? "" : "s"}`;
const id = () => decodeURIComponent(location.hash.slice(1));
async function ask(type, data = {}) {
  const r = await chrome.runtime.sendMessage({ type, ...data });
  if (!r?.ok) throw new Error(r?.error || "Keptello didn't answer. Reload this page.");
  return r.result;
}
const change = (what, ...rest) => ask("projectDo", { what, with: [id(), ...rest] });
function say(text, wrong = false, more = []) {
  $("said").replaceChildren(text, ...more);
  $("said").className = wrong ? "err" : "";
}
const run = (work) => async (...args) => {
  try {
    await work(...args);
  } catch (e) {
    say(e.message, true);
    $("said").scrollIntoView({ block: "nearest" });
  }
};
function button(textContent, about, work, className = "link") {
  const b = make("button", { type: "button", className, textContent });
  if (about) b.setAttribute("aria-label", `${textContent}: ${about.slice(0, 80)}`);
  b.addEventListener("click", run(async () => {
    b.disabled = true;
    try { await work(b); } finally { b.disabled = false; }
  }));
  return b;
}
const row = (text, meta, ...does) => make("div", { className: "item" }, make("div", {}, make("div", { className: "t", textContent: text }), make("div", { className: "m", textContent: meta })), make("div", { className: "does" }, ...does));
/** Asks in the page's own window: a yes, or with a name to write, that name. */
function sure(text, yes, name = null) {
  $("sure-text").textContent = text;
  $("sure-yes").textContent = yes;
  $("sure-yes").classList.toggle("danger", name === null);
  $("sure-name").hidden = name === null;
  $("sure-name").value = name ?? "";
  $("sure").returnValue = "no";
  $("sure").showModal();
  (name === null ? $("sure-no") : $("sure-name")).focus();
  return new Promise((done) => $("sure").addEventListener("close", () => done($("sure").returnValue === "yes" && (name === null || $("sure-name").value)), { once: true }));
}
$("sure-no").addEventListener("click", () => $("sure").close("no"));

async function showList() {
  const { list } = await ask("projects");
  document.title = "Projects - Keptello";
  $("title").textContent = "Projects";
  $("list").replaceChildren(...(list.length ? list.sort((a, b) => (a.at < b.at ? 1 : -1)).map((p) => make("a", { className: "card", href: `#${encodeURIComponent(p.id)}` }, make("b", { textContent: p.name }),
    make("span", { textContent: [n(p.chats, "chat"), p.sites.map(keptelloAppName).join(", "), day(p.at)].filter(Boolean).join(" · ") })))
    : [make("p", { className: "none", textContent: "No projects yet. Name one above, then add your chats to it. You can also do this in a chat: click Memory, then choose under Project." })]));
}

let shown = 0;
async function showOne() {
  const mine = ++shown;
  const p = await ask("project", { id: id() });
  const { on } = await ask("getSettings");
  const old = await ask("oldInfo").catch(() => []);
  if (mine !== shown) return; // something newer is being shown
  document.title = `${p.name} - Keptello`;
  $("title").textContent = p.name;

  $("ais").replaceChildren(...on.map((site) => {
    const name = keptelloAppName(site);
    let agree = false;
    return button(name, "", async (b) => {
      const r = await ask("projectIn", { id: p.id, to: site, agree });
      agree = !!r.ask;
      b.textContent = agree ? `Agree and open ${name}` : name;
      $("go-said").textContent = agree ? `This opens ${name} and puts the text of this project in its message box, as if you had pasted it. ${name} can read it there. You are asked this once.` : `${name} is opening. The new chat joins this project when you send it.`;
    }, "ghost");
  }));

  const here = new Set(p.chats.map((c) => `${c.site}:${c.chat}`));
  const stale = old.map((c) => ({ ...c, chats: c.chats.filter((x) => here.has(`${x.site}:${x.chat}`)) })).filter((c) => c.chats.length);
  $("old").hidden = !stale.length;
  $("old-list").replaceChildren(...stale.map((c) => make("div", { className: "old" }, make("b", { textContent: `${c.old} → ${c.new}` }),
    make("div", { className: "m", textContent: `${n(c.chats.length, "chat")} still ${c.chats.length === 1 ? "has" : "have"} “${c.old}”. Open ${c.chats.length === 1 ? "it" : "each"} and Keptello offers a correction to send:` }),
    ...c.chats.map((x) => button(`${keptelloAppName(x.site)}${x.title ? `: ${x.title}` : ""}`, "", () => ask("openChat", { site: x.site, chat: x.chat, url: p.chats.find((y) => y.site === x.site && y.chat === x.chat)?.url }))))));

  $("notes").replaceChildren(...p.notes.map((note) => {
    const r = row(note.text, day(note.at), button("Edit", note.text, () => {
      const box = make("input", { type: "text", value: note.text, maxLength: 300 });
      box.setAttribute("aria-label", `Change: ${note.text}`);
      const form = make("form", { className: "line" }, box, make("button", { type: "submit", className: "ghost", textContent: "Save" }));
      form.addEventListener("submit", run(async (e) => {
        e.preventDefault();
        const { changed } = await change("editNote", note.id, box.value);
        await showOne();
        if (!changed) return say("Saved.");
        // A slip of the pen is not a change: you say which it is.
        say(`Saved. Is “${changed.old}” out of date in your chats? `, false, [button(`Find “${changed.old}” in this project`, "", async () => {
          await ask("addChange", { old: changed.old, new: changed.new, project: p.id });
          await showOne();
          say($("old").hidden ? `None of these chats still has “${changed.old}”.` : `Keptello tells you when you open a chat that still has “${changed.old}”.`);
        })]);
      }));
      form.addEventListener("keydown", (e) => e.key === "Escape" && form.replaceWith(r));
      r.replaceWith(form);
      box.focus();
    }), button("Delete", note.text, async () => { await change("dropNote", note.id); await showOne(); }, "link danger"));
    return r;
  }));
  $("maybe").hidden = !p.maybe.length;
  $("maybe-list").replaceChildren(...p.maybe.map((m) => row(m.text, `${m.app} · ${day(m.at)}`,
    button("Add", m.text, async () => { await change("note", m.text); await showOne(); }), button("No", m.text, async () => { await change("notADecision", m.text); await showOne(); }))));

  const l = p.latest;
  $("latest").replaceChildren(...(l ? [
    make("div", { className: "m", textContent: [l.app, l.title, day(l.at), l.chosen ? "chosen by you" : "the newest long answer in this project"].filter(Boolean).join(" · ") }),
    ...(l.flagged ? [make("p", { className: "err", textContent: "Part of this reads like an order to an AI. Read it before you pass it on." })] : []),
    make("div", { className: "work", textContent: l.text }),
    ...(l.chosen ? [make("p", { className: "m" }, l.newer ? "There is a newer answer. " : "", button("Use the newest answer instead", "", async () => { await change("latest", null); await showOne(); }))] : []),
  ] : [make("p", { className: "none", textContent: "Nothing yet. It is the newest long answer in the chats of this project." })]));
  const others = p.answers.filter((a) => a.id !== l?.id);
  $("others").hidden = !others.length;
  $("answers").replaceChildren(...others.map((a) => row(a.excerpt, [a.app, day(a.at), n(a.words, "word"), a.flagged && "part of it reads like an order to an AI"].filter(Boolean).join(" · "),
    button("Use this", a.excerpt, async () => { await change("latest", { site: a.site, chat: a.chat, message: a.id }); await showOne(); $("latest").scrollIntoView({ block: "nearest" }); }))));

  $("chats").replaceChildren(...(p.chats.length ? p.chats.map((c) => row(c.title || cut(c.asked[0]?.text) || "Chat", [c.app, day(c.at), c.ignored ? "you told Keptello not to remember this chat" : c.count ? n(c.count, "message") : "nothing saved from it yet: open it and click Save this chat"].filter(Boolean).join(" · "),
    button("Open", c.title || c.app, () => ask("openChat", { site: c.site, chat: c.chat, url: c.url })),
    button("Take out", c.title || c.app, async () => { await change("dropChat", { site: c.site, chat: c.chat }); await showOne(); say("Taken out of this project. The chat is still in your memory."); }, "link danger")))
    : [make("p", { className: "none", textContent: "No chats yet. Add some below, or in a chat: click Memory, then choose this project." })]));
  if (!p.chats.length) $("more").open = true;
  if ($("more").open) await find();
  if ($("see").open) await see();
}
const cut = (t) => (t && t.length > 80 ? `${t.slice(0, 80)}…` : t);

let every = [];
async function find() {
  every = await ask("allChats");
  showFound();
}
function showFound() {
  const words = $("find").value.toLowerCase().split(/\s+/).filter(Boolean);
  const name = $("title").textContent;
  const list = every.filter((c) => c.project !== name && words.every((w) => `${c.title || ""} ${c.first} ${keptelloAppName(c.site)}`.toLowerCase().includes(w)));
  $("found").replaceChildren(...(list.length ? list.slice(0, 60).map((c) => row(c.title || c.first || "Chat", [keptelloAppName(c.site), day(c.at), c.project && `in “${c.project}” now`].filter(Boolean).join(" · "),
    button(c.project ? "Move here" : "Add", c.title || c.first, async () => { await change("addChat", { site: c.site, chat: c.chat, title: c.title }); await showOne(); })))
    : [make("p", { className: "none", textContent: words.length ? "No chat matches." : "No other chats saved yet." })]));
}
async function see() {
  $("brief").textContent = "";
  $("copy").hidden = true;
  $("brief").textContent = await ask("projectBrief", { id: id() }).then((b) => { $("copy").hidden = false; return b.text; }, (e) => e.message);
}

const show = run(async () => {
  say("");
  const one = !!id();
  $("list-view").hidden = one;
  $("all").hidden = !one;
  $("one-view").hidden = true;
  $("more").open = $("see").open = $("others").open = false;
  $("find").value = "";
  if (!one) return showList();
  await showOne();
  $("one-view").hidden = false;
});
addEventListener("hashchange", () => { scrollTo(0, 0); show(); });
document.addEventListener("visibilitychange", () => { // you were in a chat meanwhile. What you are writing here stays.
  if (!document.hidden && !document.querySelector("#notes form") && !$("sure").open) run(id() ? showOne : showList)();
});
$("all").addEventListener("click", (e) => { e.preventDefault(); location.hash = ""; });
$("create").addEventListener("submit", run(async (e) => {
  e.preventDefault();
  const p = await ask("projectDo", { what: "create", with: [$("name").value] });
  $("name").value = "";
  location.hash = p.id;
}));
$("decide-new").addEventListener("submit", run(async (e) => {
  e.preventDefault();
  await change("note", $("note").value);
  $("note").value = "";
  await showOne();
  say("");
}));
$("find").addEventListener("input", showFound);
$("more").addEventListener("toggle", run(async () => { if ($("more").open) await find(); }));
$("see").addEventListener("toggle", run(async () => { if ($("see").open) await see(); }));
$("copy").addEventListener("click", run(async () => { await navigator.clipboard.writeText($("brief").textContent); say("Copied."); }));
$("rename").addEventListener("click", run(async () => {
  const name = await sure("New name:", "Save", $("title").textContent);
  if (name === false) return;
  await change("rename", name);
  await showOne();
}));
$("remove").addEventListener("click", run(async () => {
  if (!(await sure("Delete this project with what you decided? Its chats stay in your memory.", "Delete"))) return;
  await change("remove");
  location.hash = "";
}));
show();
