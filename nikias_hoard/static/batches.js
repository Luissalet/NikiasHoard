// Colouring a collection: the queue in the sidebar and the review of its figures, one card each.
import { tr } from '/i18n.js';
import { $, el, api, fail, toast, modal, confirmBox, nf, store } from '/ui.js';

const call = (name, args = {}) => api('/api/ui/call', { method: 'POST', body: { name, arguments: args } });
const states = {
  queued: tr('En cola', 'Queued'), running: tr('Coloreando', 'Colouring'), done: tr('Lista', 'Ready'),
  error: tr('Error', 'Error'), cancelled: tr('Parada', 'Stopped'),
};
const filters = [['review', tr('Por revisar', 'To review')], ['accepted', tr('Aceptadas', 'Accepted')], ['rejected', tr('Descartadas', 'Rejected')],
  ['pending', tr('En marcha', 'In progress')], ['failed', tr('Con error', 'Failed')], ['all', tr('Todas', 'All')]];
let app, timer, current = null, filter = 'review', dialog = null;

const busy = (batch) => batch.counts.queued + batch.counts.running > 0 || ['queued', 'running'].includes(batch.export?.state);
const kindOf = (item) => item.state === 'done' ? (item.review || 'review') : item.state === 'queued' || item.state === 'running' ? 'pending' : 'failed';

function summary(batch) {
  const c = batch.counts, parts = [tr(`${c.done} de ${c.total} coloreadas`, `${c.done} of ${c.total} coloured`)];
  if (c.to_review) parts.push(tr(`${c.to_review} por revisar`, `${c.to_review} to review`));
  if (c.accepted) parts.push(tr(`${c.accepted} aceptadas`, `${c.accepted} accepted`));
  if (c.error + c.cancelled) parts.push(tr(`${c.error + c.cancelled} sin terminar`, `${c.error + c.cancelled} unfinished`));
  if (batch.export) {
    const e = batch.export;
    parts.push(['queued', 'running'].includes(e.state) ? tr(`exportando ${Math.round((e.progress || 0) * 100)} %`, `exporting ${Math.round((e.progress || 0) * 100)}%`)
      : e.state === 'done' ? tr(`${e.figures} exportadas`, `${e.figures} exported`) : e.error || states.cancelled);
  }
  return parts.join(' · ');
}

async function act(name, args) {
  try { show(await call(name, { batch_id: current.id, ...args })); return true; } catch (err) { fail(err); return false; }
}

function show(batch) {
  clearTimeout(timer);
  current = batch;
  $('batch-results').hidden = false;
  $('batch-name').textContent = batch.name;
  $('batch-progress').textContent = summary(batch);
  $('batch-fill').style.width = `${Math.round(100 * (batch.counts.total - batch.counts.queued - batch.counts.running) / Math.max(batch.counts.total, 1))}%`;
  $('batch-stop').hidden = !batch.counts.queued && !batch.counts.running;
  $('batch-again').hidden = !(batch.counts.error + batch.counts.cancelled);
  $('batch-items').replaceChildren(...batch.items.filter((i) => ['running', 'error'].includes(i.state)).slice(0, 6).map((item) => el('div', { class: 'batch-item' },
    el('span', {}, item.name || tr('Figura no disponible', 'Figure unavailable')),
    el('small', {}, states[item.state], item.state === 'running' ? ` · ${item.job.stage} ${Math.round(item.job.progress * 100)} %` : ''),
    item.error ? el('small', { class: 'hint' }, item.error) : null)));
  if (dialog) drawReview();
  if (busy(batch)) timer = setTimeout(() => refresh(batch.id), dialog ? 2500 : 4000);
}

async function refresh(id) {
  try {
    const batch = await call('batch_status', { batch_id: id });
    if (store('batch') === id) show(batch);
  } catch (err) {
    if (err.status === 404) { store('batch', null); $('batch-results').hidden = true; }
    else timer = setTimeout(() => refresh(id), 8000);
  }
}

