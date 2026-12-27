// Minimal stand-ins for the three chat sites, with the page structure the adapters look for.
// They test the extension's mechanics; they can't prove the real sites still use these selectors.
const common = (composer, sendBtn, replyHtml, finish) => `<!doctype html><html><head><meta charset="utf-8">
<style>body{font:15px sans-serif;margin:0;padding:20px 20px 160px} form{position:fixed;left:20px;right:20px;bottom:20px;display:flex;gap:8px;border:1px solid #ccc;border-radius:12px;padding:10px;background:#fff}
rich-textarea{display:block;flex:1} [contenteditable]{flex:1;min-height:24px;outline:none} textarea{flex:1}</style></head><body>
<div id="thread"><div class="old">${replyHtml('An old reply from before Keptello was installed.', false)}</div></div>
<form onsubmit="return false">${composer}${sendBtn}</form>
<script>
const replyHtml = ${replyHtml.toString()};
const box = () => document.querySelector('[contenteditable=true], textarea');
const text = () => box().tagName === 'TEXTAREA' ? box().value : box().innerText;
function clear(){ if (box().tagName === 'TEXTAREA') box().value=''; else box().innerHTML=''; }
const report = 'How software can reduce money paperwork\\n' + Array.from({ length: 200 }, (_, i) => 'Point ' + i + ': shops lose hours to invoices, reminders and tax returns.').join('\\n') + '\\nIt should always ask you before it can transfer money.\\nLast line of the report.';
function asked(t){ const u = document.createElement('user-query'); u.style.display = 'block'; u.className='user'; u.dataset.messageAuthorRole = 'user'; u.dataset.testid = 'user-message'; u.textContent = t; thread.append(u); }
if (location.pathname.startsWith('/c/') && sessionStorage.getItem('mock')) {   // an open chat after a refresh
  asked(sessionStorage.getItem('mock'));
  const wrap = document.createElement('div'); wrap.innerHTML = replyHtml('', false); thread.append(wrap);
  setTimeout(() => { wrap.querySelector('.reply-text').innerText = report; }, 500);
}
function send(){
  const t = text().trim(); if (!t) return;
  setTimeout(() => {               // like the real sites: the box clears after the key/click handlers run
    clear();
    asked(t);
    // like the real site: a new chat gets its address a moment later, when its answer is already on the page
    if (location.hostname === 'chatgpt.com' && location.pathname === '/') setTimeout(() => history.pushState({}, '', '/c/chat-' + Date.now()), 300);
    sessionStorage.setItem('mock', t);
    const wrap = document.createElement('div'); wrap.innerHTML = replyHtml('', true); thread.append(wrap);
    let i = 0; const target = wrap.querySelector('.reply-text');
    if (/deep research/i.test(t)) { setTimeout(() => { target.innerText = report; ${finish} }, 2500); return; }
    const words = ('Sure. Here is a considered answer about: ' + t).split(' ');
    const tick = setInterval(() => { target.textContent += (i ? ' ' : '') + words[i++]; if (i >= words.length) { clearInterval(tick); ${finish} } }, 40);
  }, 0);
}
document.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && box().contains(e.target)) { e.preventDefault(); send(); } });
document.querySelector('form button:not(.idea)').addEventListener('click', send);
if (document.querySelector('.late-paste')) box().addEventListener('paste', e => {   // the real Claude box adds a paste a moment later
  e.preventDefault(); const t = e.clipboardData.getData('text/plain');
  setTimeout(() => document.execCommand('insertText', false, t), 150);
});
</script></body></html>`;

const pages = {
  'https://chatgpt.com/': common(
    `<button type="button" class="idea" style="position:absolute;right:0;top:-44px;height:36px;width:220px">An idea from the site</button><div id="prompt-textarea" class="ProseMirror" contenteditable="true"></div>`,
    `<button type="button" data-testid="send-button">Send</button>`,
    (t, live) => `<div data-message-author-role="assistant"><div class="reply-text">${t}</div></div>${live ? '<button data-testid="stop-button" class="stop">Stop</button>' : ''}`,
    `document.querySelectorAll('.stop').forEach(b => b.remove());`),
  'https://claude.ai/chat/abc123': common(
    `<div class="ProseMirror late-paste" contenteditable="true"></div>`,
    `<button type="button" aria-label="Send message">Send</button>`,
    (t, live) => `<div data-is-streaming="${live}"><div class="font-claude-response"><div class="reply-text">${t}</div></div></div>`,
    `wrap.querySelector('[data-is-streaming]').dataset.isStreaming = 'false';`),
  'https://gemini.google.com/app': common(
    `<rich-textarea><div class="ql-editor" contenteditable="true"></div></rich-textarea>`,
    `<button type="button" class="send-button" aria-label="Send message">Send</button>`,
    (t) => `<model-response><message-content><div class="reply-text">${t}</div></message-content></model-response>`,
    ``),
};

pages['https://chatgpt.com/c/'] = pages['https://chatgpt.com/'];
module.exports = pages;
