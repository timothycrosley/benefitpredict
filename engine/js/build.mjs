// Run from any directory. Output and Cargo artifacts stay outside the package sources.
import { execFileSync } from 'node:child_process';
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises';
import { delimiter, join } from 'node:path';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const dir = join(root, 'build/engine-wasm');
const dest = join(dir, 'package');
const target = 'wasm32-unknown-unknown';
const env = { ...process.env, CARGO_TARGET_DIR: join(dir, 'target') };
// Support a locally extracted Fedora cross compiler on development hosts
// without rustup. Ordinary rustup installations need no environment changes.
const tools = join(dir, 'tools/usr');
if (existsSync(join(tools, 'bin/rustc'))) {
  env.PATH = [join(tools, 'bin'), env.PATH].join(delimiter);
  env.LD_LIBRARY_PATH = [join(tools, 'lib64'), env.LD_LIBRARY_PATH].filter(Boolean).join(delimiter);
  env.CARGO_TARGET_WASM32_UNKNOWN_UNKNOWN_LINKER = 'wasm-ld';
}
const run = (file, args, cwd) => execFileSync(file, args, { cwd, stdio: 'inherit', env });
run('cargo', ['build', '--release', '--locked', '--target', target], join(root, 'engine/wasm'));
await mkdir(dest, { recursive: true });
const pkg = JSON.parse(await readFile(join(root, 'engine/js/package.json')));
for (const file of pkg.files) {
  if (file === 'county.mjs') {
    const reader = await readFile(join(root, 'site/guides/market.mjs'), 'utf8');
    await writeFile(join(dest, file), reader.replace('../app/releases.js', './release.mjs'));
    continue;
  }
  const source = {
    'county.d.mts': join(root, 'engine/data/index.d.mts'),
    'wa-pins.mjs': join(root, 'site/guides/wa-pins.mjs'),
    'benefitpredict.wasm': join(env.CARGO_TARGET_DIR, target, 'release/benefitpredict_wasm.wasm'),
    'release.mjs': join(root, 'site/app/releases.js'),
    LICENSE: join(root, 'LICENSE'),
  }[file] ?? join(root, 'engine/js', file);
  await copyFile(source, join(dest, file));
}
// Only the staged package can be released. The source tree stays private.
delete pkg.private;
await writeFile(join(dest, "package.json"), JSON.stringify(pkg, null, 2) + "\n");
run('npm', ['pack','--ignore-scripts','--cache',join(dir,'npm-cache'),'--pack-destination',dir], dest);
