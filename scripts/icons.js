// Makes every icon from docs/images/logo.svg. Run: node scripts/icons.js
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
const svg = fs.readFileSync(path.join(ROOT, 'docs/images/logo.svg'), 'utf8');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  const draw = async (size, pad, files) => {
    await p.setViewportSize({ width: size, height: size });
    await p.setContent(`<style>body{margin:0}svg{display:block;margin:${pad}px;width:${size - 2 * pad}px;height:${size - 2 * pad}px}</style>${svg}`);
    for (const f of files) await p.screenshot({ path: path.join(ROOT, f), omitBackground: true });
  };
  for (const n of [16, 32, 48]) await draw(n, 0, [`extension/icons/${n}.png`]);
  await draw(128, 4, ['extension/icons/128.png', 'docs/images/icon.png']);
  await draw(512, 0, ['plugin/.claude-plugin/icon.png']);
  await b.close();
})();
