// Reads the data export of ChatGPT, Claude or Gemini (Google Takeout) inside the memory page. The file goes nowhere else.
// The same reading, and the same message IDs, as keptello/importers.py: bringing in one export here and later in the
// program stores it once. A format is recognised by its structure, not its name, and nothing is guessed.
"use strict";

const TOO_BIG = 450e6; // about the longest text a browser can hold
const MAX_TEXT = 100000;

// ---------------------------------------------------------------- the zip file, read in place (exports can be gigabytes of pictures)

async function* jsonFiles(file) {
  const bytes = async (from, to) => new DataView(await file.slice(from, to).arrayBuffer());
  if (file.size < 4 || (await bytes(0, 4)).getUint32(0, true) !== 0x04034b50) {
    if (file.size > TOO_BIG) throw new Error(`${file.name} is too big for the browser. The full Keptello program can read it.`);
    let data;
    try {
      data = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
    } catch {
      if (/\.html?$/i.test(file.name)) yield { name: file.name };
      else throw new Error(`${file.name} isn't an export file. Choose the .zip you downloaded, or a .json file from it.`);
      return;
    }
    yield { name: file.name, data };
    return;
  }
  const broken = () => new Error(`${file.name} is damaged or not completely downloaded. Download it again.`);
  const tailAt = Math.max(0, file.size - 65600);
  const tail = await bytes(tailAt, file.size);
  let end = tail.byteLength - 22;
  while (end >= 0 && tail.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw broken();
  let count = tail.getUint16(end + 10, true), size = tail.getUint32(end + 12, true), start = tail.getUint32(end + 16, true);
  if ((count === 0xffff || size === 0xffffffff || start === 0xffffffff) && end >= 20 && tail.getUint32(end - 20, true) === 0x07064b50) {
    const at = Number(tail.getBigUint64(end - 12, true)); // over 4 GB
    const big = await bytes(at, at + 56);
    if (big.byteLength < 56) throw broken();
    [count, size, start] = [32, 40, 48].map((o) => Number(big.getBigUint64(o, true)));
  }
  const list = await bytes(start, start + size);
  if (list.byteLength < size) throw broken();
  for (let i = 0, p = 0; i < count; i++) {
    if (p + 46 > list.byteLength || list.getUint32(p, true) !== 0x02014b50) throw broken();
    const flags = list.getUint16(p + 8, true), method = list.getUint16(p + 10, true);
    let packed = list.getUint32(p + 20, true), full = list.getUint32(p + 24, true), at = list.getUint32(p + 42, true);
    const n = list.getUint16(p + 28, true), extra = list.getUint16(p + 30, true);
    const name = new TextDecoder().decode(new Uint8Array(list.buffer, p + 46, n));
    for (let x = p + 46 + n; x + 4 <= p + 46 + n + extra; x += 4 + list.getUint16(x + 2, true)) {
      if (list.getUint16(x, true) !== 1) continue;
      let y = x + 4;
      const next = () => { const v = Number(list.getBigUint64(y, true)); y += 8; return v; };
      if (full === 0xffffffff) full = next();
      if (packed === 0xffffffff) packed = next();
      if (at === 0xffffffff) at = next();
    }
    p += 46 + n + extra + list.getUint16(p + 32, true);
    if (name.includes("__MACOSX") || name.endsWith("/")) continue;
    if (/activity\.html$/i.test(name)) yield { name };
    if (!/\.json$/i.test(name)) continue;
    if (flags & 1) throw new Error(`${file.name} is locked with a password. Extract it first and choose the .json file.`);
    if (full > TOO_BIG) throw new Error(`${name} is too big for the browser. The full Keptello program can read it.`);
    const head = await bytes(at, at + 30);
    if (head.byteLength < 30 || head.getUint32(0, true) !== 0x04034b50) throw broken();
    const from = at + 30 + head.getUint16(26, true) + head.getUint16(28, true);
    const part = file.slice(from, from + packed);
    if (part.size < packed || (method !== 0 && method !== 8)) throw broken();
    let text;
    try {
      text = await new Response(method ? part.stream().pipeThrough(new DecompressionStream("deflate-raw")) : part).text();
    } catch {
      throw broken();
    }
    let data;
    try {
      data = JSON.parse(text.replace(/^\uFEFF/, ""));
    } catch {
      continue;
    }
    yield { name, data };
  }
}

// ---------------------------------------------------------------- the three formats

const isObject = (x) => !!x && typeof x === "object" && !Array.isArray(x);
const listOf = (data, key) => Array.isArray(data) && isObject(data[0]) && key in data[0];
const clip = (s) => ((s = s.replaceAll("\0", "").trim()).length <= MAX_TEXT ? s : s.slice(0, MAX_TEXT) + " …[truncated]");
function time(v) {
  if (v === null || v === undefined || v === "") return null;
  // Six decimals and a missing time zone (then it is UTC) both occur.
  const d = typeof v === "number" ? new Date(v * 1000) : new Date(/T.*(Z|[+-]\d\d:?\d\d)$/.test(String(v)) ? String(v) : `${String(v).replace(" ", "T")}${String(v).length > 10 ? "Z" : ""}`);
  return isNaN(d) ? null : d.toISOString();
}
const encoder = new TextEncoder();
async function shortHash(s) {
  const b = new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(s)));
  return Array.from(b.slice(0, 8), (x) => x.toString(16).padStart(2, "0")).join("");
}

