// Opens pages the installer really installed, with the browser's network off, and checks that saved study
// progress survives an update and a rollback. Usage: node tools/test_pages.cjs <python> [--hosted]
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
// ENGINE is chromium (Chrome, Edge), firefox, or webkit (Safari's engine).
const browserType = require('playwright')[process.env.ENGINE || 'chromium'];

const [python, hosted] = process.argv.slice(2);
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'portfolio-pages-'));
const store = (action, repo) => execFileSync(python, [path.join(__dirname, 'store_step.py'), path.join(work, 'data'), action, repo],
  {encoding: 'utf8'}).trim();

// Open a page in one lasting browser profile and fail on any script error or network request.
async function visit(file, action) {
  const context = await browserType.launchPersistentContext(path.join(work, 'profile'), {offline: true});
  const page = await context.newPage(), errors = [], outside = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => /^https?:/.test(request.url()) && outside.push(request.url()));
  await page.goto(pathToFileURL(file).href);
  await page.waitForTimeout(1500);
  const result = await action(page);
  assert.deepEqual(errors, [], file);
  assert.deepEqual(outside, [], file);
  await context.close();
  return result;
}

(async () => {
  for (const [repo, title] of [['Waypoint', /Waypoint/], ['Highway-Milepost-Mapping', /Highway Milepost Mapping/]]) {
    await visit(store('install', repo), async page => assert.match(await page.title(), title));
    console.log('ok', repo, 'opens offline');
  }
  const app = store('install', 'StudyGOAT');
  const saved = page => page.evaluate(() => [JSON.parse(localStorage.getItem('cs315trainer')).xp, S.xp]);
  await visit(app, async page => {
    assert.match(await page.title(), /StudyGOAT/);
    // Use the app's own state and save function, as answering a question does.
    await page.evaluate(() => { S.xp = 137; save(); });
    assert.deepEqual(await saved(page), [137, 137]);
  });
  console.log('ok StudyGOAT opens offline and saves progress');
  for (const step of ['upgrade', 'rollback']) {
    assert.equal(store(step, 'StudyGOAT'), app, 'the address must not change');
    assert.deepEqual(await visit(app, saved), [137, 137], step);
    console.log('ok StudyGOAT progress survives', step);
  }
  if (hosted) {
    const browser = await browserType.launch(), page = await browser.newPage(), errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const reply = await page.goto('https://test3457890.github.io/StudyGOAT/StudyGOAT.html');
    assert.equal(reply.status(), 200);
    await page.waitForTimeout(2000);
    assert.match(await page.title(), /StudyGOAT/);
    assert.deepEqual(errors, []);
    await browser.close();
    console.log('ok hosted StudyGOAT opens');
  }
})().then(() => 0, error => { console.error(error); return 1; })
  .then(code => { fs.rmSync(work, {recursive: true, force: true}); process.exit(code); });
