// End-to-end: real Chromium + the extension + the real Keptello helper, on stand-in chat pages.
// Run: node tests/browser/extension.e2e.js   (needs Playwright; PYTHON may point at Keptello's python)
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const assert = require('assert/strict');
const MOCKS = require('./mock-sites');

const ROOT = path.resolve(__dirname, '../..');
const PY = process.env.PYTHON || 'python3';
const EXT_ID = 'emnmimdcgdggdjfeneibcmdkkpfkkcap';
const SHOTS = process.env.SHOTS_DIR;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'keptello-ext-'));
const db = path.join(tmp, 'memory.db');
const udd = path.join(tmp, 'profile');
const hostDir = path.join(udd, 'NativeMessagingHosts');
const env = { ...process.env, KEPTELLO_HOME: path.join(tmp, 'home'), KEPTELLO_CONFIG: path.join(tmp, 'config.json') };
fs.writeFileSync(env.KEPTELLO_CONFIG, JSON.stringify({ db, embedder: 'none', auto_cleanup: '0' }));

// A test copy of the extension whose panel uses an open shadow root, so the test can see inside it.
const ext = path.join(tmp, 'extension');
fs.cpSync(path.join(ROOT, 'extension'), ext, { recursive: true });
fs.appendFileSync(path.join(ext, 'adapters.js'), '\nglobalThis.__KEPTELLO_TEST__ = true;\n');

function installHost() {
  execFileSync(PY, ['-m', 'keptello.browser', 'install', '--browser', 'chromium', '--manifest-dir', hostDir], { env, cwd: ROOT });
}
function rows(sql) {
  if (!fs.existsSync(db)) return [];
  const out = execFileSync(PY, ['-c', `import sqlite3,json,sys; c=sqlite3.connect(sys.argv[1]); print(json.dumps(c.execute(sys.argv[2]).fetchall()))`, db, sql], { stdio: ['ignore', 'pipe', 'ignore'] });
  return JSON.parse(out);
}
async function waitFor(fn, what, ms = 8000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if (await fn()) return; } catch {}
    await sleep(150);
  }
  throw new Error(`timed out waiting for: ${what}`);
}
const episodes = (app, role) => rows(`SELECT content FROM episodes WHERE source_app='${app}' AND role='${role}' ORDER BY created_at, rowid`).map((r) => r[0]);

