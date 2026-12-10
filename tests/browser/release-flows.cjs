const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium, devices} = require('playwright');
const {AxeBuilder} = require('@axe-core/playwright');

const base = process.env.CONVERTHUB_URL || 'http://localhost:19714';
const tls = base.startsWith('https:');
const fixture = path.join(__dirname, 'fixtures', 'sample.pdf');
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGNUZHRmYGBgYmBgYGBgAAAExABpL+hlmgAAAABJRU5ErkJggg==','base64');

async function main() {
  const browser = await chromium.launch(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {});
  const options = {ignoreHTTPSErrors:process.env.CONVERTHUB_TEST_PRIVATE_CA === '1'};
  try {
    const phone = await browser.newContext({...devices['Pixel 7'], ...options});
    const page = await phone.newPage();
    page.setDefaultTimeout(60000);
    const faults = [];
    page.on('pageerror', error => faults.push(error.message));
    page.on('response', result => {
      if (result.status() >= 500) faults.push(result.status() + ' ' + result.url());
    });
    const response = await page.goto(base + '/tools/flatten-pdf');
    assert.equal(response.status(), 200);
    const stylesheet = await page.request.get(base + '/assets/style.css');
    assert.match(stylesheet.headers()['cache-control'], /(?:^|,\s*)no-cache(?:,|$)/);
    if (tls) {
      assert.equal(response.headers()['strict-transport-security'], 'max-age=31536000');
      assert.match(await page.locator('link[rel=canonical]').getAttribute('href'), /^https:\/\//);
    }
    const choose = page.getByRole('button', {name:'Choose files', exact:true});
    const chooser = page.waitForEvent('filechooser');
    await choose.tap();
    await (await chooser).setFiles(fixture);
    const action = page.getByRole('button', {name:'Flatten PDF', exact:true});
    await action.scrollIntoViewIfNeeded();
    const remove = await page.getByRole('button', {name:'Delete sample.pdf',exact:true}).boundingBox();
    assert(remove && remove.width >= 44 && remove.height >= 44, 'mobile file controls need a 44px touch target');
    const box = await action.boundingBox();
    assert(box);
    const submitted = [];
    page.on('request', request => {
      if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/jobs') submitted.push(request);
    });
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    await page.touchscreen.tap(x, y);
    await page.touchscreen.tap(x, y);
    const downloadLink = page.getByRole('link', {name:'Download', exact:true});
    await downloadLink.waitFor();
    assert.equal(submitted.length, 1, 'double tap should send one conversion request');
    assert.equal((await (await page.request.get(base + '/api/jobs')).json()).jobs.length, 1);
    const cookie = (await phone.cookies()).find(item => item.name === 'converthub_session');
    assert(cookie && cookie.httpOnly && cookie.sameSite === 'Lax');
    if (tls) assert(cookie.secure);
    const download = page.waitForEvent('download');
    await downloadLink.tap();
    assert.match(await fs.readFile(await (await download).path(), {encoding:'latin1'}), /^%PDF-/);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.locator('#clear').tap();
    await page.locator('#queue-form').waitFor({state:'hidden'});
    assert.deepEqual(faults, []);

    const desktop = await browser.newContext({...options, viewport:{width:1366,height:900}});
    const drag = await desktop.newPage();
    drag.setDefaultTimeout(60000);
    await drag.goto(base);
    await drag.locator('#choose:enabled').waitFor();
    await drag.keyboard.press('Tab');
    assert.equal(await drag.evaluate(() => document.activeElement.textContent.trim()), 'Skip to content');
    const transfer = await drag.evaluateHandle(bytes => {
      const dt = new DataTransfer();
      dt.items.add(new File([new Uint8Array(bytes)], 'dropped.png', {type:'image/png'}));
      return dt;
    }, Array.from(png));
    const dropzone = drag.locator('#dropzone');
    await dropzone.dispatchEvent('dragover', {dataTransfer:transfer});
    assert(await dropzone.evaluate(node => node.classList.contains('dragging')));
    await dropzone.dispatchEvent('drop', {dataTransfer:transfer});
    const droppedOutput = drag.getByLabel('Output format for dropped.png');
    const uploadError = drag.locator('#activity .error').first();
    await droppedOutput.or(uploadError).first().waitFor();
    if (await uploadError.isVisible()) throw new Error(await uploadError.textContent());
    await droppedOutput.selectOption('jpg');
    await drag.locator('#convert-action').focus();
    await drag.keyboard.press('Enter');
    await drag.getByRole('link', {name:'Download', exact:true}).waitFor();
    await drag.locator('#clear').click();
    await drag.locator('#queue-form').waitFor({state:'hidden'});
    await drag.locator('input[type=file]').setInputFiles(['first.png','second.png'].map(name =>
      ({name, mimeType:'image/png', buffer:png})));
    const move = drag.getByRole('button', {name:'Move second.png up', exact:true});
    await drag.locator('#choose:enabled').waitFor();
    await move.focus();
    await drag.keyboard.press('Enter');
    assert.equal(await drag.locator('.file-name').first().textContent(), 'second.png');
    assert.equal(await drag.evaluate(() => document.activeElement.getAttribute('aria-label')),
      'Move second.png down', 'keyboard focus should stay with the moved file at the boundary');
    await drag.locator('#clear').click();
    await drag.locator('#queue-form').waitFor({state:'hidden'});
    for (const route of ['/account','/admin','/tools/merge-pdf','/tools/convert-image']) {
      await drag.goto(base + route);
      await drag.locator('main h1:visible, #account-page h1:visible').first().waitFor();
      const violations = await new AxeBuilder({page:drag}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
      assert.deepEqual(violations.violations.map(({id,nodes}) => ({id,targets:nodes.map(node=>node.target)})), [], route);
    }
    console.log('PASS mobile double-tap, single job, PDF download, cookies, keyboard, drag/drop, cleanup, accessibility');
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
