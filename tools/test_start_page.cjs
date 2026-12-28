// Browser checks for Start-Here.html, opened from disk as a new user would. Needs Playwright with Chromium.
const assert = require('node:assert/strict');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
// ENGINE is chromium (Chrome, Edge), firefox, or webkit (Safari's engine).
const browserType = require('playwright')[process.env.ENGINE || 'chromium'];

const page_url = pathToFileURL(path.resolve(__dirname, '..', 'Start-Here.html')).href;
const studygoat = 'https://test3457890.github.io/StudyGOAT/StudyGOAT.html';
const base = 'https://github.com/test3457890/Install/releases/download/v1.0.0/';
const all = ['windows-x64.exe', 'macos-x64.dmg', 'macos-arm64.dmg', 'linux-x64.tar.gz', 'linux-arm64.tar.gz'];
const assets = names => names.map(name => ({
  name: `Portfolio-Install-1.0.0-${name}`, browser_download_url: `${base}Portfolio-Install-1.0.0-${name}`}));
const release = (names = all, more = {}) => ({draft: false, prerelease: false, assets: assets(names), ...more});
const WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0', MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Safari/605';
const cpu = (architecture, bitness = '64') => ({architecture, bitness});

const cases = [
  ['no release yet', WINDOWS, cpu('x86'), 404, ['Open StudyGOAT']],
  ['offline', WINDOWS, cpu('x86'), 'abort', ['Open StudyGOAT']],
  ['Windows x64', WINDOWS, cpu('x86'), release(), ['Install for Windows']],
  ['Windows ARM without a package', WINDOWS, cpu('arm'), release(), ['Open StudyGOAT']],
  ['32-bit Windows', WINDOWS, cpu('x86', '32'), release(), ['Open StudyGOAT']],
  ['Apple silicon', MAC, cpu('arm'), release(), ['Install for Mac with Apple silicon']],
  ['Intel Mac', MAC, cpu('x86'), release(), ['Install for Mac with Intel']],
  ['Safari hides the CPU', MAC, null, release(), ['Install for Mac with Intel', 'Install for Mac with Apple silicon']],
  ['Linux x64', 'Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Firefox/140.0', null, release(), ['Install for Linux (Intel or AMD)']],
  ['Linux ARM64', 'Mozilla/5.0 (X11; Linux aarch64; rv:140.0) Firefox/140.0', null, release(), ['Install for Linux (ARM64)']],
  ['Android', 'Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile', null, release(), ['Open StudyGOAT']],
  ['prerelease', WINDOWS, cpu('x86'), release(all, {prerelease: true}), ['Open StudyGOAT']],
  ['asset on another site', WINDOWS, cpu('x86'), release([], {assets: [{name: 'Portfolio-Install-1.0.0-windows-x64.exe',
    browser_download_url: 'https://evil.example/x.exe'}]}), ['Open StudyGOAT']],
];

(async () => {
  const browser = await browserType.launch();
  for (const [name, userAgent, hints, reply, expected] of cases) {
    const context = await browser.newContext({userAgent});
    await context.addInitScript(value => Object.defineProperty(navigator, 'userAgentData', {
      value: value && {getHighEntropyValues: async () => value}}), hints);
    const page = await context.newPage(), errors = [];
    page.on('pageerror', error => errors.push(error.message));
    let asked = false;
    await page.route('https://api.github.com/**', route => {
      asked = true;
      if (reply === 'abort') return route.abort();
      return route.fulfill({status: reply === 404 ? 404 : 200, contentType: 'application/json',
        headers: {'access-control-allow-origin': '*'}, body: JSON.stringify(reply === 404 ? {} : reply)});
    });
    await page.goto(page_url);
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(50);
    const buttons = await page.locator('.button').allTextContents();
    assert.deepEqual(buttons, expected, name);
    const links = await page.locator('.button').evaluateAll(items => items.map(item => item.href));
    assert(links.every(link => link === studygoat || link.startsWith(base)), name);
    assert.deepEqual(errors, [], name);
    if (hints) assert.equal(asked, hints.bitness === '64', name);
    await context.close();
    console.log('ok', name);
  }
  await browser.close();
})().catch(error => { console.error(error); process.exit(1); });
