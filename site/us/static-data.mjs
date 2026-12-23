// The Pages build pins a release on the calculator body. County entry
// points reuse that body. A plain checkout keeps its bundled files.
export function staticURL(path) {
  if (!/^(basemaps|places|rx|data|prices)\/(?:[\w-]+\/)*[\w-]+\.json$/.test(path)) {
    throw Error('Invalid public data path');
  }
  const release = globalThis.document?.body?.dataset.usRelease;
  if (!release || path === 'data/states.json') return './' + path;
  if (!/^us-static-[a-f0-9]{64}$/.test(release)) throw Error('Invalid data release');
  const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
  const origin = local ? location.origin : 'https://data.benefitpredict.org';
  return origin + '/releases/' + release + '/us/' + path;
}

export function staticData(path, signal) {
  return fetch(staticURL(path), {
    signal, credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error',
  });
}
