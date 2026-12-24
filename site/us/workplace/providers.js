// A disclosure can supply a directory of business names for one billing
// group. It does not connect each name to every NPI, ZIP or rate in it.
const normalize = s => s.toLowerCase().replace(/[^a-z0-9]/g, "");
export function providerLabel(raw, query = "") {
  if (!raw.includes(";") && raw.length <= 110) return {title:raw};
  const distinct = new Map();
  for (const part of raw.split(";")) {
    const name = part.trim().replace(/\s+/g," ");
    if (name && !distinct.has(name.toLowerCase())) distinct.set(name.toLowerCase(), name);
  }
  const names = [...distinct.values()];
  if (!names.length) return {title:"Billing group"};
  if (names.length===1 && names[0].length<=110) return {title:names[0]};
  const filter = normalize(query);
  const match = filter && names.find(n=>normalize(n).includes(filter));
  const lead = match || names[0];
  const short = lead.length > 110 ? lead.slice(0,90)+"…" : lead;
  const others = names.length - 1;
  const title = others ? short+" + "+others.toLocaleString("en-US")+
    (others===1 ? " other" : " others")+" · Billing group" : short;
  return {title, names, match:match || undefined};
}

export const groupNote = "These names share a billing group. The filing does not identify which practice serves this location or offers this price.";

export function appendNames(parent, {names}) {
  if (!names) return;
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = names.length===1 ? "Full billing name" : "Names in this filing";
  details.append(summary);
  if (names.length>1) {
    const note = document.createElement("p");
    note.textContent = groupNote;
    parent.append(note);
  }
  details.ontoggle = () => {
    if (!details.open || details.querySelector("ul")) return;
    const list = document.createElement("ul");
    list.style.cssText = "max-height:14rem;overflow:auto;overflow-wrap:anywhere;padding-left:1.2rem";
    list.tabIndex=0;
    for (const name of names) {
      const item = document.createElement("li");
      item.textContent = name;
      list.append(item);
    }
    details.append(list);
  };
  parent.append(details);
}
