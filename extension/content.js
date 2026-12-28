// Runs inside the pages of ChatGPT, Claude, Gemini and the AI sites you added.
//  - Saves what you send, read from the message box at the moment you send it.
//  - Saves the assistant's replies once they have finished appearing (if turned on).
//  - Shows a memory button by the message box: relevant memories for what you're typing,
//    which you can insert into your message. Nothing is ever added without you seeing it.
// Until you agree on the welcome page, none of this starts: the page isn't read at all.
"use strict";

(async () => {
  if (globalThis.__keptelloLoaded) return;
  globalThis.__keptelloLoaded = true;
  const store = chrome.storage.local;
  let A = globalThis.keptelloAdapterFor(location.hostname);
  if (!A) { // a site you added yourself
    const own = ((await store.get("customSites")).customSites || {})[location.host];
    if (!own) return;
    A = { site: location.host, label: own.name, any: true, asked: [], reply: [], streaming: [], chatId: () => keptelloLearn.chatAt()?.id || null };
  }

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
  const SITE_NAME = new RegExp(`^(?:${[...Object.values(KEPTELLO_SITES).map((s) => s.name), A.label].map((n) => n.replace(/[^\w ]/g, "\\$&")).join("|")}|Google Gemini|Microsoft Copilot|Le Chat|Vibe|Qwen Studio|New chat)$`, "i");
  const chatTitle = () => {
    const t = document.title.split(/\s+[-|–—]\s+/).filter((x) => x.trim() && !SITE_NAME.test(x.trim())).join(" - ").trim();
    return t ? t.slice(0, 200) : null;
  };

  const here = () => location.origin + location.pathname;
  const chatKey = () => {
    const id = A.chatId();
    return id ? `${A.site}:${id}` : null;
  };

  // ---------------------------------------------------------------- finding things

  const L = globalThis.keptelloLearn;
  const own = A.any || A.extra; // sites where Keptello goes by what happens on the page, not only by known marks
  const composer = () => {
    for (const s of A.composer || []) {
      for (const el of document.querySelectorAll(s)) {
        if (el.offsetParent !== null || el.getClientRects().length) return el;
      }
    }
    return own ? L.composer() : null;
  };
  const readText = (el) => (el ? (el.value !== undefined && el.tagName === "TEXTAREA" ? el.value : el.innerText) : "");
  const clean = (t) => t.replace(BLOCK_RE, "").replace(/ /g, " ").trim();

  // ---------------------------------------------------------------- saving what you send

  let lastSent = { text: "", at: 0 };

  let enabled = true; // this site is on, and nothing is paused
  function captureSend() {
    if (!enabled) return;
    const raw = readText(composer());
    if (!raw.trim()) return;
    const old = new WeakSet(document.querySelectorAll("*")); // what is there before the answer
    if (!own) {
      sent(raw);
      learn(raw, old);
      return;
    }
    // Was it really sent? Then the message box is empty a moment later, and your words are on the page.
    const box = composer(), id = {};
    const before = L.having(wanted(raw), box);
    trying = id;
    const start = L.lettersOf(raw).slice(0, 40);
    // Some sites load a new page when you send: then this one is over before your words are on it.
    addEventListener("pagehide", () => {
      if (id.there || trying !== id || (box.isConnected && L.lettersOf(readText(box)).includes(start))) return;
      const text = clean(raw);
      waitingFor(text);
      if (text.length > 1) ask("remember", { site: A.site, role: "user", content: text, chatId: A.chatId(), title: chatTitle(), at: new Date().toISOString() });
    }, { once: true });
    (async () => {
      const gone = () => !box.isConnected || !L.lettersOf(readText(box)).includes(start);
      for (let i = 0; i < 60 && !gone(); i++) await wait(50);
      if (!gone() || trying !== id) return;
      learn(raw, old, () => { id.there = true; sent(raw); }, before);
    })();
  }
  let trying = null;
  function sent(raw) {
    const text = clean(raw);
    if (arrived) linkUp();
    if (!text) return;
    const now = Date.now();
    if (text === lastSent.text && now - lastSent.at < 3000) return; // Enter and click both fired
    lastSent = { text, at: now };
    waitingFor(text);
    closePanel();
    if (text.length < 2) return; // "2" isn't worth keeping, but its answer may be
    const at = new Date(now).toISOString();
    withAddress(() => ask("remember", { site: A.site, role: "user", content: text, chatId: A.chatId(), title: chatTitle(), at }).then(checkOld));
  }
  /** A new chat gets its address a moment after you send. Waiting for it keeps question and answer in one chat. */
  function withAddress(send) {
    let left = A.chatId() ? 0 : 16;
    let done = false;
    const save = () => {
      if (done) return;
      if (left-- > 0 && !A.chatId() && !document.hidden) return setTimeout(save, 250);
      done = true;
      removeEventListener("pagehide", hurry);
      send();
    };
    const hurry = () => { left = 0; save(); };
    addEventListener("pagehide", hurry);
    save();
  }

  // The last thing you sent from this tab. Only answers to it are new; everything else on a page is history.
  // Kept for the tab, so an answer still counts after a refresh or a visit to another chat.
  // Compared by letters only: message boxes turn "1." into a list and change spaces and marks.
  const onlyLetters = (t) => (t.toLowerCase().match(/\p{L}+/gu) || t.match(/\S+/g) || []).join("");
  const letters = (t) => onlyLetters(t).slice(0, 150);
  const yours = new WeakSet();
  let waiting = "";
  try { waiting = sessionStorage.getItem("keptello-sent") || ""; } catch {}
  function waitingFor(text) {
    waiting = letters(text);
    try { sessionStorage.setItem("keptello-sent", waiting); } catch {}
  }
  /** Does this reply answer what you sent? Null when your messages can't be found on the page. */
  function answersYou(el, asked = mineOnPage()) {
    if (yours.has(el)) return true; // your message may have been taken off the page since: long chats do that
    if (!asked.length) return null;
    const last = asked.at(-1);
    const is = !!waiting && onlyLetters(last.innerText).includes(waiting)
      && !!(last.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
    if (is) yours.add(el);
    return is;
  }

  document.addEventListener(
    "keydown",
    (e) => {
      if (!e.isTrusted || e.key !== "Enter" || e.shiftKey || e.isComposing || e.altKey) return;
      const c = composer();
      if (c && (e.target === c || c.contains(e.target))) captureSend();
    },
    true,
  );
  document.addEventListener(
    "click",
    (e) => {
      if (!e.isTrusted) return; // the page's own script, not you
      const btn = !(e.target instanceof Element) ? null : own ? (L.around(composer())?.contains(e.target) && !composer().contains(e.target)) || (A.send && e.target.closest(A.send.join(",")))
        : e.target.closest(A.send.join(","));
      if (btn && !btn.disabled) captureSend();
    },
    true,
  );

  // ---------------------------------------------------------------- saving replies

  const seenReplies = new WeakMap(); // reply -> true for history, or how long it was when it was saved
  const watching = new Map(); // element -> {text, timer}

  // Marks learned on this site come last: they count when none of the known ones is there. Found: what no mark tells apart.
  let learned = {};
  const found = { asked: [], reply: [] };
  const mineOnPage = () => find("asked");
  const replies = () => find("reply");
  function find(what) {
    const by = every(learned[what] ? [...A[what], learned[what]] : A[what]);
    return by.length ? by : found[what].filter((el) => el.isConnected && el.getClientRects().length);
  }
  const readLearned = async () => {
    learned = (await chrome.storage.local.get(`learned-${A.site}`))[`learned-${A.site}`] || {};
  };

  /** You just sent this. When the marks known for this site don't show it, or not its answer, find both by your words and learn their marks. */
  let lesson = 0;
  const wanted = (raw) => L.lettersOf(raw.replace(BLOCK_RE, "")).slice(0, 150) || L.lettersOf(raw).slice(0, 150);
  async function learn(raw, old, onThere, before) {
    const want = wanted(raw);
    if (!want) return;
    const me = ++lesson;
    before ||= L.having(want, composer());
    const mine = () => mineOnPage().filter((el) => !old.has(el) && L.lettersOf(el.innerText).includes(want)).at(-1);
    const answered = (q) => replies().filter((el) => !old.has(el) && isBefore(q, el)).at(-1);
    let q = null;
    for (let i = 0; i < 100 && !q; i++) {
      q = mine() || (own || i > 30 ? L.yours(want, composer(), before, old) || (i > 30 && want.length > 40 ? L.yours(want.slice(0, 40), composer(), L.having(want.slice(0, 40), composer()).filter((el) => old.has(el)), old) : null) : null); // a long message may be shortened on the page
      if (!q) await wait(100);
      if (me !== lesson && !q) return;
    }
    if (!q) return;
    onThere?.();
    if (want.length < 6) return; // too little to learn from
    if (A.any && L.chatAt()) ask("chatPath", { site: A.site, before: L.chatAt().before });
    let size = -1, still = 0;
    for (let i = 0; i < 600; i++) {
      await wait(500);
      if (me !== lesson || cutOff()) return;
      if (!q.isConnected || (own && i < 20 && !mine())) q = mine() || L.yours(want, composer(), before, old) || q;
      if (!q.isConnected) continue;
      const known = mine() && answered(q);
      const a = L.answer(q, composer(), old);
      if (!a) continue;
      const now = a.textContent.length;
      still = now === size ? still + 1 : 0;
      size = now;
      if (still > 60) return; // nothing new for half a minute: it is finished
      if (still === 5 && A.streaming.some((s) => [...document.querySelectorAll(s)].some((b) => b.getClientRects().length))) { still = 4; continue; } // it says it is still writing
      if (still !== 5) continue; // a pause may be the end, or a note such as "Searching…": learn, and look again if it goes on
      // Marks that show little of the answer, or many more things than answers, were for something else.
      const good = known && L.words(known) >= 0.6 * L.words(a) && (!learned.reply || L.balanced(mineOnPage().length, replies().length));
      if (good && (!learned.reply || learned.text)) continue;
      const got = good ? { reply: learned.reply } : L.pair(q, a, mine() && !learned.asked ? { asked: A.asked.find((s) => every([s]).length) } : {});
      if (got) {
        learned = { ...learned, ...got, text: L.inside(a, got.reply), at: new Date().toISOString() };
        await chrome.storage.local.set({ [`learned-${A.site}`]: learned });
      } else {
        if (!mine()) found.asked.push(q);
        if (!found.reply.includes(a)) found.reply.push(a);
      }
      const shown = answered(q) || a;
      yours.add(shown);
      settle(shown);
      scanReplies(false);
    }
  }
  function every(selectors) {
    const found = [];
    for (const s of selectors) {
      for (const el of document.querySelectorAll(s)) {
        if (!el.getClientRects().length) continue; // chats you looked at before stay on the page, hidden
        if (!found.at(-1)?.contains(el)) found.push(el); // in the order of the page, so what holds it comes just before it
      }
      if (found.length) break;
    }
    return found;
  }

  // A site may keep its stop button on the page, hidden, so only one you can see counts.
  // On a site without a known sign: while an AI writes, the buttons by the message box look different (stop in place of send).
  let idle = null;
  const buttons = () => {
    const box = composer();
    if (!box || readText(box).trim()) return null; // you are typing: they differ for that
    return [...(L.around(box)?.querySelectorAll("button, [role='button']") || [])].filter((b) => b.getClientRects().length)
      .map((b) => `${b.disabled}${b.getAttribute("aria-label")}${b.innerHTML.length}`).join();
  };
  const busy = () => { const now = buttons(); return idle !== null && now !== null && now !== idle; };
  const streaming = (el) => el.closest("[data-is-streaming='true']") !== null
    || Date.now() - (changed.get(el) || 0) < (own || learned.reply ? 4000 : 0) // no known sign: still changing
    || (own && busy())
    || A.streaming.some((s) => [...document.querySelectorAll(s)].some((b) => b.getClientRects().length));

  function partsOf(el) {
    for (const by of [A.text, learned.text]) {
      const parts = by ? [...el.querySelectorAll(by)].filter((x) => { const up = x.parentElement.closest(by); return !up || !el.contains(up); }) : [];
      // Learned from one answer: in another one the text may be somewhere else.
      if (parts.length && (by === A.text || parts.reduce((n, x) => n + L.words(x), 0) >= 0.6 * L.words(el))) return parts;
    }
    return [];
  }
  /** The words of a reply, without the buttons and notes the site puts around them. */
  const joined = new WeakMap(); // guessed answers that are many paragraphs side by side: the first one -> all their words
  function replyText(el) {
    if (joined.has(el)) return joined.get(el);
    const parts = partsOf(el);
    return parts.length ? parts.map((x) => x.innerText.trim()).filter(Boolean).join("\n\n") : el.innerText.trim();
  }

  /** The same with its code, tables, lists and links. */
  function replyMarkdown(el) {
    if (joined.has(el)) return joined.get(el);
    const parts = partsOf(el);
    return (parts.length ? parts : [el]).map(keptelloMarkdown).filter(Boolean).join("\n\n");
  }

  // Saved once its text has stopped changing and the site has stopped writing. A site that never says it has stopped
  // is believed for a minute. If the text goes on after that, the longer version is saved too.
  const changed = new WeakMap();
  function settle(el) {
    const text = replyText(el);
    const w = watching.get(el);
    if (w && w.text === text) return;
    changed.set(el, Date.now());
    if (w) clearTimeout(w.timer);
    const since = Date.now();
    const check = () => {
      const now = replyText(el);
      if (now !== text) return settle(el);
      if (streaming(el) && Date.now() - since < 60000) {
        watching.get(el).timer = setTimeout(check, REPLY_SETTLE_MS);
        return;
      }
      saveReply(el);
    };
    watching.set(el, { text, chat: w?.chat || A.chatId(), title: chatTitle(),
                       at: w?.at || new Date().toISOString(), // when it began: your next question may come before it is saved
                       timer: setTimeout(check, REPLY_SETTLE_MS) });
  }
  function saveReply(el, leaving = false) {
    const w = watching.get(el);
    clearTimeout(w.timer);
    watching.delete(el);
    seenReplies.set(el, w.text.length);
    if (own) idle = buttons() ?? idle; // the site may have got more buttons with the first message
    const reply = clean(replyText(el) === w.text ? replyMarkdown(el) : w.text); // a reply that quotes an inserted memory block mustn't store it again
    if (reply.length < 2) return;
    const send = async () => {
      const r = await ask("remember", { site: A.site, role: "assistant", content: reply, chatId: w.chat || A.chatId(), title: chatTitle() || w.title, at: w.at });
      if (!cutOff()) tell(!r.ok ? "Not saved" : r.result?.episode_id ? "Saved ✓" : "");
    };
    if (w.chat || leaving) send();
    else withAddress(send);
  }
  // Leaving right after an answer is finished: don't wait for it to settle.
  addEventListener("pagehide", () => {
    for (const el of [...watching.keys()]) if (!streaming(el)) saveReply(el, true);
  });

  function scanReplies(initial) {
    const asked = mineOnPage();
    for (const el of replies()) {
      const saved = seenReplies.get(el);
      if (saved === true || (saved && replyText(el).length <= saved * 1.02 + 10)) continue;
      const yours = answersYou(el, asked);
      // On a site you added, a page without a message of yours may be an article.
      if (yours || (yours === null && !initial && !own)) settle(el);
      else if (initial) seenReplies.set(el, true); // replies already on the page when it loaded are not new
    }
  }

  let scanQueued = false;
  new MutationObserver(() => {
    if (scanQueued) return;
    scanQueued = true;
    setTimeout(() => { // not an animation frame: those stop while the window is hidden
      scanQueued = false;
      scanReplies(false);
      place();
    }, 50);
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  readLearned().then(() => scanReplies(true));

  // When you move to another chat, its existing replies are history, not new.
  let lastPath = location.pathname;
  setInterval(() => {
    if (location.pathname !== lastPath) {
      lastPath = location.pathname;
      old = [];
      lost = null;
      looked = "";
      showNotice();
      checkOld();
      const asked = mineOnPage();
      for (const el of replies()) if (!answersYou(el, asked)) seenReplies.set(el, true);
      closePanel();
      fetchAnswer().catch(() => {});
    }
  }, 500);

  // ---------------------------------------------------------------- memory button and panel

  const host = document.createElement("keptello-ui");
  host.style.cssText = "position:fixed!important;z-index:2147483646!important;top:0!important;left:0!important;width:0!important;height:0!important;"
    // The page can't hide it, or put it somewhere else, to have you click something you don't see.
    + "display:block!important;visibility:visible!important;opacity:1!important;transform:none!important;filter:none!important;clip-path:none!important;mask:none!important;zoom:1!important;overflow:visible!important;";
  // Closed, so the chat site's own scripts can't read your memories out of the panel.
  const root = host.attachShadow({ mode: globalThis.__KEPTELLO_TEST__ ? "open" : "closed" });
  root.innerHTML = `<style>
    :host { all: initial; }
    * { box-sizing: border-box; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
    .back[hidden], .lost[hidden] { display: none !important; } .back { color: var(--accent) !important; }
    .chip, .back, .lost { position: fixed; display: flex; align-items: center; gap: 6px; height: 30px; padding: 0 11px 0 7px;
      border-radius: 15px; border: 1px solid var(--line); background: var(--bg); color: var(--ink); font-size: 13px;
      font-weight: 600; cursor: pointer; box-shadow: 0 2px 8px rgba(0,0,0,.12); }
    .back, .lost { padding: 0 11px; white-space: nowrap; } .gone { padding: 7px 6px; border-bottom: 1px solid var(--line); overflow-wrap: anywhere; line-height: 1.4; }
    .chip:hover, .back:hover, .lost:hover { border-color: var(--accent); }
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
    .version { margin: 0 auto 0 8px; font-size: 11px; color: var(--mute); }
    .alone { font-size: 12px; margin-top: 4px; color: var(--accent); }
    label.answer { margin-left: 26px; border-left: 2px solid var(--line); border-radius: 0 9px 9px 0; }
    .save, .plain { font: inherit; font-size: 13px; color: var(--accent); background: none; border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; cursor: pointer; }
    .carry, .project { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 14px 10px; padding: 10px 12px; border-radius: 10px; background: var(--soft); font-size: 13px; }
    .carry[hidden], .project[hidden] { display: none; } .carry .to { display: contents; } .carry .plain, .project .plain { padding: 5px 10px; font-weight: 600; background: var(--bg); }
    .carry label { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--mute); cursor: pointer; } .carry input { accent-color: var(--accent); }
    .project select { flex: 1; min-width: 120px; max-width: 220px; height: 30px; border-radius: 8px; border: 1px solid var(--line); background: var(--bg); color: var(--ink); font: inherit; padding: 0 6px; }
    .name-it { display: flex; gap: 6px; flex: 1 1 100%; } .name-it[hidden] { display: none; } .name-it input { flex: 1; min-width: 0; height: 30px; border-radius: 8px; border: 1px solid var(--line); background: var(--bg); color: var(--ink); font: inherit; padding: 0 8px; }
    .carried { flex-basis: 100%; font-size: 12px; color: var(--mute); } .carried:empty { display: none; }
    .get { margin-top: 5px; font-weight: 600; }
    .save[hidden], .plain[hidden] { display: none; } .save:disabled { opacity: .6; cursor: default; } .saved { font-size: 12px; color: var(--mute); }
    .toggle { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--mute); margin-left: auto; cursor: pointer; }
    .toggle input { accent-color: var(--accent); }
    @media (prefers-color-scheme: light) { :host { --bg:#ffffff; --ink:#1f2328; --mute:#6b7280; --line:#e5e7eb; --soft:#f4f5f7; --accent:#6d28d9; --fill:#6d02df; --err:#b91c1c; } }
    @media (prefers-color-scheme: dark) { :host { --bg:#1f2023; --ink:#ececec; --mute:#9ca3af; --line:#3a3b40; --soft:#2a2b2f; --accent:#b79cff; --fill:#7c3aed; --err:#f87171; } }
    @media (prefers-reduced-motion: no-preference) { .panel.open { animation: pop .14s ease-out; } @keyframes pop { from { opacity:0; transform: translateY(6px);} } }
  </style>
  <button class="chip" type="button" aria-haspopup="dialog" aria-expanded="false" title="Keptello: your memories">
    <svg class="logo" aria-hidden="true" viewBox="415 148.5 705 705"><rect x="415" y="148.5" width="705" height="705" rx="157" fill="#6d02df"/><path fill="#fff" d="M574 326q0-25 25-25h75q25 0 25 25v81L574 523ZM574 566 843 310q10-9 23-9h134L818 485l182 194H866q-13 0-23-10L737 560q-11-9-22 0l-8 8q-6 6-6 16v157l-59-57-64 57h-4Z"/></svg><span class="name">Memory</span><span class="count"></span>
  </button>
  <button class="back" type="button" hidden></button>
  <button class="lost" type="button" hidden></button>
  <div class="panel" role="dialog" aria-label="Keptello memories">
    <header><b>Memories</b><span class="version"></span><button class="close" type="button" aria-label="Close">×</button></header>
    <form class="q"><input type="search" placeholder="Search your memory" aria-label="Search your memory" /></form>
    <div class="carry" hidden><b>Continue this chat in</b><span class="to"></span><label><input type="checkbox" class="last" /> Only the last answer</label><span class="carried" role="status"></span></div>
    <div class="project" hidden><b>Project</b><select aria-label="Project of this chat"></select><button class="plain brief" type="button" hidden></button>
      <form class="name-it" hidden><input type="text" maxlength="80" placeholder="Name, such as Coffee shop video" aria-label="Name of the new project" /><button class="plain" type="submit">Create</button></form><button class="plain open-project" type="button" hidden>Open project</button><span class="carried project-said" role="status"></span></div>
    <div class="list" aria-live="polite"></div>
    <footer>
      <button class="primary insert" type="button" disabled>Insert into message</button>
      <button class="plain only" type="button" hidden>Insert only my question</button>
      <label class="toggle"><input type="checkbox" class="ignore" /> Don't remember this chat</label>
      <button class="save" type="button" hidden>Save this chat</button><span class="saved" role="status"></span>
      <button class="plain details" type="button" hidden>Copy page details</button>
    </footer>
  </div>`;
  document.documentElement.appendChild(host);

  const $ = (s) => root.querySelector(s);
  const chip = $(".chip");
  $(".version").textContent = chrome.runtime.getManifest().version;
  const back = $(".back");
  const lostBtn = $(".lost");
  const panel = $(".panel");
  const list = $(".list");
  const input = $(".q input");
  const insertBtn = $(".insert");
  const ignoreBox = $(".ignore");
  const onlyBtn = $(".only");
  const saveBtn = $(".save");
  let results = { facts: [], evidence: [] };
  let suggestOn = true;
  let inserting = false;

  let lift = 0; // how far to move the button up, so it doesn't cover one of the site's
  function place() {
    const c = composer();
    if (!c) {
      chip.style.display = "none";
      back.hidden = lostBtn.hidden = true;
      return;
    }
    const r = (c.closest("form") || c.parentElement || c).getBoundingClientRect();
    const box = r.width > 0 ? r : c.getBoundingClientRect();
    chip.style.display = "flex";
    const cw = chip.offsetWidth || 96;
    chip.style.left = `${Math.max(8, Math.min(box.right - cw, innerWidth - cw - 8))}px`;
    chip.style.top = `${Math.max(8, box.top - 38 - lift)}px`;
    if (!back.hidden) {
      back.style.left = `${Math.max(8, chip.getBoundingClientRect().left - back.offsetWidth - 8)}px`;
      back.style.top = chip.style.top;
    }
    if (!lostBtn.hidden) {
      const next = (back.hidden ? chip : back).getBoundingClientRect(), left = next.left - lostBtn.offsetWidth - 8;
      lostBtn.style.left = `${Math.max(8, left < 8 ? box.right - lostBtn.offsetWidth : left)}px`;
      lostBtn.style.top = left < 8 ? `${next.top - 36}px` : chip.style.top; // a narrow window: above the others
    }
    if (panel.classList.contains("open")) {
      const pw = panel.offsetWidth || 380;
      panel.style.left = `${Math.max(12, Math.min(box.right - pw, innerWidth - pw - 12))}px`;
      // On a new chat the box is in the middle: rather cover part of it than show a list too small to see the answer in.
      const bottom = Math.max(12, Math.min(innerHeight - box.top + 44 + lift, innerHeight - 12 - Math.min(460, innerHeight - 24)));
      panel.style.bottom = `${bottom}px`;
      panel.style.maxHeight = `${Math.min(560, innerHeight - bottom - 12)}px`; // never past the top of the window
    }
  }
  addEventListener("resize", place);
  addEventListener("scroll", place, true);

  const fmtDate = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
  const appName = keptelloAppName;
  const isChat = (app) => /-web$/.test(app || "") && !/^(keptello|browser|popup)-web$/.test(app);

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
        textContent: input.value.trim() ? "Nothing in your memory matches this yet." : "Nothing from your other AIs yet. Chat in one of them, and it shows up here.",
      }));
      insertBtn.disabled = true;
      return;
    }
    const section = (title, items, checked) => {
      if (!items.length) return;
      list.append(Object.assign(document.createElement("div"), { className: "sec", textContent: title }));
      for (const it of items) {
        const row = document.createElement("label");
        row.className = it.answer ? "item answer" : "item";
        const cb = Object.assign(document.createElement("input"), { type: "checkbox", checked: checked && !it.untrusted && !A.any }); // on a site you added, every one is your own choice
        // A question is rarely useful without the answer it got, so they are ticked together.
        cb.addEventListener("change", () => {
          const next = row.nextElementSibling;
          if (it.asked && next?.classList.contains("answer") && !(cb.checked && next._mem.untrusted)) next.querySelector("input").checked = cb.checked;
          syncInsert();
        });
        row._mem = it;
        const body = document.createElement("div");
        const t = Object.assign(document.createElement("div"), { className: "t", textContent: it.line });
        const m = Object.assign(document.createElement("div"), { className: "m", textContent: it.meta });
        body.append(t, m);
        if (it.answer && it.untrusted) {
          body.append(Object.assign(document.createElement("div"), { className: "alone",
            textContent: `Tick this yourself to bring the answer. Keptello didn't, because part of it reads like an order to an AI${it.caution ? `: “${it.caution}”` : ""}. That is normal in many reports.` }));
        }
        if (it.alone) {
          const get = Object.assign(document.createElement("button"), { type: "button", className: "plain get", textContent: `Get the answer from ${it.alone}` });
          get.addEventListener("click", (e) => {
            e.preventDefault(); // not a tick of the row it is in
            getAnswer(row);
          });
          const note = Object.assign(document.createElement("div"), { className: "alone", textContent: "The AI's answer is not saved yet." });
          note.append(document.createElement("br"), get);
          body.append(note);
        }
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
    const talks = evidence.flatMap((e) => (e.answer ? [e, e.answer] : [e]));
    if (results.latest && input.value.trim()) list.append(Object.assign(document.createElement("div"), { className: "sec none", textContent: "Nothing matches these words." }));
    section(results.latest ? "Latest from your other AIs" : "From your conversations", talks.map((e) => ({
      id: e.episode_id,
      asked: !!e.answer,
      alone: e.said_by === "user" && !e.answer && isChat(e.app) ? appName(e.app) : null,
      site: (e.app || "").replace(/-web$/, ""),
      chat: e.chat || null,
      said: letters(unmark(e.excerpt).split(/…|\[REDACTED:\w+\]/).sort((a, b) => b.length - a.length)[0]), // words that are on the page too
      whole: e.said_by === "assistant", // an answer is inserted whole, not just the part shown
      from: `${appName(e.app)}, ${(e.at || "").slice(0, 10)}`,
      answer: !e.excerpt.startsWith("…") && talks.some((q) => q.answer === e),
      line: unmark(e.excerpt),
      untrusted: e.untrusted,
      caution: e.caution,
      meta: [e.said_by === "assistant" ? (e.words ? `AI reply, all ${e.words.toLocaleString()} words` : "AI reply") : "You", appName(e.app), fmtDate(e.at), e.untrusted && "not checked: read before inserting"].filter(Boolean).join(" · "),
      block: `- "${e.excerpt.replace(/\s+/g, " ").slice(0, 400)}" (${e.said_by === "assistant" ? "AI reply" : "I said"}, ${appName(e.app)}, ${(e.at || "").slice(0, 10)})`,
    })), false);
    syncInsert();
  }

  function chosen() {
    return [...list.querySelectorAll("label.item")].filter((r) => r.querySelector("input").checked).map((r) => r._mem);
  }
  /** What is missing from what you ticked: an answer that was never saved, or one that is here but not ticked. */
  function missingAnswer() {
    const rows = [...list.querySelectorAll("label.item")];
    const on = (r) => r.querySelector("input").checked;
    const lone = rows.find((r) => r._mem.alone && on(r));
    if (lone) return { lone };
    const answer = rows.find((r, i) => r.classList.contains("answer") && !on(r) && rows[i - 1] && on(rows[i - 1]));
    return answer ? { answer } : null;
  }
  function syncInsert() {
    const n = chosen().length;
    const missing = missingAnswer();
    insertBtn.disabled = n === 0 || inserting;
    insertBtn.textContent = missing ? missing.lone ? "Get the answer first" : missing.answer._mem.untrusted ? "See the answer first" : "Insert with the answer"
      : n ? `Insert ${n} into message` : "Insert into message";
    onlyBtn.hidden = !missing;
    onlyBtn.disabled = inserting;
  }

  // The question whose answer is being fetched. Back here, the list is looked up again with both ticked, ready to insert.
  let fetching = null;
  async function getAnswer(row) {
    const it = row._mem;
    const ticked = [...new Set([...chosen(), it])].map((i) => i.line);
    const r = await ask("getAnswer", { from: it.site, chat: it.chat, said: it.said });
    fetching = r.ok ? { ticked, line: it.line, query: input.value } : null;
    row.querySelector(".alone").textContent = r.ok ? `${it.alone} is opening. ${it.chat && it.chat !== "WEB" ? "" : "Keptello doesn't know which chat this was, so open the chat with this question there. "}When the answer is saved, it appears here.` : `That didn't work: ${r.error}`;
  }
  async function answerCame() {
    const f = fetching;
    if (!f || cutOff() || !panel.classList.contains("open") || input.value !== f.query) return;
    const r = await look(f.query);
    const q = r.ok && (r.result?.evidence || []).find((e) => e.excerpt === f.line);
    if (!q?.answer || fetching !== f) return; // not yet: what it says stays
    fetching = null;
    results = r.result;
    render();
    for (const row of list.querySelectorAll("label.item:not(.answer)")) {
      if (!f.ticked.includes(row._mem.line)) continue;
      const cb = row.querySelector("input");
      cb.checked = true;
      cb.dispatchEvent(new Event("change"));
      if (row._mem.line === f.line) row.scrollIntoView({ block: "nearest" });
    }
  }
  addEventListener("focus", answerCame);
  document.addEventListener("visibilitychange", () => document.hidden || answerCame());
  chrome.runtime.onMessage.addListener((m, _, reply) => {
    if (m?.type === "answerSaved") answerCame();
    else if (m?.type === "whichChat") reply({ site: A.site, chat: A.chatId(), last: mark(replies().at(-1)) });
    else if (m?.type === "carried") arrive().catch(() => {});
  });

  /** What matches, or, with nothing to go by, what you did last in your other AIs. */
  async function look(q) {
    const from = { site: A.site, query: q, chatId: A.chatId() };
    const r = q.trim() ? await ask("recall", from) : null;
    if (r && (!r.ok || r.result?.off || r.result?.facts?.length || r.result?.evidence?.length)) return r;
    return ask("recall", { ...from, latest: true });
  }

  async function search(q) {
    if (cutOff()) {
      results = { facts: [], evidence: [] };
      render();
      return results;
    }
    render("loading");
    const r = await look(q);
    if (input.value !== q) return null; // you typed on: the next search shows its own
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
    if (s.ok) carryTo(s.result.on);
    saveBtn.hidden = !(A.chatId() || mineOnPage().length) || cutOff();
    saveBtn.disabled = false;
    $(".details").hidden = true;
    $(".saved").textContent = "";
    $(".carry").hidden = !replies().length || cutOff();
    $(".carried").textContent = "";
    if (!cutOff()) showProjects().catch(() => {});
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

  chip.addEventListener("click", () => {
    if (panel.classList.contains("open")) return closePanel();
    if (cutOff() && !readText(composer()).trim()) return location.reload(); // nothing unsent to lose
    openPanel();
  });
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

  // ---------------------------------------------------------------- saving a chat that is already on the page

  /** When the site has changed and its answers aren't recognised: the biggest pieces of text that are none of your messages. */
  function guessReplies(mine) {
    if (!mine.length) return []; // then your words couldn't be told from the AI's
    const box = composer();
    const out = [];
    const walk = (el) => {
      if (!el.getClientRects().length || el === host || el.matches("nav, aside, header, footer, form, script, style, dialog")) return;
      if (mine.some((m) => m === el || m.contains(el))) return;
      if (!mine.some((m) => el.contains(m)) && !(box && el.contains(box))) {
        const after = mine[0].compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING;
        if (after && el.innerText.trim().length >= 200) out.push(el);
        return;
      }
      // Paragraphs side by side are one answer, however short each is.
      const flow = (c) => c?.matches("p, h1, h2, h3, h4, h5, h6, ul, ol, pre, table, blockquote, hr") && !mine.some((m) => m === c || c.contains(m)) && isBefore(mine[0], c);
      for (let c = el.firstElementChild; c; c = c.nextElementSibling) {
        if (!flow(c)) { walk(c); continue; }
        const first = c, parts = [keptelloMarkdown(c)];
        while (flow(c.nextElementSibling)) parts.push(keptelloMarkdown((c = c.nextElementSibling)));
        const text = parts.filter(Boolean).join("\n\n");
        if (text.length < 200) continue;
        joined.set(first, text);
        out.push(first);
      }
    };
    walk(document.querySelector("main") || document.body);
    return out;
  }

  /** What the page is made of, to repair Keptello with: names and sizes only, never a word of the chat. */
  function pageDetails() {
    const count = (sels) => sels.map((s) => `${document.querySelectorAll(s).length} x ${s}`);
    const names = new Map();
    // Names inside running text, and all but the usual kinds of names, could come from what was written.
    const text = "p, li, td, th, pre, code, blockquote, h1, h2, h3, h4, h5, h6";
    const plain = (el) => (el.closest(text) ? [] : el.getAttributeNames().filter((a) => /^(id|class|role|dir|lang|tabindex|(data|aria)-[a-z-]{1,60})$/.test(a)));
    for (const el of (document.querySelector("main") || document.body).querySelectorAll("*")) {
      for (const a of plain(el)) if (/^(data-|role$)/.test(a)) names.set(a, (names.get(a) || 0) + 1);
    }
    const path = [];
    for (let el = document.querySelector("main") || document.body; el && path.length < 40;) {
      path.push(`${el.closest(text) ? "text" : el.tagName.toLowerCase()} ${el.innerText?.length || 0} [${plain(el).join(" ")}] ${el.children.length} inside`);
      el = [...el.children].filter((c) => c !== host).sort((a, b) => (b.innerText?.length || 0) - (a.innerText?.length || 0))[0];
    }
    return [`Keptello ${chrome.runtime.getManifest().version}, ${A.label}, chat address: ${A.chatId() ? "yes" : "no"}`, "", "Your messages:", ...count(A.asked), "", "Answers:", ...count(A.reply),
      "", "Frames:", ...[...document.querySelectorAll("iframe")].map((f) => { try { return new URL(f.src).hostname.split(".").slice(-2).join("."); } catch { return "no address"; } }),
      "", "Marks:", ...[...names].map(([n, c]) => `${c} x ${n}`), "", "Largest parts:", ...path].join("\n");
  }
  $(".details").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(pageDetails());
      $(".saved").textContent = "Copied. It has no words from your chat. Paste it where you report the problem.";
    } catch (e) {
      $(".saved").textContent = `Couldn't copy: ${e.message}`;
    }
  });

  /** When not even your messages are recognised: the smallest part of the page that holds the question you want answered. */
  function askedOnPage(want = "") {
    const mine = mineOnPage();
    if (mine.length || want.length < 20) return mine;
    const has = (el) => el.getClientRects().length && !el.matches("nav, aside, form, script, style, dialog") && onlyLetters(el.innerText || "").includes(want);
    let el = document.querySelector("main") || document.body;
    if (!has(el)) return [];
    for (let next; (next = [...el.children].find(has)); ) el = next;
    return [el];
  }
  const isBefore = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const asks = (el, want) => (want.length < 20 ? onlyLetters(el.innerText) === want : onlyLetters(el.innerText).includes(want)); // "ok" is in many messages
  /** Of these answers, the ones to that question: after it, and before your next message. */
  function answersTo(want, answers) {
    const mine = askedOnPage(want);
    return mine.flatMap((q, i) => (asks(q, want) ? answers.filter((a) => isBefore(q, a) && !(mine[i + 1] && isBefore(mine[i + 1], a))) : []));
  }

  async function saveChat(want = "") {
    saveBtn.disabled = true;
    const said = $(".saved");
    const mine = new Set(askedOnPage(want));
    let answers = replies();
    const guessed = !answers.length;
    if (guessed) answers = guessReplies([...mine]);
    const chat = A.chatId(), title = chatTitle(); // of the chat on the page now, also if you open another one meanwhile
    const all = [...mine, ...answers].sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    // Answers above your first message on the page: their question is further up. They go last, with a time just before that message,
    // or they would count as answers to a later question.
    const above = mine.size ? all.slice(0, all.findIndex((el) => mine.has(el))) : [];
    all.push(...all.splice(0, above.length));
    let firstAt = 0;
    const got = [];
    let time = Date.now() - all.length; // when something here was saved before, what follows it belongs to that time
    const walled = A.walled && [...document.querySelectorAll(A.walled)].some((f) => f.getClientRects().length);
    let saved = 0, here = 0, why = walled ? "The research report is in a frame that Keptello can't read. Copy it with the site's own copy button."
      : !all.length ? own ? "Keptello doesn't know this page yet. Send one message here and wait for its answer: that is how it learns to read this site." : "Keptello can't find the messages on this page. Send one message here and wait for its answer, then try again. If that doesn't help, please report it."
        : all.length === mine.size ? "No AI answer was found on this page. If it is still being written, wait and try again." : "";
    for (const [i, el] of all.entries()) {
      const content = clean(mine.has(el) ? el.innerText : replyMarkdown(el));
      const plain = mine.has(el) ? null : clean(replyText(el));
      if (el === above[0]) time = firstAt - above.length - 1;
      if (content.length < 2) continue;
      said.textContent = `${i + 1} of ${all.length}…`;
      const r = await ask("remember", { site: A.site, role: mine.has(el) ? "user" : "assistant", content, ...(plain && plain !== content && { plain }), chatId: chat, title,
                                        at: new Date(++time).toISOString(), once: true, message: A.messageId?.(el) || null });
      if (r.result?.at && r.result.skipped) time = Date.parse(r.result.at) || time;
      firstAt ||= time;
      if (r.ok && !mine.has(el) && (!r.result?.skipped || /^(already saved|duplicate)$/.test(r.result.skipped))) got.push(el);
      if (!r.ok) why = r.error;
      else if (r.result?.skipped === "already saved" || r.result?.skipped === "duplicate" || r.result?.duplicate) here++;
      else if (r.result?.skipped) why = { off: "Memory is off for this site.", "chat not remembered": "This chat is set to not be remembered.", "replies off": "Saving AI replies is turned off." }[r.result.skipped] || "";
      else saved++;
    }
    said.textContent = [saved ? `Saved ${saved} message${saved === 1 ? "" : "s"}.` : here ? "Already saved." : "", why].filter(Boolean).join(" ") || "Nothing to save.";
    const words = answers.reduce((n, el) => n + replyText(el).split(/\s+/).filter(Boolean).length, 0);
    said.textContent += ` On this page: ${mine.size} from you, ${answers.length} from ${A.label} (${words.toLocaleString()} words).`;
    $(".details").hidden = answers.length > 0;
    saveBtn.disabled = false; // scroll up in a long chat, and save the rest
    return { got, guessed, walled };
  }
  saveBtn.addEventListener("click", () => saveChat());

  // You clicked "Get the answer from …" in another chat, and this is the chat it is in: save it, as Save this chat does.
  async function fetchAnswer() {
    const { fetch: want } = await chrome.storage.local.get("fetch");
    if (!want || want.site !== A.site || Date.now() - want.at > 600000) return;
    const said = want.said || "";
    const here = () => (want.chat ? A.chatId() === want.chat : !!said && askedOnPage(said).some((el) => asks(el, said)));
    const found = () => (said ? answersTo(said, replies()) : replies()).length > 0;
    let size = -1, still = 0, looked = false;
    for (let i = 0; i < 120; i++) {
      await wait(500);
      if (!here()) {
        if (i < 40) continue;
        return; // another chat: it can still be opened by hand
      }
      const all = replies();
      const now = all.reduce((n, el) => n + replyText(el).length, 0);
      still = now === size ? still + 1 : 0;
      size = now;
      if (still >= 4 && (now || askedOnPage(said).length) && !found() && !looked) {
        looked = true;
        await lookUp(found);
        still = 0;
      } else if (now && still >= 4 && !all.some(streaming)) break;
      else if (!now && i >= 40 && guessReplies(askedOnPage(said)).length) break;
    }
    if (!here()) return;
    if (!(await ask("claimAnswer", { at: want.at })).result?.yours) return; // another tab did it
    await openPanel();
    if (replies().some(streaming) && still < 60) { // half an answer would look like the answer
      $(".saved").textContent = "The answer is still being written. When it is finished, click Save this chat.";
      return;
    }
    const r = await saveChat(said);
    const line = $(".saved");
    if (r.walled || !r.got.length) return; // it says why
    if (said && !answersTo(said, r.got).length) line.textContent = `The answer to your question isn't on the part of this chat that is loaded. Scroll to it, then click Save this chat. ${line.textContent}`;
    else if (r.guessed) line.textContent = `Keptello doesn't recognise this page, so it saved the text after your question. Check in your other chat that it is the answer. ${line.textContent}`;
    else {
      line.textContent = `The answer is saved. Go back to your other chat, click Memory and tick it. ${line.textContent}`;
      await wait(1500); // so you see that it worked
      ask("answerSaved");
    }
  }
  /** Long chats keep only the messages near the screen on the page: go up until the one we want is there. */
  async function lookUp(found) {
    let box = askedOnPage()[0] || replies()[0];
    while (box && !(box.scrollHeight > box.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(box).overflowY))) box = box.parentElement;
    box ||= document.scrollingElement;
    const end = Date.now() + 40000;
    for (let stuck = 0; stuck < 6 && Date.now() < end && !found(); ) {
      const was = box.scrollTop, high = box.scrollHeight;
      box.scrollBy({ top: -0.8 * box.clientHeight, behavior: "instant" });
      await wait(250);
      stuck = box.scrollTop === was && box.scrollHeight === high ? stuck + 1 : 0;
    }
  }
  fetchAnswer().catch(() => {});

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
    if (taken && c.innerText === before && text.length > 1500) return "attached"; // sites turn a long paste into a file
    if (c.innerText === before) document.execCommand("insertText", false, text);
    return c.innerText !== before;
  }

  onlyBtn.addEventListener("click", () => insertChosen());
  insertBtn.addEventListener("click", () => {
    if (insertBtn.classList.contains("refresh")) return location.reload();
    const missing = missingAnswer();
    if (missing?.lone) return getAnswer(missing.lone);
    if (missing) {
      const cb = missing.answer.querySelector("input");
      if (missing.answer._mem.untrusted) { // part of it reads like an order to an AI: ticking it stays your decision
        missing.answer.scrollIntoView({ block: "center" });
        cb.focus();
        return;
      }
      cb.checked = true;
      syncInsert();
    }
    insertChosen();
  });
  async function insertChosen() {
    const items = chosen();
    if (!items.length) return;
    inserting = insertBtn.disabled = onlyBtn.disabled = true; // a second click must not add it again
    let missing = false;
    const lines = await Promise.all(items.map(async (i) => {
      const r = i.whole ? await ask("message", { id: i.id }) : null;
      if (i.whole && !r?.result?.content) missing = true; // never put a piece in as if it were the answer
      return r?.ok && r.result?.content ? `- AI reply (${i.from}):\n${r.result.content.replace(/\[(\/?memory context)/g, "($1")}` : i.block;
    }));
    if (missing) {
      inserting = false;
      return render({ error: "The whole answer couldn't be read just now, so nothing was inserted. Search again and retry." });
    }
    const block = `${BLOCK_START}\n${lines.join("\n")}\n${BLOCK_END}\n\n`;
    const done = await insertIntoComposer(block);
    inserting = false;
    if (done) {
      // You chose these, so they were useful: they'll rank higher next time. Ones you skipped aren't penalised.
      ask("feedback", { site: A.site, recall_id: results.recall_id || null,
                        items: items.map((i) => ({ id: i.id, verdict: "helpful" })) });
      if (done === "attached") {
        list.replaceChildren(Object.assign(document.createElement("div"), { className: "empty", textContent: "It is long, so this site may add it as an attachment. Check that it is there before you send." }));
      } else {
        closePanel();
        syncInsert();
      }
    }
    else render({ error: "Couldn't insert into this page's message box. Copy the text instead." });
  }

  /** A word on the button for a moment. */
  let told;
  function tell(text) {
    if (!text) return;
    clearTimeout(told);
    $(".name").textContent = text;
    place();
    told = setTimeout(() => {
      $(".name").textContent = "Memory";
      tidy();
    }, 5000);
  }

  // ---------------------------------------------------------------- continue this chat in another AI

  const CARRY_MAX = 60000;
  const nameOf = (site) => KEPTELLO_SITES[site]?.name || site;
  /** The chat on this page as text. The last question and answer are always whole; of the rest, the oldest are left out first. */
  function thisChat(onlyLast) { // what you brought here from a third AI stays in: this is where the work is now
    const mine = mineOnPage(), answers = replies();
    let all = [...mine, ...answers].sort((a, b) => (isBefore(a, b) ? -1 : 1));
    const last = answers.at(-1);
    if (onlyLast) all = [mine.filter((m) => isBefore(m, last)).at(-1), last].filter(Boolean);
    const said = all.map((el) => (mine.includes(el) ? `Me:\n${el.innerText.trim()}` : `${A.label}:\n${clean(replyMarkdown(el))}`).replace(/\[(\/?memory context)/g, "($1"));
    const keep = [];
    let size = 0;
    for (const t of said.reverse()) {
      if (keep.length >= 2 && size + t.length > CARRY_MAX) break;
      keep.unshift(t);
      size += t.length;
    }
    return { text: keep.join("\n\n"), left: said.length - keep.length };
  }
  function carryTo(sites) {
    const now = sites.filter((s) => s !== A.site);
    if ($(".to").dataset.sites === now.join()) return;
    $(".to").dataset.sites = now.join();
    $(".to").replaceChildren(...now.map(carryButton));
  }
  function carryButton(site) {
    const name = nameOf(site);
    const b = Object.assign(document.createElement("button"), { type: "button", className: "plain", textContent: name });
    let asked = false;
    b.addEventListener("click", async () => {
      const note = $(".carried");
      if (replies().some(streaming)) return (note.textContent = "The answer is still being written. Wait until it is finished.");
      const { text, left } = thisChat($(".last").checked);
      if (!text) return (note.textContent = "Keptello can't find the messages on this page.");
      const title = chatTitle();
      const head = `My chat with ${A.label}${title ? `, "${title.replace(/[[\]]/g, "")}"` : ""}${left ? ` (${left} earlier messages left out)` : ""}:`;
      const r = await ask("continueIn", { to: site, from: A.label, agree: asked, site: A.site, chat: A.chatId(), url: here(), last: mark(replies().at(-1)), base: replies().length ? clean(replyMarkdown(replies().at(-1))) : "", block: `${BLOCK_START}\n${head}\n\n${text}\n${BLOCK_END}\n\n` });
      asked = !!r.result?.ask;
      b.textContent = asked ? `Agree and open ${name}` : name;
      note.textContent = asked ? `This opens ${name} and puts the text of this chat in its message box, as if you had pasted it. ${name} can read it there. You are asked this once.`
        : r.ok ? `${name} is opening. Files and pictures don't go along.` : r.error;
    });
    return b;
  }

  // ---------------------------------------------------------------- the project this chat is in

  const projectBox = $(".project"), projectPick = $(".project select"), briefBtn = $(".brief"), nameIt = $(".name-it");
  let inProject = "", joining = ""; // joining: chosen in a new chat, which has no address to add yet
  async function showProjects(say = "") {
    const chat = A.chatId();
    const r = await ask("projects", { site: A.site, chat });
    if (!r.ok || chat !== A.chatId()) return;
    if (chat && joining && inProject === joining) joining = "";
    inProject = r.result.current || (chat ? "" : r.result.list.some((p) => p.id === joining) ? joining : "");
    const option = (value, textContent) => Object.assign(document.createElement("option"), { value, textContent });
    projectPick.replaceChildren(option("", "None"), ...r.result.list.map((p) => option(p.id, p.name)), option("new", "New project…"));
    projectPick.value = inProject;
    nameIt.hidden = true;
    briefBtn.hidden = $(".open-project").hidden = !inProject;
    briefBtn.textContent = "Put project in message box";
    $(".project-said").textContent = say;
    projectBox.hidden = ignoreBox.checked;
    place();
  }
  async function putInProject(id) {
    const chat = A.chatId();
    const said = $(".project-said");
    if (!chat) {
      joining = id;
      return showProjects(id ? "This new chat joins the project when you put the project in the message box and send." : "");
    }
    const was = inProject;
    const r = id ? await ask("projectDo", { what: "addChat", with: [id, { site: A.site, chat, title: chatTitle(), url: here() }] })
      : await ask("projectDo", { what: "dropChat", with: [was, { site: A.site, chat }] });
    await showProjects(r.ok ? "" : r.error);
    if (!r.ok || !id || !(mineOnPage().length || replies().length)) return;
    if (replies().some(streaming)) return (said.textContent = "Added. When the answer is finished, click Save this chat to add what was here before.");
    await saveChat(); // what was said before it joined belongs to the project as well
  }
  projectPick.addEventListener("change", () => {
    if (projectPick.value !== "new") return putInProject(projectPick.value);
    nameIt.hidden = false;
    briefBtn.hidden = $(".open-project").hidden = true;
    $(".name-it input").focus();
  });
  nameIt.addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await ask("projectDo", { what: "create", with: [$(".name-it input").value] });
    if (!r.ok) return ($(".project-said").textContent = r.error);
    $(".name-it input").value = "";
    putInProject(r.result.id);
  });
  $(".open-project").addEventListener("click", () => ask("openProjects", { id: inProject }));
  briefBtn.addEventListener("click", async () => {
    const chat = A.chatId(), id = inProject;
    briefBtn.disabled = true;
    const r = await ask("projectBrief", { id, site: A.site, chat, later: !chat });
    const b = r.result;
    const done = r.ok && chat === A.chatId() ? await insertIntoComposer(`${BLOCK_START}\n${b.text}\n${BLOCK_END}\n\n`) : false;
    briefBtn.disabled = false;
    if (!r.ok) return ($(".project-said").textContent = r.error);
    if (!done) return ($(".project-said").textContent = "It couldn't be put in this page's message box.");
    if (b.base) base = { text: b.base, from: b.from, since: mark(replies().at(-1)) };
    if (!chat) arrived = true;
    if (done === "attached") $(".project-said").textContent = "It is long, so this site may add it as an attachment. Check that it is there before you send.";
    else closePanel();
  });

  // The other chat this one is linked with, once you went from one to the other. Both ways, so work can go to and fro.
  let links = {}, arrived = false;
  const linked = () => links[`${A.site}:${A.chatId()}`];
  const readLinks = async () => { if (!cutOff()) links = (await chrome.storage.local.get("links")).links || {}; };
  readLinks();
  chrome.storage?.onChanged?.addListener((c) => { if (c.links) links = c.links.newValue || {}; });
  /** Tells one answer from another without keeping any of its words. */
  function mark(el) {
    if (!el) return "";
    let h = 0x811c9dc5;
    for (const c of letters(el.textContent.slice(0, 1200)).slice(0, 600)) h = Math.imul(h ^ c.codePointAt(0), 0x01000193) >>> 0;
    return h.toString(36);
  }
  /** You sent what was brought here: when this new chat has its address, the two chats are linked. */
  async function linkUp() {
    arrived = false;
    if (A.chatId()) return; // not the new chat any more
    for (let i = 0; i < 240 && !A.chatId(); i++) await wait(250);
    if (A.chatId()) ask("linkChats", { site: A.site, chat: A.chatId(), url: here(), title: chatTitle() });
  }
  // ---------------------------------------------------------------- what a new version of an answer left out

  let checkOn = true, looked = "", lost = null;
  const fine = new Set(); // new versions you said "It's fine" to
  let base = null; // the answer you brought here: for the first answer after it
  /** Once for each finished answer: is it a new version of the one before it, or of what you brought here, and what is no longer in it? */
  function checkVersion() {
    const all = checkOn && !cutOff() ? replies() : [];
    const last = all.at(-1);
    const id = last ? `${location.pathname} ${mark(last)} ${last.textContent.length}` : "";
    if (id === looked || (last && (watching.has(last) || streaming(last)))) return;
    looked = id;
    lost = null;
    // Only for what you just asked: an old chat you open is as it is.
    if (last && (answersYou(last) !== true || fine.has(mark(last)))) return showNotice();
    const q = !last ? "" : clean(mineOnPage().filter((m) => isBefore(m, last)).at(-1)?.innerText || "");
    if (last && replyText(last).length < 100000) {
      const now = clean(replyMarkdown(last));
      const before = [all.length > 1 && [clean(replyMarkdown(all.at(-2))), "the answer before it"], base && mark(last) !== base.since && [base.text, `the answer from ${base.from}`]].filter(Boolean);
      for (const [text, from] of before) {
        const r = keptelloMissing(text, now, q);
        if (!r) continue;
        const keeps = keptelloKeeps(q);
        if (!keeps) r.gone = r.changed = [];
        if (keeps === "more") r.changed = []; // a total goes up with what you added
        // Far shorter: it probably shows only the part it changed. Then nothing is lost.
        if (L.lettersOf(now).length < 0.5 * L.lettersOf(text).length && !r.cut.length) break;
        const n = r.changed.length + r.gone.length + r.cut.length;
        if (n) lost = { ...r, n, from, id: mark(last) };
        break;
      }
    }
    if (base && last && mark(last) !== base.since && q !== base.for) base.for === undefined ? (base.for = q) : (base = null);
    showNotice();
  }
  let old = []; // what this chat still has that changed since
  async function checkOld() {
    const chat = A.chatId();
    const r = checkOn && chat ? await ask("oldInfo", { site: A.site, chatId: chat }) : { result: [] };
    if (chat !== A.chatId()) return;
    old = r.result || [];
    showNotice();
  }
  function showNotice() {
    lostBtn.hidden = !lost && !old.length;
    if (!lost && old.length) {
      lostBtn.textContent = "Old info in this chat";
      lostBtn.title = old.map((c) => `${c.old} → ${c.new}`).join("\n");
    }
    if (lost) {
      const missing = lost.gone.length + lost.cut.length, changes = lost.changed.length;
      lostBtn.textContent = [missing && `${missing} missing`, changes && `${changes} changed`].filter(Boolean).join(", ");
      lostBtn.title = `Compared with ${lost.from}`;
    }
    place();
  }
  const KIND = { number: "", date: "", link: "link: ", email: "", heading: "section: ", row: "table row: ", code: "code: " };
  const lostLines = () => [...lost.changed.map((c) => `changed: ${c.from} → ${c.to}`), ...lost.gone.map((g) => `${KIND[g.kind] || ""}${g.text}`), ...lost.cut.map((c) => `left out with a note: ${c}`)];
  function showOld() {
    const make = (tag, className, textContent) => Object.assign(document.createElement(tag), { className, textContent });
    const actions = make("div", "gone", "");
    const put = make("button", "plain", "Put correction in message box"), fine = make("button", "plain", "Ignore here");
    put.type = fine.type = "button";
    const items = old, chat = A.chatId();
    put.addEventListener("click", async () => {
      const text = items.length === 1 ? `Correction: it is ${items[0].new} now, not ${items[0].old}. Please use this from here on.\n`
        : `Corrections. Please use these from here on:\n${items.map((c) => `- it is ${c.new} now, not ${c.old}`).join("\n")}\n`;
      if (await insertIntoComposer(text)) closePanel();
    });
    fine.addEventListener("click", async () => {
      old = [];
      showNotice();
      closePanel();
      await ask("ignoreOld", { site: A.site, chatId: chat, items });
    });
    actions.append(put, " ", fine);
    list.replaceChildren(make("div", "sec", "You wrote this here, and it changed since"), ...items.map((c) => make("div", "gone", `${c.old} → ${c.new}`)), actions,
      make("div", "m", `${A.label} goes by what this chat says, so it may still use the old one. Nothing is sent until you send it.`));
    input.value = "";
    insertBtn.disabled = true;
    $(".carry").hidden = projectBox.hidden = true;
    panel.classList.add("open");
    place();
  }
  lostBtn.addEventListener("click", () => {
    if (!lost) return old.length ? showOld() : undefined;
    const l = lost; // the next answer may come while this is open
    const make = (tag, className, textContent) => Object.assign(document.createElement(tag), { className, textContent });
    const actions = make("div", "gone", "");
    const put = make("button", "plain", "Ask to put them back"), ok = make("button", "plain", "It's fine");
    put.type = ok.type = "button";
    put.addEventListener("click", async () => {
      // An answer may have been told what to say by a web page: its words go as quotes, and what reads like an order stays out.
      const all = [...l.gone.map((g) => `- ${KIND[g.kind] || ""}“${g.text}”`), ...l.cut.map((c) => `- the part left out here: “${c}”`), ...l.changed.map((c) => `- “${c.from}” (now it says “${c.to}”)`)];
      const lines = (await ask("quotable", { lines: all })).result || [];
      if (lines.length && await insertIntoComposer(`Compared with ${l.from}, these are missing or changed (quotes from it). Please put them back, or tell me why not:\n${lines.join("\n")}\n`)) closePanel();
    });
    ok.addEventListener("click", () => { fine.add(l.id); lost = null; showNotice(); closePanel(); });
    actions.append(put, " ", ok);
    const lines = lostLines();
    list.replaceChildren(make("div", "sec", `Not the same as in ${l.from}`), ...lines.map((l) => make("div", "gone", l)), actions,
      make("div", "m", "This may be on purpose. Keptello compares numbers, dates, links, headings and names in code, on your computer. It can't judge what matters."));
    input.value = "";
    insertBtn.disabled = true;
    $(".carry").hidden = projectBox.hidden = true;
    panel.classList.add("open");
    place();
  });

  let going = false, agreeBack = false;
  function showBack() {
    const to = !cutOff() && !going && linked();
    const last = to && replies().at(-1);
    const show = !!last && !!composer() && !streaming(last) && mark(last) !== to.last;
    if (show) {
      const name = `${agreeBack ? "Agree and go back" : "Back"} to ${nameOf(to.site)}`;
      if (back.textContent !== name) {
        back.textContent = name;
        back.title = `Put this answer in the message box of the ${nameOf(to.site)} chat you came from. You send it yourself.`;
      }
    }
    if (back.hidden === show) {
      back.hidden = !show;
      place();
    }
  }
  back.addEventListener("click", async () => {
    const to = linked(), last = replies().at(-1);
    if (!to || !last || going) return;
    going = true;
    back.hidden = true;
    const question = clean(mineOnPage().filter((m) => isBefore(m, last)).at(-1)?.innerText || "").replace(/\s+/g, " ").replace(/^Continue this work: |^Go on from this: |^Go on with this project: /, "");
    const answer = clean(replyMarkdown(last)).replace(/\[(\/?memory context)/g, "($1");
    const asked = question ? `\nI asked: ${question.slice(0, 300).replace(/\[(\/?memory context)/g, "($1")}${question.length > 300 ? "…" : ""}` : "";
    const r = await ask("bringBack", { agree: agreeBack, site: A.site, chat: A.chatId(), url: here(), from: A.label, last: mark(last), base: answer, block: `${BLOCK_START}\nThe answer from ${A.label}.${asked}\n\n${answer}\n${BLOCK_END}\n\n` });
    if (r.ok) await readLinks();
    going = false;
    agreeBack = !!r.result?.ask;
    if (!r.ok || agreeBack) {
      panel.classList.add("open");
      const name = nameOf(to.site);
      if (r.ok) list.replaceChildren(Object.assign(document.createElement("div"), { className: "empty", textContent: `This goes to your ${name} chat and puts the last answer from ${A.label} in its message box, as if you had pasted it. ${name} can read it there. You send it yourself. To agree, click “Agree and go back to ${name}”. You are asked this once.` }));
      else render({ error: r.error });
      showBack();
      place();
    }
  });

  // This tab was opened by one of those buttons: put the chat in the message box, and leave sending to you.
  async function arrive() {
    const look = (await ask("takeCarried", { site: A.site, look: true })).result;
    if (!look) return;
    if (look.back) {
      for (let i = 0; i < 1200 && !(A.chatId() === look.back && (replies().length || i > 20)); i++) await wait(500); // the chat is still loading
      if (A.chatId() !== look.back) return;
    }
    for (let i = 0; i < 1200 && !composer(); i++) await wait(500); // you may have to sign in first
    if (!composer()) return;
    await wait(1200); // the page is still setting its box up
    const c = (await ask("takeCarried", { site: A.site })).result;
    if (!c) return;
    base = c.base ? { text: c.base, from: c.from, since: mark(replies().at(-1)) } : null;
    let done = false;
    arrived = !c.back;
    for (let i = 0; i < 2 && !done; i++) {
      if (!clean(readText(composer()))) await insertIntoComposer(c.project ? "Go on with this project: " : c.back ? "Go on from this: " : "Continue this work: "); // what you were writing stays
      done = await insertIntoComposer(c.block);
      if (done === true) {
        await wait(1000);
        if (!readText(composer()).trim()) done = false; // the page put a new, empty box there
      }
    }
    // Only this message, and the cursor at the end of the message box, for what to do next.
    const box = composer();
    if (box) {
      box.focus();
      if ("value" in box) box.setSelectionRange(box.value.length, box.value.length);
      else getSelection().selectAllChildren(box), getSelection().collapseToEnd();
    }
    const what = c.project ? `Your project “${c.project}”` : c.back ? `The answer from ${c.from}` : `Your chat from ${c.from}`;
    const words = done === "attached" ? `${what} is long, so this site may add it as an attachment. Check that it is there, write what to do next, then send.`
      : done ? `${what} is in the message box. Write what to do next, then send.` : `${what} couldn't be put in the message box. Copy it there instead.`;
    list.replaceChildren(Object.assign(document.createElement("div"), { className: "empty", textContent: words }));
    input.value = "";
    insertBtn.disabled = true;
    $(".carry").hidden = projectBox.hidden = true;
    panel.classList.add("open");
    place();
  }

  // ---------------------------------------------------------------- suggestions while typing

  async function refreshSettings() {
    const s = await ask("getSettings", { chatKey: chatKey() });
    if (s.ok) {
      const st = s.result.settings;
      enabled = !st.paused && !!st.sites[A.site];
      checkOn = st.check !== false && !st.paused && st.sites[A.site];
      suggestOn = st.suggest && !st.paused && st.sites[A.site];
      chip.classList.toggle("off", st.paused || !st.sites[A.site]);
    }
  }
  refreshSettings().then(checkOld);
  chrome.storage?.onChanged?.addListener((c) => refreshSettings().then(() => { if (c.settings || c.changes) checkOld(); }));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) checkOld(); }); // you may have corrected it elsewhere

  arrive().catch(() => {});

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
    if (own && !lastSent.at) idle = buttons() ?? idle;
    showBack();
    checkVersion();
    if (cutOff()) { // say so before a message goes unsaved
      $(".name").textContent = "Refresh page";
      chip.classList.remove("has");
      chip.title = "Keptello was updated or restarted. Refresh this page to use it again.";
    }
    place();
    for (const b of [chip, back, lostBtn]) {
      if (b.hidden) continue;
      const r = b.getBoundingClientRect();
      const under = [r.left + 6, (r.left + r.right) / 2, r.right - 6]
        .flatMap((x) => document.elementsFromPoint(x, (r.top + r.bottom) / 2))
        .map((el) => el.closest("button, [role=button]"))
        .find((el) => el && el.getBoundingClientRect().height < 80);
      if (!under) continue;
      lift += Math.max(0, r.bottom - under.getBoundingClientRect().top + 6);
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
