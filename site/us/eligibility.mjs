import levels from './eligibility-data.mjs';
import { povertyGuideline } from './compare.mjs';

export function familyGuide(state, size, income, babies) {
  if (
    !Object.hasOwn(levels, state) ||
    !Number.isInteger(size) ||
    size < 1 ||
    size > 99 ||
    !Number.isInteger(babies) ||
    babies < 0 ||
    babies > 10 ||
    (income !== null && (!Number.isFinite(income) || income < 0))
  )
    return [];
  const limits = levels[state];
  const rows = [];
  function add(label, count, percent) {
    const annual = povertyGuideline(state, count);
    const monthly = (annual * percent) / 1200;
    const comparison =
      income === null
        ? ''
        : income <= monthly
          ? ' Within the income guideline. Check eligibility.'
          : income <= (annual * (percent + 5)) / 1200
            ? ' Close to the guideline. An income adjustment may help.'
            : ' Above this guideline. Ask about other options.';
    rows.push(
      label +
        ' · ' +
        count +
        (count === 1 ? ' person' : ' people') +
        ' · about $' +
        Math.round(monthly).toLocaleString('en-US') +
        ' (' +
        percent +
        '% of the poverty level).' +
        comparison,
    );
  }
  if (babies) add('Pregnancy', size + babies, limits[4]);
  const starts = [0, 1, 2, 6, 19];
  for (let i = 0; i < 4; ) {
    let j = i + 1;
    while (j < 4 && limits[j] === limits[i]) j++;
    add(
      i === 0 ? 'Children under ' + starts[j] : 'Ages ' + starts[i] + '–' + (starts[j] - 1),
      size,
      limits[i],
    );
    i = j;
  }
  if (state === 'CA')
    rows.push('Some young children and children in certain California counties have higher limits.');
  const [, , , , , parent, adult, young] = limits;
  if (adult) add('Adults ' + (young ? '21–64' : '19–64'), size, adult);
  if (parent > adult) add('Parents and caretaker relatives with dependent children', size, parent);
  if (young) add('Ages 19–20', size, young);
  if (!adult)
    rows.push(
      'No general adult income guideline is listed here. Ask your state about other coverage options.',
    );
  if (['GA', 'WI', 'UT', 'OK'].includes(state))
    rows.push('Some adult coverage has extra eligibility requirements or limited benefits.');
  if (['DC', 'MN', 'OR', 'NY'].includes(state))
    rows.push(
      'Above the adult guideline? Check your state’s ' +
        (state === 'NY' ? 'Essential Plan' : 'Basic Health Program') +
        '.',
    );
  return rows;
}
