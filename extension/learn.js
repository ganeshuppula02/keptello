// Finds its way on an AI site it has never seen, and on one that has changed: you send a message, so it knows your words. Where they
// turn up on the page is your message, and the new text that grows after it is the answer. From these two it works out which marks
// (names of tags, attributes and classes) tell your messages from the AI's, and keeps those marks, never any words.
"use strict";

globalThis.keptelloLearn = (() => {
  const SKIP = "nav, aside, form, script, style, noscript, dialog, header, footer, [contenteditable='true'], textarea, button, select, keptello-ui";
  const lettersOf = (t) => (String(t).toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).join("");
  const seen = (el) => el.getClientRects().length > 0;

  /** The message box of an unknown site: the one lowest on the page. Not simply the one you are in: that may be a note, a search or an edit. */
  function composer() {
    const ok = (el) => {
      if (!el?.matches?.("textarea, [contenteditable='true'], [contenteditable=''], [contenteditable='plaintext-only']") || el.readOnly || el.disabled) return false;
      // An empty editor can be as narrow as its cursor: then what holds it counts.
      return seen(el) && [el, el.parentElement, el.parentElement?.parentElement].some((x) => x?.getBoundingClientRect().width >= 180);
    };
    return [...document.querySelectorAll("textarea, [contenteditable]")].filter(ok)
      .sort((a, b) => b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom)[0] || null;
  }

  /** The buttons that belong to the message box: the nearest part around it that has any. */
  function around(box) {
    let el = box?.parentElement;
    for (let i = 0; el && el !== document.body && i < 7; i++, el = el.parentElement) if (el.querySelector("button, [role='button'], input[type='submit']")) return el;
    return null;
  }

  /** The smallest parts of the page with these words, not counting the message box, menus and lists of chats. */
  function having(want, box) {
    const out = [];
    const walk = (el) => {
      if (el.matches(SKIP) || el === box || !lettersOf(el.textContent).includes(want)) return false;
      let deeper = false;
      for (const c of el.children) deeper = walk(c) || deeper;
      if (!deeper && seen(el)) out.push(el);
      return deeper || seen(el);
    };
    walk(document.body);
    return out;
  }
  /** Your message with these words: the closest match, and of several the last. before: where they were already, for you may ask the same twice. */
  function yours(want, box, before = [], old = null) {
    const out = having(want, box).filter((el) => !before.includes(el));
    const extra = (el) => lettersOf(el.textContent).length - want.length;
    const least = Math.min(...out.map(extra));
    const close = out.filter((el) => extra(el) <= least + 2);
    if (close.length < 2) return close[0] || null;
    // A new chat's title in a list has your words too. What comes after it is the whole chat, with your message in it, or nothing at all.
    const after = new Map(close.map((el) => [el, answer(el, box, old)]));
    const fit = close.filter((el) => !close.some((x) => x !== el && after.get(el)?.contains(x)));
    return fit.filter((el) => after.get(el)).at(-1) || fit.at(-1) || close.at(-1);
  }

  /** Its words, without those on buttons. */
  function words(el) {
    if (el.matches(SKIP) || !seen(el)) return 0;
    let n = lettersOf(el.textContent).length;
    for (const b of el.querySelectorAll("button, [role='button'], script, style, svg")) if (!b.parentElement.closest("button, [role='button']")) n -= lettersOf(b.textContent).length;
    return n;
  }

  /** The answer to a message of yours: the largest new part after it, at the nearest level that has one. old: what was there before you sent it. */
  function answer(mine, box, old, least = 20) {
    for (let n = mine; n && n !== document.body; n = n.parentElement) {
      let best = null, most = least - 1;
      for (let s = n.nextElementSibling; s; s = s.nextElementSibling) {
        if (s.contains(box) || s.matches(SKIP) || (old?.has(s) && ![...s.querySelectorAll("*")].some((x) => !old.has(x) && words(x) >= least))) continue;
        const w = words(s);
        if (w > most) [best, most] = [s, w];
      }
      if (!best) continue;
      // Down to the part that has the words, past wrappers and rows of buttons.
      for (let next; (next = [...best.children].find((c) => words(c) >= 0.9 * most && !c.matches("p, li, table, pre, code"))); ) best = next;
      return best;
    }
    return null;
  }

  const NAME = /^[a-z][a-z0-9_/-]{1,50}$/i;
  const LAYOUT = /^(block|flex|grid|inline|hidden|relative|absolute|group|container|visible|(w|h|p|m|gap|min|max|text|bg|items|justify|self|rounded|border|overflow|whitespace|break|font|leading|space|shrink|grow|size|flex|z|top|end)-|[pm][xytblrse]-)/;
  const TELLS = /user|human|query|question|prompt|sent|self|assistant|\bai\b|bot|answer|response|model|reply|markdown|prose|message|received/i;
  const KIND = /^(?:[-_/]?(?:user|human|query|question|prompt|assistant|ai|bot|answer|response|model|reply|markdown|prose|message|chat|text|content|bubble|turn))+$/i;
  /** The marks an element has, the most telling first. Values that could be words of yours, or numbers, are left out. */
  function marks(el) {
    const out = [];
    const tag = el.tagName.toLowerCase();
    if (tag.includes("-")) out.push([3, tag]);
    for (const { name, value } of el.attributes) {
      if (/^data-(state|theme|index|key|id|slot-id|radix)/.test(name)) continue;
      if (!KIND.test(value) && lettersOf(value) && lettersOf(el.textContent).includes(lettersOf(value))) continue; // a word of yours, or of the answer
      if (/^data-/.test(name) || name === "role") {
        if (NAME.test(value) && value.length <= 40 && !/\d{3}/.test(value)) out.push([TELLS.test(value) ? 5 : 2, `[${name}="${value}"]`]);
        else if (/^data-/.test(name) && !/\d/.test(name) && TELLS.test(name)) out.push([3, `[${name}]`]);
      }
    }
    for (const c of el.classList) if (NAME.test(c)) out.push([LAYOUT.test(c) && !c.includes("/") ? 0 : TELLS.test(c) ? 3 : /\d{2}|_[a-z0-9]{4,}$|^css-|^sc-/i.test(c) ? 0 : 1, `.${CSS.escape(c)}`]);
    return out;
  }

  /** The selectors that find el (or a wrapper of it below the part it shares with other, or the larger part of what is in it) and never
      touch other: [points, selector, how many there are]. */
  function selectors(el, other) {
    const found = [];
    const chain = [];
    for (let n = el; n && !n.contains(other); n = n.parentElement) chain.push(n);
    // An answer may stand next to the thoughts before it: then the part that is only the answer is better.
    for (let n = el, next, i = 0; i < 6 && (next = [...n.children].find((c) => words(c) >= 0.5 * words(n) && !c.matches("p, li, ul, ol, table, pre, code"))); i++) chain.push((n = next));
    const add = (points, s) => {
      const all = [...document.querySelectorAll(s)].filter(seen);
      if (all.some((x) => chain.includes(x)) && !all.some((x) => x === other || x.contains(other) || other.contains(x))) found.push([points, s, all.length]);
    };
    chain.forEach((part, up) => {
      const m = marks(part), before = found.length;
      for (const [points, s] of m) add(points * 10 - up, s);
      if (found.length === before) for (const [a, s] of m) for (const [b, t] of m) if (s < t && s.startsWith(".") && t.startsWith(".")) add((a + b) * 3 - up - 5, s + t);
    });
    if (!found.length) { // nothing of its own: by what is around it
      chain.forEach((part, up) => {
        for (const p of chain) if (p !== part && p.contains(part)) for (const [, s] of marks(p)) for (const [, t] of marks(part)) add(-up, `${s} ${t}`);
      });
    }
    return found.sort((a, b) => b[0] - a[0]).slice(0, 40);
  }

  const balanced = (a, b) => Math.abs(a - b) <= 1 + 0.3 * Math.max(a, b);
  /** The marks of a question and its answer. A chat has about as many of the one as of the other, so they are chosen together.
      known: the mark of one of them, when it is known already. */
  function pair(mine, answer, known = {}) {
    const as = (s) => [[0, s, [...document.querySelectorAll(s)].filter(seen).length]];
    let best = null;
    for (const [p, asked, n] of known.asked ? as(known.asked) : selectors(mine, answer)) {
      for (const [r, reply, m] of known.reply ? as(known.reply) : selectors(answer, mine)) {
        const points = p + r + 5 * Math.min(n, m, 4) - 40 * Math.min(1, Math.abs(n - m) / Math.max(n, m, 1));
        if (balanced(n, m) && (!best || points > best.points)) best = { points, asked, reply };
      }
    }
    return best && { asked: best.asked, reply: best.reply };
  }

  /** The mark of the answer's text in the part that a selector finds, which may have notes and sources around it. */
  function inside(el, by) {
    const whole = el.closest(by);
    if (!whole || whole === el) return null;
    for (const [, s] of marks(el).sort((a, b) => b[0] - a[0])) if (whole.querySelectorAll(s).length === 1) return s;
    return null;
  }

  /** The ID of the chat in the address, and what stands before it. Only what looks like an ID, not a word such as "new". */
  function chatAt(loc = location) {
    const parts = loc.pathname.split("/");
    for (let i = parts.length - 1; i > 0; i--) if (/^(?=.*\d)[\w-]{8,100}$/.test(parts[i])) return { id: parts[i], before: parts.slice(0, i).join("/") + "/" };
    return null;
  }

  return { composer, around, having, yours, answer, pair, balanced, inside, words, lettersOf, chatAt };
})();
