// "Old info in this chat": you moved, and an old chat still has the old city.
// Run: node tests/browser/old.e2e.js
const assert = require('assert');
const path = require('path');
const setup = require('./carry-setup.js');

(async () => {
  const { ctx, sw, ui, box, step, sleep, done } = await setup();
  const say = (site, chat, content, at, role = 'user') => sw.evaluate((m) => handlers.remember(m), { site, chatId: chat, content, role, at, title: `Chat ${chat}` });
  const open = async (url) => { const p = await ctx.newPage(); await p.goto(url); await ui(p, '.chip').waitFor(); return p; };
  const notice = (p) => ui(p, '.lost').filter({ hasText: 'Old info in this chat' });

  await say('chatgpt', 'gym', 'I live in Pune. Find me a gym close by.', '2026-01-05T10:00:00Z');
  await say('claude', 'food', 'Plan a week of dinners with shops in Pune.', '2026-01-06T10:00:00Z');
  await say('claude', 'name', 'Write a birthday card for Puneet.', '2026-01-06T11:00:00Z');
  await say('gemini', 'aided', 'What is the weather like in Pune in winter?', '2026-01-07T10:00:00Z');
  await say('gemini', 'aided', 'By the way, I am in Bangalore these days.', '2026-01-08T10:00:00Z');
  await say('claude', 'essay', 'Write an essay about the history of Pune.', '2026-01-06T12:00:00Z');
  await say('chatgpt', 'only', 'Pune is a city in India.', '2026-01-08T10:00:00Z', 'assistant');

  await step('Nothing changed: no word about it', async () => {
    const p = await open('https://chatgpt.com/c/gym');
    await sleep(1500);
    assert.ok(!(await notice(p).isVisible()));
    await p.close();
  });

  await step('You moved: the chats with the old city are found, not a name like it, one you corrected, or a mere answer', async () => {
    await say('gemini', 'new', 'I live in Bangalore now.', '2026-03-01T10:00:00Z');
    await say('claude', 'trip', 'Which trains go to Pune on Friday?', '2026-04-01T10:00:00Z'); // after the change: about Pune, not old info
    const r = await sw.evaluate(() => handlers.oldInfo({}));
    assert.deepEqual(r.map((c) => [c.old, c.new, c.chats.map((x) => x.chat)]), [['Pune', 'Bangalore', ['food', 'gym']]]);
  });

  await step('The chat says so, and puts the correction in the message box, not sent; once sent, it is quiet', async () => {
    const p = await open('https://chatgpt.com/c/gym');
    await notice(p).waitFor({ timeout: 5000 });
    await notice(p).click();
    assert.match(await ui(p, '.list').innerText(), /Pune → Bangalore/);
    if (process.env.SHOTS_DIR) await p.screenshot({ path: path.join(process.env.SHOTS_DIR, 'old.png') });
    await ui(p, '.gone .plain').filter({ hasText: 'Put correction' }).click();
    await sleep(700);
    assert.match(await box(p), /Correction: it is Bangalore now, not Pune\. Please use this from here on\./);
    await say('chatgpt', 'gym', 'Correction: it is Bangalore now, not Pune. Please use this from here on.', new Date().toISOString());
    await p.reload();
    await ui(p, '.chip').waitFor();
    await sleep(1500);
    assert.ok(!(await notice(p).isVisible()));
    await p.close();
  });

  await step('"Ignore here" holds for that chat', async () => {
    const p = await open('https://claude.ai/chat/food');
    await notice(p).click();
    await ui(p, '.gone .plain').filter({ hasText: 'Ignore here' }).click();
    await sleep(300);
    await p.reload();
    await ui(p, '.chip').waitFor();
    await sleep(1500);
    assert.ok(!(await notice(p).isVisible()));
    await p.close();
  });

  await step('"Something changed?" in the popup: your own words, the chats, open one, forget it', async () => {
    await say('chatgpt', 'shop', 'The launch is on 12 March. Write the invitation.', '2026-02-05T10:00:00Z');
    const p = await ctx.newPage();
    await p.goto(`chrome-extension://${new URL(sw.url()).host}/popup.html`);
    await p.click('#changed summary');
    await p.fill('#old', '12 March'); await p.fill('#new', '20 April');
    await p.click('#change button');
    const row = p.locator('#changes .res').filter({ hasText: '12 March → 20 April' });
    await row.waitFor();
    assert.match(await row.innerText(), /1 chat still has “12 March”[\s\S]*ChatGPT · Chat shop/);
    if (process.env.SHOTS_DIR) { await p.setViewportSize({ width: 360, height: 760 }); await p.screenshot({ path: path.join(process.env.SHOTS_DIR, 'popup.png') }); }
    const [chat] = await Promise.all([ctx.waitForEvent('page'), row.locator('.chat').click()]);
    await chat.waitForURL('https://chatgpt.com/c/shop');
    await notice(chat).waitFor({ timeout: 5000 });
    await p.fill('#old', 'my password is hunter2secret!'); await p.fill('#new', 'x9');
    await p.click('#change button');
    await p.locator('#change-error').filter({ hasText: /password|few words/ }).waitFor();
    await row.getByText('Forget this change').click();
    await row.waitFor({ state: 'detached' });
    assert.deepEqual(await sw.evaluate(async () => (await chrome.storage.local.get('changes')).changes), []);
    await p.close(); await chat.close();
  });

  await step('A fact you corrected on the memory page counts too, also after a backup and restore', async () => {
    await say('claude', 'job', 'My job is nurse. Write my profile.', '2026-02-06T10:00:00Z');
    const r = await sw.evaluate(async () => {
      const f = (await Local.listFacts()).find((x) => /nurse/.test(x.text));
      await Local.correct({ fact_id: f.fact_id, value: 'teacher' });
      const backup = await Local.exportAll();
      await Local.clear();
      await Local.importAll(JSON.parse(JSON.stringify(backup)));
      return (await handlers.oldInfo({})).find((c) => c.old === 'nurse');
    });
    assert.deepEqual([r.new, r.chats.map((c) => c.chat)], ['teacher', ['job']]);
  });

  await step('Warnings turned off: quiet', async () => {
    await sw.evaluate(() => handlers.setSettings({ settings: { check: false } }));
    const p = await open('https://claude.ai/chat/job');
    await sleep(1500);
    assert.ok(!(await notice(p).isVisible()));
    await p.close();
  });

  await done();
})().catch((e) => { console.error(e); process.exit(1); });
