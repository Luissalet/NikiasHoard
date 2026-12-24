// What an agent (or a careful colouring) proposed for the open figure and nobody has decided yet: a card beside the
// palette with each piece, the colour it has and the one it would take, and the figure painted either way.
import { tr } from '/i18n.js';
import { $, el, fail } from '/ui.js';

let app, store = null, stop = null, uri = '', ahead = null, showing = true, asked = 0;
const waiting = (c) => c.status === 'pending' || c.status === 'stale';
const regionOf = (c) => { const m = /^regions\/[^/]*-(\d+)\/paint$/.exec(c.path || ''); return m ? Number(m[1]) : null; };
const main = (value) => (value && typeof value === 'object' ? value.main : value) || '';

/** The colours the view shows instead of the current ones, or null. */
export const proposed = () => (ahead && showing && store?.changes.some(waiting) ? ahead : null);

const colour = (id) => [...(app.project()?.palette || []), ...(ahead?.palette || [])].find((c) => c.id === id) || null;
const said = (value) => {
  const c = colour(main(value)), name = c ? c.name || c.hex : tr('sin pintar', 'unpainted');
  return value && typeof value === 'object' ? tr(`${name} y otros`, `${name} and others`) : name;
};
const chip = (c) => { const i = el('i', { class: 'change-chip', title: c ? c.name || c.hex : tr('sin pintar', 'unpainted') }); if (c?.hex) i.style.background = c.hex; return i; };

function words(change) {
  const n = regionOf(change);
  if (n !== null) return { name: change.reason || app.pieceName(n), chips: [colour(main(change.before)), colour(main(change.after))],
    text: `${said(change.before)} → ${said(change.after)}` };
  if (change.path.startsWith('palette/') && change.op === 'insert') return { name: tr('Color nuevo', 'New colour'), chips: [change.after], text: change.after.name || change.after.hex };
  if (change.path.startsWith('palette/') && change.op === 'delete') return { name: tr('Quitar el color', 'Remove the colour'), chips: [change.before], text: change.before.name || change.before.hex };
  if (/^palette\/.*\/hex$/.test(change.path)) return { name: change.label, chips: [{ hex: change.before }, { hex: change.after }], text: `${change.before} → ${change.after}` };
  if (change.path === 'base') return { name: tr('Color de la pieza', 'Colour of the piece'), chips: [colour(change.before), colour(change.after)], text: `${said(change.before)} → ${said(change.after)}` };
  if (change.path === 'height_mm') { const tall = (v) => (v ? `${v} mm` : tr('sin fijar', 'not set'));
    return { name: tr('Altura impresa', 'Printed height'), chips: [], text: `${tall(change.before)} → ${tall(change.after)}` }; }
  if (change.path === 'name') return { name: tr('Nombre', 'Name'), chips: [], text: `${change.before ?? ''} → ${change.after ?? ''}` };
  return { name: change.label || change.path, chips: [], text: change.op === 'call' ? '' : `${change.before ?? ''} → ${change.after ?? ''}` };
}

async function decide(what) {
  try { await store.decide(what); } catch (err) { fail(err); }
}

function row(change) {
  const w = words(change), n = regionOf(change);
  const act = (what) => (event) => { event.stopPropagation(); decide({ [what]: [change.id] }); };
  return el('div', { class: 'change-row' + (store.current === change.id ? ' active' : ''), dataset: { change: change.id },
    onclick: () => store.select(change.id), onpointerenter: () => n !== null && app.light(n), onpointerleave: () => app.light(null) },
  el('span', { class: 'change-chips' }, w.chips.map(chip)),
  el('span', { class: 'change-what' }, el('b', { title: w.name }, w.name), el('small', {}, w.text)),
  el('span', { class: 'change-do' }, change.status === 'stale' ? el('small', {}, tr('Lo cambiaste después', 'You changed it since'))
    : [el('button', { type: 'button', class: 'btn small', onclick: act('keep') }, tr('Conservar', 'Keep')),
      el('button', { type: 'button', class: 'btn small', onclick: act('discard') }, tr('Descartar', 'Discard'))]));
}

