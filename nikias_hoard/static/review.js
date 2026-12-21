// What was proposed for the open figure, on the figure itself: each piece with the colour it has and the one it would take.
import { lang, tr } from '/i18n.js';
import { $, el } from '/ui.js';
import { view } from '/view3d.js';

let app, store = null, stop = null, uri = '', branch = null, showing = true, card = null, asked = 0;
const waiting = (c) => c.status === 'pending' || c.status === 'stale';
const regionOf = (c) => { const m = /^regions\/[^/]*-(\d+)\/paint$/.exec(c.path || ''); return m ? Number(m[1]) : null; };
const main = (value) => (value && typeof value === 'object' ? value.main : value) || '';

/** The colours to show in the view: those of the branch while there is something to decide and it is wanted. */
export const proposed = () => (branch && showing && store?.changes.some(waiting) ? branch : null);
export const reviewing = () => !!store?.changes.some(waiting);

function colour(id) {
  const all = [...(app.project()?.palette || []), ...(branch?.palette || [])];
  return all.find((c) => c.id === id) || null;
}
const chip = (c) => { const i = el('i', { class: `mancha${c ? '' : ' vacia'}`, 'data-look': 'data', title: c ? c.name || c.hex : tr('sin pintar', 'unpainted') }); if (c) i.style.background = c.hex; return i; };
const said = (value) => { const c = colour(main(value)); const name = c ? c.name || c.hex : tr('sin pintar', 'unpainted'); return value && typeof value === 'object' ? tr(`${name} y otros`, `${name} and others`) : name; };

function words(change) {
  const n = regionOf(change);
  if (n !== null) return { name: change.reason || app.pieceName(n), was: change.before, will: change.after };
  if (change.path.startsWith('palette/') && change.op === 'insert') return { name: tr('Color nuevo', 'New colour'), swatch: change.after, text: change.after.name || change.after.hex };
  if (change.path.startsWith('palette/') && change.op === 'delete') return { name: tr('Quitar el color', 'Take the colour out'), swatch: change.before, text: change.before.name || change.before.hex };
  if (/^palette\/.*\/name$/.test(change.path)) return { name: change.label, swatch: colour(change.path.split('/')[1]), text: tr(`se llamará ${change.after}`, `will be called ${change.after}`) };
  if (/^palette\/.*\/hex$/.test(change.path)) return { name: change.label, swatch: { hex: change.before }, to: { hex: change.after } };
  return { name: change.label || change.path, text: change.op === 'call' ? '' : `${change.before ?? ''} → ${change.after ?? ''}` };
}

const buttons = (change, small) => {
  const act = (what) => (ev) => { ev.stopPropagation(); decide({ [what]: [change.id] }); };
  if (change.status === 'stale') return [el('small', {}, tr('Lo cambiaste después', 'You changed it since'))];
  return [el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: act('discard') }, tr('Descartar', 'Discard'), small ? null : el('kbd', { class: 'h-tecl' }, 'X')),
    el('button', { class: 'h-btn h-btn-s', type: 'button', onclick: act('keep') }, tr('Conservar', 'Keep'), small ? null : el('kbd', { class: 'h-tecl' }, 'A'))];
};

async function decide(what) {
  const before = store.changes.filter(waiting).map((c) => c.id);
  const done = await store.decide(what);
  if (done === false) return;
  const left = store.changes.filter(waiting);
  const next = left.find((c) => before.indexOf(c.id) > before.indexOf([].concat(what.keep || what.discard)[0])) || left[0];
  if (Array.isArray(what.keep || what.discard) && next && regionOf(next) !== null) store.select(next.id);
}

function row(change) {
  const w = words(change), n = regionOf(change), picked = store.current === change.id;
  return el('div', { class: 'cambio', role: 'option', tabindex: '0', 'aria-selected': String(picked), dataset: { change: change.id },
    onclick: () => store.select(change.id), onkeydown: (ev) => { if (ev.key === 'Enter' && ev.target === ev.currentTarget) store.select(change.id); },
    onpointerenter: () => n !== null && view.highlight(app.pieceFaces(n)), onpointerleave: () => view.highlight(null) },
  el('span', { class: 'par' }, n !== null ? [chip(colour(main(w.was))), chip(colour(main(w.will)))] : [w.swatch ? chip(w.swatch) : null, w.to ? chip(w.to) : null]),
  el('span', { class: 'h-crece' }, el('b', { class: 'h-corta', title: w.name }, w.name),
    el('small', { class: 'h-corta' }, n !== null ? tr(`${said(w.was)} a ${said(w.will)}`, `${said(w.was)} to ${said(w.will)}`) : w.text || (w.to ? `${w.swatch.hex} a ${w.to.hex}` : ''))),
  el('span', { class: 'dos' }, buttons(change, true)));
}

