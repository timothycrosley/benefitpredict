import { decode } from "./blocks.js?v=a907ded136";

export const base = "https://data.benefitpredict.org/releases/workplace-4f3c12019132a21256d3d2c284ddc186fba222482cba935d50b5a461543f3fcd/US/";
export const insurers = {aetna:"Aetna", bcbs:"Blue Cross Blue Shield", cigna:"Cigna", uhc:"UnitedHealthcare"};

export function workplaceClient(read = fetch) {
  const cached = new Map();
  async function load(path) {
    const response = await read(base + path + ".json.gz", {
      credentials:"omit", referrerPolicy:"no-referrer", redirect:"error"
    });
    if (!response.ok) throw Error("Workplace prices unavailable.");
    // HTTP decodes Content-Encoding. A local MCP mirror may contain raw gzip.
    const bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes[0] === 31 && bytes[1] === 139)
      return new Response(new Response(bytes).body.pipeThrough(new DecompressionStream("gzip"))).json();
    return JSON.parse(new TextDecoder().decode(bytes));
  }
  function data(path) {
    if (!path.endsWith("/index") && path!=="index") return load(path);
    if (!cached.has(path)) {
      if (cached.size>=12) cached.delete(cached.keys().next().value);
      cached.set(path,load(path).catch(error=>{cached.delete(path); throw error;}));
    }
    return cached.get(path);
  }
  function catalog(payer) {
    if (!Object.hasOwn(insurers,payer)) throw Error("Choose a supported workplace insurer.");
    return data("expanded/"+payer+"/index");
  }
  async function prices(payer,state,network,code) {
    const [,names,files,terms] = await catalog(payer);
    const selected = names.indexOf(network);
    if (selected<0 || !/^[A-Z]{2}$/.test(state)) throw Error("Choose a listed network and state.");
    const folder = "expanded/"+payer+"/"+state+"/";
    const index = await data(folder+"index");
    if (!Object.hasOwn(index,code)) return null;
    const [providers,block] = await Promise.all([data(folder+"providers"),data(folder+"part-"+index[code])]);
    const result = decode(block[code],files[selected]);
    if (!result.records.length) return null;
    return {...result,providers,terms:terms.filter(t=>result.formats.has(t[0]))};
  }
  return {data,catalog,prices};
}

// The loopback server mirrors the immutable release because R2 allows the public site origin.
export const workplace = workplaceClient((url, options) =>
  fetch(["localhost","127.0.0.1"].includes(globalThis.location?.hostname) ? new URL(url).pathname : url, options));
