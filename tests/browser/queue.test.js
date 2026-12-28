// The extension's message queue, run in Node with a stand-in for the chrome.* APIs:
// nothing is lost, repeated or reordered when the helper goes away and comes back.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function load(host) {
  const area = () => {
    const data = {};
    return {
      data,
      async get(k) { await null; return structuredClone(Object.fromEntries([].concat(k).filter((x) => x in data).map((x) => [x, data[x]]))); },
      async set(o) { await null; Object.assign(data, structuredClone(o)); },
    };
  };
  const local = area();
  local.data.program = true; // the program has answered before, so this browser waits for it
  const ev = { addListener() {} };
  const chrome = {
    storage: { local, session: area(), onChanged: ev },
    action: { async setBadgeText() {}, async setBadgeBackgroundColor() {} },
    alarms: { create() {}, onAlarm: ev },
    tabs: { async create() {}, async query() { return []; }, onUpdated: ev, onRemoved: ev },
    permissions: { onAdded: ev, onRemoved: ev, async contains() { return false; } },
    scripting: { async getRegisteredContentScripts() { return []; } },
    runtime: {
      getManifest: () => ({ version: "0" }),
      onMessage: ev, onInstalled: ev, onStartup: ev, lastError: null,
      connectNative() {
        if (!host.up) throw new Error('helper not found');
        let onMsg;
        return {
          onMessage: { addListener(f) { onMsg = f; } }, onDisconnect: ev,
          postMessage(m) { setTimeout(() => onMsg({ id: m.id, ...host.answer(m) }), 1); },
        };
      },
    },
  };
  const ctx = vm.createContext({ chrome, crypto, TextEncoder, setTimeout, clearTimeout, console, structuredClone, importScripts() {} });
  for (const f of ['sites.js', 'background.js']) vm.runInContext(fs.readFileSync(path.join(__dirname, '../../extension', f), 'utf8'), ctx);
  return { ctx, local };
}

const msg = (content, chatId = 'c1') => ({ site: 'chatgpt', role: 'user', content, chatId });
const settle = () => new Promise((r) => setTimeout(r, 80));

(async () => {
  const saved = [];
  const failOnce = new Set(['during flush']);
  const host = {
    up: false,
    answer(m) {
      if (m.method !== 'remember') return { ok: true, result: {} };
      if (failOnce.delete(m.params.content)) return { ok: false, error: 'busy' };
      saved.push(m.params);
      return { ok: true, result: { episode_id: 'ep' } };
    },
  };
  const { ctx, local } = load(host);
  assert.equal((await ctx.remember(msg('before agreeing'))).skipped, 'not agreed');
  assert.equal(local.data.queue, undefined);
  local.data.agreed = 'yes';
  for (let i = 0; i < 5; i++) assert.ok((await ctx.remember(msg(`offline ${i}`))).queued);
  assert.equal(local.data.queue.length, 5);

  host.up = true;
  const flushes = [ctx.flushQueue(), ctx.flushQueue()]; // two at once
  assert.ok((await ctx.remember(msg('during flush'))).queued); // fails while the queue is being sent
  await Promise.all(flushes);
  await ctx.flushQueue();
  await settle();
  const texts = saved.map((p) => p.content).sort();
  assert.deepEqual(texts, ['during flush', ...[0, 1, 2, 3, 4].map((i) => `offline ${i}`)]);
  assert.equal(local.data.queue.length, 0);
  assert.ok(saved.every((p) => p.message_id && p.at));
  console.log('ok - nothing is lost or saved twice while the queue is sent');

  await ctx.remember(msg('yes, use option 2', 'chat A'));
  await ctx.remember(msg('yes, use option 2', 'chat A'));
  await ctx.remember(msg('yes, use option 2', 'chat B'));
  assert.equal(saved.filter((p) => p.content === 'yes, use option 2').length, 2);
  console.log('ok - the same words in another chat are saved, a repeat in the same chat is not');

  const off = load({ up: false });
  off.local.data.agreed = 'yes';
  off.local.data.queue = Array.from({ length: 5000 }, (_, i) => ({ content: `m${i}` }));
  await off.ctx.remember(msg('one more'));
  assert.equal(off.local.data.queue.length, 5000);
  assert.equal(off.local.data.queue.at(-1).content, 'one more');
  assert.equal(off.local.data.dropped, 1);
  console.log('ok - a full queue keeps the newest and counts what it had to drop');
})().catch((e) => { console.error(e); process.exit(1); });
