// How to find the message box, the send button, your messages (asked) and the assistant's replies on each site.
// These sites change their page structure often; each entry lists fallbacks, newest first.
// If capture stops working on a site, this is the file to update.
"use strict";

globalThis.KEPTELLO_ADAPTERS = [
  {
    site: "chatgpt",
    label: "ChatGPT",
    hosts: ["chatgpt.com", "chat.openai.com"],
    // In autumn 2026 ChatGPT was rebuilt, in stages, and dropped every mark the older page had. Both are supported.
    composer: ["#prompt-textarea", "[data-composer-markdown][contenteditable='true']", "form div.ProseMirror[contenteditable='true']", "form textarea"],
    send: ["button[data-testid='send-button']", "#composer-submit-button", "button[data-composer-submit]:not([data-stop-generating])", "button[aria-label*='Send' i]:not([aria-label*='feedback' i])"],
    reply: ["[data-content-search-unit-key$=':assistant']", "[data-message-author-role='assistant']", "[data-turn='assistant']", "[data-testid^='conversation-turn-'] .markdown"],
    text: "[data-markdown-text-style], .markdown", // the answer itself, without the buttons and notes around it
    asked: ["[data-content-search-unit-key$=':user']", "[data-message-author-role='user']", "[data-turn='user']"],
    // The ID the data export uses too.
    messageId: (el) => el.closest("[data-message-id]")?.dataset.messageId || el.querySelector("[data-chatgpt-selection-message-id]")?.dataset.chatgptSelectionMessageId || null,
    streaming: ["[data-composer-submit][data-stop-generating]", "[data-message-streaming]", "button[data-testid='stop-button']", "form button[aria-label*='Stop' i]"],
    walled: "iframe[title^='internal://deep-research']", // a report in a frame of another site, which can't be read from here
    chatId: () => (location.pathname.match(/\/c\/([\w-]+)(?![\w:%-])/) || [])[1] || null, // not yet at /c/WEB:…, an address for the first moments only
  },
  {
    site: "claude",
    label: "Claude",
    hosts: ["claude.ai"],
    composer: ["div.ProseMirror[contenteditable='true']", "fieldset [contenteditable='true']", "[contenteditable='true']", "textarea[data-testid='code-prompt-input']"],
    send: ["button[aria-label='Send message']", "button[data-testid='chat-input-send']", "button[data-testid='code-prompt-send']", "button[aria-label*='Send' i]:not([aria-label*='feedback' i])"],
    asked: ["[data-testid='user-message']"],
    reply: ["[data-testid='assistant-message']", "[data-is-streaming] .font-claude-response", ".font-claude-response", ".font-claude-message"],
    text: ".font-claude-response, .prose", // in Claude Code sessions, without the rows about tools
    streaming: ["[data-is-streaming='true']", "button[aria-label='Stop response' i]"],
    chatId: () => (location.pathname.match(/\/(?:chat|code(?=\/session))\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "gemini",
    label: "Gemini",
    hosts: ["gemini.google.com"],
    composer: ["rich-textarea .ql-editor[contenteditable='true']", ".ql-editor[contenteditable='true']", "textarea"],
    send: ["button.send-button", "button[aria-label*='Send' i]:not([aria-label*='feedback' i])"],
    asked: ["user-query .query-text", "user-query"],
    reply: ["model-response message-content, deep-research-immersive-panel message-content", "model-response .markdown"],
    streaming: ["model-response .loading", ".markdown[aria-busy='true']", ".send-button.stop", "button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/app\/([\w-]+)/) || [])[1] || null,
  },
];

globalThis.keptelloAdapterFor = (host) =>
  globalThis.KEPTELLO_ADAPTERS.find((a) => a.hosts.some((h) => host === h || host.endsWith("." + h))) || null;