function draw() {
  const list = $('review-list'), tab = $('tab-review');
  if (!store) return;
  app.changed();
  const all = store.changes, left = all.filter(waiting), settled = store.proposals.some((p) => p.counts.kept + p.counts.discarded);
  tab.hidden = !all.length;
  tab.textContent = left.length ? tr(`Cambios ${left.length}`, `Changes ${left.length}`) : tr('Cambios', 'Changes');
  $('review-switch').hidden = !left.length;
  phone(left.length);
  if (!all.length) { if (tab.getAttribute('aria-selected') === 'true') app.tab('palette'); hideCard(); return; }
  const first = store.proposals.find((p) => p.changes?.some(waiting)) || store.proposals[0];
  // the big pieces first; the thin ones along a border, last
  const size = (c) => { const n = regionOf(c); return n === null ? 2 : app.share(n); };
  const sorted = [...left].sort((a, b) => size(b) - size(a));
  $('review-head').replaceChildren(el('b', {}, first.request || first.title), el('small', {}, [first.agent, first.summary].filter(Boolean).join(', ')),
    el('div', { class: 'dos' },
      settled ? el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => store.undo() }, tr('Deshacer', 'Undo'), el('kbd', { class: 'h-tecl' }, 'Z')) : null,
      left.length ? el('button', { class: 'h-btn h-btn-0 h-btn-s', type: 'button', onclick: () => decide({ discard: 'all' }) }, tr('Descartar todo', 'Discard all')) : null,
      left.length ? el('button', { class: 'h-btn h-btn-1 h-btn-s', type: 'button', onclick: () => decide({ keep: 'all' }) }, tr('Conservar todo', 'Keep all')) : null));
  list.replaceChildren(...(sorted.length ? sorted.map(row) : [el('p', { class: 'nota' }, tr('Todo está decidido.', 'Everything is decided.'))]));
  list.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
  placeCard();
}

// on a phone, the way to the palette leads to the changes while there are any
function phone(count) {
  const way = $('places').querySelector('[data-ve=inspector]');
  way.dataset.side = count ? 'review' : 'palette';
  way.textContent = count ? tr(`Cambios ${count}`, `Changes ${count}`) : tr('Paleta', 'Palette');
}

// ---- the note beside the piece ------------------------------------------------------------------------------------------
function hideCard() { if (card) { card.remove(); card = null; } }
function placeCard() {
  const change = store?.changes.find((c) => c.id === store.current && waiting(c));
  const n = change ? regionOf(change) : null;
  if (n === null || !showing) { hideCard(); app.spot(null); return; }
  if (!card || card.dataset.change !== change.id) {
    hideCard();
    const w = words(change);
    card = el('div', { class: 'h-suelto nota-pieza', dataset: { change: change.id } }, el('div', {}, chip(colour(main(w.was))), el('span', {}, said(w.was)), el('span', { 'aria-hidden': 'true' }, '→'), chip(colour(main(w.will))), el('b', {}, said(w.will))),
      el('div', { class: 'dos' }, el('span', { class: 'h-crece h-corta', title: w.name }, w.name), buttons(change)));
    view.host.append(card);
    app.spot(n);
    view.face(app.pieceFaces(n));
  }
  moveCard();
}
function moveCard() {
  if (!card || !store) return;
  const change = store.changes.find((c) => c.id === card.dataset.change), n = change ? regionOf(change) : null;
  if (n === null) return hideCard();
  const at = view.screen(view.centre(app.pieceFaces(n))), w = view.host.clientWidth, h = view.host.clientHeight, cw = card.offsetWidth, ch = card.offsetHeight;
  const right = at.x < w / 2 ? at.x - cw - 46 : at.x + 46;
  card.style.transform = `translate(${Math.round(Math.min(Math.max(right, 12), w - cw - 12))}px, ${Math.round(Math.min(Math.max(at.y - ch / 2, 52), h - ch - 64))}px)`;
}

// ---- loading ------------------------------------------------------------------------------------------------------------
async function readBranch() {
  const pid = app.project()?.id, mine = ++asked;
  if (!pid || !store?.changes.some(waiting)) { branch = null; app.repaint(); return; }
  try {
    const [about, labels] = await Promise.all([fetch(`/api/projects/${pid}/branch`).then((r) => r.json()), fetch(`/api/projects/${pid}/faces/branch.bin`).then((r) => r.arrayBuffer())]);
    if (mine !== asked || app.project()?.id !== pid) return;
    branch = { palette: about.palette, labels: new Uint8Array(labels) };
  } catch { branch = null; }
  app.repaint();
  draw();
}

export function openReview(project) {
  if (project && uri === project.uri && store) return;
  stop?.(); stop = null; store = null; branch = null; hideCard();
  uri = project?.uri || '';
  $('tab-review').hidden = true; $('review-switch').hidden = true;
  phone(0);
  if (!uri || !window.hoardProposals) return;
  store = window.hoardProposals.store(uri);
  let stamp = '', first = true;
  stop = store.subscribe(() => {
    if (store.changes.some(waiting) && first) { first = false; app.tab('review'); }
    const now = store.changes.map((c) => `${c.id}${c.status}`).join();
    if (now !== stamp) { stamp = now; readBranch(); }
    draw();
  });
}

export function initReview(hooks) {
  app = hooks;
  view.host.addEventListener('view', moveCard);
  $('review-switch').addEventListener('click', (ev) => {
    const button = ev.target.closest('button');
    if (!button) return;
    showing = button.dataset.show === 'proposal';
    for (const b of $('review-switch').children) b.setAttribute('aria-pressed', String((b.dataset.show === 'proposal') === showing));
    placeCard();
    app.repaint();
  });
  document.addEventListener('hoard-proposal-applied', () => app.refresh());
  document.addEventListener('hoard-proposal-select', () => { if (store) { if (!showing) $('review-switch').querySelector('[data-show=proposal]').click(); draw(); } });
  if (!window.hoardProposals) document.querySelector('script[src="/api/family/proposals.js"]')?.addEventListener('load', () => app.project() && openReview(app.project()));
  document.documentElement.lang = lang;
}

/** A click on the figure while there is something to decide picks that piece's change. */
export function pickPiece(n) {
  const change = store?.changes.find((c) => waiting(c) && regionOf(c) === n);
  if (!change) return false;
  store.select(change.id);
  app.tab('review');
  return true;
}
