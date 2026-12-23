import { staticData } from './static-data.mjs?v=723789dc03';
// Both directory and price maps use the same local Census layers. Never send
// a ZIP, provider query or selected point to an external tile service.
const backgrounds = new Map();
const views = new WeakMap();
function background(code) {
  if (!backgrounds.has(code)) {
    const request = staticData('basemaps/' + code + '.json')
      .then((response) => {
        if (!response.ok) throw Error('Map layer unavailable');
        return response.json();
      })
      .catch(() => {
        backgrounds.delete(code);
        return null;
      });
    backgrounds.set(code, request);
  }
  return backgrounds.get(code);
}

export function drawCounty(svg, border, points, code, layers = background(code)) {
  svg.replaceChildren();
  const lat = points.map((p) => p[0]);
  // Keep Aleutian locations on the same side of the date line.
  const longitude = (x) => (code.startsWith('02') && x > 0 ? x - 360 : x);
  const lon = points.map((p) => longitude(p[1]));
  const north = Math.max(...lat),
    south = Math.min(...lat);
  const west = Math.min(...lon),
    east = Math.max(...lon);
  const cos = Math.cos(((north + south) * Math.PI) / 360);
  // Fit results, not the county's offshore islands or distant empty land.
  const scale = Math.min(560 / Math.max(0.11, (east - west) * cos), 270 / Math.max(0.075, north - south));
  const project = ([y, x]) => [
    (longitude(x) - (east + west) / 2) * scale * cos,
    ((north + south) / 2 - y) * scale,
  ];
  const fit = [code, west, east, north, south].join('/');
  const previous = views.get(svg);
  const view = previous?.fit === fit ? previous : { fit, zoom: 1, x: 0, y: 0 };
  views.set(svg, view);
  const screen = ([x, y]) => [320 + x * view.zoom + view.x, 167 + y * view.zoom + view.y];
  const position = (xy) => screen(project(xy));
  function shape(tag, attrs, parent = svg) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    parent.append(el);
    return el;
  }
  const layer = shape('g', { class: 'terrain' });
  const labels = shape('g', { class: 'towns' });
  let towns = [],
    routes = [];
  function paint(data) {
    layer.replaceChildren();
    if (data.extent) {
      const [west, south, east, north] = data.extent;
      const [x, y] = project([north, west]),
        [x2, y2] = project([south, east]);
      shape('rect', { x, y, width: x2 - x, height: y2 - y, fill: '#c9e6f2' }, layer);
    }
    for (const key of ['land', 'county', 'roads', 'highways']) {
      if (!data[key]?.length) continue;
      const closed = key === 'land' || key === 'county';
      const d = data[key]
        .map(
          (line) =>
            'M' + line.map((p) => project(p).map((n) => n.toFixed(2))).join('L') + (closed ? 'Z' : ''),
        )
        .join('');
      shape('path', { d, class: key, 'vector-effect': 'non-scaling-stroke' }, layer);
    }
    towns = data.towns || [];
    routes = data.routes || [];
  }
  paint({ county: border });
  const dots = [];
  function marker(xy, attrs) {
    const point = project(xy);
    const [cx, cy] = screen(point);
    const dot = shape('circle', { cx, cy, ...attrs });
    dots.push({ dot, point });
    return dot;
  }
  let controls = svg.nextElementSibling;
  if (!controls?.classList.contains('mapTools')) {
    controls = document.createElement('div');
    controls.className = 'mapTools';
    svg.after(controls);
    for (const [name, text] of [
      ['Zoom in', '+'],
      ['Zoom out', '−'],
      ['Fit all matches', 'Fit all'],
    ]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'secondary';
      button.setAttribute('aria-label', name);
      button.textContent = text;
      controls.append(button);
    }
    const credit = document.createElement('span');
    credit.textContent = 'US Census Bureau · 2025';
    controls.append(credit);
  }
  const [plus, minus, reset] = controls.children;
  function render() {
    layer.setAttribute(
      'transform',
      'translate(' + (320 + view.x) + ' ' + (167 + view.y) + ') scale(' + view.zoom + ')',
    );
    plus.disabled = view.zoom >= 16;
    minus.disabled = view.zoom <= 1;
    const busy = [];
    for (const { dot, point } of dots) {
      const [x, y] = screen(point);
      dot.setAttribute('cx', x);
      dot.setAttribute('cy', y);
      const r = Number(dot.getAttribute('r')) + 2;
      busy.push([x - r, y - r, x + r, y + r]);
    }
    labels.replaceChildren();
    const font = svg.clientWidth < 480 ? 21 : 15;
    // Place the cheapest ZIP labels first and keep every dot selectable.
    for (let i = dots.length - 1; i >= 0; i--) {
      const { dot, point } = dots[i];
      const price = dot.dataset.amount;
      if (!price) continue;
      const [x, y] = screen(point);
      const caption = dot.dataset.place ? dot.dataset.place + ' · ' + price : price;
      const width = caption.length * font * 0.62 + 12;
      if (x < 0 || y < 0 || x > 640 || y > 335) continue;
      const offsets = [[0, -1], [0, 1]];
      if (dot.dataset.place) offsets.push([-1, 0], [1, 0], [-1,-1], [1,-1], [-1,1], [1,1]);
      for (const [dx, dy] of offsets) {
        const top = y + dy * (font * 0.75 + 15) - font * 0.75;
        const center = x + dx * (width / 2 + 15);
        const left = center - width / 2;
        if (
          left < 3 ||
          left + width > 637 ||
          top < 3 ||
          top + font * 1.5 > 332 ||
          busy.some(([l, t, r, b]) => l < left + width && r > left && t < top + font * 1.5 && b > top)
        )
          continue;
        if (dx) shape('line', {x1:x, y1:y, x2:x+dx*18, y2:top+font*.75, stroke:'#074e49', 'stroke-width':2}, labels);
        const badge = shape('g', { class: 'mapPrice' }, labels);
        shape('rect', { x: left, y: top, width, height: font * 1.5, rx: 6, fill: '#074e49' }, badge);
        shape('text', { x:center, y: top + font * 0.75, 'font-size': font }, badge).textContent = caption;
        badge.onclick = dot.onclick;
        badge.onpointerenter = dot.onpointerenter;
        badge.onpointerleave = dot.onpointerleave;
        busy.push([left - 3, top - 3, left + width + 3, top + font * 1.5 + 3]);
        break;
      }
    }
    let placeCount = 0;
    for (const [name, lat, lon] of [...towns, ...routes]) {
      const route = /^(I-|US |[0-9])/.test(name);
      const [x, y] = position([lat, lon]);
      const width = name.length * font * 0.54 + 8;
      if (x < 0 || y < 0 || x > 640 || y > 335) continue;
      const offsets = route ? [0] : [0, -font - 6, font + 6, -2.5 * font, 2.5 * font, -4 * font, 4 * font];
      const candidates = offsets.map((dy) => [0, dy]);
      // In a dense city the dots can cover the whole label. Allow one
      // leader line to the nearest clear margin instead of hiding the city.
      if (!route && !placeCount) {
        for (const side of [-1, 1]) {
          for (const dy of [0, -55, 55, -100, 100]) candidates.push([side * 210, dy]);
        }
      }
      for (const [dx, dy] of candidates) {
        const a = Math.max(10, Math.min(x + dx - width / 2, 630 - width));
        const b = y + dy - font * 0.65;
        const c = a + width,
          d = b + font * 1.3;
        if (b < 3 || d > 332 || busy.some(([l, t, r, s]) => l < c && r > a && t < d && s > b)) continue;
        if (!route) placeCount++;
        if (dx || Math.abs(dy) > 2 * font)
          shape(
            'line',
            {
              x1: x,
              y1: y,
              x2: dx ? (dx < 0 ? c : a) : x,
              y2: y + dy,
              stroke: '#708283',
              'stroke-width': 1.4,
            },
            labels,
          );
        shape(
          'text',
          {
            class: route ? 'route' : 'place',
            x: a + width / 2,
            y: y + dy,
            'font-size': route ? font * 0.87 : font,
          },
          labels,
        ).textContent = name;
        busy.push([a - 8, b - 6, c + 8, d + 6]);
        break;
      }
    }
  }
  function zoom(factor) {
    view.zoom *= factor;
    view.x *= factor;
    view.y *= factor;
    if (view.zoom === 1) view.x = view.y = 0;
    render();
  }
  plus.onclick = () => zoom(2);
  minus.onclick = () => zoom(0.5);
  reset.onclick = () => zoom(1 / view.zoom);
  let drag;
  svg.onpointerdown = (e) => {
    if (e.button || e.target.closest('circle,.mapPrice')) return;
    svg.setPointerCapture(e.pointerId);
    drag = [e.clientX, e.clientY, view.x, view.y];
  };
  svg.onpointermove = (e) => {
    if (!drag || !svg.hasPointerCapture(e.pointerId)) return;
    const unit = 1 / svg.getScreenCTM().a;
    view.x = Math.max(-310 * view.zoom, Math.min(310 * view.zoom, drag[2] + (e.clientX - drag[0]) * unit));
    view.y = Math.max(-158 * view.zoom, Math.min(158 * view.zoom, drag[3] + (e.clientY - drag[1]) * unit));
    render();
  };
  svg.onlostpointercapture = () => {
    drag = null;
  };
  render();
  Promise.resolve(layers).then((data) => {
    if (layer.parentNode !== svg) return;
    if (data) paint(data);
    controls.lastElementChild.textContent = data
      ? 'US Census Bureau · ' + (code.startsWith('09') ? '2021 / 2025' : '2025')
      : 'Outline only · background unavailable';
    render();
  });
  return { shape, marker };
}
