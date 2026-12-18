// Load the archive once, even on static servers without HTTP range support.
import { waFetch } from "../../data-base.js?v=1e1b98af6e";

function asset(path, css = false) {
  return new Promise((resolve,reject) => {
    path = new URL(path, import.meta.url).href;
    const el = document.createElement(css ? "link" : "script");
    if (css) { el.rel = "stylesheet"; el.href = path; }
    else el.src = path;
    el.onload = resolve;
    el.onerror = reject;
    document.head.append(el);
  });
}

const source = "county";
const polygon = (id, color) => ({id, source, "source-layer":id, type:"fill", paint:{"fill-color":color}});
const font = ["Arial", "sans-serif"];
const layers = [
  {id:"land", type:"background", paint:{"background-color":"#f6f3eb"}},
  polygon("parks","#cbe5c7"), polygon("water","#acd9e7"),
  ...["local","secondary","primary"].map((id,i) => ({
    id, source, type:"line", "source-layer":"roads", filter:["==", "class", id],
    paint:{"line-color":["#dadbd4","#ebc780","#e7a151"][i],
      "line-width":["interpolate",["linear"],["zoom"],8,[0.25,0.65,1][i],14,[1.4,2.6,4][i]]}
  })),
  {id:"cities", source, type:"symbol", "source-layer":"place",
    layout:{"text-field":["get","name"],"text-font":font,"text-size":["match",["get","rank"],1,18,2,14,12]},
    paint:{"text-color":"#2e515d","text-halo-color":"white","text-halo-width":2}},
  {id:"streets", source, type:"symbol", "source-layer":"roads", minzoom:12,
    layout:{"symbol-placement":"line","text-field":["get","name"],"text-font":font,"text-size":11},
    paint:{"text-color":"#545c61","text-halo-color":"white","text-halo-width":1.2}}
];

export async function baseMap(container, redraw) {
  const king = !document.body.dataset.county;
  const slug = (document.body.dataset.county || "King").toLowerCase().replaceAll(" ", "-");
  const file = king ? "king.pmtiles" : "county.pmtiles";
  const [blob] = await Promise.all([
    waFetch(`${slug}/map/${file}`).then(r => r.blob()),
    asset("./vendor/maplibre-gl.css", true), asset("./vendor/maplibre-gl.js"), asset("./vendor/pmtiles.js")
  ]);
  const archive = new pmtiles.PMTiles(new pmtiles.FileSource(new File([blob],file)));
  const h = await archive.getHeader();
  maplibregl.addProtocol("county", async ({url}) => {
    const [z,x,y] = url.slice("county://".length).split("/").map(Number);
    return {data:(await archive.getZxy(z,x,y))?.data ?? new ArrayBuffer(0)};
  });
  const map = new maplibregl.Map({
    container, center:king ? [-122.26,47.59] : [h.centerLon,h.centerLat], zoom:king ? 10 : h.centerZoom, minZoom:h.minZoom, maxZoom:16,
    maxBounds:king ? [[-122.8,47],[-121,48]] : [[h.minLon,h.minLat],[h.maxLon,h.maxLat]], attributionControl:false,
    dragRotate:false, pitchWithRotate:false, scrollZoom:false, cooperativeGestures:true,
    style:{version:8,sources:{county:{type:"vector",tiles:["county://{z}/{x}/{y}"],minzoom:h.minZoom,maxzoom:h.maxZoom}},layers}
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({showCompass:false}));
  map.on("move",redraw);
  new ResizeObserver(() => { if (container.clientWidth) map.resize(); }).observe(container);
  return map;
}