function draw() {
  const card = $('review-card');
  const all = store?.changes || [], left = all.filter(waiting);
  const settled = !!store?.proposals.some((p) => p.counts.kept + p.counts.discarded);
  card.hidden = !all.length;
  if (!all.length) return;
  const about = store.proposals.find((p) => p.changes?.some(waiting)) || store.proposals[0];
  const size = (c) => { const n = regionOf(c); return n === null ? 2 : app.share(n); };   // the big pieces first
  card.replaceChildren(...[
    el('h2', {}, tr('Cambios propuestos', 'Proposed changes'), el('small', {}, left.length ? String(left.length) : '')),
    el('p', { class: 'hint change-asked' }, [about.request || about.title, about.summary].filter(Boolean).join(' · ')),
    left.length ? el('div', { class: 'seg', role: 'group', 'aria-label': tr('Color que se ve', 'Colours shown') },
      [['now', tr('Ahora', 'Now')], ['proposal', tr('Propuesta', 'Proposed')]].map(([key, label]) => el('button', { type: 'button',
        class: (key === 'proposal') === showing ? 'active' : '', 'aria-pressed': String((key === 'proposal') === showing),
        onclick: () => { showing = key === 'proposal'; draw(); app.repaint(); } }, label))) : null,
    el('div', { class: 'swatches' }, left.length ? [...left].sort((a, b) => size(b) - size(a)).map(row)
      : el('p', { class: 'hint' }, tr('Todo está decidido.', 'Everything is decided.'))),
    el('div', { class: 'palbar' },
      settled ? el('button', { type: 'button', class: 'btn small', onclick: () => Promise.resolve(store.undo()).catch(fail) }, tr('Deshacer', 'Undo')) : null,
      left.length ? el('button', { type: 'button', class: 'btn small', onclick: () => decide({ discard: 'all' }) }, tr('Descartar todo', 'Discard all')) : null,
      left.length ? el('button', { type: 'button', class: 'btn small primary', onclick: () => decide({ keep: 'all' }) }, tr('Conservar todo', 'Keep all')) : null)].filter(Boolean));
}

async function read() {
  const pid = app.project()?.id, mine = ++asked;
  if (!pid || !store?.changes.some(waiting)) { ahead = null; app.repaint(); return; }
  try {
    const [about, labels] = await Promise.all([fetch(`/api/projects/${pid}/branch`).then((r) => r.json()),
      fetch(`/api/projects/${pid}/faces/branch.bin`).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(String(r.status)))))]);
    if (mine !== asked || app.project()?.id !== pid) return;
    ahead = { palette: about.palette, labels: new Uint8Array(labels) };
  } catch { ahead = null; }
  app.repaint();
  draw();
}

/** Follow the proposals of this project (null: none open). */
export function openReview(project) {
  if (project && project.uri === uri && store) return;
  stop?.(); stop = null; store = null; ahead = null; showing = true;
  uri = project?.uri || '';
  $('review-card').hidden = true;
  if (!uri || !window.hoardProposals) return;
  store = window.hoardProposals.store(uri);
  let stamp = '';
  stop = store.subscribe(() => {
    const now = store.changes.map((c) => `${c.id}${c.status}`).join();
    if (now !== stamp) { stamp = now; read(); }
    draw();
  });
}

/** Ask again now: a colouring job has just left its proposal. */
export const refreshReview = () => store?.refresh();

/** A click on the figure while the proposal is shown picks that piece's change instead of painting it. */
export function pickPiece(n) {
  const change = store?.changes.find((c) => waiting(c) && regionOf(c) === n);
  if (!change) return;
  store.select(change.id);
  draw();
  $('review-card').querySelector(`[data-change="${change.id}"]`)?.scrollIntoView({ block: 'nearest' });
}

export function initReview(hooks) {
  app = hooks;
  document.addEventListener('hoard-proposal-applied', () => app.refresh());
}