async function repeat(item) {
  const wish = el('textarea', { class: 'input', rows: '3', maxlength: '500', placeholder: tr('«botas rojas», «el martillo amarillo»…', '"red boots", "yellow hammer"…') }, item.wish || '');
  const colors = el('input', { type: 'number', class: 'input', min: '2', max: '16', value: String(item.colors || '') });
  const r = await modal({ title: tr('Repetir el coloreado', 'Colour it again'), body: [
    el('p', { text: item.name }),
    el('label', { class: 'field wide' }, el('span', { text: tr('Qué tiene que cambiar', 'What should change') }), wish),
    el('label', { class: 'field' }, el('span', { text: tr('Colores (vacío: los del lote)', 'Colours (empty: as the batch)') }), colors),
    el('p', { class: 'hint', text: tr('El coloreado de ahora se guarda como una versión del proyecto.', 'The present colouring is kept as a version of the project.') })],
  buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Repetir', 'Repeat'), value: 'ok', kind: 'primary' }] });
  if (r) await act('batch_retry', { figure_id: item.figure_id, wish: wish.value.trim(), colors: Number(colors.value) || 0 });
}

function card(item) {
  const kind = kindOf(item), verdict = (value) => act('batch_review', { figure_id: item.figure_id, verdict: item.review === value ? '' : value });
  const open = () => { dialog.close(); app.openProject(item.project_id); };
  return el('article', { class: `review-card ${kind}`, dataset: { figure: item.figure_id, hoardThing: 'hoard://nikias/figure/' + item.figure_id, hoardType: 'mesh', hoardTitle: item.name } },
    item.state === 'done' ? el('button', { class: 'review-picture', type: 'button', onclick: open, title: tr('Abrir en el estudio', 'Open in the studio') },
      el('img', { loading: 'lazy', alt: tr(`${item.name} por los cuatro lados`, `${item.name} from its four sides`), src: `/api/projects/${item.project_id}/review.jpg?v=${item.attempts}.${Math.round(item.finished || 0)}` }))
      : el('div', { class: 'review-picture empty' }, states[item.state], item.state === 'running' ? ` ${Math.round(item.job.progress * 100)} %` : ''),
    el('h3', {}, item.name || tr('Figura no disponible', 'Figure unavailable')),
    el('small', {}, [item.group, item.wish ? `«${item.wish}»` : '', item.exported ? tr(`exportada · ${item.exported.files} archivos`, `exported · ${item.exported.files} files`) : ''].filter(Boolean).join(' · ')),
    item.error ? el('p', { class: 'hint' }, item.error) : null,
    el('div', { class: 'row' },
      item.state === 'done' ? [
        el('button', { class: `btn small${item.review === 'accepted' ? ' primary' : ''}`, type: 'button', 'aria-pressed': String(item.review === 'accepted'), onclick: () => verdict('accepted') }, tr('Aceptar', 'Accept')),
        el('button', { class: 'btn small', type: 'button', onclick: open }, tr('Corregir a mano', 'Correct by hand')),
        el('button', { class: 'btn small', type: 'button', 'aria-pressed': String(item.review === 'rejected'), onclick: () => verdict('rejected') }, tr('Descartar', 'Reject'))] : null,
      !['queued', 'running'].includes(item.state) ? el('button', { class: 'btn small', type: 'button', onclick: () => repeat(item) }, item.state === 'done' ? tr('Repetir…', 'Repeat…') : tr('Reintentar…', 'Retry…')) : null));
}

function drawReview() {
  const batch = current, counts = { all: batch.items.length };
  for (const i of batch.items) counts[kindOf(i)] = (counts[kindOf(i)] || 0) + 1;
  const focus = document.activeElement?.closest?.('.review-card')?.dataset.figure;
  dialog.querySelector('.review-title').textContent = batch.name;
  dialog.querySelector('.review-progress').textContent = summary(batch);
  dialog.querySelector('.review-filters').replaceChildren(...filters.filter(([k]) => k === 'all' || k === filter || counts[k]).map(([k, label]) => el('button', {
    class: k === filter ? 'active' : '', type: 'button', 'aria-pressed': String(k === filter), onclick: () => { filter = k; drawReview(); } }, `${label} ${nf.format(counts[k] || 0)}`)));
  const items = batch.items.filter((i) => filter === 'all' || kindOf(i) === filter);
  dialog.querySelector('.review-grid').replaceChildren(...(items.length ? items.slice(0, 120).map(card) : [el('p', { class: 'hint' }, tr('No hay figuras en este apartado.', 'No figures here.'))]));
  const accepted = batch.items.filter((i) => i.review === 'accepted' && !i.exported).length;
  const button = dialog.querySelector('.review-export');
  button.disabled = !accepted || ['queued', 'running'].includes(batch.export?.state);
  button.textContent = accepted ? tr(`Exportar ${accepted} aceptadas`, `Export ${accepted} accepted`) : tr('Exportar aceptadas', 'Export accepted');
  if (focus) dialog.querySelector(`[data-figure="${focus}"] .btn`)?.focus();
}

function openReview() {
  filter = current.counts.to_review ? 'review' : 'all';
  dialog = el('dialog', { class: 'dialog review', 'aria-label': tr('Revisión del lote', 'Batch review') },
    el('header', { class: 'review-head' }, el('h2', { class: 'review-title' }), el('span', { class: 'review-progress hint', role: 'status' }), el('span', { class: 'spacer' }),
      el('button', { class: 'btn small review-accept', type: 'button', onclick: async () => {
        for (const item of current.items.filter((i) => kindOf(i) === 'review')) if (!await act('batch_review', { figure_id: item.figure_id, verdict: 'accepted' })) return;
      } }, tr('Aceptar todas', 'Accept all')),
      el('button', { class: 'btn small primary review-export', type: 'button', onclick: () => act('batch_export', {}) }),
      el('button', { class: 'btn small', type: 'button', onclick: () => dialog.close() }, tr('Cerrar', 'Close'))),
    el('div', { class: 'seg review-filters', role: 'group', 'aria-label': tr('Qué figuras se ven', 'Which figures are shown') }),
    el('div', { class: 'review-grid' }));
  const mine = dialog;
  mine.addEventListener('close', () => { mine.remove(); dialog = null; });
  document.body.append(mine);
  mine.showModal();
  drawReview();
}

async function start(button, args) {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = tr('Preparando lote…', 'Preparing batch…');
  try {
    const batch = await call('batch_start', { ...args, colors: Number($('batch-colors').value) || 0, wish: $('batch-wish').value.trim() });
    store('batch', batch.id);
    app.selection.clear();
    if (!$('batch-toolbar').hidden) $('batch-select').click();
    show(batch);
    if (batch.skipped) toast(tr(`${batch.skipped} figuras ya tenían color y se dejan como están.`, `${batch.skipped} figures already had colours and were left alone.`), '', 6000);
  } catch (err) { fail(err); } finally { button.textContent = label; button.disabled = button.id === 'batch-start' && !app.selection.size; }
}

export function initBatches(hooks) {
  app = hooks;
  $('batch-start').addEventListener('click', (ev) => start(ev.currentTarget, { figure_ids: [...app.selection] }));
  $('batch-group').addEventListener('click', async (ev) => {
    const button = ev.currentTarget, lib = app.library(), where = app.group() || $('lib-search').value.trim();
    if (!where) { toast(tr('Elige una colección o busca un texto para colorear todas sus figuras.', 'Choose a collection or type a search to colour all its figures.')); return; }
    if (!await confirmBox(tr('Colorear la colección', 'Colour the collection'), tr(`Se pondrán en cola las ${nf.format(lib?.count || 0)} figuras de «${where}» que aún no tienen color. Puedes cerrar la página: la cola sigue.`,
      `The ${nf.format(lib?.count || 0)} figures of “${where}” that have no colours yet will be queued. You can close the page: the queue goes on.`), tr('Poner en cola', 'Queue them'))) return;
    start(button, { group: app.group(), query: $('lib-search').value.trim() });
  });
  $('batch-review').addEventListener('click', () => current && openReview());
  $('batch-stop').addEventListener('click', () => act('batch_cancel', {}));
  $('batch-again').addEventListener('click', () => act('batch_retry', {}));
  $('batch-close').addEventListener('click', () => { clearTimeout(timer); store('batch', null); $('batch-results').hidden = true; });
  $('batch-open').addEventListener('click', async () => {
    try {
      const { batches } = await call('batch_list');
      if (!batches.length) { toast(tr('Todavía no hay lotes.', 'There are no batches yet.')); return; }
      const pick = el('select', { class: 'input' }, batches.map((b) => el('option', { value: b.id }, `${b.name} · ${summary(b)}`)));
      const r = await modal({ title: tr('Lotes', 'Batches'), body: el('label', { class: 'field wide' }, el('span', { text: tr('Lote', 'Batch') }), pick),
        buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Olvidar', 'Forget'), value: 'forget' }, { label: tr('Abrir', 'Open'), value: 'ok', kind: 'primary' }] });
      if (!r) return;
      if (r.value === 'forget') { await call('batch_delete', { batch_id: pick.value }); if (store('batch') === pick.value) $('batch-close').click(); return; }
      store('batch', pick.value);
      show(await call('batch_status', { batch_id: pick.value }));
      openReview();
    } catch (err) { fail(err); }
  });
}

export async function resumeBatch(status) {
  const id = store('batch') || status?.batches?.[0]?.id;
  if (!id) return;
  store('batch', id);
  await refresh(id);
}
