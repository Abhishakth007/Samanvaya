// Local design review. Uses an already-installed Playwright, without downloading dependencies.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const fs = require('node:fs');
const path = require('node:path');
const out = path.join(__dirname, 'review');
fs.mkdirSync(out, { recursive: true });
(async () => {
  if (!process.env.CHROMIUM_EXECUTABLE) throw new Error('Set CHROMIUM_EXECUTABLE to an installed Chromium executable.');
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE, headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const base = 'http://127.0.0.1:8765/prototype/index.html';
  const result = { browser: 'Chromium', checks: [], errors };
  const motionOnly = process.argv.includes('--motion-only');
  for (const route of (motionOnly ? [] : ['buyer', 'supplier', 'templates', 'history'])) {
    await page.goto(base + '?t=4#' + route);
    await page.locator('main h1').waitFor();
    await page.screenshot({ path: path.join(out, route + '-desktop.png'), fullPage: true, animations:'disabled' });
    result.checks.push({ route, ...(await page.evaluate(() => ({ title: document.querySelector('h1')?.textContent, horizontalOverflow: document.documentElement.scrollWidth > innerWidth, brokenImages: [...document.images].filter(i => !i.complete || !i.naturalWidth).map(i => i.src), buttons: document.querySelectorAll('button').length }))) });
  }
  if (!motionOnly) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(base + '?reduce=1#buyer');
  await page.locator('main h1').waitFor();
  await page.screenshot({ path: path.join(out, 'buyer-mobile-reduced.png'), fullPage: true });
  result.checks.push({ route: 'buyer-mobile-reduced', ...(await page.evaluate(() => ({ horizontalOverflow: document.documentElement.scrollWidth > innerWidth, motionClass: document.documentElement.className + ' ' + document.body.className }))) });
  await page.goto('http://127.0.0.1:8765/state-gallery.html');
  await page.locator('#voice-state').selectOption('denied');
  result.checks.push({route:'state-gallery-mobile',...(await page.evaluate(()=>({horizontalOverflow:document.documentElement.scrollWidth>innerWidth,voiceState:document.querySelector('#voice-output h3').textContent,designedStateCards:document.querySelectorAll('.card').length})))});
  await page.setViewportSize({width:1440,height:1000});
  await page.screenshot({path:path.join(out,'state-gallery.png'),fullPage:true,animations:'disabled'});
  }
  await page.setViewportSize({width:1280,height:900});
  for (const reduced of [false,true]) {
    await page.goto('http://127.0.0.1:8765/assets/animation-preview.html?t=1' + (reduced ? '&reduce=1' : ''));
    await page.waitForFunction(() => document.querySelector('#stage').dataset.frame !== undefined);
    await page.screenshot({path:path.join(out,'motion-'+(reduced?'reduced':'normal')+'.png'),fullPage:true});
    result.checks.push({route:'motion-'+(reduced?'reduced':'normal'),...(await page.evaluate(()=>({frame:document.querySelector('#stage').dataset.frame,reduced:document.querySelector('#stage').dataset.reduced,status:document.querySelector('#status').textContent}))) });
  }
  fs.writeFileSync(path.join(out, 'browser-report.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  await browser.close();
  if (errors.length || result.checks.some(c => c.horizontalOverflow || c.brokenImages?.length)) process.exitCode = 1;
})().catch(e => { console.error(e); process.exitCode = 1; });
