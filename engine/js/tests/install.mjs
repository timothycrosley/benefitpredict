// Install the actual tarball into a new temporary project outside the checkout.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { copyFile, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { createServer } from 'node:http';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../../../', import.meta.url));
const build = join(root, 'build/engine-wasm');
const consumer = await mkdtemp(join(tmpdir(), 'benefitpredict-js-'));
const read = async path => JSON.parse(await readFile(join(root, path)));
const pkg = await read('engine/js/package.json');
const command = (file, ...args) => execFileSync(file, args, { cwd: consumer, stdio: 'inherit' });
console.log('Isolated example directory', consumer);
await writeFile(join(consumer, 'package.json'), '{"private":true,"type":"module"}');
command('npm', 'install', '--offline', '--no-audit', '--no-fund', '--ignore-scripts',
  '--cache', join(build, 'npm-cache'), join(build, 'benefitpredict-' + pkg.version + '.tgz'));
const installed = JSON.parse(await readFile(join(consumer, 'node_modules/benefitpredict/package.json')));
assert.equal(installed.private, undefined);
assert.equal(installed.version, pkg.version);
for (const path of ['tests/consumer.mjs', 'examples/compare.mts', 'examples/node.mjs', 'examples/browser.html']) {
  await copyFile(join(root, 'engine/js', path), join(consumer, path.split('/')[1]));
}
const localTsc = join(build, 'tools/node_modules/.bin/tsc');
command(existsSync(localTsc) ? localTsc : 'tsc', '--strict', '--target', 'ES2022', '--module', 'NodeNext', 'compare.mts');
const counties = await read('site/us/data/DC.json');
const catalogs = {};
for (const key of ['DC/' + counties['11001'][2], 'DC27/11001']) catalogs[key] = await read('site/us/data/' + key + '.json');
const market = { state: 'DC', revision: 'site-test', links: [], book: { state: 'DC', base_year: 2026, counties, catalogs } };
await writeFile(join(consumer, 'dc-market.json'), JSON.stringify(market));
command('node', '--test', 'consumer.mjs');
command('node', 'node.mjs', 'dc-market.json');
const { compare } = await import(pathToFileURL(join(consumer, 'compare.mjs')));
const expected = await compare(market);

const server = createServer(async (request, response) => {
  const path = request.url.slice(1);
  const type = { html: 'text/html', mjs: 'text/javascript', wasm: 'application/wasm', json: 'application/json' }[path.split('.').at(-1)];
  if (!type || !['browser.html', 'compare.mjs', 'dc-market.json', ...pkg.files.map(p => 'node_modules/benefitpredict/' + p)].includes(path)) {
    response.writeHead(404).end();
    return;
  }
  response.writeHead(200, { 'Content-Type': type });
  response.end(await readFile(join(consumer, path)));
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
let browser;
try {
  const origin = 'http://127.0.0.1:' + server.address().port;
  browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  const page = await browser.newPage({ viewport: { width: 360, height: 720 } });
  const errors = [], requests = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    requests.push(url.pathname);
    return url.origin === origin && !url.search ? route.continue() : route.abort();
  });
  await page.goto(origin + '/browser.html');
  await page.getByRole('status').filter({ hasText: /Compared|could not run/ }).waitFor({ timeout: 8000 });
  assert.deepEqual(errors, []);
  assert(requests.includes('/node_modules/benefitpredict/benefitpredict.wasm'));
  assert.deepEqual(await page.locator('li').evaluateAll(rows => rows.map(r => r.dataset.plan)), expected.map(q => q.id));
  await page.context().setOffline(true);
  const offline = await page.evaluate(async market => (await (await import('./compare.mjs')).compare(market)), market);
  assert.deepEqual(offline, expected);
  console.log('Chromium', browser.version(), 'offline Node equality for', offline.length, 'DC quotes');
} finally {
  await browser?.close();
  server.close();
}
