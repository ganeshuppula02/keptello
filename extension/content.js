// Runs inside ChatGPT, Claude and Gemini pages.
//  - Saves what you send, read from the message box at the moment you send it.
//  - Saves the assistant's replies once they have finished appearing (if turned on).
//  - Shows a memory button by the message box: relevant memories for what you're typing,
//    which you can insert into your message. Nothing is ever added without you seeing it.
// Until you agree on the welcome page, none of this starts: the page isn't read at all.
"use strict";

(() => {
  const A = globalThis.keptelloAdapterFor(location.hostname);
  if (!A || globalThis.__keptelloLoaded) return;
  globalThis.__keptelloLoaded = true;

  const store = chrome.storage.local;
  // Agreed to what it does now, or to an earlier version whose promise still holds because the program is there.
  const yes = async () => {
    const s = await store.get(["agreed", "agreedTo", "program"]);
    return s.agreed && (s.agreedTo >= 2 || s.program);
  };
  yes().then((on) => {
    if (on) return start(A);
    const wait = async (c) => {
      if (!(c.agreed || c.program) || !(await yes()) || !store.onChanged.hasListener(wait)) return;
      store.onChanged.removeListener(wait);
      start(A);
    };
    store.onChanged.addListener(wait);
  });
})();

function start(A) {

  const BLOCK_START = "[memory context, from keptello]";
  const BLOCK_END = "[/memory context]";
  const BLOCK_RE = /\[memory context, from (?:keptello|memlayer)\][\s\S]*?\[\/memory context\]\s*/g;
  const REPLY_SETTLE_MS = 1500;

  // ---------------------------------------------------------------- messaging

  // After the extension is updated or restarted, a page that was already open is cut off from it until it is refreshed.
  const cutOff = () => !chrome.runtime?.id;

  function ask(type, data = {}) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage({ type, ...data }, (r) => {
          if (chrome.runtime.lastError) resolve({ ok: false, error: chrome.runtime.lastError.message });
          else resolve(r || { ok: false, error: "no answer" });
        });
      } catch (e) {
        resolve({ ok: false, error: String(e) }); // extension was reloaded
      }
    });
  }

  // The chat's title from the browser tab, without the site's name ("Trip ideas - ChatGPT" -> "Trip ideas").
  const chatTitle = () => {
    const t = document.title.replace(/\s*[-|–]\s*(ChatGPT|Claude|Gemini|Google Gemini)\s*$/i, "").trim();
    return t && !/^(ChatGPT|Claude|Gemini|Google Gemini|New chat)$/i.test(t) ? t.slice(0, 200) : null;
  };

  const chatKey = () => {
    const id = A.chatId();
    return id ? `${A.site}:${id}` : null;
  };

  // ---------------------------------------------------------------- finding things

  const first = (sels, root = document) => {
    for (const s of sels) {
      const el = root.querySelector(s);
      if (el) return el;
    }
    return null;
  };
  const composer = () => {
    for (const s of A.composer) {
      for (const el of document.querySelectorAll(s)) {
        if (el.offsetParent !== null || el.getClientRects().length) return el;
      }
    }
    return null;
  };
  const readText = (el) => (el ? (el.value !== undefined && el.tagName === "TEXTAREA" ? el.value : el.innerText) : "");
  const clean = (t) => t.replace(BLOCK_RE, "").replace(/ /g, " ").trim();

  // ---------------------------------------------------------------- saving what you send

  let lastSent = { text: "", at: 0 };

  function captureSend() {
    const text = clean(readText(composer()));
    if (text.length < 2) return;
    const now = Date.now();
    if (text === lastSent.text && now - lastSent.at < 3000) return; // Enter and click both fired
    lastSent = { text, at: now };
    ask("remember", { site: A.site, role: "user", content: text, chatId: A.chatId(), title: chatTitle() });
    closePanel();
  }

  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.isComposing || e.altKey) return;
      const c = composer();
      if (c && (e.target === c || c.contains(e.target))) captureSend();
    },
    true,
  );
  document.addEventListener(
    "click",
    (e) => {
      const btn = e.target instanceof Element ? e.target.closest(A.send.join(",")) : null;
      if (btn && !btn.disabled) captureSend();
    },
    true,
  );

  // ---------------------------------------------------------------- saving replies

  const seenReplies = new WeakSet();
  const watching = new Map(); // element -> {text, timer}

  function replies() {
    const found = [];
    for (const s of A.reply) {
      for (const el of document.querySelectorAll(s)) {
        if (!found.some((f) => f.contains(el) || el.contains(f))) found.push(el);
      }
      if (found.length) break;
    }
    return found;
  }

  const streaming = (el) =>
    el.closest("[data-is-streaming='true']") !== null || first(A.streaming) !== null;

  function settle(el) {
    const text = el.innerText.trim();
    const w = watching.get(el);
    if (w && w.text === text) return;
    if (w) clearTimeout(w.timer);
    const timer = setTimeout(() => {
      if (streaming(el)) return settle(el);
      const now = el.innerText.trim();
      if (now !== text) return settle(el);
      watching.delete(el);
      seenReplies.add(el);
      const reply = clean(now); // a reply that quotes an inserted memory block mustn't store it again
      if (reply.length >= 2) ask("remember", { site: A.site, role: "assistant", content: reply, chatId: A.chatId(), title: chatTitle() });
    }, REPLY_SETTLE_MS);
    watching.set(el, { text, timer });
  }

  function scanReplies(initial) {
    for (const el of replies()) {
      if (seenReplies.has(el)) continue;
      if (initial) seenReplies.add(el); // replies already on the page when it loaded are not new
      else settle(el);
    }
  }

  let scanQueued = false;
  new MutationObserver(() => {
    if (scanQueued) return;
    scanQueued = true;
    requestAnimationFrame(() => {
      scanQueued = false;
      scanReplies(false);
      place();
    });
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  scanReplies(true);

  // When you move to another chat, its existing replies are history, not new.
  let lastPath = location.pathname;
  setInterval(() => {
    if (location.pathname !== lastPath) {
      lastPath = location.pathname;
      for (const el of replies()) seenReplies.add(el);
      closePanel();
    }
  }, 500);

  // ---------------------------------------------------------------- memory button and panel

  const host = document.createElement("keptello-ui");
  host.style.cssText = "position:fixed;z-index:2147483646;top:0;left:0;width:0;height:0;";
  // Closed, so the chat site's own scripts can't read your memories out of the panel.
  const root = host.attachShadow({ mode: globalThis.__KEPTELLO_TEST__ ? "open" : "closed" });
  root.innerHTML = `<style>
    :host { all: initial; }
    * { box-sizing: border-box; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
    .chip { position: fixed; display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 11px 0 7px;
      border-radius: 15px; border: 1px solid var(--line); background: var(--bg); color: var(--ink); font-size: 13px;
      font-weight: 600; cursor: pointer; box-shadow: 0 2px 8px rgba(0,0,0,.12); }
    .chip:hover { border-color: var(--accent); }
    .chip:focus-visible, button:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    .logo { width: 18px; height: 18px; }
    .chip.off .logo { filter: grayscale(1); opacity: .6; }
    .count { min-width: 18px; height: 18px; border-radius: 9px; background: var(--fill); color: #fff; font-size: 11px;
      display: none; place-items: center; padding: 0 5px; }
    .chip.has .count { display: grid; }
    .panel { position: fixed; width: min(380px, calc(100vw - 24px)); max-height: min(70vh, 560px); display: none;
      flex-direction: column; border-radius: 14px; border: 1px solid var(--line); background: var(--bg); color: var(--ink);
      box-shadow: 0 12px 40px rgba(0,0,0,.22); overflow: hidden; font-size: 14px; }
    .panel.open { display: flex; }
    header { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px 8px; }
    header b { font-size: 15px; }
    header button { border: 0; background: none; color: var(--mute); font-size: 20px; line-height: 1; cursor: pointer;
      width: 32px; height: 32px; border-radius: 8px; }
    header button:hover { background: var(--soft); color: var(--ink); }
    .q { margin: 0 14px 8px; display: flex; gap: 6px; }
    .q input { flex: 1; min-width: 0; height: 36px; border-radius: 9px; border: 1px solid var(--line); background: var(--soft);
      color: var(--ink); padding: 0 10px; font-size: 14px; }
    .list { overflow: auto; padding: 0 8px 8px; }
    .sec { font-size: 12px; font-weight: 700; color: var(--mute); padding: 10px 6px 4px; }
    label.item { display: grid; grid-template-columns: 20px 1fr; gap: 8px; padding: 8px 6px; border-radius: 9px; cursor: pointer; }
    label.item:hover { background: var(--soft); }
    label.item input { margin: 2px 0 0; width: 16px; height: 16px; accent-color: var(--accent); }
    .t { line-height: 1.4; overflow-wrap: anywhere; }
    .m { color: var(--mute); font-size: 12px; margin-top: 2px; }
    .empty { color: var(--mute); padding: 18px 8px; text-align: center; line-height: 1.5; }
    .err { color: var(--err); }
    footer { border-top: 1px solid var(--line); padding: 10px 14px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    .primary { height: 36px; padding: 0 14px; border-radius: 9px; border: 0; background: var(--fill); color: #fff;
      font-weight: 650; font-size: 14px; cursor: pointer; }
    .primary:disabled { opacity: .45; cursor: default; }
    .toggle { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--mute); margin-left: auto; cursor: pointer; }
    .toggle input { accent-color: var(--accent); }
    @media (prefers-color-scheme: light) { :host { --bg:#ffffff; --ink:#1f2328; --mute:#6b7280; --line:#e5e7eb; --soft:#f4f5f7; --accent:#6d28d9; --fill:#6d02df; --err:#b91c1c; } }
    @media (prefers-color-scheme: dark) { :host { --bg:#1f2023; --ink:#ececec; --mute:#9ca3af; --line:#3a3b40; --soft:#2a2b2f; --accent:#b79cff; --fill:#7c3aed; --err:#f87171; } }
    @media (prefers-reduced-motion: no-preference) { .panel.open { animation: pop .14s ease-out; } @keyframes pop { from { opacity:0; transform: translateY(6px);} } }
  </style>
  <button class="chip" type="button" aria-haspopup="dialog" aria-expanded="false" title="Keptello: your memories">
    <svg class="logo" aria-hidden="true" viewBox="415 148.5 705 705"><rect x="415" y="148.5" width="705" height="705" rx="157" fill="#6d02df"/><path fill="#fff" d="M574 326q0-25 25-25h75q25 0 25 25v81L574 523ZM574 566 843 310q10-9 23-9h134L818 485l182 194H866q-13 0-23-10L737 560q-11-9-22 0l-8 8q-6 6-6 16v157l-59-57-64 57h-4Z"/></svg><span class="name">Memory</span><span class="count"></span>
  </button>
  <div class="panel" role="dialog" aria-label="Keptello memories">
    <header><b>Memories</b><button class="close" type="button" aria-label="Close">×</button></header>
    <form class="q"><input type="search" placeholder="Search your memory" aria-label="Search your memory" /></form>
    <div class="list" aria-live="polite"></div>
    <footer>
      <button class="primary insert" type="button" disabled>Insert into message</button>
      <label class="toggle"><input type="checkbox" class="ignore" /> Don't remember this chat</label>
    </footer>
  </div>`;
  document.documentElement.appendChild(host);

  const $ = (s) => root.querySelector(s);
  const chip = $(".chip");
  const panel = $(".panel");
  const list = $(".list");
  const input = $(".q input");
  const insertBtn = $(".insert");
  const ignoreBox = $(".ignore");
  let results = { facts: [], evidence: [] };
  let suggestOn = true;

  let lift = 0; // how far to move the button up, so it doesn't cover one of the site's
  function place() {
    const c = composer();
    if (!c) {
      chip.style.display = "none";
      return;
    }
    const r = (c.closest("form") || c.parentElement || c).getBoundingClientRect();
    const box = r.width > 0 ? r : c.getBoundingClientRect();
    chip.style.display = "flex";
    const cw = chip.offsetWidth || 96;
    chip.style.left = `${Math.max(8, Math.min(box.right - cw, innerWidth - cw - 8))}px`;
    chip.style.top = `${Math.max(8, box.top - 38 - lift)}px`;
    if (panel.classList.contains("open")) {
      const pw = panel.offsetWidth || 380;
      panel.style.left = `${Math.max(12, Math.min(box.right - pw, innerWidth - pw - 12))}px`;
      panel.style.bottom = `${Math.max(12, innerHeight - box.top + 44 + lift)}px`;
    }
  }
  addEventListener("resize", place);
  addEventListener("scroll", place, true);

  const fmtDate = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
  const appName = (a) => ({ "chatgpt-web": "ChatGPT", "claude-web": "Claude", "gemini-web": "Gemini", "keptello-web": "Added by you", "chatgpt-memory": "ChatGPT's saved memory" })[a] || a || "";

  function render(state) {
    list.replaceChildren();
    if (state === "loading") {
      list.append(Object.assign(document.createElement("div"), { className: "empty", textContent: "Searching…" }));
      return;
    }
    insertBtn.classList.toggle("refresh", cutOff());
    if (cutOff()) {
      list.append(Object.assign(document.createElement("div"), {
        className: "empty",
        textContent: "Keptello was updated or restarted, so this page has to be refreshed before it can remember anything. Copy your unsent message first.",
      }));
      insertBtn.textContent = "Refresh this page";
      insertBtn.disabled = false;
      return;
    }
    if (state && state.error) {
      const d = Object.assign(document.createElement("div"), { className: "empty err" });
      d.textContent = /native messaging host not found|Specified native messaging host/i.test(state.error)
        ? "The Keptello program can't be found on this computer. Click the Keptello icon to see what to do."
        : state.error;
      list.append(d);
      insertBtn.disabled = true;
      return;
    }
    const { facts = [], evidence = [] } = results;
    if (!facts.length && !evidence.length) {
      list.append(Object.assign(document.createElement("div"), {
        className: "empty",
        textContent: input.value.trim() ? "Nothing in your memory matches this yet." : "Type a message or search to see related memories.",
      }));
      insertBtn.disabled = true;
      return;
    }
    const section = (title, items, checked) => {
      if (!items.length) return;
      list.append(Object.assign(document.createElement("div"), { className: "sec", textContent: title }));
      for (const it of items) {
        const row = document.createElement("label");
        row.className = "item";
        const cb = Object.assign(document.createElement("input"), { type: "checkbox", checked: checked && !it.untrusted });
        cb.addEventListener("change", syncInsert);
        row._mem = it;
        const body = document.createElement("div");
        const t = Object.assign(document.createElement("div"), { className: "t", textContent: it.line });
        const m = Object.assign(document.createElement("div"), { className: "m", textContent: it.meta });
        body.append(t, m);
        row.append(cb, body);
        list.append(row);
      }
    };
    section("Facts", facts.map((f) => ({
      id: f.fact_id,
      line: f.text + (f.previously ? ` (previously ${f.previously})` : ""),
      meta: [f.source && appName(f.source.app), f.since && `since ${fmtDate(f.since)}`, f.untrusted && "not checked: read before inserting"].filter(Boolean).join(" · "),
      untrusted: f.untrusted,
      block: `- ${f.text} (since ${(f.since || "").slice(0, 10)})`,
    })), true);
    section("From your conversations", evidence.map((e) => ({
      id: e.episode_id,
      line: e.excerpt,
      meta: [e.said_by === "assistant" ? "AI reply" : "You", appName(e.app), fmtDate(e.at), e.untrusted && "not checked: read before inserting"].filter(Boolean).join(" · "),
      block: `- "${e.excerpt.replace(/\s+/g, " ").slice(0, 400)}" (${e.said_by === "assistant" ? "AI reply" : "I said"}, ${appName(e.app)}, ${(e.at || "").slice(0, 10)})`,
    })), false);
    syncInsert();
  }

  function chosen() {
    return [...list.querySelectorAll("label.item")].filter((r) => r.querySelector("input").checked).map((r) => r._mem);
  }
  function syncInsert() {
    const n = chosen().length;
    insertBtn.disabled = n === 0;
    insertBtn.textContent = n ? `Insert ${n} into message` : "Insert into message";
  }

  async function search(q) {
    if (!q.trim() || cutOff()) {
      results = { facts: [], evidence: [] };
      render();
      return results;
    }
    render("loading");
    const r = await ask("recall", { site: A.site, query: q, chatId: A.chatId() });
    if (!r.ok) {
      render({ error: r.error });
      return null;
    }
    results = r.result || { facts: [], evidence: [] };
    render();
    return results;
  }

  async function openPanel() {
    panel.classList.add("open");
    chip.setAttribute("aria-expanded", "true");
    const key = chatKey();
    const s = await ask("getSettings", { chatKey: key });
    ignoreBox.checked = !!(s.ok && s.result.chatIgnored);
    ignoreBox.disabled = !key;
    ignoreBox.parentElement.title = key ? "" : "Available once the chat has started";
    input.value = clean(readText(composer())).slice(0, 500);
    place();
    await search(input.value);
    input.focus();
  }
  function closePanel() {
    panel.classList.remove("open");
    chip.setAttribute("aria-expanded", "false");
  }

  chip.addEventListener("click", () => (panel.classList.contains("open") ? closePanel() : openPanel()));
  $(".close").addEventListener("click", closePanel);
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closePanel();
      chip.focus();
    }
  });
  $(".q").addEventListener("submit", (e) => {
    e.preventDefault();
    search(input.value);
  });
  let typing;
  input.addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(() => search(input.value), 350);
  });
  ignoreBox.addEventListener("change", () => ask("ignoreChat", { chatKey: chatKey(), ignored: ignoreBox.checked }));

  // ---------------------------------------------------------------- inserting into the message box

  const wait = (ms) => new Promise((done) => setTimeout(done, ms));

  async function insertIntoComposer(text) {
    const c = composer();
    if (!c) return false;
    c.focus();
    if (c.tagName === "TEXTAREA") {
      c.setRangeText(text, 0, 0, "end");
      c.dispatchEvent(new Event("input", { bubbles: true }));
      return true;
    }
    await wait(250); // an editor ignores a cursor moved to the start just after it gets focus
    const sel = getSelection();
    const range = document.createRange();
    range.selectNodeContents(c);
    range.collapse(true);
    sel.removeAllRanges();
    sel.addRange(range);
    await wait(50); // and notices a moved cursor a moment later
    const before = c.innerText;
    // Rich editors (ProseMirror, Quill) handle a paste of plain text best; plain fields take insertText.
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    const taken = !c.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    // A site that took the paste may add the text a moment later. Inserting it as well would add it twice.
    for (let i = 0; taken && c.innerText === before && i < 40; i++) await wait(50);
    if (c.innerText === before) document.execCommand("insertText", false, text);
    return c.innerText !== before;
  }

  insertBtn.addEventListener("click", async () => {
    if (insertBtn.classList.contains("refresh")) return location.reload();
    const items = chosen();
    if (!items.length) return;
    insertBtn.disabled = true; // a second click must not add it again
    const block = `${BLOCK_START}\n${items.map((i) => i.block).join("\n")}\n${BLOCK_END}\n\n`;
    if (await insertIntoComposer(block)) {
      // You chose these, so they were useful: they'll rank higher next time. Ones you skipped aren't penalised.
      ask("feedback", { site: A.site, recall_id: results.recall_id || null,
                        items: items.map((i) => ({ id: i.id, verdict: "helpful" })) });
      closePanel();
      syncInsert();
    }
    else render({ error: "Couldn't insert into this page's message box. Copy the text instead." });
  });

  // ---------------------------------------------------------------- suggestions while typing

  async function refreshSettings() {
    const s = await ask("getSettings", { chatKey: chatKey() });
    if (s.ok) {
      const st = s.result.settings;
      suggestOn = st.suggest && !st.paused && st.sites[A.site];
      chip.classList.toggle("off", st.paused || !st.sites[A.site]);
    }
  }
  refreshSettings();
  chrome.storage?.onChanged?.addListener(refreshSettings);

  let draftTimer;
  let lastDraft = "";
  document.addEventListener(
    "input",
    (e) => {
      const c = composer();
      if (!c || !(e.target === c || c.contains(e.target))) return;
      clearTimeout(draftTimer);
      draftTimer = setTimeout(async () => {
        const d = clean(readText(c));
        if (!suggestOn || d === lastDraft) return;
        lastDraft = d;
        if (d.length < 12) {
          chip.classList.remove("has");
          return;
        }
        const r = await ask("recall", { site: A.site, query: d.slice(0, 500), chatId: A.chatId() });
        if (!clean(readText(composer()))) return; // sent while we were looking
        const n = r.ok ? (r.result.facts || []).length + (r.result.evidence || []).length : 0;
        $(".count").textContent = n ? String(n) : "";
        chip.classList.toggle("has", n > 0);
      }, 700);
    },
    true,
  );

  // Sites re-render the message box: keep the button next to it, off the site's own buttons, and drop an old count.
  function tidy() {
    lift = 0;
    if (cutOff()) { // say so before a message goes unsaved
      $(".name").textContent = "Refresh page";
      chip.classList.remove("has");
      chip.title = "Keptello was updated or restarted. Refresh this page to use it again.";
    }
    place();
    const r = chip.getBoundingClientRect();
    const under = [r.left + 6, (r.left + r.right) / 2, r.right - 6]
      .flatMap((x) => document.elementsFromPoint(x, (r.top + r.bottom) / 2))
      .map((el) => el.closest("button, [role=button]"))
      .find((el) => el && el.getBoundingClientRect().height < 80);
    if (under) {
      lift = Math.max(0, r.bottom - under.getBoundingClientRect().top + 6);
      place();
    }
    if (lastDraft && !clean(readText(composer()))) {
      lastDraft = "";
      chip.classList.remove("has");
    }
  }
  tidy();
  setInterval(tidy, 1000);
}
