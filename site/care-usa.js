// Small, schematic Albers-style overview drawn against the 2025 Census
// cartographic boundaries. AK and HI are inset. Use the county layers for
// detail, never these simplified outlines for matching a location to a plan.
const outlines = {
  WA:'M71 42L72 15 86 22 84 32 90 24 89 13Q111 20 133 24L127 59 109 55 82 54 79 46Z',
  OR:'M71 42L79 46 82 54 109 55 127 59 130 65 120 77 122 81 115 106 90 100 54 89 54 79 62 69Z',
  CA:'M54 89L90 100 81 134 120 193 123 202 115 212 115 219 90 216 87 205 80 197 76 190 61 184 62 176 55 161 57 153 61 156 58 147 53 149 50 134 48 120 44 111 51 102Z',
  NV:'M90 100L115 106 141 111 130 170 127 181 121 179 120 193 81 134Z',
  ID:'M133 24L141 26 138 39 149 56 145 69 151 68 157 85 172 87 167 116 141 111 115 106 122 81 120 77 130 65 127 59Z',
  MT:'M141 26Q189 36 236 40L233 76 232 87 173 80 172 87 157 85 151 68 145 69 149 56 138 39Z',
  WY:'M173 80L232 87 228 135 183 130 165 128 167 116Z',
  UT:'M141 111L167 116 165 128 183 130 177 178 130 170Z',
  AZ:'M130 170L177 178 167 245 147 242 112 222 115 219 115 212 123 202 120 193 121 179 127 181Z',
  CO:'M183 130L228 135 246 136 243 184 234 184 177 178Z',
  NM:'M177 178L234 184 229 244 192 242 177 242 176 246 167 245Z',
  ND:'M236 40Q262 42 290 43L295 79 233 76Z',
  SD:'M233 76L295 79 295 108 298 119 288 115 278 114 230 111Z',
  NE:'M230 111L278 114 288 115 298 119 302 142 306 150 245 148 246 136 228 135Z',
  KS:'M245 148L306 150 311 153 308 156 313 160 313 186 243 184Z',
  OK:'M234 184L243 184 313 186 315 226 308 223 299 225 281 221 273 222 261 215 262 191 233 190Z',
  TX:'M233 190L262 191 261 215 273 222 281 221 299 225 308 223 315 226 320 230 320 241 326 257 321 272 311 275 309 281 288 293 283 302 285 319 267 313 256 293 246 275 234 271 226 279 215 274 210 262 192 242 229 244Z',
  MN:'M290 43H306L307 38 311 45 320 49 332 49 352 53 339 59 331 69 331 77 326 81 327 93 341 103 342 107 295 108 295 79Z',
  IA:'M295 108L342 107 343 115 352 123 344 132 346 141 342 144 302 142 298 119Z',
  MO:'M302 142L342 144 341 147 353 162 353 170 362 177 365 186 361 197 354 197 356 191 313 192 313 160 308 156 311 153 306 150Z',
  AR:'M313 192L356 191 354 197 361 197 355 209 348 220 348 233 320 234 320 230 315 226Z',
  LA:'M320 234L348 233 351 241 345 257 364 256 366 266 358 267 367 269 373 277 369 280 361 274 355 280 342 270 321 272 326 257 320 241Z',
  WI:'M331 69L342 66 342 70 365 77 368 93 376 85 372 99 372 117 347 118 343 115 342 107 341 103 327 93 326 81 331 77Z',
  IL:'M347 118L372 117 375 126 379 162 374 174 370 181 365 186 362 177 353 170 353 162 341 147 342 144 346 141 344 132 352 123Z',
  MI:'M346 71L358 67 367 58 362 67 377 70 391 64 392 69 401 72 380 75 370 83 365 77Z M383 125Q389 116 382 102L384 89 391 81 392 76 405 79 409 90 404 99 413 94 418 106 409 123 399 123Z',
  IN:'M375 126L399 123 403 155 396 162 393 169 374 174 379 162Z',
  OH:'M399 123L409 123 416 126 425 124 437 115 441 142 432 149 427 160 416 157 411 160 403 155Z',
  KY:'M365 186L370 181 374 174 393 169 396 162 403 155 411 160 416 157 427 160 432 170 417 183Z',
  TN:'M365 186L417 183 436 181 414 203 401 205 376 207 355 209 361 197Z',
  MS:'M355 209L376 207 378 263 366 266 364 256 345 257 351 241 348 233 348 220Z',
  AL:'M376 207L401 205 412 237 412 252 386 255 389 263 382 258 378 263Z',
  GA:'M401 205L414 203 425 202 423 206 453 234 449 251 443 250 443 256 412 252 412 237Z',
  FL:'M386 255L412 252 443 256 443 250 449 251 457 269 471 294 470 311 463 316 455 308 439 286 446 282 439 282 436 272 424 261 412 267 408 262 389 263Z',
  WV:'M427 160L432 149 438 144 438 128 441 142 450 140 451 147 457 140 466 139 458 147 447 168 436 174 432 170Z',
  VA:'M417 183L432 170 436 174 447 168 458 147 466 139 474 145 474 153 484 157 479 159 491 171 436 181Z',
  NC:'M414 203L436 181 491 171 492 177 484 180 494 181 482 186 490 191 480 195 471 208 458 199 445 197 425 202Z',
  SC:'M425 202L445 197 458 199 471 208 463 222 453 234 423 206Z',
  PA:'M437 115L443 109 443 111 481 106 489 113 486 119 492 127 488 131 441 142Z',
  MD:'M450 140L483 132 487 149 493 147 487 156 479 140 478 145 483 155 474 153 474 145 466 139 457 140 451 147Z',
  DC:'M472 145L475 143 477 146 474 148Z',
  DE:'M483 132L488 131 488 137 493 147 487 149Z',
  NJ:'M489 113L498 115 496 120 498 123 493 141 488 137 488 131 492 127 486 119Z',
  NY:'M443 111L449 103 447 98 465 95 470 87 467 82 475 73 490 68 497 93 498 115 489 113 481 106Z M498 115L517 107 512 113 497 119Z',
  VT:'M490 68L505 64 503 73 504 91 497 93Z',
  NH:'M505 64L508 59 518 84 517 87 504 91 503 73Z',
  ME:'M508 59L513 43 516 31 520 33 525 29 533 47 543 55 534 65 529 62 518 84Z',
  MA:'M497 93L517 87 520 89 518 93 525 99 529 96 530 99 522 103 516 98 497 102Z',
  CT:'M497 102L512 99 514 107 498 115Z',
  RI:'M512 99L516 98 520 105 514 107Z',
  AK:'M46 277L41 268 58 258 39 254 58 251 42 241 70 228 112 235V278L119 277 129 288 140 290 143 302 132 296 124 288 114 283 101 281 94 276 82 284 88 274 66 299 44 307 63 296 70 283 59 288 53 278Z M75 299L81 288 83 291Z M33 307L40 304 39 307Z M23 304L29 305 26 307Z',
  HI:'M174 296L181 298 185 304 176 310Z M166 289L174 291 170 294Z M151 282L155 281 156 286Z M139 278L143 276 142 281Z M161 286L166 287 163 289Z',
};

