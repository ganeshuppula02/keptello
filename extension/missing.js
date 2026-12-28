// What a new version of an answer silently lost or changed: numbers, dates, links, code, sections and table rows.
// A false alarm is worse than a miss here, so a detail counts as still there when its value turns up anywhere in the
// new text in any spelling, and as changed only when its surroundings are found exactly once in each text.
"use strict";

(() => {
  const SAME_TEXT = 0.35; // share of the shorter text's three-word runs that must be in both
  const MIN_WORDS = 60, MOST = 12, LONGEST = 80;
  const MANY = 4000; // above this many numbers the surroundings are not compared, to stay quick
  const TOO_MANY = 10000; // and above this many numbers are left out altogether: that is data, not an answer
  const setOf = (s) => new Set(s.trim().split(/\s+/));

  // ---------------------------------------------------------------- words

  const NO_SPACES = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Thai}ー]/u;
  const NO_SPACES_ALL = new RegExp(NO_SPACES.source, "gu");
  const STOP = setOf(`this that with from have will your their about into them they were been than then each more most some
    such only also very when what which there here would could should these those over under after before while where
    और का की के को में से है हैं पर यह वह लिए एक तक भी oder und eine einen einer sind wird nicht para como pour avec dans`);
  const spelled = new Map();
  /** British and American spelling fold to the same word. Both texts get it, so an odd result does no harm. */
  function fold(w) {
    let f = spelled.get(w);
    if (f !== undefined) return f;
    f = w.toLowerCase();
    if (f.length > 4) {
      f = f.replace(/is(e|ed|es|er|ers|ing|ation|ations)$/, "iz$1").replace(/ys(e|ed|es|er|ing)$/, "yz$1")
        .replace(/our(?=$|s$|ed$|ing$|ite$|ites$|able$|ful$|hood$)/, "or").replace(/([tb])re(s?)$/, "$1er$2")
        .replace(/ogue(s?)$/, "og$1").replace(/ll(ed|ing|er|ers)$/, "l$1").replace(/ence$/, "ense").replace(/^programme/, "program");
    } else if (f === "grey") f = "gray";
    if (spelled.size > 50000) spelled.clear();
    spelled.set(w, f);
    return f;
  }
  /** Lower-case words without punctuation; "#" stands for a number. A script without spaces gives one word a character. */
  function words(text) {
    if (NO_SPACES.test(text)) text = text.replace(NO_SPACES_ALL, " $& ");
    if (/['’]/.test(text)) text = text.replace(/(?<=\p{L})['’](?=\p{L})/gu, "");
    if (/\d[^\d\s]\d/.test(text)) text = text.replace(/(?<=\d)[,.'’](?=\d{3}(?!\d))/g, "");
    return (text.match(/[\p{L}\p{M}\p{N}_]+|#/gu) || []).map(fold);
  }
  const stem = (w) => (w.length > 4 ? w.replace(/(?:ies|es|s|ed|ing|y|e)$/, "") : w.replace(/(?<=..[^s])s$/, ""));
  const matters = (w) => (w.length >= 4 || (w.length === 3 && /[^\u0000-\u024f]/.test(w)) || NO_SPACES.test(w)) && !STOP.has(w) && !/^\d+$/.test(w);
  /** The words that say what a text is about. Characters go in pairs where words have no spaces. */
  function topic(list) {
    const out = new Set();
    list.forEach((w, i) => {
      if (NO_SPACES.test(w)) { if (i && NO_SPACES.test(list[i - 1])) out.add(list[i - 1] + w); }
      else if (matters(w)) out.add(stem(w));
    });
    return out;
  }
  const share = (part, whole) => {
    let n = 0;
    for (const x of part) if (whole.has(x)) n++;
    return part.size ? n / part.size : 0;
  };
  const ids = () => {
    const seen = new Map();
    return (w) => { let n = seen.get(w); if (n === undefined) seen.set(w, n = seen.size + 1); return n; };
  };
  function runs(list, id) {
    const out = new Set();
    let a = 0, b = 0;
    for (const w of list) {
      const c = id(/^\d+$/.test(w) ? "0" : w) % 131072;
      if (a) out.add((a * 131072 + b) * 131072 + c);
      a = b; b = c;
    }
    return out;
  }

  // ---------------------------------------------------------------- numbers

  const UNITS = new Map();
  // One line for each thing measured: words, how many of the smallest unit they are.
  for (const [base, list] of Object.entries({
    g: "mg milligram milligrams .001; g gm gms gram grams gramm grammes gramos ग्राम 1; kg kgs kilo kilos kilogram kilograms kilogramm किलो किलोग्राम 1000; oz ounce ounces !28.35; lb lbs !453.6; tonne tonnes tonnen 1e6",
    m: "mm .001; cm सेमी .01; m metre metres meter meters metros mètres मीटर 1; km kms kilometre kilometres kilometer kilometers किमी किलोमीटर 1000; ft foot feet !.3048; inch inches !.0254; mile miles mi !1609.3; yard yards !.9144",
    ml: "ml millilitre millilitres milliliter milliliters मिली 1; cl 10; dl 100; l litre litres liter liters litros लीटर 1000; tsp teaspoon teaspoons tl !5; tbsp tablespoon tablespoons el !15; cup cups tasse tassen कप !240",
    s: "ms millisecond milliseconds .001; s sec secs second seconds sekunden segundos secondes सेकंड 1; min mins minute minutes minuten minutos मिनट 分钟 60; h hr hrs hour hours stunde stunden hora horas heure heures घंटे घंटा घण्टे 小时 時間 3600; day days tag tage tagen día días dia dias jour jours दिन दिनों 天 86400; week weeks wk wks woche wochen semana semanas semaine semaines हफ्ते हफ़्ते सप्ताह 604800",
    mo: "month months monat monate monaten mes meses mois महीने महीना माह 1; year years yr yrs jahr jahre jahren año años an ans वर्ष साल 12",
    "%": "% percent pct prozent प्रतिशत फीसदी 1", C: "°c ℃ 1", F: "°f ℉ 1", x: "x × times fold गुना 1",
    MB: "kb .001; mb 1; gb 1000; tb 1e6", kmh: "km/h kmh kph 1; mph !1.609", kcal: "kcal cal cals calories kalorien 1",
    W: "w watt watts 1; kw 1000", kWh: "kwh 1", V: "v volt volts 1", m2: "m² sqm 1", ft2: "sqft ft² 1", px: "px pixels 1",
    "₹": "₹ rs inr rupee rupees रु रुपये रुपए रुपया 1", $: "$ usd dollar dollars 1", "€": "€ eur euro euros 1", "£": "£ gbp 1", "¥": "¥ jpy yen cny rmb yuan 円 元 1",
  })) for (const group of list.split(";")) {
    const names = group.trim().split(" "), size = names.pop();
    for (const n of names) UNITS.set(n, { base, size: +size.replace("!", ""), foreign: size[0] === "!" });
  }
  const MONEY = new Set("₹$€£¥");
  const TIMES = new Map(Object.entries({ k: 1e3, thousand: 1e3, tausend: 1e3, mil: 1e3, हजार: 1e3, हज़ार: 1e3, lakh: 1e5, lakhs: 1e5, lac: 1e5, lacs: 1e5, लाख: 1e5,
    crore: 1e7, crores: 1e7, cr: 1e7, करोड़: 1e7, million: 1e6, millions: 1e6, millionen: 1e6, millones: 1e6, mio: 1e6, mn: 1e6, billion: 1e9, billions: 1e9, bn: 1e9, 万: 1e4, 億: 1e8, 亿: 1e8 })
    .map(([w, n]) => [w.normalize("NFC"), n]));
  const COUNTED = new Map(Object.entries({ a: 1, an: 1, ein: 1, eine: 1, einem: 1, einer: 1, einen: 1, un: 1, une: 1, एक: 1, half: .5, quarter: .25, dozen: 12 }));
  for (const list of ["one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty",
    "eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf", "uno dos tres cuatro cinco seis siete ocho nueve diez", "un deux trois quatre cinq six sept huit neuf dix",
    "एक दो तीन चार पांच छह सात आठ नौ दस", "ek do teen char paanch chhe saat aath nau das"]) list.split(" ").forEach((w, i) => COUNTED.set(w, i + 1));
  for (const [n, list] of Object.entries({ 11: "onze", 12: "doce douze बारह", 15: "quince quinze fünfzehn पंद्रह पन्द्रह", 20: "veinte vingt zwanzig बीस", 30: "treinta trente dreißig तीस", 25: "पच्चीस", 50: "पचास", 100: "सौ" })) for (const w of list.split(" ")) COUNTED.set(w, +n);
  "thirty forty fifty sixty seventy eighty ninety hundred".split(" ").forEach((w, i) => COUNTED.set(w, 30 + 10 * i));
  const NOTHING = { base: "", size: 1 };
  const HALVES = { "½": .5, "¼": .25, "¾": .75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": .125 };
  const round = (n) => (Number.isInteger(n) && n < 1e6 ? n : Number.isFinite(n) ? +n.toPrecision(6) : 0);

  const NUMBER = /\d{1,3}(?:[ \u00a0\u202f'’]\d{3})+(?!\d)(?:[.,]\d{1,2}(?!\d))?|\d+(?:[.,]\d+)*/g;
  /** What "1,50,000", "1.500", "3,5" and "2.4.1" may stand for. */
  function valuesOf(t) {
    t = t.replace(/[ \u00a0\u202f'’]/g, "");
    if (t.length > 40) return [t];
    const comma = t.includes(","), dot = t.includes(".");
    if (!comma && !dot) return [t.length > 15 ? t : +t];
    if (comma && dot) {
      const last = Math.max(t.lastIndexOf(","), t.lastIndexOf("."));
      return [+`${t.slice(0, last).replace(/[.,]/g, "")}.${t.slice(last + 1)}`];
    }
    const parts = t.split(comma ? "," : "."), tail = parts[parts.length - 1];
    if (parts.length === 2) {
      const point = +parts.join("."), whole = +parts.join("");
      if (tail.length !== 3 || parts[0] === "0" || parts[0].length > 3) return [point];
      return comma ? [whole] : [point, whole];
    }
    if (tail.length === 3 && parts.slice(1).every((p) => p.length === 3 || (comma && p.length === 2))) return [+parts.join("")];
    return comma ? parts.map(Number) : [t];
  }

  const LABEL = /(?:^|[^\p{L}\p{M}])(?:steps?|phases?|days?|weeks?|sections?|chapters?|parts?|options?|items?|no|nos|nr|numbers?|fig|figure|tables?|pages?|questions?|levels?|tiers?|slides?|points?|versions?|rows?|months?|years?|rooms?|class|grade|stage|round|sprint|milestone|priority|tag|woche|schritt|jour|día|paso|दिन|चरण|भाग|अध्याय|第)[ \u00a0.:-]{0,2}$|#$/iu;
  const BEFORE = /(₹|\$|€|£|¥|(?<!\p{L})(?:rs\.?|inr|usd|us\$|eur|gbp|jpy))[ \u00a0]?$/iu;
  const AFTER = /^(\+?\)?[ \u00a0-]?)(%|₹|\$|€|£|¥|°[ ]?[CFcf]|℃|℉|×|分钟|小时|時間|天|円|元|万|億|亿|km\/h|sq\.? ?(?:ft|feet)(?!\p{L})|square feet|per cent|[\p{L}\p{M}]+[²]?)/u;

  // ---------------------------------------------------------------- dates

  const MONTHS = new Map();
  for (const list of ["jan feb mar apr may jun jul aug sep oct nov dec", "january february march april may june july august september october november december",
    "januar februar märz april mai juni juli august september oktober november dezember", "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre", "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
    "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre", "जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
    "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितम्बर अक्तूबर नवम्बर दिसम्बर"]) list.split(" ").forEach((w, i) => MONTHS.set(w.normalize("NFC"), i + 1));
  MONTHS.set("sept", 9);
  const M = `(?<![\\p{L}\\p{M}])(${[...MONTHS.keys()].sort((a, b) => b.length - a.length).join("|")})(?![\\p{L}\\p{M}])\\.?`;
  const MONTH_START = new RegExp([...new Set([...MONTHS.keys()].map((w) => w.slice(0, 3)))].join("|"), "i");
  const TH = "(?:st|nd|rd|th|\\.|er|º)?", TO = "[ ]?(?:-|–|—|to|bis|and|und|&|et|y|से|और)[ ]?", YEAR = "(?:19|20)\\d\\d(?!\\d)";
  const DAY_MONTH = new RegExp(`(?<![\\d.,:/])(\\d{1,2})${TH}(?:${TO}(\\d{1,2})${TH})?[ \\u00a0-]?(?:of |de )?${M}(?:,?[ -]?(?:de )?(${YEAR}|['’]\\d\\d(?!\\d)|(?<=-)\\d\\d(?!\\d)))?`, "giu");
  const MONTH_DAY = new RegExp(`${M}[ \\u00a0-](\\d{1,2})(?:st|nd|rd|th)?(?![\\d%]|[:.,]\\d)(?:${TO}(\\d{1,2})(?:st|nd|rd|th)?(?![\\d%]|[:.,]\\d))?(?:,?[ ](${YEAR}))?`, "giu");
  const MONTH_YEAR = new RegExp(`${M},?[ -]?(?:de )?(${YEAR}|['’]\\d\\d(?!\\d))`, "giu");
  const ISO = /(?<!\d)((?:19|20)\d\d)([-/.])(\d{1,2})\2(\d{1,2})(?!\d)/g;
  const NUMERIC = /(?<![\d./-])(\d{1,2})([-/.])(\d{1,2})\2((?:19|20)\d\d|\d\d)(?!\d|[./-]\d)/g;
  const SHORT_MONTH = /(?<![\d./-])(\d{1,2})\/((?:19|20)\d\d)(?![\d/])/g;
  const HAN_DATE = /(?:(\d{4})年)?(\d{1,2})月(?:(\d{1,2})[日号]?(?:(?:から|[〜～~–—至到-])(\d{1,2})[日号])?)?|(\d{4})年/g;
  const PHONE = /(?<![\d+])(?:\+\d{1,3}[ .-]?\(?\d[\d ().-]{5,16}\d|\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4})(?!\d)/g;
  const CLOCK = /(?<![\d:.])(\d{1,2})(?:[:.](\d\d))?[ \u00a0]?([ap])\.?m(?![\p{L}])\.?|(?<![\d:.])(\d{1,2})(?::|[ ]?h[ ]?)(\d\d)(?!\d|:\d|[ ]?m)|(?<![\d:.,])(\d{1,2})[ \u00a0]?(?:uhr|बजे|点|時)(?!間)/giu;
  const year = (y) => (!y ? 0 : /\d{4}/.test(y) ? +y.slice(-4) : 2000 + +y.slice(-2));

  /** Every number and date of one line or cell. "loose" are values that only count as still there, never as lost. */
  function scan(line, loose, inHeading) {
    const found = [];
    if (!/\d/.test(line) && !/[½¼¾⅓⅔⅛]/.test(line)) return found;
    let rest = line;
    const take = (at, end, item) => { found.push({ at, end, text: line.slice(at, end), ...item }); };
    const each = (re, fn) => {
      let hidden = "", from = 0, m;
      re.lastIndex = 0;
      while ((m = re.exec(rest))) {
        if (!m[0]) { re.lastIndex++; continue; }
        const text = m[0].replace(/[ .]+$/, ""), end = m.index + (fn.whole ? m[0].length : text.length);
        if (fn(m, m.index, end) === false) continue;
        hidden += rest.slice(from, m.index) + "\u0001".repeat(end - m.index);
        from = end;
      }
      if (from) rest = hidden + rest.slice(from);
    };
    const date = (at, end, y, m, d, both) => {
      if (m > 12 || (d && d > 31)) { [m, d] = [d, m]; both = false; }
      if (!m || m > 12 || d > 31) return false;
      take(at, end, { kind: "date", days: both && d <= 12 && d !== m ? [[m, d], [d, m]] : [[m, d || 0]], y });
    };
    const month = (w) => (w === "may" || w === "mar" ? 0 : MONTHS.get(w.toLowerCase()) || 0); // "12 may be enough"
    const both = (at, end, y, m, d1, d2) => {
      if (!m || !d1 || d1 > 31) return false;
      take(at, end, { kind: "date", days: [[m, d1]], y });
      if (d2 && d2 <= 31) take(at, end, { kind: "date", days: [[m, d2]], y });
    };
    const joined = /\d[-/. )]{1,2}\d/.test(line);
    if (joined) each(ISO, (m, at, end) => date(at, end, +m[1], +m[3], +m[4]));
    if (joined) each(NUMERIC, (m, at, end) => (+m[1] && +m[3] ? date(at, end, year(m[4]), +m[3], +m[1], m[2] !== ".") : false));
    if (joined) each(SHORT_MONTH, (m, at, end) => (+m[1] <= 12 ? date(at, end, +m[2], +m[1], 0) : false));
    if (line.includes("月") || line.includes("年")) each(HAN_DATE, (m, at, end) => {
      if (m[5]) take(at, end, { kind: "date", days: [[0, 0]], y: +m[5] });
      else return m[3] ? both(at, end, +m[1] || 0, +m[2], +m[3], +m[4]) : date(at, end, +m[1] || 0, +m[2], 0);
    });
    if (MONTH_START.test(line)) { // the long patterns only where they can match
      each(DAY_MONTH, (m, at, end) => both(at, end, year(m[4]), month(m[3]), +m[1], +m[2]));
      each(MONTH_DAY, (m, at, end) => both(at, end, year(m[4]), month(m[1]), +m[2], +m[3]));
      each(MONTH_YEAR, (m, at, end) => (month(m[1]) ? date(at, end, year(m[2]), month(m[1]), 0) : false));
    }
    if (joined) each(PHONE, (m, at, end) => {
      const digits = m[0].replace(/\D/g, "");
      if (digits.length < 9) return false;
      take(at, end, { kind: "number", v: [], phone: digits.slice(-9), unit: NOTHING });
    });
    if (/\d:\d|\d[ \u00a0]?[aph点時बu]|\d\.\d\d[ ]?[ap]/i.test(line)) each(CLOCK, (m, at, end) => {
      const h = +(m[1] || m[4] || m[6]), min = +(m[2] || m[5] || 0);
      if (h > 24 || min > 59) return false;
      const half = m[3] ? /p/i.test(m[3]) : h > 12 ? true : null;
      take(at, end, { kind: "number", v: [(h % 12) * 60 + min], unit: { base: "clock", size: 1 }, half, hour: min ? null : h, sum: half === null ? h * 3600 + min * 60 : 0 }); // 1:30 may be 90 minutes
    });

    // The numbers that are left, with what stands around them.
    let last = null, m;
    NUMBER.lastIndex = 0;
    while (found.length <= TOO_MANY && (m = NUMBER.exec(rest))) {
      let at = m.index, end = at + m[0].length, v = valuesOf(m[0]);
      const ahead = rest.slice(end, end + 24), lead = rest.slice(Math.max(0, at - 14), at);
      const plain = v.length === 1 && /^\d+$/.test(m[0]);
      let weak = v.length > 2, unit = NOTHING, money = BEFORE.exec(lead), grown = 1, fraction;
      if (plain && (fraction = /^(?:([ ]\d)\/(\d)|\/(\d{1,2}))(?![\d/])/.exec(ahead))) { // 1 1/2, 3/4
        v = fraction[1] ? [v[0] + fraction[1] / fraction[2]] : [v[0] / fraction[3], ...v];
        if (!fraction[1]) weak = true;
        end += fraction[0].length;
      } else if (HALVES[ahead[0]] || HALVES[ahead[1]] && ahead[0] === " ") {
        const n = HALVES[ahead[0]] ? 1 : 2;
        v = [v[0] + HALVES[ahead[n - 1]]];
        end += n;
      }
      NUMBER.lastIndex = end;
      if (money) {
        at -= money[0].length;
        unit = UNITS.get(money[1].toLowerCase().replace(/^us\$/, "$").replace(".", ""));
      }
      let next = AFTER.exec(rest.slice(end, end + 24)), attached = false;
      const word = () => next && next[2].toLowerCase().normalize("NFC");
      if (next) {
        const w = word();
        let by = next[1].endsWith("-") ? 0 : TIMES.get(w) || (/^(M|MM|Mio|Mrd)$/.test(next[2]) ? (next[2] === "Mrd" ? 1e9 : 1e6) : 0);
        if (!by && money && /^[mlbt]$/i.test(w)) by = { m: 1e6, l: 1e5, b: 1e9, t: 1e12 }[w.toLowerCase()];
        if (by) {
          grown = by;
          v = v.map((x) => (typeof x === "number" ? x * by : x));
          end += next[0].length;
          const more = NO_SPACES.test(w) && /^\d{1,4}(?![\d.,])/.exec(rest.slice(end, end + 5)); // 1万8000
          if (more) { v = v.map((x) => x + +more[0]); end += more[0].length; }
          if (rest[end] === ".") end += /^\.[ ]/.test(rest.slice(end, end + 2)) && w.length < 4 ? 1 : 0;
          next = AFTER.exec(rest.slice(end, end + 24));
        }
      }
      if (next && !money) {
        const w = word().replace(/° /, "°"), u = UNITS.get(/^sq/.test(w) ? "sqft" : w === "per cent" ? "%" : w);
        // "1920x1080" is not "1920 times", and "5 s" at the end of "1990s" is no second
        if (u && !(u.base === "x" && /^[ ]?\d/.test(rest.slice(end + next[0].length))) && !(w === "s" && !next[1] && plain && v[0] >= 1000) && !(w === "an" || w === "el")) {
          unit = u;
          end += next[0].length;
        } else if (/[a-z]/i.test(next[2][0]) && !next[1]) attached = true;
      }
      const sizes = v.map((x) => (typeof x === "number" ? round(x * unit.size) : x));
      const bare = !unit.base, whole = plain && grown === 1;
      const kin = /^[ ]?(?:-|–|—|to|bis|से)[ ]?$/.test(last ? rest.slice(last.end, at) : "x") ? last : null; // 10 to 15 kg, $40-45k
      if (kin && !kin.named) {
        if (!kin.unit.base && kin.kind === "number" && (unit.base || grown > 1)) {
          kin.v = [...kin.v, ...kin.v.map((x) => (typeof x === "number" ? round(x * grown * unit.size) : x))];
          kin.weak = kin.weak || !unit.base;
          kin.unit = unit;
        } else if (bare && MONEY.has(kin.unit.base)) {
          unit = kin.unit;
          if (grown > 1) kin.v = [...kin.v, ...kin.v.map((x) => (typeof x === "number" ? round(x * grown) : x))]; // ₹1-2 lakh
        }
      }
      if (attached || (!money && /[\p{L}_][-–]?$/u.test(lead) && !NO_SPACES.test(lead.slice(-1)))) { // A4, Q3, 3D, 1st
        sizes.forEach((x) => loose.add(x));
        last = { named: true, end };
        continue;
      }
      if (bare && whole && (LABEL.test(lead) || kin?.named)) { // Step 3, Day 2-4, FY2025-26
        sizes.forEach((x) => loose.add(x)); last = { named: true, end }; continue; }
      if (bare && whole && m[0].length === 2 && /['’]$/.test(lead)) { // Q2'25
        take(at, end, { kind: "date", days: [[0, 0]], y: 2000 + v[0], weak: true });
        last = null;
        continue;
      }
      if (bare && whole && m[0].length === 4 && v[0] >= 1900 && v[0] < 2100) {
        const short = /^[-–/]\d\d(?!\d)/.exec(rest.slice(end, end + 4));
        if (short) NUMBER.lastIndex = end += 3;
        take(at, end, { kind: "date", days: [[0, 0]], y: v[0], weak: inHeading || /^s/.test(ahead) });
        last = null;
        continue;
      }
      weak = weak || (bare && grown === 1 && typeof v[0] === "number" && v[0] <= 12 && Number.isInteger(v[0]))
        || v[0] === 0 || (!money && v[0] === 1) || (unit.base === "%" && v[0] === 100)
        || (bare && /^\d{1,2}\.\d\d?$/.test(m[0]) && rest[end] === "."); // "am 12.03." may be a date
      if (fraction && !fraction[1] && unit.base) weak = false;
      take(at, end, { kind: "number", v: sizes, unit, weak });
      last = found[found.length - 1];
      NUMBER.lastIndex = Math.max(NUMBER.lastIndex, end);
    }
    if (/[½¼¾⅓⅔⅛]/.test(rest) && found.length < MANY) for (const c of rest.matchAll(/(?<![\d ])[½¼¾⅓⅔⅛]|(?<!\d) [½¼¾⅓⅔⅛]/g)) {
      const at = c.index + c[0].length - 1, next = AFTER.exec(rest.slice(at + 1, at + 25)), u = next && UNITS.get(next[2].toLowerCase());
      take(at, at + 1 + (u ? next[0].length : 0), { kind: "number", v: [round(HALVES[line[at]] * (u ? u.size : 1))], unit: u || NOTHING, weak: !u });
    }
    found.sort((a, b) => a.at - b.at);
    for (let i = 1; i < found.length; i++) { // 21 hours and 30 minutes, 5 ft 8 inches
      const a = found[i - 1], b = found[i];
      if (a.unit?.base && a.unit.base === b.unit?.base && a.unit.size > b.unit.size && /^,?[ ]?(?:and|und|y|et|e|और)?[ ]?$/.test(line.slice(a.end, b.at))) a.sum = b.sum = round(a.v[0] + b.v[0]);
    }
    return found;
  }

  // ---------------------------------------------------------------- reading a text

  const DIGITS = /[\u0660-\u0669\u06f0-\u06f9\u0966-\u096f\u09e6-\u09ef\uff10-\uff19]/g;
  const zero = (c) => { const n = c.charCodeAt(0); return String((n >= 0xff10 ? n - 0xff10 : n >= 0x9e6 ? n - 0x9e6 : n >= 0x966 ? n - 0x966 : n >= 0x6f0 ? n - 0x6f0 : n - 0x660)); };
  const URL_TEXT = /https?:\/\/[^\s<>"`|\\]+/gi;
  const EMAIL = /(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,5}/g;
  const NAMES = [
    /^\s*(?:export\s+)?(?:default\s+)?(?:pub\s+)?(?:public\s+|private\s+|protected\s+|static\s+|abstract\s+|final\s+|async\s+){0,4}(?:def|function\*?|func|fun|fn|class|interface|struct|enum|trait)\s+([\p{L}_$][\p{L}\p{N}_$]{1,80})/u,
    /^(?:export\s+)?(?:const|let|var)\s+([\p{L}_$][\p{L}\p{N}_$]{1,80})\s*[=:]/u,
    /^\s{0,8}(?:const|let|var)\s+([\p{L}_$][\p{L}\p{N}_$]{1,80})\s*=\s*(?:async\s*)?(?:function|\([^()]{0,200}\)\s*=>|\w{1,40}\s*=>)/u,
    /^([A-Z][A-Z0-9_]{2,80})\s*=/,
    /^\s*(?:public|private|protected)\s+(?:static\s+|final\s+|async\s+){0,3}[\w<>[\],.?]{1,80}\s+([\w$]{2,80})\s*\(/,
    /^\s*create\s+(?:or\s+replace\s+)?(?:table|view|function|procedure)\s+(?:if\s+not\s+exists\s+)?["`]?([\w.]{2,80})/i,
  ];
  const plainName = (n) => n.toLowerCase().replace(/[_$]/g, "");
  /** One address, however it is written. */
  function address(url) {
    url = url.replace(/[\s.,;:!?'"”’*_…।。，、]+$/, "").replace(/^mailto:/i, "");
    while (url.endsWith(")") && url.split("(").length < url.split(")").length && url.length < 3000) url = url.slice(0, -1);
    let [path, query = ""] = url.replace(/^https?:\/\//i, "").replace(/^www\./i, "").split("#")[0].split(/\?(.*)/s);
    query = query.split("&").filter((p) => p && !/^(utm_|gclid|fbclid|ref=|source=)/i.test(p)).join("&");
    path = path.replaceAll("&amp;", "&").replaceAll("%28", "(").replaceAll("%29", ")");
    const slash = path.indexOf("/");
    path = slash < 0 ? path.toLowerCase() : path.slice(0, slash).toLowerCase() + path.slice(slash);
    return path.replace(/(?<!\/)\/+$/, "") + (query && `?${query}`);
  }

  function read(text) {
    const doc = { items: [], loose: new Set(), links: [], emails: [], names: [], sections: [], rows: [], lines: [], code: false, all: [], codeWords: new Set(), closing: 0 };
    text = text.normalize("NFC").replace(/\r\n?/g, "\n").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u200b-\u200d\ufeff]/g, (c) => (c === "\u200d" || c === "\u200c" ? c : "")).replace(DIGITS, zero);
    const raw = text.split("\n");
    doc.raw = raw;
    let fence = null, header = null, section = { title: "", key: "", level: 0, words: [], from: 0 };
    const start = section;
    /** The line without its marks. Addresses are kept aside, and inline code sits between \u0002 and \u0003. */
    const clean = (s) => {
      if (s.includes("](")) s = s.replace(/!?\[([^[\]]{0,400})\]\(<?((?:https?:\/\/|mailto:)[^\s()<>]*(?:\([^\s()]*\)[^\s()<>]*){0,3})>?(?:[ ]"[^"]{0,200}")?\)/gi, (all, t, url) => {
        (/^mailto/i.test(url) ? doc.emails : doc.links).push({ text: url.replace(/^mailto:/i, ""), section });
        return /^\W*\d+\W*$/.test(t) || /^https?:/i.test(t) ? " " : t;
      });
      if (/https?:/i.test(s)) s = s.replace(URL_TEXT, (u) => {
        u = u.replace(/[.,;:!?'"”’*_…\])।。，、]+$/, (x) => (x[0] === ")" && u.includes("(") ? ")" : ""));
        doc.links.push({ text: u, section });
        return " ";
      });
      if (s.includes("@")) s = s.replace(EMAIL, (e) => { doc.emails.push({ text: e.replace(/[._-]+$/, ""), section }); return " "; });
      if (s.includes("`")) s = s.replace(/(?<!`)`{1,3}([^`]{1,400})`{1,3}/g, "\u0002$1\u0003");
      if (s.includes("<")) s = s.replace(/<\/?[a-z][^<>]{0,200}>/gi, " ");
      if (s.includes("[")) s = s.replace(/\[\^?\d{1,3}\]/g, "");
      if (s.includes("\\")) s = s.replace(/\\([^\w\s])/g, "$1");
      s = s.replace(/\*+|~~+|`+/g, "");
      if (s.includes("_")) s = s.replace(/_+/g, (u, at) => (/[\p{L}\p{N}]/u.test(s[at - 1] || "") && /[\p{L}\p{N}]/u.test(s[at + u.length] || "") ? u : ""));
      return s;
    };
    const add = (line, where) => {
      let looked = line;
      if (line.includes("\u0002")) looked = line.replace(/\u0002[^\u0003]*\u0003/g, (c) => {
        for (const n of c.match(NUMBER) || []) valuesOf(n).forEach((v) => doc.loose.add(v));
        return "\u0001".repeat(c.length);
      });
      const items = doc.items.length > TOO_MANY ? [] : scan(looked, doc.loose, where.heading);
      for (const it of items) it.text = it.text.replace(/\u0001/g, "").trim();
      const place = { line, items, section, ...where };
      items.forEach((it, i) => { it.place = place; it.nth = i; doc.items.push(it); });
      return place;
    };
    const open = (title, level, i) => {
      section = { title: title.trim(), level, from: doc.all.length, line: i };
      section.words = words(title);
      section.key = section.words.join(" ");
      doc.sections.push(section);
    };
    raw.forEach((line, i) => {
      const mark = /^\s{0,12}(?:>\s?)?(`{3,}|~{3,})(.*)$/.exec(line);
      if (mark && (fence ? mark[1][0] === fence[0] && mark[1].length >= fence.length && !mark[2].trim() : !mark[2].includes("`"))) {
        fence = fence ? null : mark[1];
        doc.code = true;
        header = null;
        return;
      }
      if (fence) {
        line = line.slice(0, 2000);
        for (const re of NAMES) {
          const m = re.exec(line);
          if (m && !/^__|^(main|_+)$/.test(m[1])) { doc.names.push({ text: m[1], section }); break; }
        }
        for (const n of line.match(NUMBER) || []) valuesOf(n).forEach((v) => doc.loose.add(v));
        for (const w of line.match(/[\p{L}\p{N}_$]+/gu) || []) doc.codeWords.add(plainName(w));
        for (const w of words(line)) doc.all.push(w);
        return;
      }
      if (!line.trim()) { header = null; return; }
      if (/^[ \t|:+-]+$/.test(line)) { // the line under a table's header, or a rule
        if (line.includes("|") && line.includes("-") && !header && i && raw[i - 1].includes("|")) header = cells(raw[i - 1]).map((c) => words(clean(c)).join(" "));
        return;
      }
      const isNext = raw[i + 1] !== undefined && raw[i + 1].length < 400 ? raw[i + 1] : "";
      if (header && line.includes("|")) {
        const own = cells(line).map(clean), row = { cells: own, section, words: own.map(words) };
        row.label = row.words.findIndex((w) => w.some((x) => /[^\d#]/.test(x)));
        row.places = own.map((c, col) => add(c, { row, col, header: header[col] || String(col), text: c }));
        doc.rows.push(row);
        for (const w of row.words) { doc.lines.push(w.join(" ")); for (const x of w) doc.all.push(x); }
        return;
      }
      header = null;
      if (line.includes("|") && /^[ \t|:-]+$/.test(isNext) && isNext.includes("-") && isNext.includes("|")) { // a table's header
        const w = words(clean(line));
        for (const x of w) doc.all.push(x);
        for (const c of cells(line)) doc.lines.push(words(c).join(" "));
        return;
      }
      const hash = /^\s{0,3}(#{1,6})\s+(\S.*)$/.exec(line);
      const bold = !hash && /^\s{0,3}(?:\*\*|__)([^*_]{2,80})(?:\*\*|__):?\s*$/.exec(line);
      const under = !hash && !bold && line.length < 120 && /^(=+|-{3,})\s*$/.exec(isNext) && !/^\s*[-*+|]/.test(line);
      let s = hash ? hash[2].replace(/\s#+\s*$/, "") : line.replace(/^\s*(?:>\s?){0,5}(?:[-*+•]\s+)?(?:\[[ xX]\]\s+)?/, "");
      s = clean(s).replace(hash || bold || under ? /^\s*(?:\d{1,3}(?:\.\d{1,3}){0,3}[.):]?|[(]\d{1,3}[)])\s+(?=[^\d%])/ : /^\s*(?:\d{1,3}(?:\.\d{1,3}){1,3}[.)]?(?=\s+\p{Lu})|\d{1,3}[.)]|[(]\d{1,3}[)])\s+/u, "");
      if (hash || bold || under) open(s.replace(/[\u0002\u0003]/g, "").replace(/[:\s]+$/, ""), hash ? hash[1].length : bold ? 7 : isNext[0] === "=" ? 1 : 2, i);
      const titled = !!(hash || bold || under);
      if (titled || /^\s*(?:[-*+•>|]|\d{1,3}[.)])\s/.test(line)) doc.closing = 0;
      else if (!i || !raw[i - 1].trim()) doc.closing = doc.all.length;
      add(s, { heading: titled });
      const w = words(s);
      doc.lines.push(w.join(" "));
      for (const x of w) doc.all.push(x);
    });
    doc.sections.forEach((s, i) => {
      s.end = doc.closing > s.from + s.words.length ? doc.closing : doc.all.length; // the last words belong to no section
      for (let j = i + 1; j < doc.sections.length && j < i + 400; j++) if (doc.sections[j].level <= s.level) { s.end = doc.sections[j].from; break; }
    });
    start.end = 0;
    return doc;
  }
  const cells = (line) => line.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "").split(/(?<!\\)\|/);

  // ---------------------------------------------------------------- is it still there?

  function finder(doc) {
    const values = new Map(), days = new Map(), months = new Map(), years = new Set(), phones = new Set(), measured = new Map();
    const put = (map, k, v) => { let s = map.get(k); if (!s) map.set(k, s = new Set()); s.add(v); };
    for (const it of doc.items) {
      if (it.kind === "date") {
        years.add(it.y);
        for (const [m, d] of it.days) if (m) { put(months, m, it.y); if (d) put(days, m * 100 + d, it.y); }
      } else if (it.phone) phones.add(it.phone);
      else for (const v of it.v) {
        put(values, v, it.unit.base === "clock" ? `clock${it.half ?? ""}` : it.unit.base);
        if (it.sum) put(values, it.sum, it.unit.base === "clock" ? "s" : it.unit.base);
        if (it.unit.base) { // apart by system: metric and the other one
          const key = it.unit.base + !!it.unit.foreign, list = measured.get(key);
          if (!list) measured.set(key, [it]);
          else if (list.length < 500) list.push(it);
        }
      }
    }
    for (const v of doc.loose) put(values, v, "");
    // "12 and 15 March", a day in a list under "March", "fifteen minutes": found here so that nobody is alarmed.
    let digits = null;
    const written = () => {
      if (digits !== null) return;
      const text = doc.raw.join("\n");
      digits = (text.replace(/[ ().\-–]+/g, "").match(/\d{7,}/g) || []).join(" ");
      if (/hour and a half|anderthalb stunden/i.test(text)) put(values, 5400, "s");
      let head = 0;
      for (const line of doc.raw) {
        if (line.length > 5000) continue;
        const list = (line.match(/[\p{L}\p{M}]+|\d+/gu) || []).map((w) => w.toLowerCase());
        const here = list.map((w) => MONTHS.get(w)).filter(Boolean);
        if (here.length && /^\s*[#*]/.test(line)) head = here[0];
        for (const w of list) if (/^\d{1,2}$/.test(w)) for (const m of here.length ? here.slice(0, 4) : head ? [head] : []) put(days, m * 100 + +w, 0);
        list.forEach((w, i) => {
          const n = COUNTED.get(w);
          if (!n) return;
          const ones = n >= 20 && n < 100 && COUNTED.get(list[i + 1]); // twenty-five
          if (ones && ones < 10) put(values, n + ones, "");
          const u = UNITS.get(list[i + 1]);
          if (u) put(values, round(n * u.size), u.base);
          else if (n > 1) put(values, n, "");
        });
      }
    };
    const nearYear = (set, y) => !!set && (!y || set.has(y) || set.has(0));
    const has = (it) => {
      if (it.kind === "date") return it.days.some(([m, d]) => (d ? nearYear(days.get(m * 100 + d), it.y) : m ? nearYear(months.get(m), it.y) : years.has(it.y)));
      if (it.phone) return phones.has(it.phone);
      if (it.sum && values.get(it.sum)?.has(it.unit.base === "clock" ? "s" : it.unit.base)) return true;
      const base = it.unit.base;
      if (base === "%" ? values.get(round(it.v[0] / 100))?.has("") : !base && it.v[0] < 1 && values.get(round(it.v[0] * 100))?.has("%")) return true; // 6% and 0.06
      return it.v.some((v) => {
        const units = values.get(v);
        if (base === "clock") return !!units && (units.has("clock") || (it.half === null ? units.has("clocktrue") || units.has("clockfalse") : units.has(`clock${it.half}`)));
        const alike = { g: "ml", ml: "g" }[base]; // cooks weigh water
        return !!units && (!base || units.has("") || units.has(base) || (!!alike && units.has(alike)));
      }) || (it.hour != null && !!values.get(it.hour)?.has(""));
    };
    return {
      quick: has,
      slow(it) {
        written();
        if (has(it)) return true;
        const bare = (it.phone || it.text.replace(/\D/g, ""));
        if (it.kind === "number" && bare.length >= 5 && digits.includes(bare)) return true;
        if (it.kind === "date" && it.y && !it.days[0][0]) return doc.loose.has(it.y);
        // 350°F and 180°C, 1 lb and 450 g: the same thing in other units, rounded
        if (it.kind !== "number" || !it.v.length || typeof it.v[0] !== "number") return false;
        const warm = { C: "F", F: "C" }[it.unit.base], a = it.v[0];
        if (warm) return (measured.get(`${warm}false`) || []).some((o) => Math.abs((warm === "F" ? a * 1.8 + 32 : (a - 32) / 1.8) - o.v[0]) <= (warm === "F" ? 10 : 6));
        return (measured.get(it.unit.base + !it.unit.foreign) || []).some((o) => Math.abs(o.v[0] - a) <= .06 * a);
      },
    };
  }
  /** Do two numbers or dates say the same? */
  function same(a, b) {
    if (a.kind !== b.kind) return false;
    if (a.kind === "date") return (!a.y || !b.y || a.y === b.y) && a.days.some(([m, d]) => b.days.some(([n, e]) => (m === n || !m || !n) && (d === e || !d || !e)));
    if (a.phone || b.phone) return a.phone === b.phone;
    if (a.unit.base && b.unit.base && a.unit.base !== b.unit.base) return false;
    if (a.unit.base === "clock" && a.half != null && b.half != null && a.half !== b.half) return false;
    return a.v.some((v) => b.v.includes(v)) || (a.hour != null && b.v.includes(a.hour)) || (b.hour != null && a.v.includes(b.hour));
  }

  // ---------------------------------------------------------------- the same surroundings

  /** What stands around a number, in the few ways that make it sure to be the same place in the other text. */
  function surroundings(it) {
    const { place } = it, out = [], shape = it.kind === "date" ? `d${it.days[0].filter(Boolean).length}` : it.phone ? "p" : "n";
    const count = place.items.length;
    if (place.row) {
      const { row, col, header } = place;
      if (row.label >= 0 && row.label !== col && !/^(no|nr|rank|priority|order|step|s no|sr no|)$/.test(header)) {
        const label = row.words[row.label].join(" ");
        out.push(`t${shape}|${label}|${header}|${it.nth}/${count}`);
        if (row.cells.length === 2) out.push(`l${shape}|${label}|${count}`);
      }
      return out;
    }
    if (it.nth && place.items[it.nth - 1].at === it.at) return out; // the second day of "12-15 March"
    const show = (from, to) => { // the words around it, with other numbers as "#"
      let s = "", at = from;
      for (let i = Math.max(0, it.nth - 12); i < Math.min(count, it.nth + 13); i++) {
        const o = place.items[i];
        if (o.end <= at || o.at >= to) continue;
        s += `${place.line.slice(at, Math.max(at, o.at))} # `;
        at = o.end;
      }
      return s + place.line.slice(at, Math.max(at, to));
    };
    const from = Math.max(0, it.at - 70), to = Math.min(place.line.length, it.end + 70);
    const left = show(from, it.at), right = show(it.end, to);
    const colon = /^([^:=]{2,60})(?:[:=：]|\s[-–—])[\s~≈]*(?:about |approx\.? |around |up to )?$/i.exec(left);
    if (colon && !from) { const w = words(colon[1]); if (w.some((x) => /[^\d#]/.test(x))) out.push(`l${shape}|${w.join(" ")}|${count}`); }
    const l = words(left), r = words(right);
    if (from) l.shift();
    if (to < place.line.length) r.pop();
    const ok = (list) => list.some((w) => matters(w)), a = l.slice(-2), b = r.slice(0, 2);
    const stops = !r.length || /^[\s)"”]*[.;!?।。](?:\s|$)/.test(right), starts = !l.length;
    if (a.length === 2 && b.length === 2 && ok(a) && ok(b)) out.push(`w${shape}|${a.join(" ")}|${b.join(" ")}`);
    if (l.length > 2 && r.length > 2 && (ok(l.slice(-3)) || ok(r.slice(0, 3)))) out.push(`w${shape}|${l.slice(-3).join(" ")}|${r.slice(0, 3).join(" ")}`);
    if (l.length > 2 && r.length && ok(l.slice(-3)) && ok(r.slice(0, 1))) out.push(`x${shape}|${l.slice(-3).join(" ")}|${r[0]}`);
    if (r.length > 2 && l.length && ok(r.slice(0, 3)) && ok(l.slice(-1))) out.push(`y${shape}|${l[l.length - 1]}|${r.slice(0, 3).join(" ")}`);
    if (stops && l.length > 1 && ok(l.slice(-3))) out.push(`e${shape}|${l.slice(-3).join(" ")}`);
    if (starts && r.length > 2 && ok(r.slice(0, 3))) out.push(`b${shape}|${r.slice(0, 3).join(" ")}`);
    return out;
  }
  const ONCE = (doc) => { // surroundings -> the only number that has them (null when there are more)
    const map = new Map();
    const put = (k, it) => map.set(k, map.has(k) ? null : it);
    for (const it of doc.items) for (const k of (it.keys = surroundings(it))) { put(k, it); if (it.place.section.key) put(`${it.place.section.key}§${k}`, it); }
    return map;
  };
  /** Pairs of a number and the one that took its place. */
  function replaced(old, now, still) {
    const out = new Map();
    if (old.items.length > MANY || now.items.length > MANY || !old.items.length || !now.items.length) return out;
    const was = ONCE(old), is = ONCE(now), used = new Set();
    const titles = (doc) => new Set(doc.sections.map((s) => s.key)), oldTitles = titles(old), newTitles = titles(now);
    for (const it of old.items) {
      for (const key of it.keys.flatMap((k) => (it.place.section.key ? [`${it.place.section.key}§${k}`, k] : [k]))) {
        const to = is.get(key);
        if (!to || was.get(key) !== it || used.has(to)) continue;
        if (same(it, to)) break; // the same place says the same: nothing changed here
        const a = it.place.section.key, b = to.place.section.key;
        if (a !== b && (newTitles.has(a) || oldTitles.has(b))) continue;
        const u = it.unit?.base, v = to.unit?.base;
        if (u && v && u !== v && !(MONEY.has(u) && MONEY.has(v))) continue;
        if (MONEY.has(u) !== MONEY.has(v) && u !== v && !/^[^§]*§?t/.test(key)) continue; // $500 and "3 nights" are different things
        // The old value is still in the text somewhere: only a label or a table cell is sure enough.
        if (still(it) && (!/^(?:[^§]*§)?[tlw][dnp]/.test(key) || to.place.items.some((o) => same(o, it)) || it.place.items.some((o) => same(o, to)))) continue;
        used.add(to);
        out.set(it, to);
        break;
      }
    }
    return out;
  }

  // ---------------------------------------------------------------- "rest of the code unchanged"

  const REST = "(?:code|codes|file|script|functions?|methods?|class|classes|components?|imports?|logic|implementation|document|doc|sections?|text|content|table|lists?|rows?|items|entries|steps|chapters?|paragraphs?|styles|routes|config|module|page|plan|report|answer)";
  const LEFT_OUT = [
    new RegExp(`^(?:the |your |all |all the )?(?:rest|remainder) of (?:the |your |my )?(?:\\w+ ){0,2}${REST}(?![\\p{L}])[^.]{0,45}$`, "iu"),
    new RegExp(`^(?:the |your |all |all the |keep |other |all other )?(?:existing|remaining|previous|original|other|unchanged)(?: \\w+){0,2} ${REST}(?![\\p{L}]).{0,20}(?:here|unchanged|the same|as before|as is|omitted|above|as above)$`, "iu"),
    new RegExp(`^.{0,60}(?<![\\p{L}])${REST} (?:(?:is|are|remains?|stays?|kept|left) )?(?:unchanged|the same|as before)(?: (?:as|from) .{3,40})?$`, "iu"),
    new RegExp(`^(?:the |your )?(?:existing|remaining|previous) (?:code|${REST})$`, "iu"),
    /^(?:.{0,40} )?(?:omitted|truncated|shortened|abbreviated) for (?:brevity|clarity|space)$/i,
    /^(?:same|unchanged|identical) (?:as|from) (?:before|above|the original|original|previous(?: version)?)$/i,
    /^(?:everything|all) else (?:\w+ )?(?:unchanged|the same|as before)$/i,
    /^(?:der )?rest (?:des|der|vom) .{2,30}(?:unverändert|gleich|wie zuvor|bleibt.{0,12})$|^(?:le )?reste du .{2,30}(?:inchangé|identique)$|^(?:el )?resto del? .{2,30}(?:sin cambios|igual|permanece igual)$/i,
    /^बाकी .{2,30}(?:वही|वैसा ही|समान|पहले जैसा).{0,8}$|^(?:其余|其他|剩余|以下|后续).{0,14}(?:不变|相同|省略|保持不变|同上)$|^(?:残り|以降|その他).{0,14}(?:変更なし|同じ|省略|そのまま)$/,
  ];
  const DOTTED = /^(?:the |your |all )?(?:rest|existing|remaining|previous|unchanged|same as|same|as before|other|omitted|continues?|truncated|remainder)(?![\p{L}])|(?:unchanged|as before|omitted|stays? the same|remains? the same|for brevity)$/iu;
  /** Lines that stand in for something that was left out. */
  function leftOut(doc, before) {
    const out = [], known = new Set(before.raw.map((l) => l.trim().toLowerCase()));
    let fenced = false;
    for (const line of doc.raw) {
      const t = line.trim();
      if (/^(?:`{3}|~{3})/.test(t)) { fenced = !fenced; continue; }
      if (t.length < 3 || t.length > 160 || known.has(t.toLowerCase())) continue;
      if (/^\|(?:\s*(?:\.{3}|…)\s*\|){2,20}$/.test(t) || /^[*_]{0,2}[[(](?:\.{3}|…)[\])][*_]{0,2}$/.test(t)) { out.push(t); continue; }
      const open = /^(?:#+|\/\/+|\/\*+|\{\/\*|<!--|--|%|;|'|[[(]|\*+[[(]?|_[[(]?|\.{3}|…)/.exec(t);
      if (!open) continue;
      const body = t.replace(/^[\s#/*{<!\-%;'[(_]+/, "").replace(/[\s*/}\->\])_]+$/, "");
      const dots = /^(?:\.{3}|…)/.test(body);
      const core = body.replace(/^[.…\s([]+/, "").replace(/[.…\s)\]:]+$/, "");
      if (core.length < 3) continue;
      if (dots ? DOTTED.test(core) || LEFT_OUT.some((re) => re.test(core)) : (fenced || !/^#/.test(t) || /unchanged|same|as before/i.test(core)) && LEFT_OUT.some((re) => re.test(core))) out.push(t);
    }
    return [...new Set(out)];
  }

  // ---------------------------------------------------------------- what was asked for

  const NOT = /(?:\b(?:do not|don['’]?t|dont|never|without|not|nicht|ohne|mat)\b|मत|बिना|不要|别)/i;
  const SHORTEN = /(?<!too )\bshorter\b|\bshorten|\bsummari[sz]e|\bcondens|\bconcise|\bbriefer\b|\btrim\b|\btl;?dr\b|\bcut (?:it |this )?down\b|\bcompress\b|\bless detail|\bin (?:one|\d+) (?:words?|sentences?|lines?|paragraphs?|bullets?)\b|\bone[- ]pager?\b|(?<!\p{L})(?:kürz|zusammenfass|zusammenzufass|knapper|fass )|raccourci|plus court|résume|resum[ei]|resumir|acorta|más corto|mais curto|encurt|accorci|riassum|più breve|\bchh?ot[aei]\b|sankshep|छोटा|छोटी|छोटे|संक्षिप्त|संक्षेप|सारांश|कम शब्द|缩短|简短|总结|概括|精简|摘要|短く|要約|簡潔|줄여|요약|짧게|сократ|короче|кратк|اختصر|لخص/iu;
  const SHORT_NOUN = /\b(?:make|keep|get|want|need|give|turn|in|as)\b.{0,40}\b(?:short|brief|summary|crisp)\b|^\W*(?:short|brief|summary)\b|\bsummary (?:only|please)\b/i;
  const ADDING = /\b(?:add|include|insert|append|with|write)\b.{0,30}\b(?:short|brief|summary|concise|summari[sz]e)/i;
  const PART = /(?:\b(?:only|just)\b (?:the|give|show|send|keep|list|return|need|want)|\bkeep only\b|\bnur (?:den|die|das)\b|केवल|सिर्फ|\bsirf\b|只要|只需|だけ)/i;
  const EDITING = /\b(?:change|update|edit|fix|modify|replace|rewrite|correct|add|move)\b.{0,25}\b(?:only|just)\b|\b(?:only|just)\b.{0,20}\b(?:change|update|edit|fix|modify|replace|correct|add)\b/i;
  const REMOVE = /\b(?:remove|delete|drop|without|no|omit|strip|exclude|skip|take out|get rid|leave out|cut|hide|ohne|entfern\w*|lösch\w*|streich\w*|sans|supprim\w*|enl[eè]v\w*|sin|elimina\w*|quita\w*|hata\w*|nikal\w*)\b|हटा|निकाल|बिना|删|去掉|移除|削除|消し|なし/i;
  const CHANGE = /\b(?:change|replace|update|rename|merge|combine|swap|convert|rewrite|move|turn|instead|make|set|reduce|increase|lower|raise|cheaper|ersetze|ändere|badal\w*)\b|बदल|改|変更/i;
  const WHOLE_KINDS = {
    link: /\b(?:links?|urls?|sources?|citations?|references|hyperlinks?|quellen)\b|लिंक|链接|リンク/i,
    email: /\b(?:e-?mails?|contact details|personal (?:data|details|information))\b|ईमेल/i,
    number: /\b(?:numbers|figures|prices|costs|amounts|statistics|stats|quantities|preise|zahlen|precios|prix)\b|कीमत|价格|数字/i,
    date: /\b(?:dates|timeline|schedule|years|daten|fechas)\b|तारीख|日期|日付/i,
    code: /\b(?:code|functions|snippets?|comments?)\b|कोड|代码|コード/i,
    heading: /\b(?:headings|headers|sections|titles)\b|标题|見出し/i,
    row: /\b(?:tables?|rows)\b|तालिका|टेबल|表/i,
  };
  const RECOUNT = /\b(?:convert|metric|imperial|ounces|grams|double|triple|halve|half|scale|servings|portions|recalculate|umrechnen|currency|exchange rate|(?:in|to|into) (?:usd|dollars|eur|euros|inr|rupees|gbp|pounds))\b|\b(?:for|serves?|feeds?) \d+ (?:people|persons|guests|servings)\b|दोगुना/i;
  const MOVE_DATES = /\b(?:reschedule|postpone|shift|push back|bring forward|delay)\b|\bmove\b.{0,40}\b(?:week|month|day|date|year|to)\b|\b(?:start|starting|begin|beginning)\b.{0,20}\b(?:on|in|from|next)\b/i;

  function wishes(asked) {
    const none = { short: false, skip: () => false, skipSection: () => false, skipKind: () => false };
    if (!asked.trim()) return none;
    asked = asked.slice(0, 20000);
    const said = topic(words(asked)), all = new Set(words(asked)), items = [], now = read(asked);
    items.push(...now.items);
    const refuses = (re) => { const m = re.exec(asked); return !!m && NOT.test(asked.slice(Math.max(0, m.index - 22), m.index)); };
    const removes = REMOVE.test(asked) && !(refuses(REMOVE) || /\b(?:do not|don['’]?t|dont|never)\b.{0,15}\b(?:remove|delete|drop|omit|skip|cut|leave out)\b/i.test(asked));
    const changes = removes || CHANGE.test(asked);
    // "Add detail to the Risks section" is no wish to lose it.
    const guards = !changes && /\b(?:keep|add|expand|extend|include|more detail|longer|do not|don['’]?t)\b/i.test(asked) || /\b(?:do not|don['’]?t|dont|never)\b.{0,15}\b(?:remove|delete|drop|omit|skip|change)\b/i.test(asked);
    const named = (list) => { // every word of a title or label was said
      const t = topic(list);
      return !guards && (t.size ? share(t, said) === 1 : list.length > 0 && list.every((w) => all.has(w)) && list.some((w) => /\D/.test(w)));
    };
    const fewer = new Map(); // "make it 5 days": Day 6 and Day 7 go
    for (const m of asked.matchAll(/(\d{1,3})[ -]?(\p{L}{3,12})/gu)) fewer.set(stem(fold(m[2])), +m[1]);
    const beyond = (list) => list.length > 1 && /^\d{1,3}$/.test(list[1]) && fewer.has(stem(list[0])) && +list[1] > fewer.get(stem(list[0]));
    const skipLabel = (list) => named(list) || beyond(list);
    const aboutPart = removes || /\b(?:sections?|parts?|chapters?|abschnitt|kapitel|sección|partie)\b|भाग|सेक्शन|部分|章/i.test(asked), memo = new Map();
    const skipSection = (s) => {
      if (!s || !s.title) return false;
      // "Lower the cost of X" is not about everything under "Costs", but "update the Costs section" is.
      if (!memo.has(s)) memo.set(s, beyond(s.words) || (aboutPart && named(s.words)) || (removes && s.words.length > 0 && topic(s.words).size > 0 && share(topic(s.words), said) >= .75));
      return memo.get(s);
    };
    const labelOf = (it) => {
      const p = it.place;
      if (p.row) return p.row.label >= 0 ? p.row.words[p.row.label] : [];
      const m = /^([^:=]{2,60})[:=]/.exec(p.line);
      return m && m[1].length < it.at ? words(m[1]) : [];
    };
    return {
      short: ((SHORTEN.test(asked) && !refuses(SHORTEN)) || (SHORT_NOUN.test(asked) && !refuses(SHORT_NOUN))) && !ADDING.test(asked) || (PART.test(asked) && !EDITING.test(asked)),
      skip: (it) => items.some((o) => same(o, it)) || skipLabel(labelOf(it)),
      skipSection, skipLabel,
      skipName: (n) => new RegExp(`(?<![\\w$])${n.replace(/\$/g, "\\$")}(?![\\w$])`).test(asked),
      skipKind: (k) => (removes && WHOLE_KINDS[k].test(asked)) || (k === "number" && RECOUNT.test(asked)) || (k === "date" && MOVE_DATES.test(asked)) || (k === "code" && /\b(?:rename|camel ?case|snake_case|refactor)\b/i.test(asked)),
      skipLink: (u) => now.links.some((l) => address(l.text) === u),
    };
  }

  // ---------------------------------------------------------------- the answer

  const cutText = (t) => { t = t.replace(/[\u0002\u0003]/g, "").replace(/\s+/g, " ").trim(); return t.length > LONGEST ? `${t.slice(0, LONGEST - 1).replace(/[\ud800-\udbff]$/, "")}…` : t; };
  const ORDER = ["number", "date", "link", "email", "code", "heading", "row"];
  const NEWS = /^(?:what(?:s| has| i| is)? (?:ive )?(?:changed|new|fixed|improved)|(?:summary of |key |main )?(?:changes|improvements|fixes)(?: made)?|changelog)(?: |$)/; // notes about the last version

  function missing(before, after, asked = "") {
    before = typeof before === "string" ? before : ""; after = typeof after === "string" ? after : ""; asked = typeof asked === "string" ? asked : "";
    const old = read(before), now = read(after);
    if (old.all.length <= MIN_WORDS || now.all.length <= MIN_WORDS) return null;
    const id = ids(), oldRuns = runs(old.all, id), newRuns = runs(now.all, id);
    if ((oldRuns.size < newRuns.size ? share(oldRuns, newRuns) : share(newRuns, oldRuns)) < SAME_TEXT) return null;

    // Digits of other scripts are read as 0-9, but shown as they were written.
    const own = (text, t) => {
      if (!/\d/.test(t) || text.search(DIGITS) < 0) return cutText(t);
      const m = new RegExp(t.slice(0, 200).replace(/[.*+?^${}()|[\]\\/-]/g, "\\$&").replace(/\d/g, (d) => `[${[48, 0x660, 0x6f0, 0x966, 0x9e6, 0xff10].map((z) => String.fromCharCode(z + +d)).join("")}]`)).exec(text);
      return cutText(m ? m[0] : t);
    };
    const wish = wishes(asked), result = { gone: [], changed: [], cut: [] };
    const seek = finder(now), memo = new Map();
    const still = (it) => { if (!memo.has(it)) memo.set(it, seek.quick(it) || seek.slow(it)); return memo.get(it); };
    const inside = new Map(), newsy = (s) => { if (!inside.has(s)) inside.set(s, NEWS.test(s.key || "")); return inside.get(s); };
    const skipped = (s) => newsy(s) || wish.skipSection(s);
    // A wish about a section is about the smaller ones in it too.
    const parents = [];
    const leftBy = new Map();
    for (const s of old.sections) {
      while (parents.length && parents[parents.length - 1].level >= s.level) parents.pop();
      leftBy.set(s, skipped(s) || parents.some((p) => leftBy.get(p)));
      if (parents.length < 8) parents.push(s);
    }
    const unwanted = (s) => leftBy.get(s) || false;

    const pairs = replaced(old, now, still), moved = [];
    for (const [from, to] of pairs) {
      moved.push(from);
      if (unwanted(from.place.section) || wish.skip(from) || wish.skip(to) || wish.skipKind(from.kind)) continue;
      result.changed.push({ kind: from.kind, from: own(before, from.text), to: own(after, to.text), money: MONEY.has(from.unit?.base) });
    }
    const seen = new Set();
    result.changed = result.changed.sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind) || b.money - a.money)
      .map(({ kind, from, to }) => ({ kind, from, to })).filter((c) => { const k = `${c.from}\n${c.to}`; return !seen.has(k) && seen.add(k); }).slice(0, MOST);
    if (wish.short) return result;

    const gone = Object.fromEntries(ORDER.map((k) => [k, []])), told = new Set();
    const tell = (kind, text, key) => { if (gone[kind].length < MOST && !told.has(`${kind} ${key}`)) { told.add(`${kind} ${key}`); gone[kind].push({ kind, text: own(before, text) }); } };

    const changedKeys = new Set(moved.map((it) => JSON.stringify([it.v, it.days, it.y, it.unit?.base])));
    const countable = old.items.length <= TOO_MANY && now.items.length <= TOO_MANY;
    if (countable) for (const it of old.items) {
      if (it.weak || gone[it.kind].length >= MOST) continue;
      const key = JSON.stringify([it.v, it.days, it.y, it.unit?.base, it.phone]);
      if (told.has(`${it.kind} ${key}`) || changedKeys.has(JSON.stringify([it.v, it.days, it.y, it.unit?.base])) || still(it)) continue;
      if (unwanted(it.place.section) || wish.skipKind(it.kind) || wish.skip(it)) continue;
      tell(it.kind, it.text, key);
    }

    const addresses = new Set();
    const linkable = after.match(/[^\s()[\]<>"'`|]{4,3000}/g) || [];
    for (const l of now.links) addresses.add(address(l.text));
    for (const t of linkable) if (t.includes(".") || t.includes("@")) addresses.add(address(t));
    for (const l of old.links) {
      const a = address(l.text);
      if (a && !addresses.has(a) && !unwanted(l.section) && !wish.skipKind("link") && !wish.skipLink?.(a)) tell("link", l.text, a);
    }
    if (old.emails.length) {
      const lower = after.toLowerCase(), saidLower = asked.toLowerCase();
      for (const e of old.emails.slice(0, 300)) {
        const a = e.text.toLowerCase();
        if (!lower.includes(a) && !saidLower.includes(a) && !unwanted(e.section) && !wish.skipKind("email")) tell("email", e.text, a);
      }
    }
    if (old.names.length && !wish.skipKind("code")) {
      const known = now.code ? now.codeWords : new Set((after.match(/[\p{L}\p{N}_$]+/gu) || []).map(plainName));
      for (const n of old.names) if (!known.has(plainName(n.text)) && !unwanted(n.section) && !wish.skipName?.(n.text)) tell("code", n.text, n.text);
    }

    // Sections and rows: the name and the content must both be missing.
    const about = topic(now.all), flat = ` ${now.all.join(" ")} `, begins = `\n${now.lines.join(" \n")} \n`;
    let looks = 300; // each look goes through the whole text
    const has = (text, part) => (looks-- > 0 ? text.includes(part) : true);
    const newTitles = now.sections.map((s) => topic(s.words)).slice(0, 600), lost = [];
    for (const s of old.sections) {
      if (lost.some((p) => s.from < p.end) || !s.words.length || unwanted(s) || wish.skipKind("heading")) continue;
      const body = old.all.slice(s.from + s.words.length, Math.min(s.end, s.from + 4000)), subject = topic(body);
      if (subject.size < 2) continue;
      const there = share(subject, about);
      if (there >= (subject.size < 6 ? .34 : .6) || share(runs(body, id), newRuns) >= .12) continue;
      const title = topic(s.words);
      if (newTitles.some((t) => share(title, t) >= .5) || has(begins, `\n${s.key} `)) continue;
      lost.push(s);
      tell("heading", s.title, s.key);
    }
    if (!wish.skipKind("row")) for (const row of old.rows) {
      if (gone.row.length >= MOST) break;
      if (row.label < 0 || unwanted(row.section) || lost.some((p) => row.section.from >= p.from && row.section.from < p.end)) continue;
      const label = row.words[row.label], subject = topic(label);
      if (subject.size ? share(subject, about) >= .5 : has(flat, ` ${label.join(" ")} `)) continue;
      if (wish.skipLabel?.(label)) continue;
      let filled = 0, kept = 0;
      row.words.forEach((w, i) => {
        if (i === row.label || !w.length) return;
        const items = row.places[i].items, t = topic(w);
        if (!items.length && !t.size) return;
        filled++;
        if (items.length ? items.some(still) : share(t, about) >= .6) kept++;
      });
      if (kept * 2 > filled || (filled === 1 && kept)) continue;
      if (row.words[row.label].length) tell("row", row.cells[row.label], label.join(" "));
    }

    // Many lost numbers must not hide that a whole section went, so up to three sections always have a place.
    const room = MOST - Math.min(3, gone.heading.length), first = [...gone.number, ...gone.date, ...gone.link, ...gone.email, ...gone.code];
    result.gone = [...first.slice(0, Math.max(room, 0)), ...gone.heading, ...gone.row].slice(0, MOST);
    if (first.length > room && result.gone.length < MOST) result.gone = [...first.slice(0, MOST - gone.heading.length - gone.row.length), ...gone.heading, ...gone.row].slice(0, MOST);
    result.cut = leftOut(now, old).map(cutText).slice(0, MOST);
    return result;
  }

  // When does an answer have to keep what the one before it had? When you asked for another form ("friendlier", "as a table") or for more
  // ("add a section"). "What if it is 15 years?" changes the content, so nothing is missing then. Not sure means no: a warning that is often
  // wrong is worse than none.
  const FORM = /\b(?:tone|friendl\w+|formal(?:ly)?|informal|casual|warm(?:er)?|professional(?:ly)?|polish\w*|proof-?read|grammar|spelling|typos?|styles?|rewrite|re-?phrase|reword|paraphrase|(?:re)?format(?:ted|ting)?|(?:a|as|into) table(?! of)|(?:in|into) tables?|bullets?|bullet points|markdown|headings?|nicer|neater|cleaner|clean (?:it |this )?up|tidy|readable|readability|improve|enhance|flow|sound (?:more|less|better|like|warm\w*|natural)|engaging|natural|human|(?:re)?organi[sz]e|(?:re)?structure|(?:make|write) (?:it|this) better|better (?:written|worded|english|wording)|behtar|sudh?aa?ro?|theek)\b|बेहतर|सुधार|ठीक कर/i;
  const MORE = /\b(?:add|include|insert|append|expand|extend|elaborate|longer|more details?|in detail|more detailed|jodo|jod do)\b|जोड़/i;
  const CONTENT = /\d|\b(?:change|replace|swap|remove|delete|drop|omit|without|instead|cheaper|less|fewer|only|just|short(?:er|en)?|concise|brief(?:er)?|condense|compress|trim|cut|summar\w+|simplif\w+|simpler|translate|convert|into (?:english|hindi|\w+ish|french|german)|another|other|different|else|same (?:for|but)|what if|what about|how about|instead|not|don['’]?t|no|under|below|vegan|vegetarian|async|as an? (?!table|list|bullet|markdown)\w+|for (?:an?|my|the|mr|mrs|ms|dr)\b|new)\b/i;
  const KEEPING = /\b(?:without (?:changing|losing|removing|dropping|cutting)|(?:don['’]?t|do not) (?:change|lose|remove|drop|cut)|keep(?:ing)?)\b[^.!?\n]*/gi;
  /** What you asked for: "form", "more", or null when the new answer may well leave things out. */
  globalThis.keptelloKeeps = (asked) => {
    const q = String(asked || "").trim();
    if (!q) return "form";
    if (q.length > 400) return null; // it has its own material in it
    const rest = q.replace(KEEPING, " ");
    if (CONTENT.test(rest)) return null;
    return MORE.test(rest) ? "more" : FORM.test(rest) || rest !== q ? "form" : null;
  };

  globalThis.keptelloMissing = missing;
})();
