// AI sites Keptello has never seen: it learns to read them from one message. With the extension by itself.
// Run: node tests/browser/anysite.e2e.js
const assert = require('assert');
const path = require('path');
const setup = require('./carry-setup.js');

const WORDS = 'Start with a small cart near the station. Rent is about 9,000 a month there, and mornings bring the most people. Keep the menu short: ginger tea, masala tea and one snack.';
const esc = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
// Every page: css, what it draws for your message and for an answer, and its message box. The rest is shared: a page that types the answer.
const PAGES = {
  // Classes made by a build tool, the same bubble for both, told apart by one class only. Enter sends.
  'bubbles.example': {
    box: '<div class="bar"><textarea placeholder="Ask"></textarea><button>↑</button></div>',
    you: (t) => `<div class="css-1ab2c3 row justify-end"><div class="css-9z8y7x bubble">${t}</div></div>`,
    ai: () => '<div class="css-1ab2c3 row justify-start"><img alt="" width=20 height=20><div class="css-9z8y7x bubble"><div class="md out"></div><div class="tools"><button>Copy</button><button>Share</button></div></div></div>',
  },
  // Roles in data attributes, an editor box, a button without a name, notes while it searches, small print under the box and a list of chats.
  'roles.example': {
    side: '<nav><a href="#">Tea cart plan</a><a href="#">How do I open a tea shop near the station?</a></nav>',
    box: '<div class="wrap"><div contenteditable="true" class="ed"></div><div><span role="button" class="go">Go</span></div></div><p class="fine">AI can make mistakes. Check important information before you rely on it, always.</p>',
    you: (t) => `<article data-author="human"><p>${t}</p><time>10:42</time><button>Edit</button></article>`,
    ai: () => '<article data-author="machine"><section class="steps">Searching the web for tea shops near stations in your city</section><div class="out"></div><footer>3 sources</footer></article>',
    before: (el) => el.querySelector('.steps'),
  },
  // Own tags, and the whole list drawn again when the chat gets its address.
  'tags.example': {
    box: '<chat-input><textarea></textarea><button aria-label="senden">x</button></chat-input>',
    you: (t) => `<user-turn><span>${t}</span></user-turn>`,
    ai: () => '<model-turn><div class="out"></div></model-turn>',
    redraw: true, address: '/room/7f3a9c21-aa',
  },
  // Paragraphs with nothing around them that tells who said it but the place in the page.
  'localhost:3411': {
    box: '<div id="io"><textarea id="in"></textarea><button id="b">Send</button></div>',
    you: (t) => `<div class="m"><div class="who">You</div><div class="txt">${t}</div></div>`,
    ai: () => '<div class="m"><div class="who">llama</div><div class="txt out"></div></div>',
  },
};
const html = (p) => `<!doctype html><meta charset="utf-8"><title>Chat</title><style>body{font:15px sans-serif;margin:0 20px 140px} nav{float:left;width:180px} nav a{display:block}
.bar,.wrap,chat-input,#io{position:fixed;left:220px;right:20px;bottom:40px;display:flex;border:1px solid #aaa;padding:8px} .fine{position:fixed;bottom:0;left:220px} textarea,.ed{flex:1;min-height:24px}</style>
${p.side || ''}<main><div class="list"></div></main>${p.box}<script>
const you = ${p.you}, ai = ${p.ai}, before = ${p.before || 'null'}, list = document.querySelector('.list');
const box = document.querySelector('textarea, [contenteditable]'), read = () => box.value ?? box.innerText;
function send() {
  const t = read().trim(); if (!t || t === 'only a line') return;
  setTimeout(() => {
    if ('value' in box) box.value = ''; else box.innerHTML = '';
    list.insertAdjacentHTML('beforeend', you(t.replace(/</g, '&lt;')));
    ${p.address ? `if (location.pathname === '/') setTimeout(() => { history.pushState({}, '', '${p.address}'); ${p.redraw ? "list.innerHTML = list.innerHTML; cur = list.lastElementChild.querySelector('.out') || cur;" : ''} }, 400);` : ''}
    let cur;
    setTimeout(() => {
      list.insertAdjacentHTML('beforeend', ai()); const el = list.lastElementChild; cur = el.querySelector('.out');
      window.start = () => { const parts = ('About "' + t + '": ${WORDS}').split(' '); let i = 0;
        const k = setInterval(() => { const o = [...list.querySelectorAll('.out')].at(-1); o.textContent += (i ? ' ' : '') + parts[i++]; if (i === parts.length) { clearInterval(k); o.innerHTML = '<p>' + o.innerHTML + '</p><ul><li>First</li><li>Second</li></ul>'; } }, 30); };
      if (before) { const go = document.querySelector('.go'); go.innerHTML = '<i>stop</i>'; setTimeout(() => { before(el).remove(); window.start(); }, 7000); setTimeout(() => { go.innerHTML = 'Go'; }, 10500); } else window.start();
    }, 250);
  });
}
box.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } });
[...document.querySelectorAll('button, [role=button]')].forEach((b) => b.addEventListener('click', send));
</script>`;