function chatgpt(data, out) {
  for (const c of data) {
    const map = isObject(c?.mapping) ? c.mapping : {};
    const chat = String(c?.conversation_id || c?.id || "");
    // The version of the chat you ended on: from its last message back to the start.
    let id = c?.current_node;
    if (!(id in map)) {
      id = Object.keys(map).filter((k) => !map[k].children?.length)
        .reduce((a, k) => (a === null || (map[k].message?.create_time || 0) > (map[a].message?.create_time || 0) ? k : a), null);
    }
    const chain = [], seen = new Set();
    while (id && id in map && !seen.has(id)) {
      seen.add(id);
      chain.push(map[id]);
      id = map[id].parent;
    }
    for (const node of chain.reverse()) {
      const m = node.message, body = m?.content || {}, role = m?.author?.role;
      if (!m) continue;
      if (role === "user" && body.content_type === "user_editable_context") {
        const text = Object.keys(body).filter((k) => (k === "user_profile" || k === "user_instructions") && body[k]).map((k) => String(body[k])).join("\n");
        if (text.trim()) out.items.push({ site: "chatgpt", role: "user", content: clip(text), at: time(m.create_time), message_id: `ci:${chat}:${m.id}`, title: "Custom instructions" });
        continue;
      }
      if ((role !== "user" && role !== "assistant") || m.metadata?.is_visually_hidden_from_conversation) continue;
      const text = body.content_type === "text" || body.content_type === "multimodal_text" ? (body.parts || []).filter((x) => typeof x === "string").join("\n")
        : body.content_type === "code" && typeof body.text === "string" ? body.text : "";
      if (text.trim()) out.items.push({ site: "chatgpt", role, content: clip(text), at: time(m.create_time) || time(c.create_time), chat, title: c.title || null, message_id: `${chat}:${m.id || node.id}` });
    }
  }
}

function claude(data, out) {
  for (const c of data) {
    const chat = String(c?.uuid || "");
    (Array.isArray(c?.chat_messages) ? c.chat_messages : []).forEach((m, i) => {
      const role = { human: "user", assistant: "assistant" }[m?.sender];
      const text = m?.text || (Array.isArray(m?.content) ? m.content.filter((b) => b?.type === "text").map((b) => b.text || "").join("\n") : "");
      if (role && text.trim()) out.items.push({ site: "claude", role, content: clip(text), at: time(m.created_at) || time(c.created_at), chat, title: c.name || null, message_id: `${chat}:${m.uuid || `${chat}:${i}`}` });
    });
  }
}

const isGemini = (data) => listOf(data, "title") && "time" in data[0] && data.slice(0, 50).some((d) => `${d?.header}${d?.products}`.includes("Gemini"));
const plain = (html) => new DOMParser().parseFromString(html.replace(/<br\s*\/?>|<\/p>|<\/li>|<\/h\d>/gi, "\n"), "text/html").documentElement.textContent.replace(/\n{3,}/g, "\n\n").trim();
async function gemini(data, out) {
  // One entry for each question, newest first, without saying which chat it was in.
  for (const d of [...data].reverse()) {
    if (!`${d?.header}${d?.products}`.includes("Gemini")) continue;
    const prompt = String(d.title || "").replace(/^(Prompted|You said|Asked)\s*:?\s*/, "").trim();
    const item = { site: "gemini", at: time(d.time), chat: "takeout", title: "Gemini activity" }, id = `takeout:${d.time}|${await shortHash(prompt)}`;
    if (prompt && prompt !== "Used Gemini Apps" && prompt !== "Gemini Apps") out.items.push({ ...item, role: "user", content: clip(prompt), message_id: `${id}:q` });
    const reply = (Array.isArray(d.safeHtmlItem) ? d.safeHtmlItem : []).map((x) => plain(String(x?.html || ""))).join("\n");
    if (reply.trim()) out.items.push({ ...item, role: "assistant", content: clip(reply), message_id: `${id}:a` });
  }
}

const memoryList = (data) => (Array.isArray(data) ? data : data?.memories || data?.items || []);
const isMemories = (name, data) => /^memor/i.test(name.split("/").pop()) && Array.isArray(memoryList(data)) && memoryList(data).every((i) => isObject(i) || typeof i === "string");
async function memories(data, out) {
  for (const [i, it] of memoryList(data).entries()) {
    const text = typeof it === "string" ? it : it.content || it.text || it.memory || "";
    if (typeof text !== "string" || !text.trim() || it.enabled === false) continue;
    out.items.push({ site: "chatgpt-memory", role: "assistant", content: clip(text), at: time(it.timestamp || it.created_at || it.updated_at || it.create_time),
                     message_id: `mem:${typeof it === "string" ? i : it.id || (await shortHash(text))}`, title: "Saved memory" });
  }
}

/** What an export holds, oldest first: { items, found: [names] }. Nothing is saved yet. */
async function readExport(files) {
  const out = { items: [], found: [] };
  let html = false;
  for (const file of files) {
    for await (const { name, data } of jsonFiles(file)) {
      if (data === undefined) html = true;
      else if (data?.keptello_browser_backup) throw new Error("This is a Keptello backup. Use “Restore a backup” at the bottom of this page.");
      else if (listOf(data, "mapping")) chatgpt(data, out), out.found.push("ChatGPT");
      else if (listOf(data, "chat_messages")) claude(data, out), out.found.push("Claude");
      else if (isGemini(data)) await gemini(data, out), out.found.push("Gemini");
      else if (isMemories(name, data)) await memories(data, out), out.found.push("ChatGPT");
    }
  }
  if (!out.items.length) {
    throw new Error(html ? "This export is in HTML, which can't be read. In Google Takeout, choose JSON as the format for My Activity and export again."
      : "No chats found in this file. Choose the .zip you got from ChatGPT, Claude or Google Takeout.");
  }
  out.found = [...new Set(out.found)];
  const now = new Date().toISOString();
  for (const i of out.items) i.at ??= now;
  out.items.sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
  return out;
}
