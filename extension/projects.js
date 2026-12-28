// Projects: chats from all your AIs about one piece of work. A project is a small list, kept in this browser's own storage:
// its name, which chats belong to it, and what you decided. The chats themselves stay where your memory is.
"use strict";

const PROJECTS_MAX = 50, CHATS_MAX = 30, NOTES_MAX = 50;
const LATEST_WORDS = 40; // a shorter answer ("Done!") isn't a version of the work
const LATEST_MAX = 40000;

/** What you wrote that sounds like a decision. Only offered: it counts once you say so. English. */
const DECIDED = new RegExp("^(?:(?:ok|okay|yes|great|perfect|good|so|and|also|then)[,.! ]+)*(?:"
  + "let['’]?s (?:go with|use|keep|call it|stick with|do) \\S"
  + "|(?:we|i)(?:['’]ll| will| are going to|['’]re going to| am going to|['’]m going to) (?:go with|use|keep|call it|stick with) \\S"
  + "|(?:we|i)(?:['’]ve| have)? (?:decided|chose|finali[sz]ed|settled|agreed) \\S"
  + "|(?:final|decision|decided)\\s*:\\s*\\S"
  + "|(?:the|our|my) (?:final |new )?(?:name|title|price|budget|deadline|launch|launch date|date|venue|colou?rs?|length|language|audience|slogan|logo|domain) (?:is|will be|should be) (?!too\\b|not (?:good|right)|wrong\\b)\\S"
  + ")", "i");
function decisionsIn(text) {
  return text.split(/\n+|(?<=[.!])\s+/).map((s) => s.trim()).filter((s) => s.length >= 8 && s.length <= 160 && !s.includes("?") && DECIDED.test(s)).map((s) => s.replace(/[.,;]+$/, ""));
}
/** "Launch on 12 March" is now "Launch on 20 April": what it was and what it is, without the words that stayed. */
function whatChanged(before, after) {
  const a = before.split(/\s+/), b = after.split(/\s+/);
  let i = 0, j = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  while (j < a.length - i && j < b.length - i && a.at(-1 - j) === b.at(-1 - j)) j++;
  const cut = (w) => w.slice(i, w.length - j).join(" ").replace(/^[^\p{L}\p{N}\p{Sc}]+|[^\p{L}\p{N}%]+$/gu, "");
  return { old: cut(a), new: cut(b) };
}

const chatKeyOf = (c) => `${c.site}:${c.chat}`;
const oneLine = (v, max) => String(v || "").replace(/\s+/g, " ").trim().slice(0, max);
/** Your own words for a project. Never a password: they go into messages later. */
function ownWords(v, max, what) {
  const t = oneLine(v, max);
  if (!t) throw new Error(`Write ${what}.`);
  if (redact(t) !== t) throw new Error("This looks like a password or a key. Keptello doesn't keep those.");
  return t;
}

