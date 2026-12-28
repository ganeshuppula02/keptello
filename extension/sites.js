// Every AI site Keptello knows by name. Used by the chat pages, the popup, the welcome page, the memory page and the background.
// open: a new chat. chat: what goes between "open" and a chat's ID. extra: off until you add it, and the browser asks you then.
// How to find the messages on each site is in adapters.js. A site that isn't here can still be added: see learn.js.
"use strict";

globalThis.KEPTELLO_SITES = {
  chatgpt: { name: "ChatGPT", hosts: ["chatgpt.com", "chat.openai.com"], open: "https://chatgpt.com/", chat: "c/" },
  claude: { name: "Claude", hosts: ["claude.ai"], open: "https://claude.ai/new", home: "https://claude.ai/", chat: "chat/" },
  gemini: { name: "Gemini", hosts: ["gemini.google.com"], open: "https://gemini.google.com/app", chat: "/" },
  grok: { name: "Grok", hosts: ["grok.com"], open: "https://grok.com/", chat: "c/", extra: true },
  perplexity: { name: "Perplexity", hosts: ["www.perplexity.ai"], open: "https://www.perplexity.ai/", chat: "search/", extra: true },
  deepseek: { name: "DeepSeek", hosts: ["chat.deepseek.com"], open: "https://chat.deepseek.com/", chat: "a/chat/s/", extra: true },
  mistral: { name: "Mistral", hosts: ["chat.mistral.ai"], open: "https://chat.mistral.ai/chat", chat: "/", extra: true },
  qwen: { name: "Qwen", hosts: ["chat.qwen.ai"], open: "https://chat.qwen.ai/", chat: "c/", extra: true },
  kimi: { name: "Kimi", hosts: ["www.kimi.com"], open: "https://www.kimi.com/", chat: "chat/", extra: true },
  meta: { name: "Meta AI", hosts: ["www.meta.ai", "meta.ai"], open: "https://www.meta.ai/", chat: "prompt/", extra: true },
  copilot: { name: "Copilot", hosts: ["copilot.microsoft.com", "www.copilot.com"], open: "https://copilot.microsoft.com/", chat: "chats/", extra: true },
};

/** "claude-web" -> "Claude". A site you added yourself goes by its address. */
globalThis.keptelloAppName = (app) =>
  ({ "keptello-web": "Added by you", "chatgpt-memory": "ChatGPT's saved memory" })[app]
  || globalThis.KEPTELLO_SITES[String(app || "").replace(/-web$/, "")]?.name || String(app || "").replace(/-web$/, "");

/** The site a host belongs to, or null. */
globalThis.keptelloSiteOf = (host) =>
  Object.keys(globalThis.KEPTELLO_SITES).find((s) => globalThis.KEPTELLO_SITES[s].hosts.some((h) => host === h || host.endsWith("." + h))) || null;
