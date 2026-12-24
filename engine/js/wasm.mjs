export class EngineError extends Error {
  constructor(code, message, options) {
    super(message, options);
    this.name = 'EngineError';
    this.code = code;
  }
}

export function ensure(condition, message, code = 'invalid_input') {
  if (!condition) throw new EngineError(code, message);
}

let cached;
async function compile(source) {
  if (source instanceof WebAssembly.Module) return source;
  if (source instanceof URL || typeof source === 'string') {
    const url = new URL(source, import.meta.url);
    if (url.protocol === 'file:') {
      source = await (await import('node:fs/promises')).readFile(url);
    } else {
      const response = await fetch(url, { credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer' });
      if (!response.ok) throw new Error('WASM fetch failed');
      source = await response.arrayBuffer();
    }
  }
  return WebAssembly.compile(source);
}

function encode(_, value) {
  if (typeof value === 'number') {
    ensure(Number.isFinite(value) && Math.abs(value) <= Number.MAX_SAFE_INTEGER, 'Invalid numeric input');
  }
  return value;
}

export async function createEngine(source) {
  let module;
  let api;
  function instantiate() {
    const { exports } = new WebAssembly.Instance(module);
    ensure(exports.memory instanceof WebAssembly.Memory &&
      ['bp_reserve', 'bp_execute', 'bp_result'].every(key => typeof exports[key] === 'function'),
      'Incompatible BenefitPredict module', 'wasm_init');
    return exports;
  }
  try {
    if (source === undefined) {
      cached ??= compile(new URL('./benefitpredict.wasm', import.meta.url)).catch(error => {
        cached = undefined;
        throw error;
      });
      module = await cached;
    } else module = await compile(source);
    api = instantiate();
  } catch (cause) {
    throw new EngineError('wasm_init', 'Unable to initialize BenefitPredict WASM', { cause });
  }
  const encoder = new TextEncoder();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  function execute(request) {
    let bytes;
    try {
      const json = JSON.stringify(request, encode);
      ensure(json, 'Expected a JSON request');
      bytes = encoder.encode(json);
    } catch (cause) {
      throw new EngineError('invalid_input', 'Request must contain valid JSON and safe numbers', { cause });
    }
    try {
      api ??= instantiate();
      // Each call may grow memory, invalidating previous typed array views.
      const ptr = api.bp_reserve(bytes.length) >>> 0;
      new Uint8Array(api.memory.buffer, ptr, bytes.length).set(bytes);
      const size = api.bp_execute() >>> 0;
      const response = JSON.parse(decoder.decode(new Uint8Array(api.memory.buffer, api.bp_result() >>> 0, size)));
      ensure(response?.schema_version === 1 && typeof response.engine_version === 'string' &&
        (Object.hasOwn(response, 'result') !== Object.hasOwn(response, 'error')) &&
        (!('error' in response) || (typeof response.error?.code === 'string' && typeof response.error.message === 'string')),
        'Invalid WASM response', 'wasm_execute');
      return response;
    } catch (cause) {
      api = undefined; // A trapped instance cannot be safely reused.
      throw new EngineError('wasm_execute', 'WASM execution failed', { cause });
    }
  }
  function run(operation, input) {
    const response = execute({ schema_version: 1, operation, input });
    if (response.error) throw new EngineError(response.error.code, response.error.message);
    return response.result;
  }
  return Object.freeze({ execute, run });
}
