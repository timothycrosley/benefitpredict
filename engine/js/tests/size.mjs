// Independent fresh processes to avoid reusing V8's in-process WASM cache.
import { execFileSync } from 'node:child_process';
import { readFileSync, statSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { brotliCompressSync, gzipSync } from 'node:zlib';
import { cpus, arch, platform } from 'node:os';

const build = new URL('../../../build/engine-wasm/', import.meta.url);
const path = name => new URL('package/' + name, build);
if (process.argv.includes('--child')) {
  const start = performance.now();
  const { createEngine } = await import(path('index.mjs'));
  const loaded = performance.now();
  const engine = await createEngine();
  const ready = performance.now();
  const { total_cents } = engine.run('annual_total', { monthly_cents: 30000, months: 12, care_cents: 123 });
  const done = performance.now();
  if (total_cents !== 360123) throw Error('Unexpected annual amount');
  await createEngine();
  const warm = performance.now();
  console.log(JSON.stringify({
    import_ms: loaded - start, init_ms: ready - loaded, first_call_ms: done - ready,
    cached_init_ms: warm - done, rss_bytes: process.memoryUsage().rss,
  }));
} else {
  const pkg = JSON.parse(readFileSync(path('package.json')));
  const wasm = readFileSync(path('benefitpredict.wasm'));
  const reps = Array.from({ length: 9 }, () => JSON.parse(execFileSync(process.execPath, [
    fileURLToPath(import.meta.url), '--child',
  ])));
  const median = Object.fromEntries(Object.keys(reps[0]).map(key =>
    [key, reps.map(r => r[key]).sort((a,b) => a - b)[Math.floor(reps.length / 2)]]));
  const result = {
    package: pkg.version, node: process.version, cpu: cpus()[0].model, platform: platform(), arch: arch(),
    wasm_bytes: wasm.length, gzip9_bytes: gzipSync(wasm, { level: 9 }).length,
    brotli_bytes: brotliCompressSync(wasm).length,
    package_bytes: ['package.json', ...pkg.files].reduce((n, file) => n + statSync(path(file)).size, 0),
    tarball_bytes: statSync(new URL('benefitpredict-' + pkg.version + '.tgz', build)).size,
    median, reps,
  };
  writeFileSync(new URL('size.json', build), JSON.stringify(result, null, 2));
  console.log({ ...result, reps: reps.length });
}
