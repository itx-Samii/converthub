const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');

async function exercise(page, base, item, downloads) {
  const tool = item.tool || item.id;
  const route = tool === 'convert' ? '/' : '/tools/' + tool;
  const response = await page.goto(base + route);
  assert.equal(response.status(), 200);
  const chooserReady = page.waitForEvent('filechooser');
  await page.getByRole('button', {name:'Choose files', exact:true}).click();
  await (await chooserReady).setFiles(item.sources);
  await page.waitForFunction(count =>
    document.querySelectorAll('#file-list .file-row').length === count &&
    !document.querySelector('#convert-action').disabled,
    item.sources.length);
  const output = item.multiple
    ? page.getByLabel('Output format', {exact:true})
    : page.getByLabel('Output format for ' + path.basename(item.sources[0]), {exact:true});
  if (await output.count()) await output.selectOption(item.output);
  if (Object.keys(item.settings).length) {
    const collapsed = page.locator('#job-controls details:not([open]) summary').first();
    if (await collapsed.count()) await collapsed.click();
  }
  for (const [name, value] of Object.entries(item.settings)) {
    await page.locator('#setting-' + name).fill(String(value));
  }
  await page.locator('#convert-action').click();
  const link = page.getByRole('link', {name:'Download', exact:true});
  const error = page.locator('.file-result .error, #activity .error').first();
  await link.or(error).first().waitFor({timeout:90000});
  if (await error.isVisible()) throw new Error(await error.textContent());
  const finished = page.waitForEvent('download');
  await link.click();
  const file = await finished;
  assert.equal(path.extname(file.suggestedFilename()), '.' + item.output);
  await file.saveAs(path.join(downloads, item.id + '.' + item.output));
  await page.getByRole('button', {name:'Delete all files', exact:true}).click();
  await page.locator('#queue-form').waitFor({state:'hidden'});
}

async function main() {
  const root = process.argv[2];
  const base = process.env.CONVERTHUB_URL || 'http://localhost:19714';
  const cases = JSON.parse(await fs.readFile(path.join(root, 'cases.json')));
  const downloads = path.join(root, 'downloads');
  await fs.mkdir(downloads, {recursive:true});
  const completed = process.env.CONVERTHUB_RESUME === '1'
    ? new Set(await fs.readdir(downloads)) : new Set();
  const remaining = cases.filter(item => !completed.has(item.id + '.' + item.output));
  if (remaining.length !== cases.length) console.log(`Retained ${cases.length - remaining.length} earlier downloads.`);
  const concurrent = Number(process.env.CONVERTHUB_BROWSER_CONCURRENCY || 2);
  assert(Number.isInteger(concurrent) && concurrent >= 1 && concurrent <= 6);
  const browser = await chromium.launch(process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {});
  const failures = [];
  let cursor = 0;
  try {
    await Promise.all(Array.from({length:concurrent}, async () => {
      const context = await browser.newContext({acceptDownloads:true,
        ignoreHTTPSErrors:process.env.CONVERTHUB_TEST_PRIVATE_CA === '1'});
      const page = await context.newPage();
      page.setDefaultTimeout(90000);
      while (cursor < remaining.length) {
        const item = remaining[cursor++];
        try {
          await exercise(page, base, item, downloads);
          console.log('PASS', item.id);
        } catch (error) {
          if (!browser.isConnected()) throw error;
          failures.push(item.id);
          console.log('FAIL', item.id, error.message.split('\n')[0]);
          await page.screenshot({path:path.join(root, item.id + '-failed.png')}).catch(() => {});
        }
      }
      await context.close();
    }));
  } finally {
    await browser.close();
  }
  console.log(`Browser workflows passed this run ${remaining.length - failures.length}/${remaining.length}.`);
  if (failures.length) process.exitCode = 1;
}

main().catch(error => { console.error(error); process.exitCode = 1; });