function shape(parent, tag, attrs) {
  const node = document.createElementNS('http://www.w3.org/2000/svg',tag);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
  parent.append(node);
  return node;
}

export function drawUSA(svg, ranges, selected, describe, choose, hover) {
  for (const [code,path] of Object.entries(outlines)) {
    const state = shape(svg,'path',{d:path,'data-state':code});
    state.classList.toggle('covered',!!ranges?.[code]);
    if (ranges?.[code]) state.dataset.kind = ranges[code].kind;
    state.classList.toggle('chosen',code === selected);
    shape(state,'title',{}).textContent = describe(code);
    state.onclick = () => choose(code);
    state.onpointerenter = () => hover(code);
    state.onpointerleave = () => hover();
  }
  for (const [code,x,y] of [['AK',80,323],['HI',163,323]]) {
    shape(svg,'text',{x,y,class:'inset'}).textContent = code;
  }
  if (selected) return;
  // A few callouts leave room to select other states. Every covered state
  // has its complete range in the state list and on pointer hover.
  for (const [code,x,y,left,top] of [['CA',74,154,103,113],['TX',261,238,241,200],['NY',473,95,461,48]]) {
    if (!ranges?.[code]) continue;
    const button = shape(svg,'g',{'data-region':code});
    const text = describe(code,true);
    shape(button,'line',{x1:x,y1:y,x2:left,y2:top});
    shape(button,'circle',{cx:x,cy:y,r:6});
    const width = text.length*9 + 17;
    shape(button,'rect',{x:left-width/2,y:top-15,width,height:30,rx:8});
    shape(button,'text',{x:left,y:top}).textContent = text;
    button.onclick = () => choose(code);
    button.onpointerenter = () => hover(code);
    button.onpointerleave = () => hover();
  }
}

