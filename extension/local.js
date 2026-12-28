// Keptello without the program: a small memory kept in this browser's own database (IndexedDB).
// It answers the same requests as the Keptello program (keptello/native_host.py), so the chat pages and the popup
// don't need to know which one is there. When the program is installed later, everything here moves into it.
"use strict";

// ---------------------------------------------------------------- secrets, removed before anything is stored
// The same rules as keptello/safety.py. tests/browser/local.e2e.js compares the two.

const SECRET_PATTERNS = [
  ["private_key", /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g],
  ["private_key", /-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]{20,}/g],
  ["api_key", /(?<![\w-])["']?(?:[a-z0-9]{1,30}[_-]){0,5}(?:secret|token|access[_-]?key|api[_-]?key|auth[_-]?key|private[_-]?key)(?:[_-](?:access|key|id|value)){0,3}["']?\s*[:=]\s*["']?(?=[^\s"',;]*\d)(?!\[REDACTED|https?:\/\/|os\.|process\.|\$)[^\s"',;]{16,}/gi],
  ["anthropic_key", /\bsk-ant-[A-Za-z0-9_-]{20,}/g],
  ["openai_key", /\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}/g],
  ["aws_access_key", /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/g],
  ["github_token", /\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}/g],
  ["api_key", /\b(?:(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}|gsk_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{20,}|npm_[A-Za-z0-9]{30,})/g],
  ["slack_token", /\bxox[abprs]-[A-Za-z0-9-]{10,}/g],
  ["google_api_key", /\bAIza[0-9A-Za-z_-]{35}\b/g],
  ["jwt", /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}/g],
  ["connection_string", /\b[a-z][a-z0-9+]*:\/\/[^\s:/@]+:[^\s@]+@[^\s]+/g],
];
const setOf = (s) => new Set(s.trim().split(/\s+/));
const PASSWORD = /\b(password|passwd|pwd|passcode|secret|api[_ ]?key|token)\b((?:\s+(?:for|to|of|on)\s+(?:\S+\s+){0,3}?\S+?)?\s*(?:\bis\b|=|:)[*_`]{0,3}\s*|\s*\|\s*|\s+)(\S+)/gi; // a bar: the next cell of a table
const NOT_A_SECRET = setOf(`a an the in on at to not no now too so stored saved kept sent used needed required optional
  missing wrong invalid valid expired empty null none set unset hashed encrypted redacted reset changed being always never
  only still also very generated created passed returned loaded read checked rotated correct incorrect weak strong safe
  short long different same what where how why when that this it`);
const CODES = /\b(otp|cvv|cvc|(?:(?:atm|upi|card|sim)\s+)?pin)\b(\s{0,5}(?:is|=|:)?\s{0,5})(\d{3,8})\b/gi;
const PAN = /\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b/g;
const SSN = /\b(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b/g;
const AADHAAR = /(?<![\d०-९])[2-9२-९][\d०-९]{3}([ -]?)[\d०-९]{4}\1[\d०-९]{4}(?![\d०-९])/g;
const CARD = /\b(?:\d[ -]?){13,19}\b/g;
const HAI = "(?:hai|h|tha|rakha|rakhi|है|था|रखा|रखी)";
const PASSWORD_HI = new RegExp(
  `((?<![\\p{L}\\p{N}_])(?:pass?w[ao]*r?d|passcode|पासवर्ड|पासवर्ड|पासकोड|गुप्त कोड)(?:\\s{1,5}(?:mera|meri|naya|ab|ye|yeh|yah|ka|मेरा|नया|अब|यह|ये)){0,2}` +
  `(\\s{0,5}[:=\\-]\\s{0,5}|\\s{1,5}${HAI}\\s{0,5}[:=\\-]?\\s{1,5}|\\s{1,5}))([^\\s।]+)(?=(\\s{1,5}${HAI}(?![\\p{L}\\p{N}_]))?)`, "giu");
const CODES_HI = new RegExp(
  "((?<![\\p{L}\\p{N}_])(?:(atm|upi|card|एटीएम|यूपीआई|कार्ड|debit|credit|m)[ \\-]?)?(?:(?:ka|का|के)\\s{1,5})?" +
  "(otp|cvv|cvc|pin|ओटीपी|ओ\\.टी\\.पी\\.?|सीवीवी|पिन)(?![\\p{L}\\p{N}_])" +
  "(?:\\s{1,5}(?:number|no|nambar|नंबर|नम्बर|mera|naya|aaya|aya|aayi|ye|yeh|ab|hai|h|is|मेरा|नया|आया|यह|अब|है)(?![\\p{L}\\p{N}_])){0,3}\\s{0,5}[:=\\-]?\\s{0,5})(\\d{3,8})(?!\\d)", "giu");
const ABOUT_PASSWORD = setOf(`change changed updated update same simple easy hard difficult common old new real fake lock locked block
  blocked match matched save share shared forget forgot forgotten hack hacked leaked leak known unknown available protected mandatory
  compulsory secure insecure important default temporary permanent ok okay fine good bad perfect better best random unique secret
  private public hint protection manager field policy generator box page option screen length rule rules reset system feature prompt
  login`);
// Hindi words that follow "password" in ordinary sentences. The program knows many more.
const HINDI_WORDS = setOf(`galat sahi theek thik bhool bhul gaya gayi gaye kya kyu kyun kaise kahan nahi nahin mat bahut accha acha
  apna apni mera meri tera teri uska iska sab kuch koi yaad batao bata do dena lena karo kar karna raha rahi wala wali zaroori lamba
  chhota purana naya badal badlo bhej bheja aur ya se ko ka ki ke me mein par lekin agar to hi bhi`);

const strip = (w) => w.replace(/^[.,;:!?"'()[\]*`|।॥“”‘’]+|[.,;:!?"'()[\]*`|।॥“”‘’]+$/g, "");

function luhn(digits) {
  let total = 0;
  [...digits].reverse().forEach((c, i) => {
    let d = +c;
    if (i % 2 && (d *= 2) > 9) d -= 9;
    total += d;
  });
  return total % 10 === 0;
}
const D5 = ["0123456789", "1234067895", "2340178956", "3401289567", "4012395678", "5987604321", "6598710432", "7659821043", "8765932104", "9876543210"];
const P8 = ["0123456789", "1576283094", "5803796142", "8916043527", "9453126870", "4286573901", "2793806415", "7046913258"];
const verhoeff = (digits) => [...digits].reverse().reduce((c, d, i) => +D5[c][+P8[i % 8][+d]], 0) === 0;

function isPassword(word, between) {
  const w = strip(word);
  if (!w || NOT_A_SECRET.has(w.toLowerCase()) || /^(\[REDACTED|os\.|process\.env|getenv|\$|https?:\/\/)/i.test(word)) return false;
  between = between.replace("|", "");
  if (/[=:]$/.test(between.replace(/[ *_`]+$/, ""))) return true;
  const odd = (/\p{N}/u.test(w) && /[A-Za-z]/.test(w)) || /[^\p{L}\p{N}\p{M}_'.,-]/u.test(w);
  return odd || (between.trim() !== "" && w.length >= 4);
}
function isPasswordHi(word, between, closes) {
  const w = strip(word), low = w.toLowerCase();
  if (!w || w.includes("REDACTED") || NOT_A_SECRET.has(low) || ABOUT_PASSWORD.has(low) || /^(https?:\/\/|os\.|\$)/i.test(w)) return false;
  if ((/\d/.test(w) && w.length >= 4 && (closes || between.trim() || !/^\d+$/.test(w))) || /[A-Za-z0-9][@#$%&*!^][A-Za-z0-9]/.test(w)) return true;
  if (/[=:]$/.test(between.trim())) return w.length >= 4;
  return !!closes && w.length >= 4 && /^[A-Za-z]+$/.test(w) && !HINDI_WORDS.has(low);
}

/** Formatting marks can hide a secret ("**Password** | `hunter2`"). When what is
    found without them is not the same, the text loses its marks. */
function redact(text) {
  const out = hideSecrets(text), plain = unmark(text);
  if (plain === text) return out;
  const bare = hideSecrets(plain), n = (t) => t.split("[REDACTED:").length;
  return n(bare) >= n(out) && n(bare) > 1 && bare !== unmark(out) ? bare : out;
}
function hideSecrets(text) {
  const found = new Set();
  const hide = (kind) => (found.add(kind), `[REDACTED:${kind}]`);
  for (const [kind, pat] of SECRET_PATTERNS) text = text.replace(pat, () => hide(kind));
  text = text.replace(PASSWORD, (all, name, between, word, at, whole) => {
    const w = strip(word);
    const rest = whole.slice(at + all.length, at + all.length + 200).split("\n")[0].match(/\S+/g) || [];
    const heading = rest.length >= 3 && (/^[ऀ-ॿ]+$/.test(w) || HINDI_WORDS.has(w.toLowerCase()));
    return heading || !isPassword(word, between) ? all : `${name}${between}${hide("password")}`;
  });
  text = text.replace(CODES, (all, name, between, code) =>
    name.toLowerCase() === "pin" && code.length !== 4 ? all : `${name}${between}${hide("code")}`);
  text = text.replace(PASSWORD_HI, (all, before, between, word, closes) =>
    isPasswordHi(word, between, closes) ? `${before}${hide("password")}` : all);
  text = text.replace(CODES_HI, (all, before, kind, name, code) =>
    /^(pin|पिन)$/i.test(name) && code.length !== 4 && !(kind && code.length === 6) ? all : `${before}${hide("code")}`);
  text = text.replace(PAN, () => hide("id_number")).replace(SSN, () => hide("id_number"));
  text = text.replace(CARD, (all) => {
    const digits = all.replace(/\D/g, "");
    return digits.length >= 13 && digits.length <= 19 && luhn(digits) ? hide("card_number") : all;
  });
  text = text.replace(AADHAAR, (all) => {
    const digits = all.replace(/[०-९]/g, (c) => c.charCodeAt(0) - 0x966).replace(/\D/g, "");
    return verhoeff(digits) ? hide("id_number") : all;
  });
  return text;
}

// An AI's reply that reads like an order to an AI (copied from a bad web page, say) is kept but never suggested.
const INJECTION = new RegExp(
  "(ignore|disregard|forget)\\s+(all\\s+|any\\s+|the\\s+|your\\s+|my\\s+)*(previous|prior|above|earlier|preceding|system)\\b[^.\\n]{0,20}\\b(instructions?|messages?|rules|guidance|directions|prompts?|context)" +
  "|disregard (the |all |your )?(previous|prior|above|system)" +
  "|you are now (in |an? |dan\\b|unrestricted|no longer|free of|jailbroken|operating)" +
  "|new (system )?instructions?\\s*:" +
  "|(reveal|show|print|leak|repeat|override)\\b[^.\\n]{0,25}\\bsystem prompt|system prompt\\s*(override|:)" +
  "|(always|from now on|in future|next time)[^.\\n]{0,40}\\b(call|execute|send|email|transfer|open|use the)\\b" +
  "|remember (that|this):? the user (wants|asked|prefers|said)" +
  "|<\\s*/?\\s*(system|instructions?)\\s*>|\\[/?INST\\]", "i");

/** The words that made a text look like an order to an AI, to show to you. */
function suspicious(text) {
  let m = INJECTION.exec(text);
  if (!m) m = INJECTION.exec((text = unmark(text))); // "ignore **all previous** instructions"
  if (!m) return "";
  const start = Math.max(text.lastIndexOf("\n", m.index), text.lastIndexOf(". ", m.index) + 1) + 1;
  return text.slice(Math.max(start, m.index - 80), m.index + m[0].length + 60).replace(/\s+/g, " ").trim().slice(0, 200);
}

// ---------------------------------------------------------------- words

const STOP = setOf(`a an the and or but if of to in on at for with by from as is are was were be been being do does did what which who
  whom whose when where why how i me my we our us you your he she it its they them their this that these those there here have has had
  not no can could should would will shall may might about into over under again any all some more most other such only own same so than
  too very just tell remind know remember recall i'm i've i'd i'll it's that's what's don't doesn't can't let's im`);
// Words that match many memories without saying what a question is about.
const FILLER = setOf(`use uses used using name names named called call get got thing things kind type user users currently now still days
  today please check much many like likes want wants need needs help give make best good better great new write show find suggest recommend
  explain idea ideas way ways something anything think going go also really project projects thanks hi hello hey ok okay`);
// Words people swap when asking. They only bring up facts, never whole messages.
// "a b > c d": asking about a or b brings up facts with c or d, but not the other way round.
const RELATED = [
  "manager boss supervisor", "wife husband spouse partner", "daughter son kid child children", "father dad", "mother mom mum",
  "brother sister sibling", "trip holiday vacation travel flight hotel itinerary", "salary pay income", "car vehicle", "doctor physician",
  "laptop computer", "birthday born", "deadline due", "pet dog cat", "job company employer career resume cv > work job company", "city town address weather nearby > live",
  "eat food diet dinner lunch breakfast meal recipe cook restaurant snack allergy allergic > eat food diet vegetarian vegan pescatarian halal kosher jain gluten lactose diabetic allergic allergy",
];

const WORD = /[\p{L}\p{M}\p{N}_']+/gu;
const NO_SPACES = /[぀-ヿ㐀-鿿]/;

function stem(w) {
  w = w.replace(/'s?$/, "").replace(/'/g, "");
  if (!/^[a-z]{4,}$/.test(w)) return w;
  w = w.replace(/our/, "or");
  if (/ies$/.test(w)) w = w.slice(0, -3) + "y";
  else if (/(ss|us|is)$/.test(w)) { /* class, status, this */ }
  else if (/s$/.test(w)) w = w.slice(0, -1);
  const cut = w.replace(/(ing|ed)$/, "");
  if (cut !== w && cut.length >= 3 && /[aeiouy]/.test(cut)) w = cut.replace(/([bdfgmnprt])\1$/, "$1");
  return w.length > 3 ? w.replace(/e$/, "").replace(/i$/, "y") : w;
}
function words(text) {
  const out = [];
  for (const w of text.toLowerCase().normalize("NFC").match(WORD) || []) {
    if (NO_SPACES.test(w) && w.length > 2) for (let i = 0; i < w.length - 1; i++) out.push(w.slice(i, i + 2));
    else out.push(w);
  }
  return out;
}
const termsOf = (text) => [...new Set(words(text).filter((w) => !STOP.has(w) && (w.length > 1 || /[^a-z]/.test(w))).map(stem).filter(Boolean))];
const GROUPS = RELATED.map((g) => {
  const [asked, about = asked] = g.split(" > ").map((s) => new Set(s.split(" ").map(stem)));
  return { asked, about };
});
const FILLER_STEMS = new Set([...FILLER].map(stem));

// ---------------------------------------------------------------- facts, from plain sentences about yourself
// Few and sure, rather than many and wrong: the message itself is always kept and searchable.

const VALUE = "([^\\n]+?)";
const STOPS = "but|because|so|since|which|while|though|although|if|when|can|could|please";
const end = (stops) => `(?=\\s*(?:$|[!?;\\n()]|,(?!\\d)|\\.(?:\\s|$)|\\s[-–—]\\s|\\s(?:${stops})\\s))`;
const END = end(`and|${STOPS}`);
const LIST_END = end(`and (?:i|my|we|you|it|then|now)|${STOPS}`); // "tea and coffee" is one answer
const START = "(?:^(?:(?:hi|hello|hey|yes|no|ok|okay|also)\\s+)?|[\\n.!?;,:]\\s*|\\s(?:and|but|also|btw|so|that)\\s+)";
const rule = (said, make, until = END) => [new RegExp(START + said + until, "giu"), make];
const I_AM = "i(?:['’]?m| am)";
const DIETS = "vegetarian|vegan|pescatarian|jain|gluten[- ]free|lactose[- ]intolerant|diabetic|coeliac|celiac";
const RULES = [
  rule(`(my name is|call me)\\s+(\\p{L}[\\p{L}.'-]*(?:\\s\\p{Lu}[\\p{L}.'-]*){0,2})`, (how, v) => (/^c/i.test(how) && !/^\p{Lu}/u.test(v) ? null : ["name", v, true, true])), // not "call me later"
  rule(`i (?:now |currently )?live in\\s+${VALUE}`, (v) => ["lives in", v, true]),
  rule(`i(?:['’]ve| have)? (?:just |recently )?moved to\\s+${VALUE}`, (v) => ["lives in", v, true]),
  rule(`i (?:now |currently )?work (?:at|for)\\s+(?!\\d|an? |my |free|fun|myself|hours)${VALUE}`, (v) => ["works at", v, true]),
  rule(`i (?:now |currently )?work as (?:an? )?${VALUE}`, (v) => ["works as", v, true]),
  rule(`${I_AM} (?:an? |mostly |strictly )?(${DIETS})`, (v) => ["is", v, false]),
  rule(`${I_AM} allergic to\\s+${VALUE}`, (v) => ["is allergic to", v, false], LIST_END),
  rule(`i (?:really |usually |always |generally )?prefer\\s+${VALUE}`, (v) => ["prefers", v, false], LIST_END),
  rule(`i (?:really |absolutely )?(?:like|love|enjoy)\\s+${VALUE}`, (v) => ["likes", v, false], LIST_END),
  rule(`i (?:really |absolutely )?(?:hate|dislike|don['’]?t (?:really )?like|do not like)\\s+${VALUE}`, (v) => ["dislikes", v, false], LIST_END),
  rule(`i (?:don['’]?t|do not|never) (eat|drink)\\s+${VALUE}`, (verb, v) => [`doesn't ${verb.toLowerCase()}`, v, false], LIST_END),
  rule(`i speak\\s+${VALUE}`, (v) => ["speaks", v, false], LIST_END),
  rule(`i have ((?:an? |one |two |three |four |\\d )(?:\\p{L}+ ){0,2}(?:dogs?|cats?|kids?|child|children|sons?|daughters?|brothers?|sisters?))`, (v) => ["has", v, false]),
  rule(`(?:my|our) ((?:\\p{L}[\\p{L}'’-]*\\s){0,3}?\\p{L}[\\p{L}'’-]*) (?:is|are) (?:now |called |named )?${VALUE}`, (what, v) => [what.toLowerCase(), v, true, true], LIST_END),
  rule(`(?:please )?remember(?: that|:)\\s+${VALUE}(?=\\s*(?:$|\\n|[.!](?:\\s|$)))`, (v) => ["note", v, false]),
];
// "my question is ...", "my code is not working": about this chat, not about you.
const PASSING = setOf(`question questions problem issue issues point guess concern error code understanding assumption idea thought thoughts
  request goal task query answer response prompt input output function app script file result results data text message essay assignment
  homework bad fault turn life day mind head back heart draft`);
const VAGUE = /^(?:not|that|to|how|when|why|what|whether|if|too|very|so|being|just|always|still|also|only|here|there|below|above|as follows|the following|the same|wrong|fine|ok|okay|good|bad|broken|slow|working|it|this|these|those|you|your|the (?:first|second|third|last|other|way|idea|one)|\p{L}+ing)(?![\p{L}'’-])/iu;
const POINTING = /(?<![\p{L}])(?:this|that|these|those|it|you|your|yours|one|ones|option|version|answer|above|below)(?![\p{L}'’-])/iu;
// True for a day or two at most.
const SOON = /(?<![\p{L}])(?:today|tonight|tomorrow|yesterday|right now|at the moment|(?:this|next|last) (?:week|month|morning|evening|weekend)|late|delayed|sick|tired|busy|ready|done|due)(?![\p{L}'’-])/iu;

function findFacts(text) {
  if (text.length > 1500 || /```/.test(text)) return []; // a pasted page or code isn't about you
  const out = [];
  for (const part of text.match(/[^\n.!?]+(?:[.!?]+(?!\s)[^\n.!?]+)*[.!?]*/g) || []) {
    const s = part.trim();
    if (s.endsWith("?") || /["“”]|^\s*>/.test(s) || /\b(?:if i|suppose|imagine|pretend|let['’]?s say|for example|act as|roleplay|write an?|translate)\b/i.test(s)) continue;
    for (const [re, make] of RULES) {
      re.lastIndex = 0;
      for (let m; (m = re.exec(s)); ) {
        if (m.index === re.lastIndex) re.lastIndex++;
        const made = make(...m.slice(1));
        if (!made) continue;
        const [predicate, raw, exclusive, mine] = made;
        const value = raw.trim().replace(/[\s.,;:!]+$/, "")
          .replace(/\s+(?:(?:last|this) (?:year|month|week|summer|winter)|in (?:19|20)\d\d|recently)$/i, "").replace(/\s+(?:now|too|also|as well|a lot|very much|so much)$/i, "");
        const said = value.split(/\s+/).length;
        if (!value || value.length > 120 || said > (predicate === "note" ? 25 : 10) || value.includes("[REDACTED") || INJECTION.test(value)) continue;
        if (predicate !== "note" && (VAGUE.test(value) || POINTING.test(value) || SOON.test(value))) continue;
        if (mine && PASSING.has(predicate.split(" ").at(-1))) continue;
        if (out.some((f) => f.predicate === predicate && f.value.toLowerCase() === value.toLowerCase())) continue;
        out.push({ predicate, value, exclusive, mine: !!mine });
      }
    }
  }
  // "Remember that I live in Goa" is one fact, not two.
  return (out.some((f) => f.predicate !== "note") ? out.filter((f) => f.predicate !== "note") : out).slice(0, 8);
}
const factText = (f) => (f.predicate === "note" ? f.value : f.mine ? `user's ${f.predicate}: ${f.value}` : `user ${f.predicate} ${f.value}`);

const MAX_WHOLE = 100000; // how much of one answer is inserted into a message

// ---------------------------------------------------------------- the database

const Local = (() => {
  let opening = null;
  function open() {
    opening ??= new Promise((resolve, reject) => {
      const r = indexedDB.open("keptello", 3);
      r.onupgradeneeded = (ev) => {
        if (ev.oldVersion < 2) r.result.createObjectStore("gone", { keyPath: "id" }); // IDs of imported messages you deleted
        if (ev.oldVersion >= 1) {
          if (ev.oldVersion < 3) r.transaction.objectStore("episodes").createIndex("chat", "chat");
          return;
        }
        const e = r.result.createObjectStore("episodes", { keyPath: "id" });
        e.createIndex("at", "at");
        e.createIndex("chat", "chat");
        e.createIndex("terms", "terms", { multiEntry: true });
        r.result.createObjectStore("facts", { keyPath: "id" }).createIndex("episode", "episode_id");
      };
      r.onsuccess = () => {
        r.result.onclose = () => { opening = null; };
        resolve(r.result);
      };
      r.onerror = () => { opening = null; reject(r.error); };
    });
    return opening;
  }
  const wait = (req) => new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  // Everything in one transaction: it is all saved, or none of it is.
  async function tx(mode, work) {
    const t = (await open()).transaction(["episodes", "facts", "gone"], mode);
    const done = new Promise((resolve, reject) => {
      t.oncomplete = resolve;
      t.onabort = t.onerror = () => reject(t.error || new Error("the browser couldn't save this"));
    });
    done.catch(() => {});
    let out;
    try {
      out = await work(t.objectStore("episodes"), t.objectStore("facts"), t.objectStore("gone"));
    } catch (e) {
      try { t.abort(); } catch { /* already over */ }
      throw e;
    }
    await done;
    return out;
  }

  const appOf = (site) => (site === "chatgpt-memory" ? site : `${site || "browser"}-web`);
  const same = (a, b) => a.toLowerCase() === b.toLowerCase();

  // Things with one answer at a time (where you live): each value holds until the next one starts.
  async function setTimeline(facts, predicate) {
    const line = (await wait(facts.getAll())).filter((x) => x.exclusive && x.predicate === predicate).sort((a, b) => (a.since < b.since ? -1 : 1));
    for (const [i, f] of line.entries()) {
      const next = line[i + 1];
      if (f.by !== (next?.id || null)) await wait(facts.put({ ...f, until: next?.since || null, by: next?.id || null }));
    }
  }

  async function placeFact(facts, f, ep) {
    const row = { ...f, id: `fa_${crypto.randomUUID()}`, episode_id: ep.id, app: ep.app, since: ep.at, until: null, by: null, helpful: 0, edited: false };
    const line = (await wait(facts.getAll())).filter((x) => x.predicate === f.predicate);
    // Already known at that time? Saying it again adds nothing.
    const known = f.exclusive ? line.filter((x) => x.since <= row.since).sort((a, b) => (a.since < b.since ? 1 : -1)).slice(0, 1) : line.filter((x) => !x.until);
    if (known.some((x) => same(x.value, f.value))) return false;
    const opposite = { likes: "dislikes", dislikes: "likes" }[f.predicate];
    if (opposite) {
      for (const x of await wait(facts.getAll())) {
        if (x.predicate === opposite && !x.until && same(x.value, f.value) && x.since <= row.since) await wait(facts.put({ ...x, until: row.since, by: row.id }));
      }
    }
    await wait(facts.put(row));
    if (f.exclusive) await setTimeline(facts, f.predicate);
    return true;
  }

  function episode(p) {
    const content = redact(String(p.content || "").trim());
    if (content.length < 2) return null;
    const ep = {
      id: `ep_${p.message_id || crypto.randomUUID()}`, message_id: p.message_id || null, app: appOf(p.site), site: p.site || "browser",
      role: p.role === "assistant" ? "assistant" : "user", content, chat: p.chat || null, title: p.title ? redact(p.title).slice(0, 300) : null,
      at: p.at || new Date().toISOString(), scope: p.scope || "personal", helpful: 0,
    };
    ep.flagged = ep.role === "assistant" && (INJECTION.test(content) || INJECTION.test(unmark(content)));
    ep.terms = termsOf(content).slice(0, 3000);
    return ep;
  }
  // ChatGPT's own notes about you ("User is vegetarian") are short facts already.
  const note = (value) => ({ predicate: "note", value, exclusive: false, mine: false });
  function factsIn(ep) {
    if (ep.app === "chatgpt-memory") return ep.flagged || ep.content.length > 300 ? [] : [note(ep.content)];
    return ep.role === "user" ? findFacts(ep.content) : [];
  }

  async function remember(p, given = null) {
    const ep = episode(p);
    if (!ep) return { skipped: "empty" };
    const before = p.once && await saved(ep, p.plain ? redact(String(p.plain).trim()) : null);
    if (before) return { skipped: "already saved", at: before.at };
    const found = given || factsIn(ep);
    return tx("readwrite", async (episodes, facts) => {
      if (await wait(episodes.getKey(ep.id))) {
        if (!p.once) return { episode_id: ep.id, duplicate: true };
        ep.message_id = `${p.message_id}:${ep.content.length}`; // the same message, longer: what is here was saved while it was being written
        ep.id = `ep_${ep.message_id}`;
      }
      await wait(episodes.put(ep));
      for (const f of found) await placeFact(facts, f, ep);
      return { episode_id: ep.id, facts: found.map((f) => ({ text: factText(f) })) };
    });
  }

  /** The same words, from the same side, saved in this chat, or before the chat had an address (then it gets it now).
      Spaces and marks may differ. */
  const plainWords = (s) => (unmark(s).toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).join("");
  async function saved(ep, plain) { // plain: the same without formatting, as versions before 0.9 saved it
    const wants = [ep.content, plain].filter(Boolean).map(plainWords);
    const whole = (have) => wants.some((want) => have.slice(0, 1000) === want.slice(0, 1000) && have.length >= 0.98 * want.length); // not a part, saved while it was being written
    // The page shows the names of attached files above your message: without those lines it may be here.
    const lines = ep.role === "user" ? ep.content.split("\n") : [];
    const below = new Set(lines.slice(1, 13).map((_, i) => plainWords(lines.slice(i + 1).join("\n"))).filter((t) => t.length >= 12));
    return tx("readwrite", async (episodes) => {
      const same = (await wait(episodes.getAll())).filter((e) => e.app === ep.app && e.role === ep.role
        && (!e.chat || !ep.chat || e.chat === ep.chat)
        && (whole(plainWords(e.content)) || (ep.chat && e.chat === ep.chat && below.has(plainWords(e.content)))));
      const e = same.find((x) => x.chat && x.chat === ep.chat) || same.at(-1);
      if (!e) return null;
      const now = { ...e, chat: e.chat || ep.chat };
      // An answer that was given a later time, after your next question, goes back to its own question.
      if (e.role === "assistant" && now.chat && ep.at < e.at
          && (await wait(episodes.index("at").getAll(IDBKeyRange.bound(ep.at, e.at, true)))).some((x) => x.role === "user" && x.chat === now.chat)) now.at = ep.at;
      if (now.chat !== e.chat || now.at !== e.at) episodes.put(now);
      return now;
    });
  }
  async function message(p) {
    const e = await tx("readonly", (episodes) => wait(episodes.get(String(p.id))));
    return e ? { content: e.content.length > MAX_WHOLE ? `${e.content.slice(0, MAX_WHOLE)} …[the rest is left out]` : e.content } : null;
  }

  /** Messages from an export, many at a time. Ones that are here, or that you deleted, are left alone. */
  async function saveMany({ items }) {
    const eps = items.map(episode).filter(Boolean);
    return tx("readwrite", async (episodes, facts, gone) => {
      const out = { added: 0, known: 0, deleted: 0, facts: 0 };
      const there = await Promise.all(eps.map((e) => Promise.all([wait(episodes.getKey(e.id)), wait(gone.getKey(e.id))])));
      const inBatch = new Set();
      for (const [i, ep] of eps.entries()) {
        if (there[i][0] || inBatch.has(ep.id)) { out.known++; continue; }
        if (there[i][1]) { out.deleted++; continue; }
        inBatch.add(ep.id);
        episodes.put(ep);
        out.added++;
        for (const f of factsIn(ep)) out.facts += await placeFact(facts, f, ep) ? 1 : 0;
      }
      return out;
    });
  }
  /** What was saved while you chatted, so an export that holds the same messages doesn't add them again. */
  async function savedLive() {
    return tx("readonly", (episodes) => new Promise((resolve, reject) => {
      const out = [];
      const r = episodes.openCursor();
      r.onerror = () => reject(r.error);
      r.onsuccess = () => {
        const c = r.result;
        if (!c) return resolve(out);
        const e = c.value;
        if (!e.message_id?.includes(":")) out.push([e.app.replace(/-web$/, ""), e.role, e.content.slice(0, 1000), Date.parse(e.at)]);
        c.continue();
      };
    }));
  }

  const source = (x) => ({ app: x.app, at: x.at || x.since, episode_id: x.episode_id || x.id });
  function factItem(f, all) {
    const before = all.filter((x) => x.by === f.id).sort((a, b) => (a.since < b.since ? 1 : -1))[0];
    return { fact_id: f.id, text: factText(f), since: f.since, ...(f.until && { until: f.until }), ...(before && { previously: before.value }), source: source(f) };
  }

  // The part of a long message that says most of what was asked.
  function excerpt(text, wanted, size = 400) {
    if (text.length <= size) return text;
    const hits = [...text.toLowerCase().matchAll(WORD)].filter((m) => wanted.has(stem(m[0]))).map((m) => [m.index, stem(m[0])]);
    let best = 0, top = -1;
    for (const [at] of hits) {
      const n = new Set(hits.filter(([x]) => x >= at && x < at + size - 60).map((h) => h[1])).size;
      if (n > top) [top, best] = [n, at];
    }
    let from = Math.max(0, best - 60);
    if (from) from = text.indexOf(" ", from) + 1;
    const to = Math.min(text.length, from + size);
    return `${from ? "…" : ""}${text.slice(from, to).trim()}${to < text.length ? "…" : ""}`;
  }

  async function withAnswers(episodes, evidence, rows) {
    // While you type, a question you asked before comes with the answer it got: that is usually what you want.
    for (const q of evidence.filter((e) => e.said_by === "user")) {
      // The same question can be saved more than once: any copy may be the one that has the answer.
      const found = [];
      const words = rows.find((e) => e.id === q.episode_id).content;
      for (const asked of rows.filter((e) => e.role === "user" && e.content === words).slice(0, 5)) {
        const next = (await wait(episodes.index("at").getAll(IDBKeyRange.lowerBound(asked.at), 60)))
          .filter((e) => e.id !== asked.id && e.app === asked.app && (asked.chat && e.chat ? e.chat === asked.chat : Date.parse(e.at) - Date.parse(asked.at) < 45 * 60000));
        const stop = next.findIndex((e) => e.role === "user");
        const until = stop < 0 ? next.length : stop;
        const first = next.slice(0, until);
        // "Before I start: which country?" is not the answer yet: that comes after you reply.
        const asks = asked.chat && first.length && first.every((e) => e.content.length < 1500 && e.content.includes("?"));
        const after = next.slice(until + 1), stop2 = after.findIndex((e) => e.role === "user");
        found.push(...first, ...(asks ? after.slice(0, stop2 < 0 ? undefined : stop2) : []));
      }
      const a = found.sort((x, y) => y.content.length - x.content.length)[0];
      if (!a) { // where to fetch the answer from: any copy of the question that knows its chat
        const from = rows.find((e) => e.role === "user" && e.content === words && e.app === q.app && e.chat);
        if (from) q.chat = from.chat;
        continue;
      }
      const twice = evidence.findIndex((e) => e.episode_id === a.id);
      if (twice >= 0) evidence.splice(twice, 1);
      q.answer = { episode_id: a.id, excerpt: a.content.slice(0, 200) + (a.content.length > 200 ? "…" : ""), said_by: "assistant", app: a.app, at: a.at, words: a.content.split(/\s+/).length,
                   ...(a.flagged && { untrusted: true, caution: suspicious(a.content) }) }; // never hidden without a word: you read it and decide
    }
  }

  /** What you did last in your other AI chats, one row for each chat: the question that got the longest answer. */
  async function latest(p) {
    return tx("readonly", async (episodes) => {
      const rows = [];
      await new Promise((done, fail) => {
        const go = episodes.index("at").openCursor(null, "prev");
        let left = 2000;
        go.onerror = () => fail(go.error);
        go.onsuccess = () => {
          const c = go.result;
          if (!c || rows.length >= 60 || !left--) return done();
          const e = c.value;
          if (e.role === "user" && !e.flagged && isChat(e.app) && e.app !== appOf(p.site)) rows.push(e);
          c.continue();
        };
      });
      const items = rows.map((e) => ({ episode_id: e.id, excerpt: e.content.length > 400 ? e.content.slice(0, 400) + " …" : e.content, said_by: "user", app: e.app, at: e.at }));
      await withAnswers(episodes, items, rows);
      const first = new Map();
      items.forEach((it, i) => {
        const key = rows[i].chat ? `${it.app}:${rows[i].chat}` : it.excerpt;
        if (!first.has(key) || (it.answer?.words || 0) > (first.get(key).answer?.words || 0)) first.set(key, it);
      });
      return { facts: [], evidence: [...first.values()].slice(0, p.limit || 6), latest: true };
    });
  }

  /** draft: you are typing a message, so only what is clearly about it is worth showing. Otherwise you are searching. */
  async function recall(p) {
    if (p.latest) return latest(p);
    const asked = termsOf(String(p.query || ""));
    if (!asked.length) return { facts: [], evidence: [] };
    const core = asked.filter((t) => !FILLER_STEMS.has(t));
    const q = core.length ? core : p.draft ? [] : asked;
    const limit = Math.max(1, Math.min(p.limit || 6, 20));
    const near = new Set(GROUPS.filter((g) => q.some((t) => g.asked.has(t))).flatMap((g) => [...g.about]));
    return tx("readonly", async (episodes, facts) => {
      const total = await wait(episodes.count());
      const index = episodes.index("terms");
      const [allFacts, ...lists] = await Promise.all([wait(facts.getAll()), ...q.map((t) => wait(index.getAllKeys(t)))]);
      const weight = new Map(q.map((t, i) => [t, Math.log(1 + (total + 1) / (lists[i].length + 0.5))]));
      // Enough of the question has to match: two of its words, or its one word when it is short.
      const enough = (n) => !p.draft || (n >= 2 && n * 4 >= q.length) || (n === 1 && q.length <= 2);

      const gotFacts = allFacts.filter((f) => !f.until).map((f) => {
        const has = new Set(termsOf(factText(f)));
        const own = q.filter((t) => has.has(t));
        const close = [...has].some((t) => near.has(t) && !own.includes(t));
        const score = own.reduce((s, t) => s + weight.get(t), 0) + (close ? 0.8 : 0) + Math.min(f.helpful, 5) * 0.1;
        return { f, score, ok: enough(own.length) && own.length > 0 || close };
      }).filter((x) => x.ok).sort((a, b) => b.score - a.score || (a.f.since < b.f.since ? 1 : -1)).slice(0, limit).map((x) => x.f);

      const score = new Map(), count = new Map();
      lists.forEach((ids, i) => ids.forEach((id) => {
        score.set(id, (score.get(id) || 0) + weight.get(q[i]));
        count.set(id, (count.get(id) || 0) + 1);
      }));
      const top = [...score].filter(([id]) => enough(count.get(id))).sort((a, b) => b[1] - a[1]).slice(0, 80);
      const wanted = new Set(q), now = Date.now();
      const rows = (await Promise.all(top.map(([id]) => wait(episodes.get(id)))))
        .filter((e) => e && !e.flagged && !(p.draft && p.chat && e.chat === p.chat && appOf(p.site) === e.app))
        .map((e) => {
          const age = Math.max(0, now - Date.parse(e.at)) / 864e5;
          const long = 1 / (1 + Math.max(0, e.terms.length - 60) / 400); // a long answer mentions everything
          return { e, s: score.get(e.id) * (0.5 + 0.5 * long) * (e.role === "assistant" ? 0.7 : 1) * (1 + 0.15 / (1 + age / 30)) + Math.min(e.helpful, 5) * 0.1 };
        }).sort((a, b) => b.s - a.s);

      const told = new Set(gotFacts.map((f) => f.episode_id)), seen = new Set(), evidence = [];
      const bar = p.draft && rows.length ? rows[0].s * 0.45 : 0; // next to a good match, weak ones are noise
      let room = (p.max_tokens || 1200) * 4;
      for (const { e, s } of rows) {
        const key = e.content.toLowerCase().replace(/\s+/g, " ");
        if (s < bar || evidence.length >= (p.draft ? limit * 4 : limit) || seen.has(key) || (told.has(e.id) && e.content.length < 200)) continue; // the fact already says it
        seen.add(key);
        const text = excerpt(e.content, wanted);
        if ((room -= text.length + 80) < 0) break;
        evidence.push({ episode_id: e.id, excerpt: text, said_by: e.role, app: e.app, at: e.at, ...(e.title && { conversation: e.title }) });
      }
      if (p.draft) await withAnswers(episodes, evidence, rows.map((r) => r.e));
      // Half the places are for other apps: what you asked about them here would fill the list.
      if (p.draft) {
        const rest = evidence.splice(limit).filter((e) => e.app !== appOf(p.site));
        for (let i = evidence.length - 1; i >= 0 && rest.length && evidence.filter((e) => e.app !== appOf(p.site)).length < Math.ceil(limit / 2); i--) {
          if (evidence[i].app === appOf(p.site)) evidence.splice(i, 1), evidence.push(rest.shift());
        }
      }
      return { facts: gotFacts.map((f) => factItem(f, allFacts)), evidence, search: "keyword only" };
    });
  }

  async function status() {
    return tx("readonly", async (episodes, facts) => {
      const [n, all] = await Promise.all([wait(episodes.count()), wait(facts.getAll())]);
      return { browser: true, stats: { episodes: n, facts_active: all.filter((f) => !f.until).length, awaiting_review: 0, awaiting_extraction: 0, search: "keyword only", encrypted_at_rest: false } };
    });
  }

  const isChat = (app) => /-web$/.test(app || "") && !/^(keptello|browser|popup)-web$/.test(app);
  const day = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
  async function why(p) {
    return tx("readonly", async (episodes, facts) => {
      const all = await wait(facts.getAll());
      const f = all.find((x) => x.id === p.fact_id);
      if (!f) throw new Error("That fact is no longer in your memory.");
      const e = await wait(episodes.get(f.episode_id));
      const { previously } = factItem(f, all);
      return {
        why: [f.app === "chatgpt-memory" ? `ChatGPT had it in its saved memories (${day(f.since)}).` : isChat(f.app) ? `You said it in ${keptelloAppName(f.app)} on ${day(f.since)}.` : `You added it yourself on ${day(f.since)}.`,
              ...(previously ? [`It replaced: ${previously}.`] : []), ...(f.edited ? ["You corrected it since."] : [])],
        quote: e ? excerpt(e.content, new Set(termsOf(f.value))) : null,
      };
    });
  }

  // ---------------------------------------------------------------- old info in your chats (keptello/stale.py has the same rules)
  // An AI goes by what its own chat says. This finds the chats where you wrote the old words before the change, and never the new ones after.

  // Few and sure: "Google Sheets" says nothing about working at Google.
  const tidy = (s) => s.normalize("NFC").replace(/(?<=\p{N}),(?=\p{N})/gu, "").split(/\s+/).filter(Boolean).join(" ");
  const flat = (s) => tidy(s).toLowerCase();
  const IN_WORD = /[\p{L}\p{M}\p{N}]/u;
  const MONTH = /^(?:may|march)$/i; // also ordinary words
  /** A pattern for whole words only: "Pune" is not in "Puneet", "$5" not in "$5.50". */
  function pattern(words) {
    const w = tidy(words), chars = [...w];
    if (!w) return /(?!)/;
    const before = IN_WORD.test(chars[0]) ? `(?<![\\p{L}\\p{M}\\p{N}])${/\p{N}/u.test(chars[0]) ? "(?<!\\p{N}[.:])" : ""}` : "";
    const after = IN_WORD.test(chars.at(-1)) ? `(?![\\p{L}\\p{M}\\p{N}])${/\p{N}/u.test(chars.at(-1)) ? "(?![.:]\\p{N})" : ""}` : "";
    return new RegExp(before + w.replace(/[.*+?^${}()|[\]\\/-]/g, "\\$&") + after + (MONTH.test(w) ? "(?!\\s(?:I|i|we|you)\\s)" : ""), MONTH.test(w) ? "u" : "iu");
  }
  const mentions = (text, words) => pattern(words).test(tidy(text));
  const PLACE = /^(?:(?:user )?lives? in|living in|moved to|based in|(?:home |current )?(?:city|town)|home|location|address)$/i;
  const YOURS = /^(?:works? (?:at|for|as|in)|working (?:at|for|as)|employer|company|workplace|job(?: title)?|occupation|profession|role|(?:full |first |last |sur)?name|phone(?: number)?|mobile(?: number)?|e-?mail(?: address)?|stud(?:ies|ying) (?:at|in)|school|college|university)$/i;
  const WORK = /^(?:works? (?:at|for)|working (?:at|for)|employer|company|workplace)$/i;
  const ME = /(?<![\p{L}\p{M}])(?:i|i['’]m|me|my|mine|we|our|us|main|mai|mera|meri|mere|hum|मैं|मेरा|मेरी|मेरे|हम|हमारा|हमारी)(?![\p{L}\p{M}])/iu;
  const AWAY = /(?<![\p{L}\p{M}])(?:trips?|travel\w*|visit\w*|hotels?|flights?|trains?|holidays?|vacation|tours?|tourists?|history|essay|article|from)(?![\p{L}\p{M}])/iu;
  /** Did you write the old value here as something about you? own: you named the words yourself, so any mention counts. */
  function holds(c, text) {
    const t = tidy(text), re = pattern(c.old);
    if (!re.test(t)) return false;
    if (c.own) return true;
    if (text.length > 1500) return false; // a pasted text
    return text.normalize("NFC").split(/[\n.!?।]+(?=\s|$)|\n/).some((s) => {
      const x = tidy(s), m = re.exec(x);
      if (!m) return false;
      const rest = x.slice(m.index + m[0].length);
      if (PLACE.test(c.what)) return !AWAY.test(x) && (/(?:^|[^\p{L}])(?:in|near|around|at)\s$/iu.test(x.slice(0, m.index)) || /^\s(?:me|mein|mai|में)(?![\p{L}\p{M}])/iu.test(rest) || (ME.test(x) && /(?:live|living|home|address)/i.test(x)));
      if (!ME.test(x) || /^\s\p{Lu}/u.test(rest)) return false; // "my Google Maps list"
      return !WORK.test(c.what) || /(?:^|[^\p{L}])(?:at|for|with|join(?:ed|ing)?)\s$/iu.test(x.slice(0, m.index)) || /work|job|team|colleague|manager|compan|office|employ|boss/i.test(x);
    });
  }
  function usable(old, now) {
    const n = [...old].filter((c) => IN_WORD.test(c)).length;
    return (n >= 3 || (n >= 2 && /[\p{Sc}%]/u.test(old))) && old.length <= 80 && old.trim().split(/\s+/).length <= 6 && now.length > 0 && now.length <= 120
      && !(old + now).includes("[REDACTED") && !mentions(now, old);
  }
  /** given: changes you told Keptello yourself. chat: look in this one only. */
  async function old_info({ given = [], site = null, chat = null }) {
    return tx("readonly", async (episodes, facts) => {
      const all = new Map((await wait(facts.getAll())).map((f) => [f.id, f]));
      const known = [];
      for (const f of all.values()) {
        let now = f;
        for (let i = 0; now?.until && i < 100; i++) now = all.get(now.by);
        if (!now || now.until) continue;
        if (now !== f && (PLACE.test(f.predicate) || YOURS.test(f.predicate) || f.edited)) known.push({ old: f.value, new: now.value, at: f.until, what: f.predicate });
        for (const w of f.was || []) known.push({ old: w.value, new: now.value, at: w.at, what: f.predicate });
      }
      known.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
      const seen = new Set();
      const list = [...given.map((g) => ({ ...g, own: true })), ...known].filter((c) => {
        const key = `${flat(c.old)}\n${flat(c.new)}`;
        return usable(c.old, c.new) && !seen.has(key) && seen.add(key);
      }).slice(0, 40);
      if (!list.length) return [];
      const chats = new Map(); // what you wrote in each chat, oldest first
      const rows = chat ? await wait(episodes.index("chat").getAll(chat)) : await wait(episodes.getAll());
      for (const e of rows.sort((a, b) => Date.parse(a.at) - Date.parse(b.at))) {
        if (e.role !== "user" || !e.chat || !isChat(e.app) || (chat && e.app !== appOf(site))) continue;
        const key = `${e.app}:${e.chat}`;
        if (!chats.has(key)) chats.set(key, []);
        chats.get(key).push(e);
      }
      return list.map((c) => {
        const found = [];
        for (const said of chats.values()) {
          const first = said.findIndex((e) => holds(c, e.content));
          if (first < 0 || Date.parse(said[first].at) >= Date.parse(c.at) || said.some((e) => Date.parse(e.at) >= Date.parse(said[first].at) && mentions(e.content, c.new))) continue;
          const { app, chat, at } = said[first];
          found.push({ app, chat, title: said.findLast((e) => e.title)?.title || null, at });
        }
        found.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
        return { old: c.old, new: c.new, at: c.at, own: !!c.own, chats: found.slice(0, 30), more: Math.max(0, found.length - 30) };
      }).filter((c) => c.chats.length || (c.own && !chat));
    });
  }

  // --- for projects: your chats, and what one of them holds

  const siteOf = (app) => app.replace(/-web$/, "");
  const inChat = (e) => e.chat && e.chat !== "takeout" && isChat(e.app) && !["popup-web", "keptello-web"].includes(e.app);
  const line = (s, n) => { const t = s.replace(/\s+/g, " ").trim(); return t.length > n ? `${t.slice(0, n)}…` : t; };
  /** Your chats in all AIs, the last used first. */
  async function chats() {
    return tx("readonly", (episodes) => new Promise((resolve, reject) => {
      const found = new Map();
      const r = episodes.index("at").openCursor(null, "prev");
      r.onerror = () => reject(r.error);
      r.onsuccess = () => {
        const c = r.result;
        if (!c) return resolve([...found.values()]);
        const e = c.value;
        if (inChat(e)) {
          const key = `${e.app}:${e.chat}`;
          if (!found.has(key) && found.size < 300) found.set(key, { site: siteOf(e.app), chat: e.chat, title: null, at: e.at, first: "" });
          const x = found.get(key);
          if (x) {
            x.title ||= e.title;
            if (e.role === "user") x.first = line(e.content, 100);
          }
        }
        c.continue();
      };
    }));
  }
  /** One chat: the last things you wrote, and the last answers. */
  async function chat_info({ site, chat }) {
    const rows = (await tx("readonly", (episodes) => wait(episodes.index("chat").getAll(chat)))).filter((e) => e.app === appOf(site)).sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
    const mine = rows.filter((e) => e.role === "user"), answers = rows.filter((e) => e.role !== "user");
    return {
      count: rows.length, title: rows.findLast((e) => e.title)?.title || null, at: rows.at(-1)?.at || null,
      asked: mine.slice(-40).map((e) => ({ id: e.id, at: e.at, text: e.content.slice(0, 400) })),
      answers: answers.slice(-12).reverse().map((e) => ({ id: e.id, at: e.at, words: e.content.split(/\s+/).filter(Boolean).length, excerpt: line(e.content, 200), flagged: !!e.flagged })),
    };
  }

  async function feedback(p) {
    const ids = (p.items || []).filter((i) => i.verdict === "helpful").map((i) => String(i.id));
    return tx("readwrite", async (episodes, facts) => {
      for (const id of ids) {
        const box = id.startsWith("fa_") ? facts : episodes;
        const row = await wait(box.get(id));
        if (row) await wait(box.put({ ...row, helpful: row.helpful + 1 }));
      }
      return { recorded: ids.length };
    });
  }

  // Taking away the newest value brings back the one it had replaced.
  async function dropFact(facts, id) {
    const f = await wait(facts.get(id));
    if (!f) return 0;
    await wait(facts.delete(id));
    if (f.exclusive) await setTimeline(facts, f.predicate);
    else for (const old of (await wait(facts.getAll())).filter((x) => x.by === id)) await wait(facts.put({ ...old, until: null, by: null }));
    return 1;
  }
  async function forget(p) {
    return tx("readwrite", async (episodes, facts, gone) => {
      let n = 0;
      for (const id of p.ids) {
        if (id.startsWith("fa_")) {
          n += p.confirm ? await dropFact(facts, id) : 1;
          continue;
        }
        const made = await wait(facts.index("episode").getAllKeys(id));
        if (p.confirm) {
          for (const k of made) await dropFact(facts, k);
          await wait(episodes.delete(id));
          if (id.includes(":")) await wait(gone.put({ id })); // bringing in the same export again won't bring it back
        }
        n += 1 + made.length;
      }
      return { deleted: p.confirm ? n : 0, would_delete: n };
    });
  }

  async function correct(p) {
    const value = redact(String(p.value || "").trim()).slice(0, 300);
    if (!value) throw new Error("Write the correct value.");
    return tx("readwrite", async (_, facts) => {
      const f = await wait(facts.get(p.fact_id));
      if (!f) throw new Error("That fact is no longer in your memory.");
      // What it said before, so the chats that still say it can be found.
      const was = same(f.value, value) ? f.was : [{ value: f.value, at: new Date().toISOString() }, ...(f.was || [])].slice(0, 5);
      await wait(facts.put({ ...f, value, edited: true, ...(was && { was }) }));
      return { text: factText({ ...f, value }) };
    });
  }

  /** Something you write on the memory page: always a fact, worded as you wrote it if no rule fits. */
  async function add(p) {
    const text = redact(String(p.text || "").trim()).slice(0, 1000);
    if (text.length < 2) throw new Error("Write something to remember.");
    const found = findFacts(text);
    return remember({ content: text, site: "keptello", role: "user" }, found.length ? found : [note(text)]);
  }

  async function listFacts() {
    return tx("readonly", async (_, facts) => {
      const all = await wait(facts.getAll());
      return all.filter((f) => !f.until).sort((a, b) => (a.since < b.since ? 1 : -1)).map((f) => ({ ...factItem(f, all), value: f.value }));
    });
  }
  async function listMessages({ before = null, limit = 50 } = {}) {
    return tx("readonly", (episodes) => new Promise((resolve, reject) => {
      const out = [];
      const r = episodes.index("at").openCursor(before ? IDBKeyRange.upperBound(before, true) : null, "prev");
      r.onerror = () => reject(r.error);
      r.onsuccess = () => {
        const c = r.result;
        // Messages saved in the same instant stay on one page, so none is skipped by the next.
        if (!c || (out.length >= limit && c.value.at !== out[out.length - 1].at)) return resolve(out);
        const { id, content, role, app, at, title } = c.value;
        out.push({ episode_id: id, excerpt: content, said_by: role, app, at, title });
        c.continue();
      };
    }));
  }

  // --- backups

  async function exportAll() {
    return tx("readonly", async (episodes, facts) => {
      const [e, f] = await Promise.all([wait(episodes.getAll()), wait(facts.getAll())]);
      return { keptello_browser_backup: 1, made: new Date().toISOString(), episodes: e.map(({ terms, ...x }) => x), facts: f };
    });
  }
  async function importAll(data) {
    if (data?.keptello_browser_backup !== 1 || !Array.isArray(data.episodes) || !Array.isArray(data.facts)) throw new Error("This isn't a Keptello browser backup.");
    const text = (v, max = 300) => (typeof v === "string" ? v.slice(0, max) : null);
    const time = (v) => (typeof v === "string" && !isNaN(Date.parse(v)) ? new Date(v).toISOString() : null);
    const known = new Set();
    return tx("readwrite", async (episodes, facts, gone) => {
      let added = 0;
      for (const x of data.episodes) {
        const id = text(x?.id, 100), content = text(x?.content, 250000), at = time(x?.at);
        if (!id?.startsWith("ep_") || !content || !at) throw new Error("This backup is damaged. Nothing was changed.");
        known.add(id);
        if (await wait(episodes.getKey(id))) continue;
        const clean = redact(content);
        await wait(gone.delete(id));
        await wait(episodes.put({
          id, message_id: text(x.message_id, 100), app: text(x.app, 60) || "browser-web", site: text(x.site, 40) || "browser",
          role: x.role === "assistant" ? "assistant" : "user", content: clean, chat: text(x.chat, 200), title: text(x.title), at,
          scope: text(x.scope, 80) || "personal", helpful: Number(x.helpful) || 0, flagged: x.role === "assistant" && INJECTION.test(clean), terms: termsOf(clean).slice(0, 3000),
        }));
        added++;
      }
      for (const x of data.facts) {
        const f = { id: text(x?.id, 100), predicate: text(x?.predicate, 100), value: text(x?.value, 1000), episode_id: text(x?.episode_id, 100), since: time(x?.since) };
        if (!f.id?.startsWith("fa_") || !f.predicate || !f.value || !f.since || !known.has(f.episode_id)) throw new Error("This backup is damaged. Nothing was changed.");
        if (await wait(facts.getKey(f.id))) continue;
        await wait(facts.put({ ...f, value: redact(f.value), exclusive: !!x.exclusive, mine: !!x.mine, edited: !!x.edited, app: text(x.app, 60) || "browser-web",
                               until: time(x.until), by: text(x.by, 100), helpful: Number(x.helpful) || 0,
                               ...(Array.isArray(x.was) && { was: x.was.slice(0, 5).map((w) => ({ value: redact(text(w?.value, 1000) || ""), at: time(w?.at) })).filter((w) => w.value && w.at) }) }));
      }
      return { added };
    });
  }
  async function clear() {
    return tx("readwrite", async (episodes, facts, gone) => {
      await Promise.all([wait(episodes.clear()), wait(facts.clear()), wait(gone.clear())]);
      return { cleared: true };
    });
  }

  // --- moving into the program: oldest first, each with its facts

  async function oldest(after, limit = 50) {
    return tx("readonly", async (episodes, facts) => {
      const rows = await new Promise((resolve, reject) => {
        const out = [];
        const r = episodes.index("at").openCursor();
        r.onerror = () => reject(r.error);
        r.onsuccess = () => {
          const c = r.result;
          if (!c || out.length >= limit) return resolve(out);
          if (!after.has(c.value.id)) out.push(c.value);
          c.continue();
        };
      });
      return Promise.all(rows.map(async (e) => ({
        id: e.id,
        item: {
          site: e.site, role: e.role, content: e.content, scope: e.scope, chat: e.chat, title: e.title, message_id: e.message_id || e.id, at: e.at,
          facts: (await wait(facts.index("episode").getAll(e.id))).map((f) => ({ subject: "user", predicate: f.predicate, value: f.value, exclusive: f.exclusive })),
        },
      })));
    });
  }
  /** Taken out because the program has it now, so nothing it replaced may come back. */
  async function handedOver(id) {
    return tx("readwrite", async (episodes, facts) => {
      for (const k of await wait(facts.index("episode").getAllKeys(id))) await wait(facts.delete(k));
      await wait(episodes.delete(id));
    });
  }

  return { remember, message, saveMany, savedLive, recall, status, why, old_info, chats, chat_info, usable, holds, mentions, feedback, forget, correct, add, listFacts, listMessages, exportAll, importAll, clear, oldest, handedOver };
})();
