// How to find the message box, the send button, your messages (asked) and the assistant's replies on each site.
// These sites change their page structure often; each entry lists fallbacks, newest first.
// If capture stops working on a site, this is the file to update.
"use strict";

globalThis.KEPTELLO_ADAPTERS = [
  {
    site: "chatgpt",
    label: "ChatGPT",
    hosts: ["chatgpt.com", "chat.openai.com"],
    composer: ["#prompt-textarea", "form div.ProseMirror[contenteditable='true']", "form textarea"],
    send: ["button[data-testid='send-button']", "#composer-submit-button", "button[aria-label*='Send' i]"],
    reply: ["[data-message-author-role='assistant']", "[data-turn='assistant']", "[data-testid^='conversation-turn-'] .markdown"],
    asked: ["[data-message-author-role='user']"],
    messageId: (el) => el.closest("[data-message-id]")?.dataset.messageId || null, // the ID the data export uses too
    streaming: ["button[data-testid='stop-button']", "button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/c\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "claude",
    label: "Claude",
    hosts: ["claude.ai"],
    composer: ["div.ProseMirror[contenteditable='true']", "fieldset [contenteditable='true']", "[contenteditable='true']"],
    send: ["button[aria-label='Send message']", "button[aria-label*='Send' i]"],
    asked: ["[data-testid='user-message']"],
    reply: ["[data-is-streaming] .font-claude-response", ".font-claude-response", ".font-claude-message"],
    streaming: ["[data-is-streaming='true']"],
    chatId: () => (location.pathname.match(/\/(?:chat|code(?=\/session))\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "gemini",
    label: "Gemini",
    hosts: ["gemini.google.com"],
    composer: ["rich-textarea .ql-editor[contenteditable='true']", ".ql-editor[contenteditable='true']", "textarea"],
    send: ["button.send-button", "button[aria-label*='Send' i]"],
    asked: ["user-query .query-text", "user-query"],
    reply: ["model-response message-content", "model-response .markdown"],
    streaming: ["model-response .loading", "button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/app\/([\w-]+)/) || [])[1] || null,
  },
];

globalThis.keptelloAdapterFor = (host) =>
  globalThis.KEPTELLO_ADAPTERS.find((a) => a.hosts.some((h) => host === h || host.endsWith("." + h))) || null;
