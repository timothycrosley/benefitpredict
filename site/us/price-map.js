import { drawCounty } from './county-map.mjs?v=bd499ddbfc';
import { zipPrices } from './group-prices.mjs';

export function priceMap(container, geography, refresh, money, prefix = 'price', admission = false, fips) {
  const label = document.createElement('label');
  label.textContent = admission ? 'ZIP area by lowest price per admission' : 'ZIP area by lowest price per visit';
  const select = document.createElement('select');
  select.id = prefix + 'Area';
  label.append(select);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.id = prefix + 'Map';
  svg.setAttribute('viewBox', '0 0 640 335');
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', 'Lowest listed price in each ZIP area. Use the ZIP list to filter.');
  const summary = document.createElement('p');
  summary.className = 'priceSummary';
  summary.setAttribute('role', 'status');
  const note = document.createElement('p');
  note.className = 'hint';
  container.replaceChildren(label, svg, summary, note);
  select.onchange = refresh;
  return (rows, quote) => {
    const areas = zipPrices(rows, geography.points);
    const selected = areas.has(select.value) ? select.value : '';
    svg.style.display = areas.size ? '' : 'none';
    label.hidden = summary.hidden = !areas.size;
    if (!areas.size) {
      select.replaceChildren();
      note.textContent = 'No matching ZIP centers. All matching groups are listed below.';
      return rows;
    }
    const border = geography.border || [];
    const { shape, marker: addDot } = drawCounty(svg, border, Array.from(areas.values(), (a) => a.xy), fips);
    const options = [new Option('All locations', '')];
    let unmapped = rows.length;
    const dots = [];
    for (const [zip, { xy, price, city, count }] of areas) {
      unmapped -= count;
      const owe = quote(price / 100);
      const text =
        city +
        ' ' +
        zip +
        ' · ' +
        money.format(price / 100) +
        (owe == null ? '' : ' · You could owe ' + money.format(owe) + ' total');
      options.push(new Option(text, zip));
      dots.push({ zip, xy, text, price });
    }
    select.replaceChildren(...options);
    select.value = selected;
    const best = dots[0].price;
    const tied = dots.every((dot) => dot.price === best);
    // Draw inexpensive and selected locations last so they stay visible.
    for (const { zip, xy, text, price } of dots.reverse()) {
      const lowest = !tied && price === best;
      const dot = addDot(xy, {
        r: lowest ? 12 : 8,
        class: zip === selected ? 'picked' : lowest ? 'lowest' : '',
      });
      if (prefix === 'clinic') dot.dataset.amount = money.format(price / 100);
      const title = shape('title', {});
      title.textContent = text;
      dot.append(title);
      dot.onclick = () => {
        select.value = selected === zip ? '' : zip;
        refresh();
      };
    }
    const picked = svg.querySelector('.picked');
    if (picked) svg.append(picked);
    summary.textContent =
      (selected ? 'Lowest in ' + selected : 'Lowest on map') +
      ' · ' +
      select.options[selected ? select.selectedIndex : 1].text;
    note.textContent =
      'Choose a ZIP or tap a dot to filter the list. Dots mark approximate ZIP centers. Billing addresses may differ from care locations. Confirm the office and network before scheduling. ' +
      (tied
        ? areas.size > 1
          ? 'All mapped ZIPs start at the same price.'
          : ''
        : 'Larger dots mark the lowest prices before insurance.') +
      (unmapped ? ' ' + unmapped + ' listings without coordinates remain under All locations.' : '');
    return selected ? rows.filter((row) => row.postal === selected) : rows;
  };
}
