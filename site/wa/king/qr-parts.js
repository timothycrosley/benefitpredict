// Camera-only frames, never links. Zero is the separate key frame.
const chunk = 440;
const maxParts = Math.ceil(Math.ceil(16384*4/3)/chunk);
export function frames(slug,{id,expires,encoded,secret}) {
  const parts = [];
  for (let i=0;i<encoded.length;i+=chunk) parts.push(encoded.slice(i,i+chunk));
  return [secret,...parts].map((part,i)=>['BP1',slug,id,expires,parts.length,i,part].join(':'));
}

export function collector(slug) {
  let batch, parts, count = 0;
  return text => {
    if (typeof text!=='string' || text.length>600) return;
    const [version,county,id,time,total,index,value,...extra] = text.split(':');
    if (version!=='BP1' || county!==slug || extra.length || !/^[\w-]{43}$/.test(id || '') ||
        !/^\d{13}$/.test(time) || !/^[1-9]\d?$/.test(total) || !/^(0|[1-9]\d?)$/.test(index) ||
        !value || !/^[\w-]+$/.test(value)) return;
    const expires = Number(time), size = Number(total), i = Number(index);
    if (expires<=Date.now() || expires>Date.now()+660000 || size>maxParts || i>size ||
        value.length>chunk || (!i && value.length!==43) || (i && i<size && value.length!==chunk)) return;
    if (!batch && i) {
      batch = {id,expires,size};
      parts = Array(size).fill(null);
    }
    if (!batch || batch.id!==id || batch.expires!==expires || batch.size!==size) return;
    if (i===0) {
      if (count===size) return {id,expires,encoded:parts.join(''),secret:value};
      return;
    }
    if (parts[i-1]) return;
    parts[i-1] = value;
    count++;
    return {count,size,expires,missing:parts.indexOf(null)+1};
  };
}
