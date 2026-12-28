// What the tests of moving a chat between AIs share: a browser with the extension, stand-in pages, and the clicks.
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

module.exports = async ({ allow = [] } = {}) => { // allow: sites whose permission counts as given, for a test can't click the browser's own question
  const ext = path.join(tmp, 'ext');
  fs.cpSync(process.env.EXTENSION_DIR || path.join(ROOT, 'extension'), ext, { recursive: true });
  fs.appendFileSync(path.join(ext, 'adapters.js'), '\nglobalThis.__KEPTELLO_TEST__ = true;\n');
  if (allow.length) {
    const f = path.join(ext, 'manifest.json'), m = JSON.parse(fs.readFileSync(f));
    fs.writeFileSync(f, JSON.stringify({ ...m, host_permissions: allow }));
  }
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
    const create = chrome.tabs.create;
    chrome.tabs.create = async (o) => {
      if (!/^https:/.test(o.url)) return create.call(chrome.tabs, o);
      const tab = await create.call(chrome.tabs, { ...o, url: 'about:blank' });
      return chrome.tabs.update(tab.id, { url: o.url });
    };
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
  return { ctx, sw, saved, ui, box, say, carry, step, sleep, page: (html) => { claude = html ?? MOCKS['https://claude.ai/chat/abc123']; }, claude,
    async done() { await ctx.close(); fs.rmSync(tmp, { recursive: true, force: true }); console.log(`\n${n} checks passed`); } };
};
