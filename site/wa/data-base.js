// Immutable Washington data release hosted on Cloudflare R2 (data.benefitpredict.org).
// On localhost / 127.0.0.1, checks the local /releases/ proxy first before falling back to R2.
export const WA_DATA = {
  version: "wa-site-2026.12.21.1",
  base: "https://data.benefitpredict.org/releases/wa-site-2026.12.21.1/WA/",
};

const isLocal = typeof location !== "undefined" && ["localhost", "127.0.0.1"].includes(location.hostname);

export async function waFetch(relPath) {
  const clean = relPath.replace(/^\/+/, "");
  const urls = isLocal
    ? [`/releases/${WA_DATA.version}/WA/${clean}`, `${WA_DATA.base}${clean}`]
    : [`${WA_DATA.base}${clean}`];
  let lastErr;
  for (const url of urls) {
    try {
      const res = await fetch(url);
      if (res.ok) return res;
      lastErr = new Error(`${clean}: ${res.status}`);
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr;
}

export const waJson = (relPath) => waFetch(relPath).then((r) => r.json());
