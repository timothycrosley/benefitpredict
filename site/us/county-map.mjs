// County outlines and approximate ZIP centers share a local projection.
export function drawCounty(svg, border, points) {
  svg.replaceChildren();
  const lat = points.map((p) => p[0]),
    lon = points.map((p) => p[1]);
  const north = Math.max(...lat),
    south = Math.min(...lat);
  const west = Math.min(...lon),
    east = Math.max(...lon);
  const cos = Math.cos(((north + south) * Math.PI) / 360);
  const scale = Math.min(590 / Math.max(0.01, (east - west) * cos), 290 / Math.max(0.01, north - south));
  const position = ([y, x]) => [
    320 + (x - (east + west) / 2) * scale * cos,
    167 - (y - (north + south) / 2) * scale,
  ];
  function shape(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    svg.append(el);
    return el;
  }
  for (const ring of border) shape('path', { d: 'M' + ring.map(position).join('L') + 'Z' });
  return { shape, position };
}
