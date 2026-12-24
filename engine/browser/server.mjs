// Loopback-only development overlay. The existing local site server handles all
// normal routes, including its own public data mirror and optional releases.
import { createServer, request } from 'node:http';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

export function createOverlay(enabled) {
  const base = new URL('../../build/engine-browser/', import.meta.url);
  const allowed = new Set(['index.html','home.css','us/national.js','wa/king/app.js',
    ...['index.mjs','worker.mjs','wasm.mjs','markets.mjs','release.mjs','benefitpredict.wasm'].map(f => 'candidate/' + f)]);
  return createServer(async (req, res) => {
    if (!['GET','HEAD'].includes(req.method) || !/^\/(?!\/)/.test(req.url)) {
      res.writeHead(405).end();
      return;
    }
    const path = req.url.split('?')[0].slice(1) || 'index.html';
    if (enabled && allowed.has(path)) {
      try {
        const bytes = await readFile(new URL(path, base));
        res.writeHead(200, { 'Content-Type': path === 'home.css' ? 'text/css' : path === 'index.html' ? 'text/html; charset=utf-8' : path.endsWith('.wasm') ? 'application/wasm' : 'text/javascript',
          'Content-Length': bytes.length, 'Cache-Control': 'no-store' }).end(bytes);
      } catch { res.writeHead(404).end(); }
      return;
    }
    const upstream = request({ hostname: '127.0.0.1', port: 8123, method: req.method, path: req.url,
      headers: req.headers.range ? { range: req.headers.range } : {} }, response => {
      res.writeHead(response.statusCode, response.headers);
      response.pipe(res);
    });
    upstream.on('error', () => res.writeHead(502).end('Start the local site server on 8123.'));
    req.on('aborted', () => upstream.destroy());
    upstream.end();
  });
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const enabled = process.argv.includes('--wasm');
  createOverlay(enabled).listen(8124, '127.0.0.1', () => {
    console.log('http://127.0.0.1:8124', enabled ? 'WASM candidate' : 'JavaScript reference');
  });
}
