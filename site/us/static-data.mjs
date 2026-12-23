// The candidate Pages build pins a release on the calculator body. County
// entry points reuse that body. A plain checkout keeps its bundled files.
export function staticData(path) {
  if (!/^(basemaps|places|rx)\/(?:[\w-]+\/)*[\w-]+\.json$/.test(path)) {
    throw Error('Invalid public data path');
  }
  const release = globalThis.document?.body?.dataset.usRelease;
  if (!release) return fetch('./' + path);
  if (!/^us-static-[a-f0-9]{64}$/.test(release)) throw Error('Invalid data release');
  return fetch('https://data.benefitpredict.org/releases/' + release + '/us/' + path, {
    credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error',
  });
}
