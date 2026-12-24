// JSON Lines conformance runner. Read requests locally, never log inputs.
import { createInterface } from 'node:readline';
import { once } from 'node:events';
import { createEngine } from './wasm.mjs';

const engine = await createEngine(new URL('../../build/engine-wasm/package/benefitpredict.wasm', import.meta.url));
for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  let request;
  try { request = JSON.parse(line); }
  catch { request = null; }
  const response = engine.execute(request);
  if (!process.stdout.write(JSON.stringify(response) + '\n')) await once(process.stdout, 'drain');
}
