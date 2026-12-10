const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');
const { AxeBuilder } = require('@axe-core/playwright');

const baseURL = process.env.CONVERTHUB_URL || 'http://127.0.0.1:8000';
const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGNUZHRmYGBgYmBgYGBgAAAExABpL+hlmgAAAABJRU5ErkJggg==','base64');

async function assertAccessible(page, name) {
  const result = await new AxeBuilder({page})
    .withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa'])
    .analyze();
  const violations = result.violations.map(issue => ({
    id:issue.id,
    targets:issue.nodes.map(node => node.target)
  }));
  assert.deepEqual(violations,[],name + ' WCAG A/AA scan');
}

async function dataFlow(page) {
  await page.goto(baseURL + '/tools/convert-data');
  await page.getByRole('heading',{name:'Convert data',exact:true}).waitFor();
  await page.getByText('Paste text instead',{exact:true}).click();
  await page.getByLabel('Text format').selectOption('json');
  await page.getByLabel('Source text').fill('[{"name":"Ada","count":2}]');
  await page.getByRole('button',{name:'Add text to queue'}).click();
  await page.getByText('Preview source text',{exact:true}).click();
  await page.locator('.preview-body pre').getByText('[{"name":"Ada","count":2}]',{exact:true}).waitFor();
  await page.getByLabel('Output format for pasted.json').selectOption('csv');
  await page.getByRole('button',{name:'Convert data',exact:true}).click();
  const individual = page.getByRole('link',{name:'Download',exact:true});
  await individual.waitFor();
  const downloading = page.waitForEvent('download');
  await individual.click();
  const localPath = await (await downloading).path();
  const lines = (await fs.readFile(localPath,'utf8')).trim().split(/\r?\n/);
  assert.deepEqual(lines,['name,count','Ada,2']);
  await page.getByRole('button',{name:'Delete all files'}).click();
  await page.locator('#queue-form').waitFor({state:'hidden'});
}

const fixture = name => path.join(__dirname,'fixtures',name);

async function clearWorkspace(page) {
  await page.getByRole('button',{name:'Delete all files'}).click();
  await page.locator('#queue-form').waitFor({state:'hidden'});
}

async function previewWorkflow(page, catalog) {
  const tools = new Map(catalog.tools.map(tool => [tool.id,tool]));
  async function openTool(id, filename) {
    if (!tools.has(id)) return false;
    await page.goto(baseURL + '/tools/' + id);
    await page.getByRole('heading',{name:tools.get(id).title,exact:true}).waitFor();
    await page.locator('input[type=file]').setInputFiles(fixture(filename));
    await page.locator('.file-name',{hasText:filename}).waitFor();
    return true;
  }
  for (const [kind,id,filename] of [
    ['audio','convert-audio','sample.wav'],
    ['video','convert-video','sample.webm']
  ]) {
    if (!(await openTool(id,filename))) continue;
    await page.getByText('Preview source ' + kind,{exact:true}).click();
    const player = page.locator('.preview-body ' + kind);
    await player.waitFor();
    await player.evaluate(element => element.load());
    await page.waitForFunction(tag => Number.isFinite(document.querySelector('.preview-body ' + tag)?.duration),kind);
    assert(await player.evaluate(element => element.duration > 0));
    await clearWorkspace(page);
  }
  const resultTools = [
    ['archive-contents','sample.zip','Preview archive contents','<report>.txt'],
    ['preview-sheet','sample.csv','View result preview','Ada'],
    ['preview-slides','sample.odp','View result preview','Sample slide text'],
    ['preview-pdf','sample.pdf','View result preview',null]
  ];
  for (const [id,filename,summary,expectedText] of resultTools) {
    if (!(await openTool(id,filename))) continue;
    await page.getByRole('button',{name:tools.get(id).title,exact:true}).click();
    await page.getByText(summary,{exact:true}).click();
    const panel = page.locator('.file-result .preview-body');
    if (expectedText) await panel.getByText(expectedText,{exact:true}).waitFor();
    else {
      const image = panel.getByRole('img',{name:'First PDF page'});
      await image.waitFor();
      assert(await image.evaluate(async pageImage => {
        await pageImage.decode();
        return pageImage.naturalWidth > 0;
      }));
    }
    await clearWorkspace(page);
  }
  console.log('Browser source and result previews verified for installed tools.');
}

async function accountFlow(page) {
  await page.goto(baseURL + '/account');
  const email = randomUUID() + '@example.test';
  const password = 'Playwright-test-password!13';
  const register = page.locator('#account-page section').filter({has:page.getByRole('heading',{name:'Create an account'})});
  await register.getByLabel('Email address').fill(email);
  await register.getByLabel('Password',{exact:true}).fill(password);
  await register.getByRole('button',{name:'Create account'}).click();
  await page.getByText(email,{exact:true}).waitFor();
  await page.getByRole('button',{name:'Sign out'}).click();
  const signIn = page.locator('#account-page section').filter({has:page.getByRole('heading',{name:'Sign in'})});
  await signIn.getByLabel('Email address').fill(email);
  await signIn.getByLabel('Password',{exact:true}).fill(password);
  await signIn.getByRole('button',{name:'Sign in'}).click();
  await page.getByText(email,{exact:true}).waitFor();
  await page.goto(baseURL + '/admin');
  await page.locator('#account-page .error').waitFor();
  await page.goto(baseURL + '/account');
  await page.getByLabel('Password',{exact:true}).fill(password);
  await page.getByRole('checkbox').check();
  await page.getByRole('button',{name:'Delete account'}).click();
  await page.getByRole('heading',{name:'Sign in'}).waitFor();
  console.log('Playwright registration, sign-out, sign-in, admin authorization and account deletion passed.');
}