(async () => {
  installHost();
  const ctx = await chromium.launchPersistentContext(udd, {
    headless: true,
    channel: 'chromium', // the headless mode that supports extensions
    env,
    args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`],
    viewport: { width: 1100, height: 760 },
  });
  // Keep every other request to these sites (icons and so on) off the network.
  // Registered first: in Playwright the route added last wins, so the pages below take priority.
  await ctx.route(/^https:\/\/(chatgpt\.com|chat\.openai\.com|claude\.ai|gemini\.google\.com)\//, (r) => r.fulfill({ status: 204, body: '' }));
  for (const [url, html] of Object.entries(MOCKS)) {
    await ctx.route(url + '*', (r) => r.fulfill({ contentType: 'text/html', body: html }));
  }
  let sw = ctx.serviceWorkers()[0] || (await ctx.waitForEvent('serviceworker'));
  assert.ok(sw.url().startsWith(`chrome-extension://${EXT_ID}/`), 'extension has its fixed ID');
  const results = [];
  const step = async (name, fn) => { await fn(); results.push(name); console.log('ok -', name); };

  const page = await ctx.newPage();
  if (process.env.DEBUG) {
    page.on('console', (m) => console.log('[page]', m.text()));
    sw.on('console', (m) => console.log('[sw]', m.text()));
  }

  await step('Nothing is read or saved before you agree on the welcome page', async () => {
    const welcome = ctx.pages().find((p) => p.url().endsWith('/welcome.html')) || (await ctx.waitForEvent('page', { predicate: (p) => p.url().endsWith('/welcome.html') }));
    await page.goto('https://chatgpt.com/');
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('Typed before agreeing.');
    await page.keyboard.press('Enter');
    await sleep(2500);
    assert.equal(await page.locator('keptello-ui').count(), 0);
    const kept = await sw.evaluate(async () => JSON.stringify([await chrome.storage.local.get(null), await remember({ site: 'chatgpt', role: 'user', content: 'Typed before agreeing.' })]));
    assert.match(kept, /not agreed/);
    assert.ok(!kept.includes('Typed'), kept);
    assert.equal(rows('SELECT count(*) FROM episodes')[0]?.[0] || 0, 0);
    await welcome.locator('#no').click();
    assert.ok(await welcome.locator('#off').isVisible());
    await welcome.reload();
    if (SHOTS) await welcome.screenshot({ path: path.join(SHOTS, 'welcome.png'), fullPage: true });
    await welcome.locator('#yes').click();
    await welcome.locator('#ok').waitFor();
    await page.locator('keptello-ui .chip').waitFor(); // starts in the open chat, without a reload
    await sleep(2500);
    assert.equal(rows('SELECT count(*) FROM episodes')[0]?.[0] || 0, 0); // what came before stays out
    await welcome.close();
  });

  await step('ChatGPT: a sent message is saved, an old reply is not, the new reply is', async () => {
    await page.goto('https://chatgpt.com/');
    const box = page.locator('div.ProseMirror');
    await box.click();
    await waitFor(async () => {
      const [a, b] = [await page.locator('keptello-ui .chip').boundingBox(), await page.locator('.idea').boundingBox()];
      return a && a.y + a.height <= b.y;
    }, "the Memory button is off the site's own button");
    await page.keyboard.type('For project acme we deploy with fly.io and always use pnpm.');
    await page.keyboard.press('Enter');
    await waitFor(() => episodes('chatgpt-web', 'user').length === 1, 'user message saved');
    assert.deepEqual(episodes('chatgpt-web', 'user'), ['For project acme we deploy with fly.io and always use pnpm.']);
    await waitFor(() => episodes('chatgpt-web', 'assistant').length === 1, 'reply saved', 10000);
    assert.match(episodes('chatgpt-web', 'assistant')[0], /^Sure\. Here is a considered answer about: For project acme/);
    assert.ok(!rows("SELECT content FROM episodes").flat().some((c) => c.includes('old reply')), 'old reply not saved');
  });

  await step('Claude: send button works; memory panel finds it and inserts it visibly', async () => {
    await page.goto('https://claude.ai/chat/abc123');
    const box = page.locator('div.ProseMirror');
    await box.click();
    await page.keyboard.type('How do we deploy acme again?');
    await page.waitForTimeout(1200); // suggestion while typing
    const chip = page.locator('keptello-ui .chip');
    await waitFor(async () => (await chip.locator('.count').textContent()) !== '', 'suggestion count');
    await chip.click();
    const item = page.locator('keptello-ui label.item').first();
    await item.waitFor();
    assert.match(await item.textContent(), /fly\.io/);
    if (SHOTS) {
      await sleep(300); // let the panel finish fading in
      await page.screenshot({ path: path.join(SHOTS, 'panel.png') });
    }
    await item.locator('input').check();
    await page.locator('keptello-ui .insert').click();
    await waitFor(async () => /memory context/.test(await box.innerText()), 'memory inserted');
    await sleep(500);
    const text = await box.innerText();
    assert.match(text, /^\[memory context, from keptello\]/);
    assert.equal(text.split('[memory context, from').length, 2, 'inserted once');
    assert.match(text, /fly\.io/);
    assert.match(text, /How do we deploy acme again\?$/);
    await waitFor(() => rows("SELECT count(*) FROM feedback WHERE verdict='helpful' AND app='claude-web'")[0]?.[0] === 2, // the message and the answer it got
                  'inserted memory recorded as helpful');
    await page.locator('button[aria-label="Send message"]').click();
    await waitFor(() => episodes('claude-web', 'user').length === 1, 'claude message saved');
    await waitFor(async () => !(await chip.getAttribute('class')).includes('has'), 'the count goes away once sent');
    assert.deepEqual(episodes('claude-web', 'user'), ['How do we deploy acme again?'], 'inserted memory block is not saved again');
    await waitFor(() => episodes('claude-web', 'assistant').length === 1, 'claude reply saved', 10000);
    assert.ok(!episodes('claude-web', 'assistant')[0].includes('memory context'), 'a reply quoting the block is stored without it');
  });

  await step("Claude: 'Don't remember this chat' stops saving that chat", async () => {
    await page.locator('keptello-ui .chip').click();
    await page.locator('keptello-ui .ignore').check();
    await page.locator('keptello-ui .close').click();
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('This is private and should not be kept.');
    await page.keyboard.press('Enter');
    await sleep(2500);
    assert.equal(episodes('claude-web', 'user').length, 1);
    assert.ok(!rows("SELECT content FROM episodes").flat().some((c) => c.includes('private')));
  });

  let popup = await ctx.newPage();
  await step('Popup: shows connected, counts, and search', async () => {
    await popup.goto(`chrome-extension://${EXT_ID}/popup.html`);
    await waitFor(async () => (await popup.locator('#state').textContent()) === 'On', 'popup says On');
    assert.equal(await popup.locator('#n-msgs').textContent(), String(rows('SELECT count(*) FROM episodes')[0][0]));
    // "Open memory inbox" starts the inbox on this computer and opens it in a new tab.
    const [inboxTab] = await Promise.all([ctx.waitForEvent('page'), popup.locator('#open-inbox').click()]);
    await inboxTab.waitForSelector('text=Your memory', { timeout: 20000 });
    assert.match(inboxTab.url(), /^http:\/\/127\.0\.0\.1:\d+\/$/);
    await inboxTab.close();
    // The popup closes itself once the inbox is open; open it again.
    popup = await ctx.newPage();
    await popup.goto(`chrome-extension://${EXT_ID}/popup.html`);
    await waitFor(async () => (await popup.locator('#state').textContent()) === 'On', 'popup says On again');
    // Projects read their chats from the program.
    const [projects] = await Promise.all([ctx.waitForEvent('page'), popup.locator('#open-projects').click()]);
    await projects.fill('#name', 'Website');
    await projects.click('#create button');
    await projects.locator('#found .item button').first().click();
    await waitFor(async () => /\d message/.test(await projects.locator('#chats .item').first().textContent()), 'the chat in the project');
    await projects.click('#see summary');
    await waitFor(async () => /My project: "Website"[\s\S]*My chats about it so far/.test(await projects.locator('#brief').textContent()), 'the text of the project');
    await projects.close();
    popup = await ctx.newPage();
    await popup.goto(`chrome-extension://${EXT_ID}/popup.html`);
    await waitFor(async () => (await popup.locator('#state').textContent()) === 'On', 'popup says On once more');
    await popup.locator('#q').fill('pnpm');
    await waitFor(async () => (await popup.locator('.res').count()) > 0, 'popup search results');
    // "Why?" under a fact says where it came from.
    execFileSync(PY, ['-c', `from keptello.store import MemoryStore
s = MemoryStore(${JSON.stringify(db)})
s.remember("I moved to Lisbon", source_app="cursor", facts=[{"subject": "user", "predicate": "lives in", "value": "Lisbon"}])
s.close()`], { env: { ...env, KEPTELLO_EMBEDDER: 'none' }, cwd: ROOT });
    await popup.locator('#q').fill('lisbon');
    await popup.locator('.res .why').first().click();
    await waitFor(async () => /You said it in Cursor on/.test(await popup.locator('.whybox').first().textContent()), 'the reason');
    assert.doesNotMatch(await popup.locator('.whybox').first().textContent(), /looked it up/);  // the popup is you, not an AI app
    assert.equal(await popup.locator('.whybox blockquote').first().textContent(), 'I moved to Lisbon');
    if (SHOTS) {
      await popup.setViewportSize({ width: 360, height: 600 });
      await popup.screenshot({ path: path.join(SHOTS, 'popup.png'), fullPage: true });
    }
  });

  await step('Pause and per-site switches stop saving; turning back on resumes', async () => {
    await popup.locator('#paused').check();
    await page.goto('https://gemini.google.com/app');
    await page.locator('.ql-editor').click();
    await page.keyboard.type('Paused message should not be saved.');
    await page.keyboard.press('Enter');
    await sleep(1500);
    assert.equal(episodes('gemini-web', 'user').length, 0);
    await popup.locator('#paused').uncheck();
    await popup.locator('[data-site="gemini"]').uncheck();
    await page.locator('.ql-editor').click();
    await page.keyboard.type('Gemini is switched off.');
    await page.keyboard.press('Enter');
    await sleep(1500);
    assert.equal(episodes('gemini-web', 'user').length, 0);
    await popup.locator('[data-site="gemini"]').check();
    await page.locator('.ql-editor').click();
    await page.keyboard.type('Gemini is back on now.');
    await page.locator('button.send-button').click();
    await waitFor(() => episodes('gemini-web', 'user').length === 1, 'gemini message saved');
    await waitFor(() => episodes('gemini-web', 'assistant').length === 1, 'gemini reply saved', 10000);
  });

  await step('Helper unavailable: messages wait in a queue and are saved once it is back', async () => {
    fs.renameSync(path.join(hostDir, 'com.keptello.host.json'), path.join(tmp, 'hidden.json'));
    // A new browser-side connection is needed for the missing helper to matter.
    sw = ctx.serviceWorkers()[0];
    await sw.evaluate(() => { try { port && port.disconnect(); } catch {} port = null; });
    await page.goto('https://chatgpt.com/');
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('Saved later, when Keptello is reachable again.');
    await page.keyboard.press('Enter');
    await waitFor(async () => (await sw.evaluate(async () => (await chrome.storage.local.get('queue')).queue?.length || 0)) >= 1, 'message queued');
    assert.ok(!rows("SELECT content FROM episodes").flat().some((c) => c.includes('Saved later')));
    fs.renameSync(path.join(tmp, 'hidden.json'), path.join(hostDir, 'com.keptello.host.json'));
    await popup.reload(); // the popup's status check flushes the queue
    await waitFor(() => rows("SELECT content FROM episodes").flat().some((c) => c.includes('Saved later')), 'queued message saved');
  });

  await step('Someone who used the program before 0.4 keeps going, without being asked again', async () => {
    await sw.evaluate(async () => { await chrome.storage.local.remove(['program', 'agreedTo']); probedAt = 0; });
    await page.goto('https://chatgpt.com/');
    await page.locator('keptello-ui .chip').waitFor({ state: 'attached' });
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('Still in the program after the update.');
    await page.keyboard.press('Enter');
    await waitFor(() => rows("SELECT content FROM episodes").flat().some((c) => c.includes('after the update')), 'saved in the program');
    assert.equal(await sw.evaluate(async () => (await Local.status()).stats.episodes), 0);
  });

  const recent = () => rows("SELECT source_app, role, content, conversation_id FROM episodes ORDER BY rowid");
  await step('Research in a new ChatGPT chat: the long answer is saved, found from Claude with its question, and inserted whole', async () => {
    await page.goto('https://chatgpt.com/');
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('do a deep research how we can implement ai in financial side to decrease the work burden');
    await page.keyboard.press('Enter');
    await waitFor(() => recent().some((r) => r[2].includes('Last line of the report')), 'the long answer is saved', 9000);
    const [q, a] = recent().slice(-2);
    assert.deepEqual([q[1], a[1]], ['user', 'assistant']);
    assert.ok(q[3] && q[3] === a[3], 'question and answer are in one conversation');
    await page.goto('https://claude.ai/chat/abc123');
    await page.addStyleTag({ content: 'form { bottom: 45vh !important }' }); // the box is in the middle on a new chat
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('ai in financial research');
    const chip = page.locator('keptello-ui .chip');
    await waitFor(async () => (await chip.locator('.count').textContent()) !== '', 'suggestion count');
    await chip.click();
    const answer = page.locator('keptello-ui label.answer', { hasText: 'How software can reduce' });
    await answer.waitFor();
    assert.match(await answer.textContent(), /AI reply, all 2,\d\d\d words · ChatGPT/);
    assert.ok((await page.locator('keptello-ui .panel').boundingBox()).y >= 0, 'the panel stays inside the window');
    if (SHOTS) { await page.bringToFront(); await sleep(400); await page.screenshot({ path: path.join(SHOTS, 'answer.png') }); }
    await page.locator('keptello-ui label.item', { hasText: 'do a deep research' }).first().locator('input').check();
    assert.ok(!(await answer.locator('input').isChecked()), 'an answer that reads like an order is yours to tick');
    await page.locator('keptello-ui .insert', { hasText: 'See the answer first' }).click(); // inserts nothing
    assert.equal(await answer.locator('input').isChecked(), false);
    assert.ok(await page.locator('keptello-ui .only').isVisible());
    assert.match(await answer.locator('.alone').textContent(), /Tick this yourself.*always ask you before it can transfer money/);
    await answer.locator('input').check();
    await page.locator('keptello-ui .insert').click();
    await waitFor(async () => (await page.locator('div.ProseMirror').innerText()).includes('Last line of the report'), 'the whole answer is in the message');
    assert.equal((await page.locator('div.ProseMirror').innerText()).split('Last line of the report').length, 2, 'once');
  });

  await step('An answer that arrives after a refresh is saved; what was there before is not', async () => {
    await page.goto('https://chatgpt.com/');
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('Please do deep research on tea exports');
    await page.keyboard.press('Enter');
    await page.waitForURL('**/c/**');
    const before = recent().filter((r) => r[2].includes('Last line of the report')).length;
    await page.reload();
    await waitFor(() => recent().filter((r) => r[2].includes('Last line of the report')).length === before + 1, 'saved after the refresh', 9000);
    assert.ok(!recent().some((r) => r[2].includes('An old reply')));
  });

  // A tab the extension opens may start loading before the stand-in pages take over, and get the real site.
  // So it opens empty here, and then goes to the address it was given.
  const opened = async (click) => {
    await sw.evaluate(() => {
      const create = chrome.tabs.create;
      chrome.tabs.create = (o) => { globalThis.openedAt = o.url; chrome.tabs.create = create; return create.call(chrome.tabs, { ...o, url: 'about:blank' }); };
    });
    const [tab] = await Promise.all([ctx.waitForEvent('page'), click()]);
    const url = await sw.evaluate(() => globalThis.openedAt);
    await tab.goto(url);
    return [tab, url];
  };

  await step('A chat whose question was saved long ago, without its answer: warned, then Save this chat puts them together', async () => {
    const day = '2026-01-05T10:00:00+00:00', said = 'Please do deep research on tea exports';
    execFileSync(PY, ['-c', `import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); a=c.execute("SELECT conversation_id FROM episodes WHERE content=?",(sys.argv[2],)).fetchone()[0]
c.execute("DELETE FROM episodes WHERE conversation_id=? AND role='assistant'",(a,)); c.execute("UPDATE episodes SET conversation_id=NULL, occurred_at=? WHERE content=?",(sys.argv[3],sys.argv[2])); c.commit()`, db, said, day], { stdio: ['ignore', 'ignore', 'inherit'] });
    const look = async () => {
      await page.locator('div.ProseMirror').click();
      await page.keyboard.type('research on tea exports');
      await page.locator('keptello-ui .chip').click();
      await page.locator('keptello-ui label.item', { hasText: said }).first().locator('input').check();
    };
    await look();
    await page.locator('keptello-ui .alone', { hasText: 'not saved yet' }).first().waitFor();
    if (SHOTS) await page.screenshot({ path: path.join(SHOTS, 'alone.png') });
    assert.ok(await page.locator('keptello-ui .only').isVisible());
    // Its chat isn't known, so ChatGPT opens, and the chat is recognised by the question once you open it.
    const [tab, home] = await opened(() => page.locator('keptello-ui .insert', { hasText: 'Get the answer first' }).click());
    assert.equal(home, 'https://chatgpt.com/');
    await tab.goto(page.url());
    await tab.locator('keptello-ui .saved', { hasText: 'The answer is saved. Go back' }).waitFor();
    await tab.close();
    const [q, a] = recent().filter((r) => r[2] === said || r[2].includes('Last line of the report')).slice(-2);
    assert.equal(q[3], a[3], 'one conversation');
    assert.ok(rows("SELECT occurred_at FROM episodes WHERE content LIKE '%Last line of the report%' ORDER BY rowid DESC LIMIT 1")[0][0].startsWith('2026-01-05T10:00:00'), 'the answer gets the time of its question');
    await page.locator('keptello-ui .q input').press('Enter');
    await page.locator('keptello-ui label.answer', { hasText: 'How software can reduce' }).first().waitFor();
    await page.reload();
    await page.locator('keptello-ui .chip').waitFor();
  });

  await step('Get the answer from ChatGPT: one click in Claude opens the chat, saves it, and the answer is there', async () => {
    const chat = page.url().split('/').pop();
    execFileSync(PY, ['-c', `import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); assert c.execute("DELETE FROM episodes WHERE conversation_id=? AND role='assistant'",('chatgpt-web:'+sys.argv[2],)).rowcount; c.commit()`, db, chat], { stdio: ['ignore', 'ignore', 'inherit'] });
    const claude = await ctx.newPage();
    await claude.goto('https://claude.ai/chat/abc123');
    await claude.locator('keptello-ui .chip').waitFor();
    await claude.locator('div.ProseMirror').click();
    await claude.keyboard.type('research on tea exports');
    await claude.locator('keptello-ui .chip').click();
    const get = claude.locator('keptello-ui .get').first();
    await get.waitFor();
    if (SHOTS) { await sleep(400); await claude.screenshot({ path: path.join(SHOTS, 'get.png') }); }
    const [tab, url] = await opened(() => get.click());
    assert.equal(url, `https://chatgpt.com/c/${chat}`);
    await tab.locator('keptello-ui .saved', { hasText: 'The answer is saved. Go back' }).waitFor();
    if (SHOTS) await tab.screenshot({ path: path.join(SHOTS, 'got.png') });
    await claude.locator('keptello-ui .insert', { hasText: 'See the answer first' }).waitFor();
    assert.equal(await claude.evaluate(() => document.visibilityState), 'visible', 'Claude is in front again');
    // The site changes again and no answer is marked as one: the big text that isn't yours is still found.
    await tab.evaluate(() => document.querySelectorAll('[data-content-search-unit-key$=":assistant"]').forEach((e) => { e.removeAttribute('data-content-search-unit-key'); }));
    await tab.locator('keptello-ui .save').first().click();
    await tab.locator('keptello-ui .saved', { hasText: /1 from ChatGPT \([1-9]/ }).waitFor();
    // Nothing at all to find: it says so, and the details for a report hold no words of the chat.
    await tab.evaluate(() => document.querySelectorAll('.reply-text').forEach((e) => e.remove()));
    await tab.locator('keptello-ui .close').click();
    await tab.locator('keptello-ui .chip').click();
    await tab.locator('keptello-ui .save').first().click();
    await tab.locator('keptello-ui .saved', { hasText: 'No AI answer was found' }).waitFor();
    await ctx.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: 'https://chatgpt.com' });
    await tab.locator('keptello-ui .details').click();
    await tab.locator('keptello-ui .saved', { hasText: 'Copied.' }).waitFor();
    const details = await tab.evaluate(() => navigator.clipboard.readText());
    assert.match(details, /[1-9] x \[data-content-search-unit-key/);
    assert.ok(!/tea|exports|Worked|invoice/i.test(details), details);
    await tab.close();
    // Back in Claude the answer is there by itself, with the question ticked; the answer has a sentence to read first.
    const asked = claude.locator('keptello-ui label.item', { hasText: 'tea exports' }).first();
    assert.ok(await asked.locator('input').isChecked());
    if (SHOTS) { await claude.bringToFront(); await sleep(300); await claude.screenshot({ path: path.join(SHOTS, 'back.png') }); }
    await claude.locator('keptello-ui .only').click();
    await claude.waitForFunction(() => /tea exports/.test(document.querySelector('div.ProseMirror').innerText) && /memory context/.test(document.querySelector('div.ProseMirror').innerText));
    assert.ok(!/How software can reduce/.test(await claude.locator('div.ProseMirror').innerText()));
    await claude.close();
  });

  await step("ChatGPT's older page still works, and nothing from a hidden chat was ever saved", async () => {
    const back = page.url();
    await page.goto('https://chat.openai.com/');
    await page.locator('#prompt-textarea').click();
    await page.keyboard.type('A question on the older page');
    await page.keyboard.press('Enter');
    await waitFor(() => recent().some((r) => r[1] === 'assistant' && r[2].endsWith('A question on the older page')), 'its answer is saved', 9000);
    const all = recent().map((r) => r[2]).join('\n');
    assert.ok(!/Hidden answer|Another chat|Worked for 1m/.test(all), 'only the words of the chat you see');
    await page.goto(back);
    await page.locator('keptello-ui .chip').waitFor();
    // An answer that was unticked comes along, unless you choose only your question.
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('question on the older page');
    await page.locator('keptello-ui .chip').click();
    await page.locator('keptello-ui label.item:not(.answer)', { hasText: 'older page' }).first().locator('input').check();
    await page.locator('keptello-ui label.answer', { hasText: 'considered answer about: A question on the older' }).locator('input').uncheck();
    await page.locator('keptello-ui .insert', { hasText: 'Insert with the answer' }).click();
    await page.waitForFunction(() => /considered answer about: A question on the older page/.test(document.querySelector('div.ProseMirror').innerText));
    await page.reload();
    await page.locator('keptello-ui .chip').waitFor();
    await sleep(1000);
  });

  await step('Save this chat: adds what is on the page, leaves out what is here', async () => {
    const n = recent().length;
    await page.locator('keptello-ui .chip').click();
    const save = page.locator('keptello-ui .save'), said = page.locator('keptello-ui .saved');
    await save.click();
    await said.filter({ hasText: 'Already saved.' }).waitFor(); // the step before saved it all
    assert.equal(recent().length, n);
    await page.locator('keptello-ui .close').click();
    await page.locator('keptello-ui .chip').click();
    await save.click();
    await said.filter({ hasText: 'Already saved.' }).waitFor();
    assert.equal(recent().length, n);
    await page.locator('keptello-ui .close').click();
  });

  await step('A page left open while the extension restarts says to refresh, and works after it', async () => {
    const chip = page.locator('keptello-ui .chip');
    const settings = await ctx.newPage(); // as on a real computer: without Developer mode Chrome turns an unpacked extension off
    await settings.goto('chrome://extensions');
    await settings.evaluate(() => chrome.developerPrivate.updateProfileConfiguration({ inDeveloperMode: true }));
    await settings.close();
    await sw.evaluate(() => setTimeout(() => chrome.runtime.reload(), 50)).catch(() => {});
    await chip.filter({ hasText: 'Refresh page' }).waitFor({ timeout: 15000 });
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('What do I like?');
    await chip.click();
    await page.locator('keptello-ui .list', { hasText: 'has to be refreshed' }).waitFor();
    await sleep(1500); // the restarted extension is up
    if (process.env.SHOTS_DIR) await page.screenshot({ path: path.join(process.env.SHOTS_DIR, 'refresh.png') });
    await page.locator('keptello-ui .insert').click();
    await chip.filter({ hasText: 'Memory' }).waitFor({ timeout: 15000 });
    // New files in its folder, as after an update of the program: it starts again with them by itself.
    const m = path.join(ext, 'manifest.json');
    fs.writeFileSync(m, fs.readFileSync(m, 'utf8').replace(/"version": "[^"]+"/, '"version": "99.0.0"'));
    const popup = await ctx.newPage();
    await popup.goto(`chrome-extension://${EXT_ID}/popup.html`);
    await popup.evaluate(() => chrome.alarms.create('flush', { when: Date.now() + 100 })).catch(() => {});
    await chip.filter({ hasText: 'Refresh page' }).waitFor({ timeout: 45000 });
    await sleep(1500);
    await page.reload();
    await chip.filter({ hasText: 'Memory' }).waitFor({ timeout: 15000 });
    assert.equal(await page.locator('keptello-ui .version').textContent(), '99.0.0');
    await page.locator('div.ProseMirror').click();
    await page.keyboard.type('Sent after the restart.');
    await page.keyboard.press('Enter');
    await waitFor(() => rows("SELECT content FROM episodes").flat().some((c) => c.includes('after the restart')), 'saved again');
  });

  await ctx.close();
  console.log(`\n${results.length} browser checks passed`);
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
