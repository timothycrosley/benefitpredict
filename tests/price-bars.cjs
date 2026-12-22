// Verify the painted scale, not just the presence of a shared component.
const assert = require('node:assert/strict');

module.exports = async function checkPrices(page, { full = false } = {}) {
  const status = await page.evaluate(() => {
    const visible = el => el && el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) &&
      el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0;
    const number = el => {
      if (!visible(el) || !el.innerText.includes('$')) return null;
      return Number(el.innerText.replace(/[^0-9.]/g, ''));
    };
    const errors = [];
    const check = (ok, message) => { if (!ok) errors.push(message); };
    const keys = document.querySelectorAll('.shopping-results .range-scale-key');
    const cards = [...document.querySelectorAll('.shopping-results .best, .shopping-results .plan-wrap:not(.is-best,.plan-uninsured)')].filter(visible);
    let complete = 0, count = 0;
    for (const card of cards) {
      const bar = card.querySelector('.cost-range');
      if (!bar) {
        check(visible(card.querySelector('.range-missing')), 'Missing price bar without an explanation');
        continue;
      }
      const key = bar.querySelector('.range-note') ? keys[keys.length - 1] : keys[0];
      const [min, max] = [...(key?.querySelectorAll('b') || [])].map(number);
      count++;
      check(visible(key) && max > min, 'Missing scale or collapsed bounds');
      const rail = bar.querySelector('.range-rail').getBoundingClientRect();
      check(rail.width > 100 && rail.height > 0, 'Collapsed rail');
      let previous = -Infinity;
      const values = [];
      const markers = [];
      for (const [cls, label] of [['best', 'least'], ['expected', 'est'], ['worst', 'most']]) {
        const text = bar.querySelector('.rl-' + label + ' b');
        const price = number(text);
        const dot = bar.querySelector('.range-dot.dot-' + cls);
        check(visible(text), 'Hidden ' + label + ' label');
        if (price == null) {
          check(!dot && /excluded|unknown|unavailable/i.test(text?.innerText), 'Unsupported marker ' + cls);
          continue;
        }
        values.push(price);
        check(price >= min && price <= max && price >= previous, 'Incorrect endpoint order');
        previous = price;
        check(visible(dot), 'Invisible ' + cls + ' dot');
        if (!dot) continue;
        const rect = dot.getBoundingClientRect();
        for (const other of markers) {
          const covers = (a, b) => a.left <= b.left && a.right >= b.right && a.top <= b.top && a.bottom >= b.bottom;
          check(!covers(rect, other) && !covers(other, rect), 'Occluded ' + cls + ' dot');
        }
        markers.push(rect);
        const offset = rect.left + rect.width / 2 - rail.left;
        let expectedOffset = rail.width * (price - min) / (max - min);
        if (cls === 'expected') {
          const lowPrice = number(bar.querySelector('.rl-least b'));
          const highPrice = number(bar.querySelector('.rl-most b'));
          const lowGap = lowPrice == null ? Infinity : rail.width * (price - lowPrice) / (max - min);
          const highGap = highPrice == null ? Infinity : rail.width * (highPrice - price) / (max - min);
          expectedOffset += Math.max(0, 9 - lowGap) - Math.max(0, 9 - highGap);
        }
        check(Math.abs(offset - expectedOffset) < 1.5, 'Misplaced ' + cls + ' marker');
      }
      if (values.length < 3) continue;
      complete++;
      check(visible(bar.querySelector('.range-span')) || values[0] === values[2], 'Hidden interval');
      const featured = card.classList.contains('best');
      if (featured) {
        check(visible(card.querySelector('.best-ring')), 'Missing composition ring');
        check(values[1] === number(card.querySelector('.annual-price')), 'Leader differs from estimate');
        check(values[0] === number(card.querySelector('.split-prem b')), 'Premium differs from least');
      }
      const care = number(card.querySelector('.split-care b')) ??
        number(card.querySelectorAll('.fig')[1]);
      if (care != null) check(Math.abs(values[0] + care - values[1]) <= 1, 'Inconsistent care amount');
    }
    return { count, complete, cards: cards.length, errors: [...new Set(errors)] };
  });
  assert.deepEqual(status.errors, [], page.url() + ' ' + status.errors.join(', '));
  if (full) {
    assert.ok(status.complete > 1 && status.complete === status.cards, page.url() + ' ' + JSON.stringify(status));
    assert.ok(await page.isVisible('.best .cost-range'));
  }
  return status;
};
