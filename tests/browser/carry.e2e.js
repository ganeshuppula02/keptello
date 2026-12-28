// "Continue this chat in …", the latest chats of the other AIs, and the "Saved" sign, with the extension by itself.
// Run: node tests/browser/carry.e2e.js (EXTENSION_DIR=<folder> tests another copy, such as the unpacked store zip)
const { chromium } = require('playwright');
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const MOCKS = require('./mock-sites.js');

const ROOT = path.resolve(__dirname, '../..');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'keptello-carry-'));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let n = 0;
const step = async (name, fn) => { await fn(); n++; console.log('ok - ' + name); };

(async () => {
  const ext = path.join(tmp, 'ext');
  fs.cpSync(process.env.EXTENSION_DIR || path.join(ROOT, 'extension'), ext, { recursive: true });
  fs.appendFileSync(path.join(ext, 'adapters.js'), '\nglobalThis.__KEPTELLO_TEST__ = true;\n');
  const ctx = await chromium.launchPersistentContext(path.join(tmp, 'profile'), {
    headless: true, channel: 'chromium', viewport: { width: 1100, height: 760 }, env: { ...process.env, HOME: tmp },
    args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`] });
  let claude = MOCKS['https://claude.ai/chat/abc123'];
  await ctx.route(/^https:\/\/(chatgpt\.com|claude\.ai|gemini\.google\.com)\//, (r) => {
    const u = new URL(r.request().url());
    if (r.request().resourceType() !== 'document') return r.fulfill({ status: 204, body: '' });
    r.fulfill({ contentType: 'text/html', body: u.hostname === 'claude.ai' ? claude : MOCKS[u.hostname === 'chatgpt.com' ? 'https://chatgpt.com/' : 'https://gemini.google.com/app'] });
  });
  const sw = ctx.serviceWorkers()[0] || (await ctx.waitForEvent('serviceworker'));
  await sleep(700);
  await sw.evaluate(() => {
    const update = chrome.tabs.update; // the stand-in pages need a moment to take over a tab the extension opens
    chrome.tabs.update = async (id, o) => { if (o.url) await new Promise((r) => setTimeout(r, 600)); return update.call(chrome.tabs, id, o); };
    return handlers.agree({});
  });
  const saved = () => sw.evaluate(async () => (await Local.exportAll()).episodes.map((e) => `${e.app}|${e.role}|${e.content}`));
  const ui = (p, s) => p.locator(`keptello-ui ${s}`);
  const box = (p) => p.evaluate(() => document.querySelector('.ProseMirror, .ql-editor').innerText);
  const say = async (p, t) => { await p.locator('.ProseMirror, .ql-editor').first().click(); await p.keyboard.press('Control+End'); await p.keyboard.type(t); await p.keyboard.press('Enter'); };
  const carry = async (p, to, { last = false, wait = true } = {}) => {
    await p.bringToFront();
    if (await ui(p, '.panel.open').count() && !(await ui(p, '.carry').isVisible())) await ui(p, '.close').click();
    if (!(await ui(p, '.panel.open').count())) await ui(p, '.chip').click();
    await ui(p, '.carry .last').setChecked(last);
    const [tab] = await Promise.all([ctx.waitForEvent('page'), ui(p, '.carry .plain', { }).filter({ hasText: to }).click()]);
    if (wait) await ui(tab, '.list').filter({ hasText: 'Your chat from' }).waitFor({ timeout: 20000 });
    return tab;
  };
  const gpt = await ctx.newPage();

  await step('An answer is saved, and the button says so', async () => {
    await gpt.goto('https://chatgpt.com/');
    await ui(gpt, '.chip').click();
    await ui(gpt, '.list').filter({ hasText: 'Nothing from your other AIs yet' }).waitFor();
    await ui(gpt, '.close').click();
    await say(gpt, 'Write a script for my video. My password is hunter2secret!');
    await ui(gpt, '.chip').filter({ hasText: 'Saved ✓' }).waitFor({ timeout: 15000 });
    await ui(gpt, '.chip').filter({ hasText: 'Memory' }).waitFor({ timeout: 9000 });
  });

  await step('One click in ChatGPT, and the chat is in the message box of Claude: without the password, and not sent', async () => {
    const before = (await saved()).length;
    // The first time it asks, and does nothing until you agree.
    await gpt.bringToFront();
    await ui(gpt, '.chip').click();
    await ui(gpt, '.carry .plain').filter({ hasText: 'Claude' }).click();
    await ui(gpt, '.carried').filter({ hasText: 'You are asked this once' }).waitFor();
    if (process.env.SHOTS_DIR) await gpt.screenshot({ path: path.join(process.env.SHOTS_DIR, 'continue.png') });
    await sleep(1000);
    assert.ok(!ctx.pages().some((p) => p.url().includes('claude.ai')));
    const t = await carry(gpt, 'Claude');
    assert.ok(t.url().startsWith('https://claude.ai/new'));
    const got = await box(t);
    assert.match(got, /^\[memory context, from keptello\]\s+My chat with ChatGPT/);
    assert.match(got, /Me:\s+Write a script for my video/);
    assert.match(got, /ChatGPT:\s+Sure\. Here is a considered answer about: Write a script/);
    assert.ok(!got.includes('hunter2secret'), got);
    assert.ok(!/Another chat|Hidden answer|Worked for 1m/.test(got));
    assert.match(got, /Continue this work:\s*$/);
    assert.equal(await t.locator('.user').count(), 0, 'nothing was sent');
    assert.equal((await saved()).length, before, 'nothing was saved twice');
    if (process.env.SHOTS_DIR) { await t.bringToFront(); await sleep(400); await t.screenshot({ path: path.join(process.env.SHOTS_DIR, 'carried.png') }); }
    // The cursor is in the box already. Sending it saves your own words only.
    await t.bringToFront();
    await t.keyboard.type('make scene one shorter');
    await t.keyboard.press('Enter');
    await sleep(6500);
    assert.ok((await saved()).includes('claude-web|user|Continue this work: make scene one shorter'), JSON.stringify(await saved()));
    // Once: a refresh doesn't put it there again, and neither does another tab.
    await t.reload();
    await sleep(2500);
    assert.equal((await box(t)).trim(), '');
    const other = await ctx.newPage();
    await other.goto('https://claude.ai/new');
    await sleep(2500);
    assert.equal((await box(other)).trim(), '');
    assert.deepEqual(await sw.evaluate(async () => Object.keys(await chrome.storage.session.get(null)).filter((k) => k.startsWith('carry'))), []);
    await other.close();
    await t.close();
  });

  await step('Only the last answer, and a long chat: the newest whole, the oldest left out and counted', async () => {
    await gpt.bringToFront();
    await ui(gpt, '.close').click();
    await say(gpt, 'Now deep research on tea shops');
    await gpt.locator('.reply-text', { hasText: 'Last line of the report' }).waitFor({ timeout: 9000 });
    await ui(gpt, '.chip').click();
    await ui(gpt, '.carry .plain').filter({ hasText: 'Claude' }).click(); // still being written
    await ui(gpt, '.carried').filter({ hasText: 'still being written' }).waitFor();
    await sleep(3000);
    const one = await carry(gpt, 'Claude', { last: true });
    const got = await box(one);
    assert.ok(got.includes('Now deep research on tea shops') && got.includes('Last line of the report.') && !got.includes('Write a script for my video'));
    await one.close();
    await gpt.evaluate(() => {
      const add = (role, t) => { const d = document.createElement('div'); d.dataset.contentSearchUnitKey = `x${Math.random()}:0:${role}`; d.textContent = t; thread.append(d); };
      for (let i = 0; i < 12; i++) { add('user', `Question number ${i}.`); add('assistant', `Answer number ${i}. ` + 'word '.repeat(2000)); }
      add('user', 'The final question'); add('assistant', 'START ' + 'long '.repeat(14000) + 'END');
    });
    const t = await carry(gpt, 'Claude');
    const long = await box(t);
    assert.ok(long.includes('The final question') && long.includes('START') && long.includes('END'));
    assert.match(long, /\(\d+ earlier messages left out\)/);
    assert.ok(!long.includes('Question number 0.'));
    await t.close();
  });

  await step('To Gemini and to ChatGPT, with a box that comes late, and one that loses what was put in it', async () => {
    const start = claude;
    const from = await ctx.newPage();
    await from.goto('https://claude.ai/chat/abc123');
    await say(from, 'Plan a small garden');
    await ui(from, '.chip').filter({ hasText: 'Saved ✓' }).waitFor({ timeout: 15000 });
    const g = await carry(from, 'Gemini');
    assert.match(await box(g), /My chat with Claude[\s\S]*Plan a small garden/);
    await say(g, 'and add roses');
    await g.locator('.reply-text', { hasText: 'add roses' }).last().waitFor();
    await sleep(1000);
    const c = await carry(g, 'ChatGPT', { last: true });
    assert.match(await box(c), /My chat with Gemini[\s\S]*\(memory context, from keptello\]\s+My chat with Claude[\s\S]*Plan a small garden[\s\S]*add roses/);
    await c.close();
    await g.close();
    claude = start.replace('<body>', '<body><script>setTimeout(() => { const f = document.querySelector("form"); f.hidden = false; f.style.display = "flex"; }, 3000); addEventListener("DOMContentLoaded", () => { document.querySelector("form").style.display = "none"; });</script>');
    const late = await carry(gpt, 'Claude', { last: true });
    assert.match(await box(late), /My chat with ChatGPT/);
    await late.close();
    claude = start.replace('<body>', '<body><script>let once = 1; addEventListener("input", () => { if (once && document.querySelector(".ProseMirror").innerText.includes("My chat with")) { once = 0; setTimeout(() => { document.querySelector(".ProseMirror").innerHTML = ""; }, 200); } }, true);</script>');
    const lost = await carry(gpt, 'Claude', { last: true });
    assert.match(await box(lost), /My chat with ChatGPT[\s\S]*The final question/);
    await lost.close();
    // A long paste becomes an attachment.
    claude = start.replace('<body>', '<body><script>addEventListener("paste", (e) => { const t = e.clipboardData.getData("text/plain"); if (t.length > 4000) { e.preventDefault(); e.stopImmediatePropagation(); window.attached = (window.attached || 0) + 1; } }, true);</script>');
    const file = await carry(gpt, 'Claude', { last: true });
    await ui(file, '.list').filter({ hasText: 'may add it as an attachment' }).waitFor();
    assert.equal(await file.evaluate(() => window.attached), 1);
    assert.match(await box(file), /^Continue this work:\s*$/);
    await file.close();
    claude = start;
    await from.close();
  });

  await step('Code, tables, lists and links are still there in the other AI, and an answer saved without them is not saved again', async () => {
    const t0 = await ctx.newPage();
    await t0.goto('https://chatgpt.com/c/rich');
    const add = (html, q) => t0.evaluate(([html, q]) => {
      document.querySelector('#thread').innerHTML = `<div data-content-search-unit-key="q:0:user">${q}</div><div data-content-search-unit-key="a:1:assistant"><button>Worked for 1m</button><div data-markdown-text-style>${html}</div><button>Copy</button></div>`;
    }, [html, q]);
    const RICH = `<h2>Totals</h2><p>Use <strong>pandas</strong>, see <a href="https://pandas.pydata.org/docs/">the docs</a>.</p>
      <pre><div><div>python<button>Copy code</button></div><div><code class="language-python"><span>def total(rows):</span>\n    <span>return sum(rows)</span>\n</code></div></div></pre>
      <ol><li>Load it<ul><li>as CSV</li></ul></li><li>Add it up</li></ol>
      <table><tr><th>Shop</th><th>Cost</th></tr><tr><td>Tea</td><td>5</td></tr></table>`;
    await add(RICH, 'How do I add up my costs?');
    const plain = await t0.evaluate(() => document.querySelector('[data-markdown-text-style]').innerText);
    await sw.evaluate((content) => Local.remember({ site: 'chatgpt', role: 'assistant', content, chat: 'rich', at: new Date(Date.now() - 6e4).toISOString() }), plain);
    const answers = async () => (await saved()).filter((s) => s.includes('def total')).length;
    await ui(t0, '.chip').click();
    await ui(t0, '.save').click();
    await ui(t0, '.saved').filter({ hasText: 'On this page: 1 from you, 1 from ChatGPT' }).waitFor();
    assert.equal(await answers(), 1, 'saved before, as plain text');
    await add(RICH.replaceAll('total', 'grand_total'), 'And the grand total, please?');
    for (const text of ['Saved 2 messages', 'Already saved']) {
      await ui(t0, '.save').click();
      await ui(t0, '.saved').filter({ hasText: text }).waitFor();
    }
    const want = '## Totals\n\nUse **pandas**, see [the docs](https://pandas.pydata.org/docs/).\n\n```python\ndef grand_total(rows):\n    return sum(rows)\n```\n\n1. Load it\n   - as CSV\n2. Add it up\n\n| Shop | Cost |\n| --- | --- |\n| Tea | 5 |';
    assert.ok((await saved()).includes(`chatgpt-web|assistant|${want}`), JSON.stringify((await saved()).slice(-2)));
    const c = await carry(t0, 'Claude', { last: true });
    // The stand-in's box is a plain one: only its spaces and empty lines differ.
    const lines = (s) => s.replace(/\u00a0/g, ' ').split('\n').filter((l) => l.trim());
    const got = lines(await box(c));
    for (const l of lines(want)) assert.ok(got.includes(l) || got.includes(l.trim()), `${l}\n---\n${got.join('\n')}`);
    await c.close();
    // The list in the panel shows words, not marks.
    const g = await ctx.newPage();
    await g.goto('https://claude.ai/new');
    await ui(g, '.chip').click();
    const row = ui(g, 'label.item.answer').filter({ hasText: 'Totals' }).first();
    await row.waitFor();
    assert.ok(!/\*\*|##|```/.test(await row.innerText()), await row.innerText());
    await g.close();
    await t0.close();
  });

  await step('Too late, or turned off: nothing is put anywhere', async () => {
    await sw.evaluate(() => { const real = Date.now; globalThis.back = () => { Date.now = real; }; Date.now = () => real() - 700000; });
    const old = await carry(gpt, 'Claude', { last: true, wait: false });
    await sw.evaluate(() => back());
    await sleep(4500);
    assert.equal((await box(old)).trim(), '');
    await old.close();
    await assert.rejects(sw.evaluate(() => handlers.continueIn({ to: 'https://example.com', block: 'x' })));
    assert.equal(await sw.evaluate(() => handlers.takeCarried({ site: 'claude' }, { tab: { id: 424242 } })), null);
  });

  await step('With nothing typed, or no match, the latest chats of the other AIs are there, each with its answer', async () => {
    const t = await ctx.newPage();
    await t.goto('https://claude.ai/new');
    await ui(t, '.chip').click();
    await ui(t, '.sec').filter({ hasText: 'Latest from your other AIs' }).waitFor();
    assert.ok(!/make scene one shorter|Plan a small garden/.test(await ui(t, '.list').innerText()), 'not what you did here');
    if (process.env.SHOTS_DIR) { await sleep(400); await t.screenshot({ path: path.join(process.env.SHOTS_DIR, 'latest.png') }); }
    const row = ui(t, 'label.item:not(.answer)').filter({ hasText: 'add roses' });
    await row.locator('input').check();
    await ui(t, '.insert').filter({ hasText: 'Insert 2 into message' }).click();
    await t.waitForFunction(() => /considered answer about: and add roses|considered answer about: .*add roses/s.test(document.querySelector('.ProseMirror').innerText));
    await t.reload();
    await t.locator('.ProseMirror').click();
    await t.keyboard.type('zebra quantum lighthouse');
    await ui(t, '.chip').click();
    await ui(t, '.none').filter({ hasText: 'Nothing matches these words' }).waitFor();
    await ui(t, '.sec').filter({ hasText: 'Latest from your other AIs' }).waitFor();
    await t.close();
  });

  await ctx.close();
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(`\n${n} checks passed`);
})().catch((e) => { console.error(e); process.exit(1); });