const Projects = (() => {
  let turn = Promise.resolve();
  const all = async () => (await chrome.storage.local.get("projects")).projects || [];
  /** One change at a time, so none undoes another. */
  function change(work) {
    const run = turn.then(async () => {
      const list = await all();
      const out = await work(list);
      await chrome.storage.local.set({ projects: list });
      return out;
    });
    turn = run.catch(() => {});
    return run;
  }
  const pick = (list, id) => {
    const p = list.find((x) => x.id === id);
    if (!p) throw new Error("That project isn't there any more.");
    return p;
  };
  const edit = (id, work) => change(async (list) => {
    const p = pick(list, id);
    const out = await work(p, list);
    p.at = new Date().toISOString();
    return out ?? {};
  });
  const of = (list, c) => list.find((p) => p.chats.some((x) => chatKeyOf(x) === chatKeyOf(c)));
  function put(list, p, c) { // a chat is in one project at a time
    const from = of(list, c);
    if (from === p) return;
    if (p.chats.length >= CHATS_MAX) throw new Error(`A project holds up to ${CHATS_MAX} chats.`);
    if (from) from.chats = from.chats.filter((x) => chatKeyOf(x) !== chatKeyOf(c));
    p.chats.push(c);
  }
  const clean = (c) => {
    if (!/^[\w.:-]{1,100}$/.test(c?.site || "") || typeof c.chat !== "string" || !/^[\w-]{1,100}$/.test(c.chat)) throw new Error("This chat has no address yet. Send a message first.");
    return { site: c.site, chat: c.chat, url: c.url || null, title: redact(oneLine(c.title, 200)) || null };
  };

  return {
    all, edit, of,
    create: (name) => change((list) => {
      if (list.length >= PROJECTS_MAX) throw new Error(`You can have up to ${PROJECTS_MAX} projects. Delete one first.`);
      const p = { id: crypto.randomUUID(), name: ownWords(name, 80, "a name for the project"), at: new Date().toISOString(), chats: [], notes: [], no: [], latest: null };
      if (list.some((x) => x.name.toLowerCase() === p.name.toLowerCase())) throw new Error("You already have a project with this name.");
      list.unshift(p);
      return { id: p.id, name: p.name };
    }),
    rename: (id, name) => edit(id, (p) => { p.name = ownWords(name, 80, "a name for the project"); }),
    remove: (id) => change((list) => { pick(list, id); list.splice(list.findIndex((p) => p.id === id), 1); return {}; }),
    addChat: (id, c) => edit(id, (p, list) => { put(list, p, clean(c)); return { name: p.name }; }),
    dropChat: (id, c) => edit(id, (p) => {
      p.chats = p.chats.filter((x) => chatKeyOf(x) !== chatKeyOf(c));
      if (p.latest && chatKeyOf(p.latest) === chatKeyOf(c)) p.latest = null;
    }),
    note: (id, text) => edit(id, (p) => {
      const t = ownWords(text, 300, "what you decided");
      if (p.notes.some((n) => n.text.toLowerCase() === t.toLowerCase())) return {};
      if (p.notes.length >= NOTES_MAX) throw new Error(`A project holds up to ${NOTES_MAX} decisions.`);
      p.notes.push({ id: crypto.randomUUID(), text: t, at: new Date().toISOString() });
    }),
    editNote: (id, note, text) => edit(id, (p) => {
      const n = p.notes.find((x) => x.id === note);
      if (!n) throw new Error("That decision isn't there any more.");
      const before = n.text;
      Object.assign(n, { text: ownWords(text, 300, "what you decided"), at: new Date().toISOString() });
      return { before, after: n.text };
    }),
    dropNote: (id, note) => edit(id, (p) => { p.notes = p.notes.filter((x) => x.id !== note); }),
    notADecision: (id, text) => edit(id, async (p) => { p.no = [await hashText(oneLine(text, 300).toLowerCase()), ...p.no].slice(0, 200); }),
    /** The version of the work to go on from: an answer you chose, or none for the newest one. */
    latest: (id, l) => edit(id, (p) => { p.latest = l && typeof l.message === "string" ? { site: l.site, chat: l.chat, message: l.message.slice(0, 100) } : null; }),
    /** From a backup. Projects that are here stay as they are. */
    restore: (saved) => change((list) => {
      for (const x of Array.isArray(saved) ? saved.slice(0, PROJECTS_MAX) : []) {
        try {
          if (typeof x?.id !== "string" || list.some((p) => p.id === x.id) || list.length >= PROJECTS_MAX) continue;
          const time = (v) => (isNaN(Date.parse(v)) ? new Date().toISOString() : new Date(v).toISOString());
          const p = { id: x.id.slice(0, 60), name: redact(oneLine(x.name, 80)) || "Project", at: time(x.at), chats: [], no: [], latest: null,
            notes: (Array.isArray(x.notes) ? x.notes : []).slice(0, NOTES_MAX).map((n) => ({ id: crypto.randomUUID(), text: redact(oneLine(n?.text, 300)), at: time(n?.at) })).filter((n) => n.text) };
          for (const c of (Array.isArray(x.chats) ? x.chats : []).slice(0, CHATS_MAX)) if (!of(list, c)) p.chats.push({ ...clean(c), url: null });
          list.push(p);
        } catch { /* a damaged one is left out */ }
      }
    }),
  };
})();
