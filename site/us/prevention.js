import markets from './filings/markets.mjs';

const adults = 'https://www.healthcare.gov/preventive-care-adults/';
const women = 'https://www.healthcare.gov/preventive-care-women/';
const children = 'https://www.healthcare.gov/preventive-care-children/';
const colon = 'https://www.cms.gov/cciio/resources/fact-sheets-and-faqs/downloads/faqs-part-51.pdf#page=11';

const topics = [
  [
    'Checkups',
    'Routine screenings and counseling can qualify. Ask which services are included in the visit.',
    'Discussing a new symptom or changing treatment for an existing condition can add a separate office charge.',
    adults,
  ],
  [
    'Blood tests',
    'Cholesterol or diabetes screening may qualify based on age and risk.',
    'A blood panel ordered at a physical can still cost money. Ask which tests are screening and which monitor a condition, such as an A1C for diabetes.',
    adults,
  ],
  [
    'Colonoscopy and upper endoscopy',
    'Colorectal screening generally qualifies from ages 45 to 75. If a qualifying stool screening is positive, the follow-up colonoscopy is part of that screening.',
    'A colonoscopy for pain or bleeding can be diagnostic. Ask about earlier high-risk screening and surveillance after polyps. An upper endoscopy for Barrett’s esophagus can have its own charges even on the same day.',
    colon,
  ],
  [
    'Vaccines',
    'Recommended immunizations such as flu, tetanus and shingles shots can qualify based on age and risk.',
    'Confirm the specific vaccine, provider and pharmacy. Travel shots and the consultation may have separate rules.',
    adults,
  ],
  [
    'Breast and cervical screening',
    'Screening mammograms, Pap tests and HPV tests can qualify at recommended intervals.',
    'A new lump or an abnormal result may lead to diagnostic testing. Ask which follow-up tests your plan and state cover without cost sharing.',
    women,
  ],
  [
    'Children’s care',
    'Well-child visits, routine vaccines and certain hearing, vision and developmental screenings can qualify.',
    'Treatment for an illness and additional tests at a checkup can be billed separately.',
    children,
  ],
  [
    'Sexual and reproductive health',
    'Certain STI screenings, contraceptive services and breastfeeding supplies can qualify.',
    'Ask about the specific product and supplier. Tests for symptoms and treatment of an infection may have a charge.',
    women,
  ],
  [
    'Scans and imaging',
    'A lung cancer screening CT can qualify based on age and smoking history.',
    'An MRI for knee pain or an X-ray after an injury generally uses diagnostic benefits. Check the facility and reading fees.',
    adults,
  ],
];
const files = new Map();
function el(tag, text) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}
function link(label, url) {
  const a = el('a', label);
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}
export function renderTopics(box, service, code) {
  const selected = /^(453|432)/.test(code || '')
    ? 2
    : { 'Primary care': 0, 'Lab tests': 1, 'Well-baby care': 5, Imaging: 7, 'X-rays': 7 }[service];
  box.replaceChildren();
  for (const [index, [label, free, charge, url]] of topics.entries()) {
    const d = el('details');
    d.open = index === selected;
    d.append(
      el('summary', label),
      el('strong', 'What can qualify'),
      el('p', free),
      el('strong', 'What to check'),
      el('p', charge),
      link(
        url === colon ? 'Federal guidance on follow-up colonoscopy (PDF)' : 'Federal preventive care list',
        url,
      ),
    );
    if (d.open) box.prepend(d);
    else box.append(d);
  }
}

function entry([, name, status, explanation, exclusions]) {
  const item = el('details');
  item.append(el('summary', name));
  if (status) item.append(el('strong', 'Filed coverage status · ' + status));
  if (explanation) item.append(el('p', explanation));
  if (exclusions) item.append(el('strong', 'Exclusions'), el('p', exclusions));
  return item;
}

export async function renderNotes(box, plan, market, preventive, query) {
  const id = plan && plan.id + '-' + (plan.suffix || '01');
  const unknown =
    'No matching filing notes here. Check the plan documents above or ask the insurer about this exact benefit.';
  box.replaceChildren(el('p', unknown));
  if (!plan || plan.missingReduction || !markets.includes(market)) return;
  box.textContent = 'Loading benefit notes…';
  if (!files.has(market))
    files.set(
      market,
      fetch('./filings/' + market + '.json')
        .then((response) => {
          if (!response.ok) throw new Error(market);
          return response.json();
        })
        .catch(() => {
          files.delete(market);
          return null;
        }),
    );
  const file = await files.get(market);
  if (!file) {
    box.textContent = 'Filing notes could not load. Close and reopen to retry.';
    return;
  }
  const rows = (file.plans[id] || [])
    .map((i) => file.notes[i])
    .filter(
      (row) =>
        !preventive || /prevent|well (baby|child)|screening|mammogra|contracept|immunization/i.test(row[1]),
    )
    .sort((a, b) => a[1].localeCompare(b[1]));
  box.replaceChildren();
  if (!rows.length) {
    box.append(el('p', unknown));
    return;
  }
  const results = el('div');
  const count = el('p');
  count.setAttribute('role', 'status');
  const show = (text) => {
    const words = text.toLowerCase().trim().split(/\s+/);
    const selected = rows.filter((row) => words.every((w) => row.join(' ').toLowerCase().includes(w)));
    results.replaceChildren(...selected.map(entry));
    count.textContent = selected.length
      ? selected.length + (selected.length === 1 ? ' benefit with notes' : ' benefits with notes')
      : 'No match. Try a shorter term or check the policy.';
  };
  if (!preventive) {
    const label = el('label', 'Search benefit names, explanations and exclusions');
    const input = el('input');
    input.type = 'search';
    input.placeholder = 'Try MRI, therapy or vaccine';
    input.value = query.value;
    input.oninput = () => {
      query.value = input.value;
      show(input.value);
    };
    label.append(input);
    box.append(label, count);
  }
  show(preventive ? '' : query.value);
  box.append(results, link('CMS benefits file (ZIP) · ' + id, file.source));
}
