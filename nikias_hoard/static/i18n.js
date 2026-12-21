// The studio defaults to Spanish and follows the browser's English preference when set.
const requested = new URLSearchParams(location.search).get('lang') || navigator.language;
export const lang = /^en(?:-|$)/i.test(requested) ? 'en' : 'es';
export const tr = (es, en) => lang === 'en' ? en : es;

// data-en: the text; data-en-label, -title, -hint: the aria-label, the title and the placeholder
export function translateStatic() {
  document.documentElement.lang = lang;
  for (const node of document.querySelectorAll('[data-en-label]')) if (!node.title && node.querySelector('svg')) node.title = node.getAttribute('aria-label');
  if (lang !== 'en') return;
  for (const node of document.querySelectorAll('[data-en]')) {
    const words = [...node.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
    if (words) words.textContent = node.dataset.en;
    else node.prepend(node.dataset.en);
  }
  for (const node of document.querySelectorAll('[data-en-label]')) { if (node.title === node.getAttribute('aria-label')) node.title = node.dataset.enLabel; node.setAttribute('aria-label', node.dataset.enLabel); }
  for (const node of document.querySelectorAll('[data-en-title]')) node.title = node.dataset.enTitle;
  for (const node of document.querySelectorAll('[data-en-hint]')) node.placeholder = node.dataset.enHint;
}