(async () => {
  const hosts = Object.keys(PAGES);
  const { ctx, sw, saved, ui, box, say, carry, step, sleep, done } = await setup({ allow: hosts.map((h) => `${h.startsWith('localhost') ? 'http' : 'https'}://${h}/*`) });
  for (const h of hosts) await ctx.route((u) => u.host === h, (r) => r.fulfill({ contentType: 'text/html', body: html(PAGES[h]) }));
  const at = (h) => `${h.startsWith('localhost') ? 'http' : 'https'}://${h}/`;
  const write = async (p, t, how = 'Enter') => {
    await p.bringToFront();
    await p.locator('textarea, [contenteditable]').first().click();
    await p.keyboard.type(t);
    if (how === 'Enter') await p.keyboard.press('Enter'); else await p.locator(how).click();
  };
  const learned = (h) => sw.evaluate(async (h) => (await chrome.storage.local.get(`learned-${h}`))[`learned-${h}`], h);
  const until = async (f, what, ms = 25000) => { for (let i = 0; i < ms / 200; i++) { if (await f()) return; await sleep(200); } throw new Error(`no ${what}`); };

  await step('Not on a site you did not add', async () => {
    const p = await ctx.newPage();
    await p.goto(at(hosts[0]));
    await sleep(1500);
    assert.equal(await p.locator('keptello-ui').count(), 0);
    await p.close();
    await assert.rejects(sw.evaluate(() => handlers.addSite({ url: 'https://claude.ai/' })));
    await assert.rejects(sw.evaluate(() => handlers.addSite({ url: 'chrome://extensions/' })));
  });

  const open = {};
  await step('Added, it learns each page from one message, and saves question and answer whole', async () => {
    for (const h of hosts) await sw.evaluate((url) => handlers.addSite({ url }), at(h));
    await Promise.all(hosts.map(async (h) => { open[h] = await ctx.newPage(); await open[h].goto(at(h)); await ui(open[h], '.chip').waitFor(); }));
    const q = 'How do I open a tea shop near the station?';
    for (const [i, h] of hosts.entries()) await write(open[h], q, i === 1 ? '.go' : 'Enter');
    for (const h of hosts) {
      await until(async () => (await saved()).some((s) => s.startsWith(`${h}-web|assistant|`)), `answer of ${h}`);
      const got = (await saved()).filter((s) => s.startsWith(`${h}-web|`)).sort().reverse(); // yours first
      assert.deepEqual(got, [`${h}-web|user|${q}`, `${h}-web|assistant|About "${q}": ${WORDS}\n\n- First\n- Second`], JSON.stringify([got, await learned(h)], null, 1));
    }
  });

  await step('The marks it learned are names only, and a second message needs no learning', async () => {
    for (const h of hosts) {
      const m = await learned(h);
      assert.ok(!m || !/tea|station|open/i.test(JSON.stringify(m)), JSON.stringify(m));
      console.log(`     ${h}: ${m ? `${m.asked}  |  ${m.reply}` : 'by place'}`);
    }
    for (const h of hosts) await write(open[h], 'And what does a licence cost?');
    for (const h of hosts) {
      await until(async () => (await saved()).filter((s) => s.startsWith(`${h}-web|assistant|`)).length === 2, `second answer of ${h}`);
      assert.equal((await saved()).filter((s) => s.startsWith(`${h}-web|`)).length, 4, h);
    }
  });

  await step('Enter that only makes a new line is not taken for sending', async () => {
    const before = (await saved()).length;
    await write(open[hosts[0]], 'only a line');
    await sleep(4000);
    assert.equal((await saved()).length, before);
    await open[hosts[0]].locator('textarea').fill('');
  });

  await step('Continue from it in Claude, and back to the same chat', async () => {
    const h = 'tags.example', p = open[h];
    await sw.evaluate(() => chrome.storage.local.set({ agreedCarry: 'yes', agreedBack: 'yes' }));
    const c = await carry(p, 'Claude');
    const got = await box(c);
    assert.match(got, /My chat with tags\.example[\s\S]*Me:\s+How do I open a tea shop[\s\S]*tags\.example:\s+About[\s\S]*Me:\s+And what does a licence cost\?/);
    await say(c, 'make it shorter');
    await ui(c, '.back').filter({ hasText: 'Back to tags.example' }).waitFor({ timeout: 20000 });
    await ui(c, '.back').click();
    await ui(p, '.list').filter({ hasText: 'The answer from Claude is in the message box' }).waitFor({ timeout: 15000 });
    assert.match(await p.locator('textarea').inputValue(), /The answer from Claude\.[\s\S]*make it shorter/);
    await c.close();
  });

  await step('Continue to it, and back, when its address has the chat', async () => {
    const gpt = await ctx.newPage();
    await gpt.goto('https://chatgpt.com/');
    await say(gpt, 'Plan my tea shop');
    await ui(gpt, '.chip').filter({ hasText: 'Saved ✓' }).waitFor({ timeout: 15000 });
    const t = await carry(gpt, 'tags.example');
    assert.match(await t.locator('textarea').inputValue(), /My chat with ChatGPT[\s\S]*Plan my tea shop/);
    await write(t, 'as a table please');
    await ui(t, '.back').filter({ hasText: 'Back to ChatGPT' }).waitFor({ timeout: 25000 });
    assert.equal(await sw.evaluate(async () => (await chrome.storage.local.get('customSites')).customSites['tags.example'].chat), '/room/');
    await t.close(); await gpt.close();
  });

  await step('Turned off: gone from the page, and nothing is saved', async () => {
    const h = hosts[0];
    await sw.evaluate(async (h) => handlers.setSettings({ settings: { sites: { ...(await settings()).sites, [h]: false } } }), h);
    const p = await ctx.newPage();
    await p.goto(at(h));
    await sleep(1500);
    assert.equal(await p.locator('keptello-ui').count(), 0);
    assert.ok(!(await sw.evaluate(async () => (await chrome.scripting.getRegisteredContentScripts()).map((s) => s.id))).includes(`site-${h}`));
    await p.close();
  });

  await step('ChatGPT changes its page: it learns the new one from your next message', async () => {
    await ctx.unrouteAll({ behavior: 'ignoreErrors' });
    const p2 = { ...PAGES['roles.example'], box: PAGES['roles.example'].box.replace('class="ed"', 'id="prompt-textarea" class="ed"').replace('class="go"', 'data-testid="send-button" class="go"').replaceAll('span', 'button') };
    await ctx.route((u) => u.host === 'chatgpt.com', (r) => r.fulfill({ contentType: 'text/html', body: html(p2) }));
    const p = await ctx.newPage();
    await p.goto('https://chatgpt.com/');
    await ui(p, '.chip').waitFor();
    await write(p, 'Is the new page any trouble for you?', '.go');
    await until(async () => (await saved()).some((s) => s.startsWith('chatgpt-web|assistant|About "Is the new page')), 'answer on the changed page');
    const got = (await saved()).filter((s) => s.includes('Is the new page')).sort().reverse();
    assert.deepEqual(got, ['chatgpt-web|user|Is the new page any trouble for you?', `chatgpt-web|assistant|About "Is the new page any trouble for you?": ${WORDS}\n\n- First\n- Second`]);
    await p.close();
  });

  await done();
})().catch((e) => { console.error(e); process.exit(1); });
