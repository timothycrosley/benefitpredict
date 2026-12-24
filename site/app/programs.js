function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

// The handbook, links and program-specific benefit rules are supplied by the source.
export function programComparison(panel, plans, draw) {
  const results = node('div', '');
  if (plans.length > 2) {
    const picker = node('details', '');
    const summary = node('summary', 'Choose plans to compare');
    picker.append(summary, node('p', 'Leave all unchecked to see every plan in this list.'));
    const selected = new Set();
    const update = () => {
      summary.textContent = 'Choose plans to compare' + (selected.size ? ' (' + selected.size + ' selected)' : '');
      draw(results, selected.size ? plans.filter(plan => selected.has(plan)) : plans);
    };
    for (const plan of plans) {
      const label = node('label', plan.name);
      const input = node('input', '');
      input.type = 'checkbox';
      input.onchange = () => {
        if (input.checked) selected.add(plan);
        else selected.delete(plan);
        update();
      };
      label.prepend(input);
      picker.append(label);
    }
    const clear = node('button', 'Clear selection');
    clear.type = 'button';
    clear.onclick = () => {
      selected.clear();
      picker.querySelectorAll('input').forEach(input => { input.checked = false; });
      update();
    };
    picker.append(clear);
    panel.append(picker);
  }
  panel.append(results);
  draw(results, plans);
}

export function programSection(plans, title, render, open = false) {
  const box = node('details', '');
  box.open = open;
  box.append(node('summary', title));
  const list = node('dl', '');
  for (const plan of plans) {
    const term = node('dt', '');
    term.append(node('strong', plan.name));
    const value = node('dd', '');
    render(value, plan);
    const pair = node('div', '');
    pair.append(term, value);
    list.append(pair);
  }
  box.append(list);
  return box;
}
