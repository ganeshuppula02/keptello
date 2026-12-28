// An answer on a page, as Markdown, so that code, tables, lists and links are still there in another AI.
// "unmark" goes the other way: the words without the marks, for looking up, comparing and safety checks.
// keptello/safety.py has the same unmark.
"use strict";

(() => {
  const count = (t) => (t.match(/[\p{L}\p{N}]/gu) || []).length;
  const LANGUAGE = /^[a-z][\w+#.-]{0,18}$/i;
  const KNOWN = /^(python|py|javascript|js|jsx|typescript|ts|tsx|java|c|c\+\+|cpp|c#|csharp|go|rust|ruby|php|swift|kotlin|scala|r|matlab|sql|html|xml|css|scss|json|yaml|yml|toml|ini|bash|shell|sh|zsh|powershell|dockerfile|makefile|markdown|md|text|plaintext|diff|graphql|lua|perl|dart|latex|vba)$/i;
  const LONGEST_LINK = 2000;

  /** The words without the marks. Line by line work only, so a long text stays quick. */
  function unmark(text) {
    if (!/[*`|\]#>~]|^[ \t]*(?:[-+]|\d{1,4}[.)])[ \t]/m.test(text)) return text;
    return text
      .replace(/^[ \t]*(?:`{3,}|~{3,})[\w+#.-]*[ \t]*$/gm, "")
      .replace(/^[ \t|:-]{3,}$/gm, "")
      .replace(/!?\[([^[\]\n]{0,500})\]\((?:https?:\/\/|mailto:)[^\s()]*(?:\([^\s()]*\)[^\s()]*){0,3}\)/g, "$1")
      .replace(/^[ \t]*(?:>[ \t]?){0,5}(?:#{1,6}[ \t]+|[-*+][ \t]+|\d{1,4}[.)][ \t]+)?(?:\[[ x]\][ \t]+)?/gm, "")
      .replace(/\*\*|~~|`/g, "")
      .replace(/(^|[\s([{"'])\*(?=\S)/gm, "$1").replace(/(\S)\*(?=[\s)\]}"'.,;:!?]|$)/gm, "$1")
      .replace(/^[ \t]*\|[ \t]*|(?<!\\)[ \t]*\|[ \t]*$/gm, "").replace(/(?<!\\)[ \t]*\|[ \t]*/g, "\t").replaceAll("\\|", "|");
  }

  function convert(root) {
    let dropped = 0, added = 0; // letters left out or put in on purpose, for the check at the end
    const drop = (el) => { dropped += count(el.innerText || ""); return ""; };
    const add = (t) => { added += count(t); return t; };

    const kind = (el) => {
      const role = el.getAttribute("role");
      if (role === "heading") return `h${Math.min(6, Math.max(1, +el.getAttribute("aria-level") || 2))}`;
      if (role === "table" || role === "grid") return "table";
      if (role === "list" && !/^[uo]l$/i.test(el.tagName)) return "ul";
      return el.tagName.toLowerCase();
    };
    const isBlock = (el, style) => !/^(inline|contents|ruby|none)/.test(style.display) || /^(p|div|ul|ol|li|table|pre|blockquote|hr|h[1-6])$/.test(kind(el));
    const gone = (el, style) => style.display === "none" || style.visibility === "hidden" || /^(script|style|template|noscript|svg|canvas|iframe|audio|video|select|textarea)$/.test(kind(el));
    const formula = (el) => {
      const tex = (el.querySelector("annotation[encoding='application/x-tex']")?.textContent || el.getAttribute("data-math") || "").trim();
      if (!tex) return null;
      drop(el);
      add(tex);
      return el.closest(".katex-display, .math-block") || el.matches(".katex-display, .math-block") || el.querySelector(".katex-display") ? `$$${tex}$$` : `$${tex}$`;
    };
    const FORMULA = ".katex-display, .katex, .math-block[data-math], .math-inline[data-math]";
    const wrap = (text, mark) => {
      const m = text.match(/^(\s*)([\s\S]*?)(\s*)$/);
      return !m[2] || m[2].includes("\n") || m[2].includes(mark) ? text : `${m[1]}${mark}${m[2]}${mark}${m[3]}`;
    };
    const longestRun = (t) => Math.max(0, ...(t.match(/`+/g) || []).map((r) => r.length));

    /** Words in a line. A line break in it stays one. */
    function inline(node, ws, inside = {}) {
      if (node.nodeType === 3) return ws.startsWith("pre") && ws !== "pre-line" ? node.data : ws === "pre-line" ? node.data.replace(/[^\S\n]+/g, " ") : node.data.replace(/[^\S\u00a0]+/g, " ");
      if (node.nodeType !== 1) return "";
      const style = getComputedStyle(node), k = kind(node);
      if (k === "br") return "\n";
      if (gone(node, style)) return "";
      if (k === "button" || node.getAttribute("role") === "button") return node.querySelector("a[href], code, table, pre") || node.closest("a") ? each(node, style.whiteSpace, inside) : drop(node);
      if (node.matches(FORMULA)) {
        const f = formula(node);
        if (f) return f;
      }
      if (k === "input") return node.type === "checkbox" ? (node.checked ? "[x]" : "[ ]") : "";
      if (k === "code" || k === "kbd" || k === "samp") {
        const t = node.textContent.replace(/\s+/g, " ").trim();
        if (!t) return "";
        const fence = "`".repeat(longestRun(t) + 1);
        return t.startsWith("`") || t.endsWith("`") ? `${fence} ${t} ${fence}` : `${fence}${t}${fence}`;
      }
      const text = each(node, style.whiteSpace, k === "strong" || k === "b" ? { ...inside, bold: true } : k === "a" ? { ...inside, link: true } : inside);
      if ((k === "strong" || k === "b") && !inside.bold) return wrap(text, "**");
      if (k === "em" || k === "i") return wrap(text, "*");
      if (k === "del" || k === "s") return wrap(text, "~~");
      if (k === "a" && !inside.link) return link(node, text);
      return isBlock(node, style) && text.trim() ? `\n${text.trim()}\n` : text;
    }
    const each = (el, ws, inside) => [...el.childNodes].map((n) => inline(n, ws, inside)).join("");

    function link(a, text) {
      const words = text.replace(/\s+/g, " ").trim();
      const href = a.getAttribute("href") || "";
      if (!words || !/^(https?:\/\/|mailto:)/i.test(href) || href.length > LONGEST_LINK) return text;
      const url = href.trim().replace(/\s/g, "%20").replaceAll("(", "%28").replaceAll(")", "%29");
      const bare = (u) => u.replace(/^(https?:\/\/)?(www\.)?|^mailto:|\/$/gi, "").toLowerCase();
      const lead = text.match(/^\s*/)[0] && " ", tail = text.match(/\s*$/)[0] && " ";
      if (bare(words) === bare(href)) return `${lead}${/^mailto:/i.test(href) ? words : url}${tail}`;
      return `${lead}[${words.replace(/[[\]]/g, "")}](${url})${tail}`;
    }

    const fenced = (text, lang) => {
      const fence = "`".repeat(Math.max(3, longestRun(text) + 1));
      return `${fence}${lang}\n${text}\n${fence}`;
    };
    function code(pre, blocks) {
      const codes = pre.querySelectorAll("code");
      let body = codes.length === 1 ? codes[0] : null;
      let label = "";
      if (body) {
        const around = [...pre.querySelectorAll("*")].filter((e) => !e.children.length && !body.contains(e) && !e.closest("button")).map((e) => e.textContent.trim()).filter(Boolean);
        if (around.length === 1 && LANGUAGE.test(around[0])) label = around[0];
      } else {
        body = pre.cloneNode(true);
        for (const b of body.querySelectorAll("button")) b.remove();
      }
      // Lines are line breaks in the text, or elements of their own.
      const lines = (t) => t.split("\n").length;
      const shown = body.isConnected ? body.innerText : pre.innerText;
      let text = lines(shown) > lines(body.textContent) + 1 && !pre.querySelector("button") ? shown : body.textContent;
      if (body.isConnected && lines(body.innerText) > lines(body.textContent) + 1) text = body.innerText;
      text = text.replace(/\u00a0/g, " ").replace(/^\n+|\s+$/g, "");
      dropped += Math.max(0, count(pre.innerText || "") - count(text));
      let lang = (`${body.className?.baseVal ?? body.className ?? ""} ${pre.className}`.match(/\b(?:language|lang)-([\w+#.-]+)/) || [])[1] || label;
      lang = lang.toLowerCase();
      if (!text) return;
      blocks.push({ code: text, lang, text: fenced(text, lang) });
    }

    function table(el, ws) {
      const own = (x) => x.closest("table, [role=table], [role=grid]") === el;
      const cell = (c) => [...c.childNodes].map((n) => inline(n, getComputedStyle(c).whiteSpace)).join("").trim().replace(/\s*\n\s*/g, " ").replace(/\|/g, "\\|");
      const rows = [...el.querySelectorAll("tr, [role=row]")].filter(own)
        .map((r) => [...r.querySelectorAll("th, td, [role=columnheader], [role=rowheader], [role=cell], [role=gridcell]")].filter((c) => c.closest("tr, [role=row]") === r).map(cell)).filter((r) => r.length);
      if (!rows.length) return flow(el, ws).map((b) => b.text).join("\n\n");
      const width = Math.max(...rows.map((r) => r.length));
      const line = (r) => `| ${Array.from({ length: width }, (_, i) => r[i] || "").join(" | ")} |`;
      const title = el.querySelector("caption");
      return [...(title ? [`${title.innerText.trim()}\n`] : []), line(rows[0]), line(Array(width).fill("---")), ...rows.slice(1).map(line)].join("\n");
    }

    function list(el, ws, ordered) {
      let n = ordered ? (+el.getAttribute("start") || 1) : 0;
      const out = [];
      for (const li of el.children) {
        const style = getComputedStyle(li);
        if (gone(li, style)) continue;
        const k = kind(li);
        if (k === "ul" || k === "ol") { // a list straight inside a list
          out.push(list(li, ws, k === "ol").replace(/^/gm, "  "));
          continue;
        }
        if (ordered && li.getAttribute("value")) n = +li.getAttribute("value") || n;
        const mark = ordered ? `${n++}. ` : "- ";
        const parts = flow(li, style.whiteSpace);
        const text = parts.map((b, i) => (i ? (b.list || !b.para ? "\n" : "\n\n") : "") + b.text).join("");
        if (text) out.push(mark + text.replace(/\n(?!\n)/g, `\n${" ".repeat(mark.length)}`));
      }
      return out.join("\n");
    }

    /** The blocks in an element, one after the other. */
    function flow(el, ws) {
      const blocks = [];
      let line = "";
      const flush = (extra = {}) => {
        const text = line.replace(/\u00a0/g, " ").replace(/[ \t]+\n/g, "\n").replace(/\n[ \t]+(?=\S)/g, ws.startsWith("pre") ? "$&" : "\n").replace(/\n{3,}/g, "\n\n").trim();
        line = "";
        if (text) blocks.push({ text, ...extra });
      };
      for (const n of el.childNodes) {
        if (n.nodeType !== 1) { line += inline(n, ws); continue; }
        const style = getComputedStyle(n), k = kind(n);
        if (k !== "br" && gone(n, style)) continue;
        const holds = !/^(a|code|button)$/.test(k) && !n.matches(FORMULA) && n.querySelector("p, div, ul, ol, table, pre, blockquote, h1, h2, h3, h4, h5, h6, [role=table], [role=heading], [role=list]");
        if (k === "br" || k === "button" || n.matches(FORMULA) || (!isBlock(n, style) && !holds)) { line += inline(n, ws); continue; }
        flush({ loose: true });
        if (k === "pre") code(n, blocks);
        else if (/^h[1-6]$/.test(k)) {
          const text = each(n, style.whiteSpace, { bold: true }).replace(/\s+/g, " ").trim();
          if (text) blocks.push({ text: `${"#".repeat(+k[1])} ${text}` });
        } else if (k === "ul" || k === "ol") {
          const text = list(n, style.whiteSpace, k === "ol");
          if (text) blocks.push({ text, list: true });
        } else if (k === "table") blocks.push({ text: table(n, style.whiteSpace) });
        else if (k === "hr") blocks.push({ text: "---" });
        else if (k === "blockquote") {
          const text = flow(n, style.whiteSpace).map((b) => b.text).join("\n\n");
          if (text) blocks.push({ text: text.replace(/^/gm, "> ").replace(/^> $/gm, ">") });
        } else {
          const inner = flow(n, style.whiteSpace);
          const alone = inner.length === 1 && k !== "p";
          for (const b of inner) blocks.push({ ...b, para: k === "p" || b.para, loose: k !== "p" && b.loose !== undefined && alone });
        }
      }
      flush({ loose: true });
      // Many sites write the language in a line of its own above the code: <div>python</div><pre>, but not <p>python</p>.
      return blocks.filter((b, i) => {
        const next = blocks[i + 1];
        if (!b.loose || next?.code === undefined || !LANGUAGE.test(b.text)) return !!b.text;
        if (next.lang ? next.lang !== b.text.toLowerCase() : !KNOWN.test(b.text)) return true;
        next.lang = b.text.toLowerCase();
        next.text = fenced(next.code, next.lang);
        dropped += count(b.text);
        return false;
      });
    }

    const k = kind(root);
    const style = getComputedStyle(root);
    let blocks;
    if (/^(pre|table|ul|ol|h[1-6]|blockquote|hr)$/.test(k)) { // the element itself is one block
      const box = { childNodes: [root] };
      blocks = flow(box, style.whiteSpace);
    } else blocks = flow(root, style.whiteSpace);
    return { text: blocks.map((b) => b.text).join("\n\n").trim(), dropped, added };
  }

  /** An element as Markdown; its plain text when the two don't hold the same words. */
  function toMarkdown(el) {
    const plain = el.innerText.trim();
    try {
      const { text, dropped, added } = convert(el);
      const want = count(plain), got = count(unmark(text)) - added;
      // A list's numbers and a link's address aren't in the plain text, and unmark takes them out again.
      if (text && got + dropped >= want * 0.98 - 5 && got <= want * 1.02 + 5 && !(text.length > 100000 && plain.length < text.length)) return text;
    } catch { /* the plain text will do */ }
    return plain;
  }

  Object.assign(globalThis, { keptelloMarkdown: toMarkdown, unmark });
})();
