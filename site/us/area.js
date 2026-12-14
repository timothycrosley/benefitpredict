// Each static state/county entry loads the same versioned calculator and assets.
// The base URL is fixed before reading the template, including on a deep reload.
try {
  const response = await fetch('/us/index.html');
  if (!response.ok) throw Error('Missing calculator');
  const template = new DOMParser().parseFromString(await response.text(), 'text/html');
  const script = template.querySelector('script[type=module]').getAttribute('src');
  for (const link of template.head.querySelectorAll('link')) document.head.append(link);
  document.body.replaceWith(template.body);
  await import(script);
} catch {
  document.body.textContent = 'The calculator could not load. ';
  const retry = document.createElement('button');
  retry.textContent = 'Retry';
  retry.onclick = () => location.reload();
  document.body.append(retry);
}
