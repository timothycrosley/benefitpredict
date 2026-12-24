import { providerLabel, groupNote } from "../site/us/workplace/providers.js";
import { base } from "../site/us/workplace/data.js";

export async function workplaceLookup(client, args) {
  const {state, payer, network, limit = 10, offset = 0} = args;
  const source = base + "manifest.json";
  const note = "October 2026 RateCommons files. Labels can span contracts. Verify the filing, place of service and provider participation. Amounts are per billing unit before benefits.";
  if (!network) {
    const [,names,files] = await client.catalog(payer);
    const words = (args.query || "").toLowerCase().split(/\s+/);
    const matches = names.map((name,i)=>({network:name,files:files[i].length}))
      .filter(row=>words.every(q=>row.network.toLowerCase().includes(q)));
    return {state,payer,source,note,count:matches.length,networks:matches.slice(offset,offset+limit),
      scope:"National network names. Check availability by state and code with workplace_prices."};
  }
  const code = args.code.trim().toUpperCase();
  if (!/^(?:[A-CE-Z0-9][A-Z0-9]{4}|MS-DRG-\d{3})$/.test(code)) throw Error("Enter a medical billing code.");
  const result = await client.prices(payer,state,network,code);
  const response = {state,payer,network,code,source,note,count:0,prices:[]};
  if (!result) return response;
  const {providers,records,terms,sources,links} = result;
  const formats = new Map(terms.map(([id,basis,classification,setting,modifiers,places])=>
    [id,{basis,classification,setting,modifiers,places}]));
  const query = args.provider?.toLowerCase();
  for (const [pid,[mask],format,cents] of records) {
    const office = providers[pid];
    if (query && !office.join(" ").toLowerCase().includes(query)) continue;
    if (args.zip && office[2]!==args.zip) continue;
    if (args.file_id && !(links[mask] & (1n<<BigInt(args.file_id-1)))) continue;
    if (response.count++ < offset || response.prices.length>=limit) continue;
    const filings = sources.filter(([id])=>links[mask] & (1n<<BigInt(id-1)));
    const [provider,city,zip] = office;
    const {title,names,match} = providerLabel(provider,query);
    const group = names ? {reported_name_count:names.length, matching_name:match,
      reported_names:names.slice(0,5), name_scope:names.length>1 ? groupNote : "Full name from filing"} : {};
    response.prices.push({provider:title,...group,city,zip,cents,...formats.get(format),filing_count:filings.length,
      filings:filings.filter(([id])=>!args.file_id || id===args.file_id).slice(0,3)
        .map(([id,file,hash,date,issuer])=>({id,file,hash,date,issuer}))});
  }
  return response;
}
