// A new user's first minutes in Chromium: empty memory, past Claude Code sessions, an export file, guesses, a question.
// Run: node tests/browser/start.e2e.js   (PYTHON may point at Keptello's python; SHOTS_DIR saves screenshots)
const { chromium } = require('playwright');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const assert = require('assert/strict');

const ROOT = path.resolve(__dirname, '../..');
const PY = process.env.PYTHON || 'python3';
const SHOTS = process.env.SHOTS_DIR;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'keptello-start-'));
const env = { ...process.env, KEPTELLO_DB: path.join(tmp, 'memory.db'), KEPTELLO_EMBEDDER: 'none', KEPTELLO_CONFIG: path.join(tmp, 'none.json'), CLAUDE_CONFIG_DIR: path.join(tmp, 'claude') };

// Two past sessions of Claude Code, and a Claude export.
const line = (uuid, role, content, cwd, at) => JSON.stringify({ type: role, uuid, cwd, timestamp: at, message: { role, content } });
for (const [proj, id, ...msgs] of [['atlas', 's1', 'We use Postgres for the database. Add an index on orders.', 'Done, I added the index.'],
  ['pustak', 's2', 'I prefer small commits over big ones. Set up the Flutter app.', 'The app is ready.']]) {
  const d = path.join(tmp, 'claude', 'projects', proj); fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(path.join(d, `${id}.jsonl`), msgs.map((m, i) => line(`${id}-${i}`, i % 2 ? 'assistant' : 'user', m, `/work/${proj}`, `2026-05-0${i + 1}T10:00:00Z`)).join('\n'));
}
const chat = (i, name, text) => ({ uuid: `c${i}`, name, created_at: '2026-03-01T10:00:00Z', chat_messages: [
  { uuid: `m${i}a`, sender: 'human', text, created_at: `2026-03-0${i + 1}T10:00:00Z` }, { uuid: `m${i}b`, sender: 'assistant', text: 'Here are some ideas.', created_at: `2026-03-0${i + 1}T10:01:00Z` }] });
const exportFile = path.join(tmp, 'conversations.json');
fs.writeFileSync(exportFile, JSON.stringify([chat(0, 'Lisbon flat hunt', "I moved to Lisbon last month. I'm allergic to peanuts, which cafes are safe?"),
  chat(1, 'Lisbon tram passes', 'My wife Meera needs a tram pass.'), chat(2, 'Weekend near Lisbon', "I'm a teacher so weekends only."),
  chat(3, 'Old job', 'I drive a Kia Rio.')]));

(async () => {
  const proc = spawn(PY, ['-m', 'keptello', 'start', '--no-open'], { env, cwd: ROOT });
  const url = await new Promise((res, rej) => { proc.stdout.on('data', (d) => res(String(d).trim().split('\n')[0])); proc.on('exit', () => rej(new Error('server exited'))); });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1200, height: 900 } });
  const errors = []; page.on('pageerror', (e) => errors.push(e.message));
  const ok = (name) => console.log('ok -', name);
  const shot = async (n) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `start-${n}.png`), fullPage: true }); };

  await page.goto(url);
  await page.waitForSelector("text=Let's give your AI apps a memory");
  await page.waitForSelector('text=2 past sessions in 2 projects');
  assert.ok(await page.getByText('Tell me three things').isVisible());
  await shot('1-empty');
  ok('an empty memory says what to do, and finds the Claude Code sessions already here');

  await page.getByRole('button', { name: 'Add them' }).click();
  await page.waitForSelector('text=Added 4 messages.');
  await page.waitForSelector('text=Here is what I learned about you');
  assert.match(await page.locator('main').textContent(), /atlas, database: Postgres/);
  ok('one click brings in the sessions and shows what they say');

  await page.setInputFiles('#file', exportFile);
  await page.waitForSelector('text=Added 8 messages.');
  await page.waitForSelector('text=You live in Lisbon');
  const text = await page.locator('main').textContent();
  for (const t of ['You are allergic to peanuts', 'Your wife is Meera', 'Your job: teacher', 'Your car: Kia Rio', 'Lisbon · 3 chats']) assert.ok(text.includes(t), t);
  assert.ok(!/\bnull\b|undefined/.test(text));
  await shot('2-learned');
  ok('an export file is imported, with guesses and topics from it');

  const card = (t) => page.locator('.card.guess', { hasText: t });
  await card('You live in Lisbon').getByRole('button', { name: 'Yes' }).click();
  await page.waitForSelector('.chip.ok');
  await card('Your job: teacher').getByRole('button', { name: 'Change' }).click();
  await page.locator('.guess input[type=text]').fill('maths teacher');
  await page.locator('.guess').getByRole('button', { name: 'Save' }).click();
  await page.waitForFunction(() => document.querySelectorAll('.guess .chip.ok').length === 2);
  await card('Your car: Kia Rio').getByRole('button', { name: 'No', exact: true }).click();
  await page.waitForFunction(() => !document.querySelector('main').textContent.includes('Kia Rio'));
  const facts = execFileSync(PY, ['-c', `import sqlite3; print(sorted(r[0] for r in sqlite3.connect(${JSON.stringify(env.KEPTELLO_DB)}).execute("select value from facts where status='active'")))`]);
  assert.equal(String(facts).trim(), "['Lisbon', 'maths teacher']");
  ok('yes saves, change corrects, and no saves nothing');

  await page.fill('.askbar input', 'which cafes are safe for my allergy?');
  await page.getByRole('button', { name: 'Ask', exact: true }).click();
  await page.waitForSelector('text=Open the conversation');
  await shot('3-asked');
  ok('a question finds the right chat, with its source');

  await page.reload();
  await page.setViewportSize({ width: 390, height: 800 });
  await page.getByRole('button', { name: 'Start here' }).click();
  await page.waitForSelector('text=Did I get these right?');
  assert.ok(!(await page.locator('main').textContent()).includes('Kia Rio'), 'a no is remembered');
  const wide = await page.evaluate(() => document.documentElement.scrollWidth);
  assert.ok(wide <= 392, `no sideways scrolling on a phone (${wide}px)`);
  await shot('4-phone');
  ok('a no is remembered, and the page fits a phone-width window');

  fs.writeFileSync(path.join(tmp, 'photo.json'), '{"a": 1}');
  await page.setInputFiles('#file', path.join(tmp, 'photo.json'));
  await page.waitForSelector("text=doesn't look like a ChatGPT, Claude or Gemini export");
  ok('a wrong file gets a clear answer');

  assert.deepEqual(errors, []);
  await browser.close();
  proc.kill();
  console.log('\nstart: all checks passed');
})().catch((e) => { console.error(e); process.exit(1); });
