const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright-core');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
(async()=>{
 if(!process.env.CHROMIUM_EXECUTABLE) throw new Error('Set CHROMIUM_EXECUTABLE to an installed Chromium executable.');
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE,headless:true});
 try {
 const page=await browser.newPage({viewport:{width:1440,height:1000},reducedMotion:'reduce'});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const checks=[];const base='http://127.0.0.1:8765/prototype/index.html';
 const click=action=>page.locator('[data-action="'+action+'"]').first().click();
 await page.goto(base+'?reduce=1#buyer');
 await page.locator('[data-role="manager"]').click();
 assert.match(await page.locator('#detail-dialog').innerText(),/dispatch_task/);await page.keyboard.press('Escape');checks.push('Agent task details open and close with Escape');
 await click('review-approval');await click('confirm-approval');
 assert.match(await page.locator('#toast').innerText(),/explicitly approve/);checks.push('Unchecked buyer approval cannot create a draft');
 await page.locator('#approve-checkbox').check();await page.locator('#approval-dialog [data-action="stock-change"]').click();await click('confirm-approval');
 assert.match(await page.locator('#approval-warning').innerText(),/outdated or expired/);checks.push('Stock change invalidates an already-open approval');
 await page.screenshot({path:path.join(__dirname,'review','approval-invalidated.png'),fullPage:true,animations:'disabled'});
 await page.keyboard.press('Escape');await click('run');await page.locator('[data-action="review-approval"]').waitFor();
 await click('review-approval');assert.match(await page.locator('#approval-dialog .report').innerText(),/Nila/);await page.locator('#approve-checkbox').check();await click('confirm-approval');
 await page.locator('a[data-nav="history"]').click();await page.locator('h1').filter({hasText:'Every handoff'}).waitFor();
 const drafts=page.locator('.history-item').filter({hasText:/RFQ-\d{3}/});assert.equal(await drafts.count(),1);assert.match(await drafts.first().innerText(),/Never sent/);checks.push('Fresh alternative approval creates one unsent Nila draft');
 await page.locator('a[data-nav="buyer"]').click();await click('review-approval');await page.locator('#approve-checkbox').check();await click('confirm-approval');await page.locator('a[data-nav="history"]').click();await page.locator('h1').filter({hasText:'Every handoff'}).waitFor();assert.equal(await drafts.count(),1);checks.push('Repeated approval does not duplicate the draft');
 await page.locator('a[data-nav="supplier"]').click();await click('sample-csv');await click('publish-csv');assert.match(await page.locator('#toast').innerText(),/Confirm that you reviewed/);await page.locator('#catalogue-confirm').check();await click('publish-csv');assert.match(await page.locator('.step.current').innerText(),/Published/);checks.push('CSV row requires review before publication');
 await page.locator('#document-scope').selectOption('batch');await page.locator('#document-reference').fill('LOT-42');await click('sample-certificate');
 assert.equal(await page.locator('#document-scope').inputValue(),'batch');assert.equal(await page.locator('#document-reference').inputValue(),'LOT-42');
 assert.equal(await page.locator('#evidence-form').count(),0);await click('extract');await page.locator('#evidence-form').waitFor();assert.equal(await page.locator('#evidence-form [name="scope"]').inputValue(),'LOT-42 · batch');
 await page.locator('#evidence-form [name="reviewed"]').check();await page.locator('#evidence-form button[type="submit"]').click();assert.match(await page.locator('main').innerText(),/Supplier-confirmed evidence published/);checks.push('Batch scope survives attachment; explicit extraction and supplier review precede publication');
 await page.locator('a[data-nav="templates"]').click();await page.locator('[data-profile="food"]').click();assert.match(await page.locator('main').innerText(),/Shelf life/);await page.locator('a[data-nav="supplier"]').click();assert.equal(await page.locator('#supplier-profile').inputValue(),'food');checks.push('Food profile changes fields and supplier units');
 await page.locator('a[data-nav="buyer"]').click();await click('no-match');assert.match(await page.locator('.results').innerText(),/No|no/);await click('tool-error');assert.match(await page.locator('.results').innerText(),/another try/);await click('disconnect');assert.match(await page.locator('.results').innerText(),/connected/);checks.push('No match, tool failure and reconnect are distinct states');
 assert.deepEqual(errors,[]);const report={passed:true,checks,errors};fs.writeFileSync(path.join(__dirname,'review','interaction-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
