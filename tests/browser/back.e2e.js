// "Back to …": the answer goes to the chat you came from, with the extension by itself.
// Run: node tests/browser/back.e2e.js
const assert = require('assert');
const path = require('path');
const setup = require('./carry-setup.js');

(async () => {
  const { ctx, sw, ui, box, say, carry, step, sleep, done } = await setup();

  await step('Back to the chat it came from, with the new answer, to and fro, also when its tab was closed', async () => {
    const start = await ctx.newPage();
    await start.goto('https://chatgpt.com/');
    await say(start, 'Write a poem about rain');
    await start.waitForURL(/\/c\/chat-/);
    await ui(start, '.chip').filter({ hasText: 'Saved ✓' }).waitFor({ timeout: 15000 });
    const home = start.url();
    await sw.evaluate(() => chrome.storage.local.set({ agreedCarry: 'yes' }));
    const c = await carry(start, 'Claude', { last: true });
    await sleep(1500);
    assert.ok(!(await ui(c, '.back').isVisible()), 'no answer yet');
    await say(c, 'make it shorter, my password is hunter2secret!');
    await ui(c, '.back').filter({ hasText: 'Back to ChatGPT' }).waitFor({ timeout: 15000 });
    assert.ok(!(await ui(start, '.back').isVisible()), 'nothing new in the first chat');
    await sleep(2000); // the address has settled
    const links = await sw.evaluate(async () => JSON.stringify((await chrome.storage.local.get('links')).links));
    assert.ok(!/poem|shorter|rain/i.test(links), links);
    // The first time it asks, and does nothing until you agree.
    if (process.env.SHOTS_DIR) await c.screenshot({ path: path.join(process.env.SHOTS_DIR, 'back.png') });
    await ui(c, '.back').click();
    await ui(c, '.list').filter({ hasText: 'You are asked this once' }).waitFor();
    await sleep(2500);
    assert.ok(await ui(c, '.list').filter({ hasText: 'You are asked this once' }).isVisible(), 'time to read it');
    if (process.env.SHOTS_DIR) await c.screenshot({ path: path.join(process.env.SHOTS_DIR, 'back-agree.png') });
    assert.equal((await box(start)).trim(), '');
    // What you were writing there stays.
    await start.bringToFront();
    await start.locator('.ProseMirror').click();
    await start.keyboard.type('My own words. ');
    const tabs = ctx.pages().length;
    await c.bringToFront();
    await ui(c, '.back').filter({ hasText: 'Agree and go back to ChatGPT' }).click();
    await ui(start, '.list').filter({ hasText: 'The answer from Claude is in the message box' }).waitFor({ timeout: 15000 });
    if (process.env.SHOTS_DIR) { await sleep(400); await start.screenshot({ path: path.join(process.env.SHOTS_DIR, 'back-there.png') }); }
    assert.equal(ctx.pages().length, tabs, 'the same tab');
    assert.equal(start.url(), home);
    const got = await box(start);
    assert.match(got, /The answer from Claude\.\s+I asked: make it shorter[\s\S]*Sure\. Here is a considered answer about[\s\S]*My own words\./);
    assert.ok(!got.includes('hunter2secret'), got);
    assert.equal(await start.locator('.user').count(), 1, 'nothing was sent');
    await sleep(1500);
    assert.ok(!(await ui(c, '.back').isVisible()), 'that answer is there already');
    // The other way, once there is a new answer here.
    assert.ok(!(await ui(start, '.back').isVisible()));
    await start.locator('.ProseMirror').click();
    await start.keyboard.press('Control+End');
    await start.keyboard.press('Enter');
    await ui(start, '.back').filter({ hasText: 'Back to Claude' }).waitFor({ timeout: 20000 });
    await ui(start, '.back').click();
    await ui(c, '.list').filter({ hasText: 'The answer from ChatGPT is in the message box' }).waitFor({ timeout: 15000 });
    assert.match(await box(c), /The answer from ChatGPT\.[\s\S]*Go on from this:\s*$/);
    // The first chat is closed: it opens again.
    await start.close();
    await say(c, 'and add a title');
    await ui(c, '.back').filter({ hasText: 'Back to ChatGPT' }).waitFor({ timeout: 20000 });
    const [again] = await Promise.all([ctx.waitForEvent('page'), ui(c, '.back').click()]);
    await ui(again, '.list').filter({ hasText: 'The answer from Claude is in the message box' }).waitFor({ timeout: 25000 });
    assert.equal(again.url(), home);
    assert.match(await box(again), /and add a title/);
    // A tab that shows another chat by now is left alone.
    await again.evaluate(() => history.pushState({}, '', '/c/something-else'));
    await say(c, 'and a second verse');
    await ui(c, '.back').filter({ hasText: 'Back to ChatGPT' }).waitFor({ timeout: 20000 });
    const [third] = await Promise.all([ctx.waitForEvent('page'), ui(c, '.back').click()]);
    await ui(third, '.list').filter({ hasText: 'The answer from Claude is in the message box' }).waitFor({ timeout: 25000 });
    assert.ok(!(await box(again)).includes('second verse'));
    // A chat that came from nowhere has no such button, and Delete everything forgets the links.
    const plain = await ctx.newPage();
    await plain.goto('https://claude.ai/chat/abc123');
    await sleep(2500);
    assert.ok(!(await ui(plain, '.back').isVisible()));
    await assert.rejects(sw.evaluate(() => handlers.bringBack({ site: 'claude', chat: 'abc123', block: 'x' }, {})));
    for (const p of [third, again, plain, c]) await p.close();
  });

  await done();
})().catch((e) => { console.error(e); process.exit(1); });