// Keep the national projection for the zoom transition. Washington also has
// a dedicated county layer, loaded only when the visitor requests more detail.
export function drawState(svg, code, areas, examples, choose, hover, name, range, money) {
  const path = shape(svg,'path',{d:outlines[code],'data-state':code,class:'chosen'});
  if (range) path.dataset.kind = range.kind;
  const box = path.getBBox();
  const countiesAvailable = code === 'WA';
  const scale = Math.min((countiesAvailable ? 550 : 275)/box.width, 290/box.height);
  const transform = 'translate(' + (countiesAvailable ? 310 : 165) + 'px,170px) scale(' + scale + ') translate(' +
    -(box.x+box.width/2) + 'px,' + -(box.y+box.height/2) + 'px)';
  path.style.transform = transform;
  path.setAttribute('vector-effect','non-scaling-stroke');
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    path.animate([{transform:'none'},{transform}],{duration:380,easing:'ease-out'});
  }
  if (!countiesAvailable) {
    const panel = shape(svg,'g',{class:'state-prices'});
    function label(y, text, size) {
      const item = shape(panel,'text',{x:460,y,'font-size':size});
      item.textContent = text;
      if (item.getComputedTextLength() > 270) {
        item.setAttribute('textLength',270);
        item.setAttribute('lengthAdjust','spacingAndGlyphs');
      }
    }
    label(73,name,30);
    if (range) {
      label(111,range.count.toLocaleString('en-US') + (range.kind === 'derived' ? ' estimates' : ' rates'),19);
      label(165,'Median',20);
      label(204,money(range.mid/100),39);
      label(260,money(range.low/100) + ' – ' + money(range.high/100),21);
    } else label(155,'No matching rates',22);
    return;
  }
  import('./wa/geography.js').then(async ({default:counties}) => {
    await Promise.allSettled(path.getAnimations().map(animation => animation.finished));
    if (path.parentNode !== svg) return;
    const group = shape(svg,'g',{transform:'translate(68 10) scale(.605)'});
    for (const area of areas) {
      const county = counties[area[0].split('/')[1]];
      if (!county) continue;
      const id = area[3];
      const node = shape(group,'path',{d:county.path,'data-county':id});
      node.classList.toggle('covered',examples.has(id));
      const name = examples.get(id)?.label || area[1];
      shape(node,'title',{}).textContent = name;
      node.onpointerenter = () => hover(name);
      node.onpointerleave = () => hover();
      node.onclick = () => choose(id);
    }
    if (!group.childElementCount) return;
    path.remove();
    const labels = shape(svg,'g',{class:'county-prices'});
    const placed = [];
    for (const node of group.children) {
      const example = examples.get(node.dataset.county);
      if (!example) continue;
      const box = node.getBBox();
      const x = 68 + .605*(box.x+box.width/2), y = 10 + .605*(box.y+box.height/2);
      const width = example.price.length*10+13;
      if (x < width/2 || x+width/2 > 620 || y < 16 || y > 324 ||
          placed.some(p => Math.abs(p.x-x) < (p.width+width)/2+5 && Math.abs(p.y-y) < 32)) continue;
      placed.push({x,y,width});
      const badge = shape(labels,'rect',{x:x-width/2,y:y-14,width,height:28,rx:7});
      badge.dataset.area = node.dataset.county;
      badge.onclick = node.onclick;
      badge.onpointerenter = node.onpointerenter;
      badge.onpointerleave = node.onpointerleave;
      shape(labels,'text',{x,y}).textContent = example.price;
    }
  }).catch(() => {}); // The state outline and county selector remain usable.
}
