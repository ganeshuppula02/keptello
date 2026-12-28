// How to find the message box, the send button, your messages (asked) and the assistant's replies on each site.
// These sites change their page structure often; each entry lists fallbacks, newest first.
// If capture stops working on a site, this is the file to update.
"use strict";

globalThis.KEPTELLO_ADAPTERS = [
  {
    site: "chatgpt",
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
    composer: ["rich-textarea .ql-editor[contenteditable='true']", ".ql-editor[contenteditable='true']", "textarea"],
    send: ["button.send-button", "button[aria-label*='Send' i]:not([aria-label*='feedback' i])"],
    asked: ["user-query .query-text", "user-query"],
    reply: ["model-response message-content, deep-research-immersive-panel message-content", "model-response .markdown"],
    streaming: ["model-response .loading", ".markdown[aria-busy='true']", ".send-button.stop", "button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/app\/([\w-]+)/) || [])[1] || null,
  },
  // The sites below are off until you add them. Their marks come from what other open projects report in late 2026; where one is
  // missing or no longer fits, learn.js finds its own. Whether you sent something, and when an answer is finished, is seen from the page.
  {
    site: "grok",
    composer: ["form [data-testid='chat-input'] [contenteditable='true']", ".tiptap.ProseMirror[contenteditable='true']"],
    asked: ["[data-testid='user-message'] [data-bubble-text]", "[data-testid='user-message']"],
    reply: ["[data-testid='assistant-message']"],
    text: "[data-response-markdown], .response-content-markdown", // without its thoughts
    streaming: ["button[data-testid='composer-stop']", "form button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/c\/([\w-]+)/) || [])[1] || new URLSearchParams(location.search).get("chat") || null,
  },
  {
    site: "perplexity",
    composer: ["#ask-input[contenteditable='true']", "[data-ask-input-container] [contenteditable='true']"],
    asked: ["[data-message-bubble='right'] .select-text", "[data-message-bubble='right']", ".group\\/user-bubble"],
    reply: ["[data-workflow-final-text]:has(.prose)", "main .prose"],
    text: ".prose",
    streaming: ["button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/(?:search|session)\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "deepseek",
    composer: ["textarea.ds-scroll-area", "textarea[placeholder*='DeepSeek']"],
    asked: [".ds-message:has(.ds-collapsible-text):not(:has(.ds-assistant-message-main-content, .ds-think-content))", ".ds-message:not(:has(.ds-markdown, .ds-think-content))"],
    reply: [".ds-assistant-message-main-content", ".ds-message > .ds-markdown"],
    streaming: [".ds-button--primary:has(svg path[d^='M2 4.88'])"], // the shape of its stop sign
    chatId: () => (location.pathname.match(/\/chat\/s\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "mistral",
    composer: ["[data-chat-input-bar] .ProseMirror[contenteditable='true']", "form .ProseMirror[contenteditable='true']"],
    asked: ["[data-message-author-role='user'] .select-text", "[data-message-author-role='user']"],
    reply: ["[data-message-author-role='assistant']:has([data-message-part-type='answer'])"],
    text: "[data-message-part-type='answer']",
    messageId: (el) => el.closest("[data-message-id]")?.dataset.messageId || null,
    streaming: ["button[aria-label*='Stop' i]"],
    chatId: () => (location.pathname.match(/\/chat\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "qwen",
    composer: ["textarea.message-input-textarea"],
    asked: [".qwen-chat-message-user .user-message-content", ".qwen-chat-message-user"],
    reply: [".qwen-chat-message-assistant:has(.phase-answer)", ".qwen-chat-message-assistant"],
    text: ".response-message-content.phase-answer",
    streaming: [".stop-button"],
    chatId: () => (location.pathname.match(/\/c\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "kimi",
    composer: [".chat-input-editor[contenteditable='true']"],
    send: [".send-button-container"],
    asked: [".segment-user .user-content", ".segment-user"],
    reply: [".segment-assistant"],
    text: ".markdown-container:not(.toolcall-content-text)", // its thoughts have that second name too
    streaming: [".send-button-container.stop"],
    chatId: () => (location.pathname.match(/\/chat\/([\w-]+)/) || [])[1] || null,
  },
  {
    site: "meta",
    composer: ["[data-testid='composer-input'][contenteditable='true']"],
    asked: ["[data-message-type='user']"],
    reply: ["[data-testid='assistant-message']"],
    text: ".ur-markdown",
    streaming: [],
    chatId: () => (location.pathname.match(/\/prompt\/([\w-]+)/) || [])[1] || null,
  },
  { // it is moving to a new page: both are left to learn.js
    site: "copilot",
    asked: ["[data-content='user-message']", "[data-testid='chatQuestion'] .fai-UserMessage__message"],
    reply: ["[data-content='ai-message']", "[data-testid='markdown-reply']"],
    streaming: [],
    chatId: () => (location.pathname.match(/\/(?:chats|conversation)\/([\w-]+)/) || [])[1] || null,
  },
];

// Names and addresses are in sites.js.
globalThis.keptelloAdapterFor = (host) => {
  const site = keptelloSiteOf(host), a = site && KEPTELLO_ADAPTERS.find((x) => x.site === site);
  return a ? { ...a, label: KEPTELLO_SITES[site].name, extra: KEPTELLO_SITES[site].extra } : null;
};
