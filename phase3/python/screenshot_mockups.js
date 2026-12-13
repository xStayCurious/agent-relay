// Screenshots each phone frame of mockups.html. Requires Playwright with a Chromium install.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const dir = path.resolve(process.argv[2]);
  const names = fs.readFileSync(path.join(dir, 'names.txt'), 'utf8').split('\n');
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
  await page.goto('file://' + path.join(dir, 'mockups.html'));
  for (let i = 0; i < names.length; i++) {
    await page.locator(`#s${i} .phone`).screenshot({ path: path.join(dir, names[i] + '.png') });
  }
  await browser.close();
})();