async function main() {
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const output = process.env.CONVERTHUB_SCREENSHOTS ||
    await fs.mkdtemp(path.join(os.tmpdir(), 'converthub-browser-'));
  await fs.mkdir(output, {recursive: true});
  try {
    for (const [name, width, height] of [['desktop',1440,1000], ['tablet',820,1080], ['mobile',390,844]]) {
      const context = await browser.newContext({viewport:{width,height}, ignoreHTTPSErrors:process.env.CONVERTHUB_TEST_PRIVATE_CA === '1'});
      const page = await context.newPage();
      page.setDefaultTimeout(60000);
      const pageErrors = [];
      page.on('pageerror',error => pageErrors.push(error.message));
      await page.goto(baseURL);
      await page.locator('#tool-grid a').first().waitFor();
      await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(() => document.activeElement.textContent),'Skip to content');
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      await page.locator('#page-title').click();
      await page.screenshot({path: path.join(output, name + '.png')});
      if (name !== 'tablet') await assertAccessible(page,name + ' light');
      await page.getByRole('button',{name:'Toggle color theme'}).click();
      assert.equal(await page.locator('html').getAttribute('data-theme'),'dark');
      if (name === 'desktop') {
        await assertAccessible(page,'desktop dark');
        await page.getByRole('searchbox', {name:'Search tools'}).fill('zz invalid format');
        await page.getByText('No tools match your search.').waitFor();
        await page.getByRole('searchbox', {name:'Search tools'}).fill('');
        await page.locator('input[type=file]').setInputFiles({
          name:'damaged.png',mimeType:'image/png',buffer:Buffer.from([0x89,0x50,0x4e,0x47,0x0d,0x0a,0x1a,0x0a])
        });
        await page.locator('#activity .error').waitFor();
        await page.locator('input[type=file]').setInputFiles([
          {name:'first.png',mimeType:'image/png',buffer:image},
          {name:'second.png',mimeType:'image/png',buffer:image}
        ]);
        await page.getByRole('button',{name:'Move second.png up'}).click();
        assert.equal(await page.locator('.file-name').first().textContent(),'second.png');
        await page.getByLabel('Apply output to all unstarted files').selectOption('jpg');
        assert.equal(await page.getByLabel('Output format for first.png').inputValue(),'jpg');
        assert.equal(await page.getByLabel('Output format for second.png').inputValue(),'jpg');
        await assertAccessible(page,'desktop with files selected');
        await page.getByRole('button',{name:'Convert files'}).click();
        const individual = page.getByRole('link',{name:'Download',exact:true}).first();
        await individual.waitFor();
        const singleDownload = page.waitForEvent('download');
        await individual.click();
        const singlePath = await (await singleDownload).path();
        const jpeg = await fs.readFile(singlePath);
        assert.deepEqual(jpeg.subarray(0,2), Buffer.from([0xff,0xd8]));
        const dimensions = await page.evaluate(async bytes => {
          const image = await createImageBitmap(new Blob([new Uint8Array(bytes)],{type:'image/jpeg'}));
          return [image.width,image.height];
        },Array.from(jpeg));
        assert.deepEqual(dimensions,[2,2]);
        const zipDownload = page.waitForEvent('download');
        await page.getByRole('button',{name:'Download all as ZIP'}).click();
        const zipPath = await (await zipDownload).path();
        const zip = await fs.readFile(zipPath);
        assert.equal(zip.subarray(0,2).toString(),'PK');
        assert(zip.includes(Buffer.from('first.jpg')));
        assert(zip.includes(Buffer.from('second.jpg')));
        await page.getByRole('button',{name:'Delete all files'}).click();
        await page.locator('#queue-form').waitFor({state:'hidden'});
        const firstTool = page.locator('#tool-grid a').first();
        if (await firstTool.count()) {
          await firstTool.click();
          await page.waitForURL('**/tools/*');
          await page.getByRole('button',{name:'Choose files'}).waitFor();
          await page.getByRole('heading',{name:'How to use this tool'}).waitFor();
        }
        const catalog = await (await page.request.get(baseURL + '/api/catalog')).json();
        if (catalog.tools.some(tool => tool.id === 'convert-data')) await dataFlow(page);
        await previewWorkflow(page,catalog);
        if (process.env.CONVERTHUB_ACCOUNT_TEST === '1') await accountFlow(page);
      }
      assert.deepEqual(pageErrors,[]);
      await context.close();
    }
    console.log('Playwright upload, conversion, individual and ZIP downloads, removal, search, responsive layout, theme and tool navigation passed.');
    console.log('Automated WCAG A/AA scans passed in light, dark, mobile and file-queue states.');
    console.log('Screenshots saved to ' + output);
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
