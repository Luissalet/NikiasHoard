// Nikias's Hoard studio: library, the 3-D view with one colour per face, palette, references and exports.
import { enhance } from '/api/family/uri-links.js';
import { lang, tr, translateStatic } from '/i18n.js';
import { initBatches, resumeBatch } from '/batches.js';
import { materialReport } from '/materials.js';
import { $, el, api, toast, fail, modal, askText, confirmBox, nf, store, isTyping, fmtDate, menu, ApiError } from '/ui.js';
import { view, lin } from '/view3d.js';
import { initReview, openReview, pickPiece, proposed, reviewing } from '/review.js';

translateStatic();
const UNSET = 255;
const state = { library: null, project: null, settings: null, status: null, what: 'color', tool: 'orbit', color: 0, job: null,
  labels: null, regions: null, group: store('group') || '' };

const call = (name, args = {}) => api('/api/ui/call', { method: 'POST', body: { name, arguments: args } });
const LINES = { x: 'M4.5 4.5l7 7M11.5 4.5l-7 7', more: 'M3.5 8h.1M8 8h.1M12.5 8h.1' };
const icon = (name) => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.setAttribute('viewBox', '0 0 16 16'); svg.setAttribute('class', 'h-ic'); svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', LINES[name]);
  if (name === 'more') path.setAttribute('stroke-width', '2.2');
  svg.append(path);
  return svg;
};
const thingMeta = el('meta', { name: 'hoard-thing', content: '' });
document.head.append(thingMeta);
const hexRgb = (hex) => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];

// ------------------------------------------------------------------ colours in the view
function regionTable(count) {
  const t = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const h = (i * 0.61803398875) % 1, s = [0.85, 0.6, 0.95][i % 3], v = [0.95, 0.8, 0.65][Math.floor(i / 3) % 3];
    const k = Math.floor(h * 6) % 6, f = h * 6 - Math.floor(h * 6), p = v * (1 - s), q = v * (1 - f * s), u = v * (1 - (1 - f) * s);
    const rgb = [[v, u, p], [q, v, p], [p, v, u], [p, q, v], [u, p, v], [v, p, q]][k];
    t[3 * i] = lin(rgb[0] * 255); t[3 * i + 1] = lin(rgb[1] * 255); t[3 * i + 2] = lin(rgb[2] * 255);
  }
  return t;
}

function repaint() {
  const p = state.project;
  if (!p) return;
  const light = document.documentElement.dataset.theme === 'light';
  const clay = [lin(206), lin(198), lin(187)], unset = light ? [lin(176), lin(174), lin(170)] : [lin(120), lin(118), lin(115)];
  if (state.what === 'clay') { view.paint(null, new Float32Array(0), clay); return; }
  if (state.what === 'regions') { view.paint(state.regions, regionTable(p.regions || 1), clay); return; }
  const original = state.what === 'original', ahead = original ? null : proposed();
  const colors = original ? (p.original_palette || []) : (ahead || p).palette;
  const t = new Float32Array(colors.length * 3);
  colors.forEach((c, k) => {
    const rgb = hexRgb(c.hex);
    t[3 * k] = lin(rgb[0]); t[3 * k + 1] = lin(rgb[1]); t[3 * k + 2] = lin(rgb[2]);
  });
  view.paint(original ? state.originalLabels : ahead ? ahead.labels : state.labels, t, unset);
}

async function binary(url) {
  const response = await fetch(url);
  if (!response.ok) throw new ApiError(tr('No se pudo cargar la malla.', 'The mesh could not be loaded.'), '', '', response.status);
  return response.arrayBuffer();
}

async function projectFaces(pid, which = 'both') {
  const base = '/api/projects/' + pid + '/faces/';
  const [labels, regions] = await Promise.all([
    which === 'regions' ? null : binary(base + 'labels.bin'),
    which === 'labels' ? null : binary(base + 'regions.bin'),
  ]);
  return { labels, regions };
}

function applyFaces({ labels, regions }) {
  if (labels) state.labels = new Uint8Array(labels);
  if (regions) state.regions = new Uint16Array(regions);
}

async function loadFaces(which = 'both') {
  const pid = state.project.id;
  const faces = await projectFaces(pid, which);
  if (state.project?.id !== pid) return;
  applyFaces(faces);
  repaint();
}

// ------------------------------------------------------------------ library
let libraryRequest = 0;
const batchSelection = new Set();
$('batch-select').addEventListener('click', () => {
  const toolbar = $('batch-toolbar');
  toolbar.hidden = !toolbar.hidden;
  $('batch-select').setAttribute('aria-pressed', String(!toolbar.hidden));
  if (!toolbar.hidden) selectTab('library');
  if (toolbar.hidden) batchSelection.clear();
  $('batch-start').disabled = !batchSelection.size;
  if (state.library) drawLibrary();
});
async function loadLibrary(refresh = false) {
  const request = ++libraryRequest;
  const status = $('library-status');
  const list = $('lib-list');
  status.textContent = tr('Cargando biblioteca…', 'Loading library…');
  status.hidden = false;
  list.setAttribute('aria-busy', 'true');
  $('library-retry').hidden = true;
  try {
    const library = await call('library_scan', { refresh, limit: 500, query: $('lib-search').value.trim(), group: state.group });
    if (request !== libraryRequest) return;
    state.library = library;
    drawLibrary();
    status.hidden = true;
  } catch {
    if (request !== libraryRequest) return;
    status.textContent = tr('No se pudo cargar la biblioteca.', 'The library could not be loaded.');
    $('library-retry').hidden = false;
  } finally {
    if (request === libraryRequest) list.setAttribute('aria-busy', 'false');
  }
}
$('library-retry').addEventListener('click', () => loadLibrary(true));

function drawLibrary(focusEntry = null) {
  const lib = state.library, list = $('lib-list'), groups = $('lib-group');
  const names = Object.keys(lib.groups).sort((a, b) => a.localeCompare(b, lang));
  const tops = [...new Set(names.flatMap((g) => { const parts = g.split('/'); return parts.map((_, i) => parts.slice(0, i + 1).join('/')); }))].sort((a, b) => a.localeCompare(b, lang));
  groups.replaceChildren(el('option', { value: '' }, tr('Todas las colecciones', 'All collections') + ' (' + nf.format(Object.values(lib.groups).reduce((a, b) => a + b, 0)) + ')'),
    ...tops.map((g) => el('option', { value: g, selected: g === state.group }, `${'  '.repeat(g.split('/').length - 1)}${g.split('/').pop()}`)));
  list.replaceChildren();
  if (!lib.dirs.length && !focusEntry) {
    list.append(el('div', { class: 'h-vacio' }, el('b', {}, tr('Sin carpetas de figuras', 'No folders with figures')),
      el('button', { type: 'button', class: 'h-btn', onclick: () => openSettings().catch(fail) }, tr('Añadir carpeta', 'Add folder'))));
    return;
  }
  for (const m of lib.missing) list.append(el('p', { class: 'nota' }, tr(`No encuentro la carpeta ${m}.`, `The folder ${m} is not there.`)));
  if (!lib.entries.length) list.append(el('p', { class: 'nota' }, tr('Ninguna figura con esas palabras.', 'No figure with those words.')));
  let group = null;
  const entries = focusEntry && !lib.entries.some((e) => e.uri === focusEntry.uri) ? [focusEntry, ...lib.entries] : lib.entries;
  for (const e of entries) {
    const id = e.uri.split('/').pop();
    if (e.group !== group) { group = e.group; list.append(el('div', { class: 'grupo' }, group.replaceAll('/', ', '))); }
    const extra = [e.variants.length ? tr(`${e.variants.length} variante${e.variants.length > 1 ? 's' : ''}`, `${e.variants.length} variant${e.variants.length > 1 ? 's' : ''}`) : '',
      e.parts.length ? tr(`${e.parts.length} pieza${e.parts.length > 1 ? 's' : ''} suelta${e.parts.length > 1 ? 's' : ''}`, `${e.parts.length} loose part${e.parts.length > 1 ? 's' : ''}`) : ''].filter(Boolean).join(', ');
    const item = el('button', { class: 'h-fila', type: 'button', title: e.path, 'aria-current': String(!!state.project && state.project.source.path === e.path),
      dataset: { figure: id, path: e.path, hoardThing: e.project_id ? 'hoard://nikias/project/' + e.project_id : e.uri, hoardType: 'mesh', hoardTitle: e.name }, onclick: () => openEntry(e) },
      mini(e.project_id ? `/api/projects/${e.project_id}/thumb.png?v=${Math.round(projectStamp(e.project_id))}` : e.photo ? `/api/library/photo?name=${encodeURIComponent(e.name)}` : `/api/library/thumb.png?id=${id}`),
      el('span', { class: 'nombre' }, el('span', {}, e.name), extra ? el('small', {}, extra) : null),
      e.project_id ? strip(e.project_id) : null);
    if ($('batch-toolbar').hidden) list.append(item);
    else list.append(el('div', { class: 'fila-doble' },
      el('input', { type: 'checkbox', class: 'h-cas', checked: batchSelection.has(id), 'aria-label': e.name,
        onchange: (event) => {
          if (event.target.checked) batchSelection.add(id);
          else batchSelection.delete(id);
          $('batch-start').disabled = !batchSelection.size;
        } }), item));
  }
  if (lib.count > lib.entries.length) list.append(el('p', { class: 'nota' }, tr(`${lib.entries.length} de ${nf.format(lib.count)}. Busca para ver las demás.`, `${lib.entries.length} of ${nf.format(lib.count)}. Search to see the rest.`)));
}

const mini = (src) => el('img', { class: 'mini', loading: 'lazy', decoding: 'async', alt: '', src, onerror: (ev) => { ev.target.style.visibility = 'hidden'; } });
// with nothing open, what was being coloured is on the table to go on with it
function drawShelf() {
  const rows = (projectsLoaded || []).slice(0, 12);
  $('shelf').replaceChildren(...rows.map((p) => el('button', { class: 'h-cosa', type: 'button', dataset: { hoardThing: 'hoard://nikias/project/' + p.id, hoardType: 'mesh', hoardTitle: p.name }, onclick: () => openProject(p.id) },
    el('img', { alt: '', decoding: 'async', src: `/api/projects/${p.id}/thumb.png?v=${Math.round(p.updated || 0)}` }), el('b', {}, p.name), el('small', {}, strip(p.id) || tr('Sin colorear', 'Unpainted')))));
  $('shelf').hidden = !rows.length;
  $('empty-title').hidden = !!rows.length;
}

// the palette of a project as a strip, and when it last changed: from the list of projects
const projectOf = (id) => projectsLoaded?.find((p) => p.id === id);
const projectStamp = (id) => projectOf(id)?.updated || 0;
function strip(id) {
  const colours = projectOf(id)?.palette || [];
  return colours.length ? el('span', { class: 'tira', 'data-look': 'data', 'aria-hidden': 'true' }, colours.slice(0, 8).map((hex) => el('i', { style: `background:${hex}` }))) : null;
}

async function openEntry(e) {
  if (e.project_id) return openProject(e.project_id);
  await openProject(null, { entry: e });
  loadProjects();
}

let projectListRequest = 0;
let projectsLoaded = null;

function drawProjects() {
  if (!projectsLoaded) return;
  const normal = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase(lang);
  const words = normal($('project-search').value).trim().split(/\s+/).filter(Boolean);
  const rows = projectsLoaded.filter((project) => {
    const searchable = normal([project.name, project.group].filter(Boolean).join(' '));
    return words.every((word) => searchable.includes(word));
  });
  const list = $('project-list');
  if (!rows.length) {
    list.replaceChildren(el('p', { class: 'nota' }, words.length ? tr('Ningún proyecto con esas palabras.', 'No project with those words.')
      : tr('Todavía no has abierto ninguna figura.', 'You have not opened a figure yet.')));
    return;
  }
  list.replaceChildren(...rows.map((p) => {
    const caption = [(p.group || '').replaceAll('/', ', '), p.palette.length ? '' : tr('sin colorear', 'unpainted'),
      p.variant ? tr('variante', 'variant') : p.received ? tr('recibida', 'received') : ''].filter(Boolean).join(', ');
    return el('div', { dataset: { project: p.id }, class: 'fila-doble' },
      el('button', { class: 'h-fila', type: 'button', 'aria-current': String(state.project?.id === p.id), dataset: { hoardThing: 'hoard://nikias/project/' + p.id, hoardType: 'mesh', hoardTitle: p.name },
        onclick: () => openProject(p.id, { focusStudio: true }) },
        mini(`/api/projects/${p.id}/thumb.png?v=${Math.round(p.updated || 0)}`),
        el('span', { class: 'nombre' }, el('span', { title: p.name }, p.name), caption ? el('small', {}, caption) : null),
        strip(p.id)),
      el('button', { class: 'h-btn h-btn-0 h-btn-i', type: 'button', title: tr('Eliminar el proyecto', 'Delete project'), 'aria-label': tr('Eliminar ', 'Delete ') + p.name,
        onclick: () => removeProject(p) }, icon('x')));
  }));
}

async function loadProjects() {
  const request = ++projectListRequest;
  const status = $('projects-status');
  status.hidden = false;
  status.textContent = tr('Cargando proyectos…', 'Loading projects…');
  $('projects-retry').hidden = true;
  try {
    const { projects } = await call('project_list');
    if (request !== projectListRequest) return;
    projectsLoaded = projects;
    status.hidden = true;
    drawProjects();
    drawShelf();
    if (state.library) drawLibrary();
  } catch {
    if (request !== projectListRequest) return;
    status.textContent = tr('No se pudieron cargar los proyectos.', 'Projects could not be loaded.');
    $('projects-retry').hidden = false;
  }
}
$('projects-retry').addEventListener('click', loadProjects);
$('project-search').addEventListener('input', drawProjects);

async function removeProject(p) {
  if (!await confirmBox(tr(`¿Eliminar «${p.name}»?`, `Delete “${p.name}”?`), tr('Se elimina su coloreado. El archivo de la figura y lo exportado se quedan.', 'Its colouring is deleted. The figure file and the exports stay.'), tr('Eliminar', 'Delete'), true)) return;
  try {
    await call('project_delete', { project_id: p.id });
    if (state.project?.id === p.id) {
      clearProject();
      setRoute(null);
      store('last', null);
    }
    loadProjects(); loadLibrary();
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ family addresses
const projectRoute = /^#\/project\/([A-Za-z0-9]{1,64})(?:\/(reference|export|part)(?:\/([A-Za-z0-9]{1,64}))?)?$/;
const figureRoute = /^#\/figure\/([a-f0-9]{24})$/;
let openRequest = 0;
let arrived;
let arrivalTimer;
let referenceDialog;

function setRoute(id, target = '') {
  const hash = id ? '#/project/' + id + target : '';
  if (location.hash !== hash) history.replaceState(null, '', hash || location.pathname + location.search);
}

function scrollToItem(node) {
  node.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
  node.focus({ preventScroll: true });
}

function markArrival(node, title) {
  clearTimeout(arrivalTimer);
  if (arrived) arrived.removeAttribute('data-hoard-arrived');
  arrived = node;
  node.setAttribute('data-hoard-arrived', '');
  scrollToItem(node);
  $('arrival-status').textContent = tr('Abierto desde la familia: ', 'Opened from the family: ') + title;
  arrivalTimer = setTimeout(() => node.removeAttribute('data-hoard-arrived'), 4000);
}

function clearProject() {
  state.project = null;
  thingMeta.content = '';
  document.title = 'Nikias';
  view.clear();
  view.setSizes(null);
  $('layout').dataset.sin = 'inspector';
  $('tools').hidden = true;
  $('view-original').hidden = true;
  $('empty').hidden = false;
  $('paint-bar').hidden = true;
  $('view-tools').hidden = true;
  $('project-title').textContent = '';
  $('related-card').hidden = true;
  $('related-jump').hidden = true;
  $('related').removeAttribute('uri');
  $('related').removeAttribute('item-title');
  openReview(null);
  drawResult();
  refreshButtons();
}

function showAddressError(err, tab) {
  clearProject();
  $('empty').hidden = true;
  $('address-error').textContent = err.status === 404 || err.code === 'not_found'
    ? tr('Este elemento ya no está', 'This item is no longer available')
    : tr('No se pudo abrir este elemento', 'This item could not be opened');
  $('address-list').textContent = tab === 'library' ? tr('Ver biblioteca', 'Browse library') : tr('Ver proyectos', 'Browse projects');
  $('address-list').dataset.tab = tab;
  $('address-message').hidden = false;
  showPlace('');
  scrollToItem($('address-message'));
}

function drawRelated(p) {
  const box = $('related');
  box.toggleAttribute('data-private', !!p.private || state.jobProject === p.id);
  if (box.getAttribute('item-title') !== p.name) box.setAttribute('item-title', p.name);
  if (box.getAttribute('uri') !== p.uri) box.setAttribute('uri', p.uri);
  $('related-card').hidden = false;
  $('related-jump').hidden = false;
}

async function openFigure(id) {
  const request = ++openRequest;
  $('loading').hidden = true;
  try {
    const entry = await call('library_get', { figure_id: id });
    if (request !== openRequest) return;
    clearProject();
    $('address-message').hidden = true;
    selectTab('library');
    if (!state.library) await loadLibrary();
    if (!state.library) throw new ApiError(tr('No se pudo cargar la biblioteca.', 'The library could not be loaded.'));
    if (request !== openRequest) return;
    drawLibrary(entry);
    markArrival($('lib-list').querySelector('[data-figure="' + id + '"]'), entry.name);
  } catch (err) {
    if (request === openRequest) showAddressError(err, 'library');
  }
}

async function routeAddress() {
  referenceDialog?.close();
  const figure = figureRoute.exec(location.hash);
  if (figure) return openFigure(figure[1]);
  const project = projectRoute.exec(location.hash);
  if (project) return openProject(project[1], { arrival: true, target: project[2], targetId: project[3] });
  openRequest++;
  $('loading').hidden = true;
  if (location.hash) showAddressError(new ApiError('', '', 'not_found', 404), 'projects');
  return null;
}

async function openProject(id, { arrival = false, focusStudio = false, target, targetId, entry } = {}) {
  const request = ++openRequest;
  $('address-message').hidden = true;
  $('loading').hidden = false;
  $('loading').textContent = tr('Cargando la figura…', 'Loading the figure…');
  try {
    const p = entry ? await call('project_create', { source: entry.path }) : await call('project_get', { project_id: id });
    if (request !== openRequest) return;
    const pieces = target === 'part' ? (await call('production_parts', { project_id: p.id })).parts : null;
    if (request !== openRequest) return;
    if (pieces && !pieces.some((piece) => piece.id === targetId)) throw new ApiError('', '', 'not_found', 404);
    const ref = target === 'reference' && p.sources.find((source) => source.id === targetId);
    const record = target === 'export' && (targetId ? p.exports.find((row) => row.uri.endsWith('/' + targetId)) : p.exports[0]);
    if ((target === 'reference' && !ref) || (target === 'export' && targetId && !record)) throw new ApiError('', '', 'not_found', 404);
    if (state.project?.id !== p.id) {
      const [buffer, faces] = await Promise.all([binary('/api/projects/' + p.id + '/figure.bin'), projectFaces(p.id)]);
      if (request !== openRequest) return;
      view.only(null);
      view.show(buffer);
      applyFaces(faces);
      state.over = null;
    }
    await setProject(p);
    if (entry) {
      entry.project_id = p.id;
      if (state.library) drawLibrary();
    }
    if (p.palette.length && state.tool === 'orbit' && !reviewing()) setTool('region');
    if (!arrival) {
      if (focusStudio && matchMedia('(max-width: 760px)').matches) {
        showPlace('');
        $('studio').focus({ preventScroll: true });
      }
      return;
    }
    if (ref) {
      showRef(ref, true);
    } else if (record) {
      selectSide('figure');
      markArrival(document.getElementById('export-' + record.uri.split('/').pop()), p.name + ', ' + fmtDate(record.when));
    } else if (pieces) {
      selectSide('figure');
      drawPrintParts(pieces);
      markArrival($('part-' + targetId), p.name);
    } else markArrival($('studio'), p.name);
  } catch (err) {
    if (request !== openRequest) return;
    if (arrival) showAddressError(err, 'projects');
    else if (entry || state.project) fail(err);
    else store('last', null);
  } finally {
    if (request === openRequest) $('loading').hidden = true;
  }
}

window.addEventListener('hashchange', routeAddress);
$('address-list').addEventListener('click', () => {
  $('address-message').hidden = true;
  $('empty').hidden = false;
  setRoute(null);
  const tab = $('address-list').dataset.tab;
  selectTab(tab);
  scrollToItem($('tab-' + tab));
});

const related = $('related');
related.lang = lang;
related.setAttribute('private-label', tr('Elemento privado: no se consulta la memoria.', 'Private item: the memory is not asked.'));
const relatedOpener = enhance(related, { describe: false });
enhance($('director-log'), { lang });
enhance($('family-origin'), { lang });
enhance($('variant-origin'), { lang });
enhance($('variant-destinations'), { lang });

let relatedTimer;
related.addEventListener('hoard-related-state', (event) => {
  clearTimeout(relatedTimer);
  const root = related.shadowRoot;
  const links = root?.querySelectorAll('a[data-uri]') || [];
  const count = event.detail.count ?? links.length;
  $('related-jump').textContent = tr('Relacionado', 'Related') + (count ? ' (' + count + ')' : '');
  if (event.detail.state === 'loading') {
    relatedTimer = setTimeout(() => {
      const status = root?.querySelector('.status');
      if (status) status.textContent = tr('Sigue buscando…', 'Still looking…');
    }, 2000);
  }
  if (event.detail.state === 'unavailable') {
    const note = root?.querySelector('.note');
    const reason = event.detail.reason ?? related._data?.reason;
    if (note) note.textContent = reason === 'memory_unavailable' || reason === 'stopped' || reason === 'not_running'
      ? tr('La memoria central no está en marcha.', 'The central memory is not running.')
      : tr('La memoria central no ha podido contestar.', 'The central memory could not answer.');
  }
  // Old shared panels supply the app's home URL as an anchor. Resolve through the family opener on activation.
  for (const anchor of links) {
    anchor.setAttribute('href', '#related-card');
    const uri = anchor.dataset.uri;
    if (uri?.startsWith('hoard://atlas/file/')) {
      anchor.after(el('button', { type: 'button', class: 'h-btn h-btn-s',
        onclick: (event) => {
          event.stopPropagation();
          importSharedFile(state.project?.id, uri);
        } }, tr('Añadir como referencia', 'Add as reference')));
    }
  }
});

function openRelated(event) {
  const anchor = event.composedPath().find((node) => node.dataset?.uri);
  if (!anchor || ![0, 1].includes(event.button)) return;
  const item = related._data?.items?.find((result) => result.uri === anchor.dataset.uri);
  anchor.setAttribute('data-hoard-uri', anchor.dataset.uri);
  if (item?.locator) anchor.setAttribute('data-hoard-locator', item.locator);
  event.preventDefault();
  event.stopImmediatePropagation();
  relatedOpener.open(anchor, { tab: event.button === 1 || event.ctrlKey || event.metaKey });
}

related.addEventListener('click', openRelated, true);
related.addEventListener('auxclick', openRelated, true);
$('related-jump').addEventListener('click', () => { selectSide('figure'); showPlace('inspector'); scrollToItem(related.shadowRoot?.querySelector('.head') || $('related-card')); });

// ------------------------------------------------------------------ project
async function setProject(p) {
  const other = state.project?.id !== p.id;
  if (other) {
    state.originalLabels = null;
    state.pieceRows = null;
    if (state.what === 'original') setWhat('color');
  }
  state.project = p;
  $('empty').hidden = true;
  $('address-message').hidden = true;
  $('layout').dataset.sin = '';
  $('tools').hidden = false;
  $('paint-bar').hidden = false;
  $('view-tools').hidden = false;
  if (other) showPlace('');
  $('view-original').hidden = !p.original_palette;
  $('project-title').replaceChildren(el('b', {}, p.name), (p.source.group || '').replaceAll('/', ', '));
  document.title = p.name + ', Nikias';
  thingMeta.content = p.uri;
  if (!location.hash.startsWith('#/project/' + p.id)) setRoute(p.id);
  store('last', p.id);
  state.color = Math.min(state.color, Math.max(p.palette.length - 1, 0));
  $('reg-detail').value = String(p.detail || 4);
  if (state.sizes) view.setSizes(p.print_setup.size_mm);
  drawPalette(); drawRefs(); drawDirector(); drawResult(); drawFacts(); drawExports(); drawRelated(p); refreshButtons(); repaint();
  openReview(p);
  loadPieces();
  if (!$('side-figure').hidden) loadVersions();
  document.querySelectorAll('#project-list [data-project]').forEach((row) => row.querySelector('.h-fila').setAttribute('aria-current', String(row.dataset.project === p.id)));
  document.querySelectorAll('#lib-list .h-fila').forEach((n) => n.setAttribute('aria-current', String(n.dataset.path === p.source.path)));
}

// ---- pieces: what the figure is cut into, the big ones first, each with its colour
const pieceName = (n) => { const row = state.pieceRows?.find((r) => r.id === n); return row?.label || row?.name || tr('Pieza ', 'Part ') + (n + 1); };
async function loadPieces() {
  const pid = state.project.id;
  try {
    const { regions } = await call('regions_set', { project_id: pid });
    if (state.project?.id !== pid) return;
    const said = {};
    for (const step of state.project.director?.log || []) if (step.step === 'assign') Object.assign(said, step.parts);
    state.pieceRows = regions.map((r) => ({ ...r, name: r.label || r.key || said[r.id] || '' }));
    drawPieces();
  } catch (err) { fail(err); }
}
function drawPieces() {
  const p = state.project, rows = [...state.pieceRows].sort((x, y) => y.share - x.share);
  $('reg-count').textContent = String(rows.length);
  $('reg-list').replaceChildren(...rows.map((r) => {
    const c = r.color === null ? null : p.palette[r.color];
    const chip = el('i', { class: `mancha${c ? '' : ' vacia'}`, 'data-look': 'data' });
    if (c) chip.style.background = c.hex;
    return el('button', { class: 'h-fila pieza', type: 'button', dataset: { piece: r.id }, title: tr('Pintar con el color elegido', 'Paint with the chosen colour'),
      onclick: async () => { view.face(pieceFaces(r.id)); if (state.tool !== 'orbit' && needColor()) await bucket({ face: pieceFaces(r.id)[0] }, 'region'); },
      onpointerenter: () => view.highlight(pieceFaces(r.id)), onpointerleave: () => view.highlight(null) },
    chip, el('span', { class: 'h-crece' }, pieceName(r.id)), el('small', {}, c ? c.name || c.hex : tr('sin pintar', 'unpainted')), el('small', {}, `${nf.format(Math.round(r.share * 1000) / 10)} %`));
  }));
}

function drawFacts() {
  const p = state.project, m = p.mesh, mm = p.print_setup.size_mm.map((v) => nf.format(Math.round(v * 10) / 10)).join(' × ') + ' mm';
  const rows = [[tr('Mide', 'Size'), mm], [tr('Archivo', 'File'), p.source.path.split(/[\\/]/).pop()], [tr('Triángulos', 'Triangles'), nf.format(m.faces)],
    m.open_edges ? [tr('Bordes abiertos', 'Open edges'), nf.format(m.open_edges)] : null,
    p.source.parts.length ? [tr('Piezas sueltas', 'Loose parts'), p.source.parts.map((x) => x.name).join(', ')] : null,
    p.source.variants.length ? [tr('Variantes', 'Variants'), p.source.variants.map((x) => x.name).join(', ')] : null,
    p.transfer && p.method === 'model' ? [tr('Color de', 'Colour from'), tr(`un modelo que encaja al ${nf.format(Math.round((1 - p.transfer.fit) * 1000) / 10)} %`, `a model that fits at ${nf.format(Math.round((1 - p.transfer.fit) * 1000) / 10)}%`)] : null,
    p.transfer?.suggested_colors && p.transfer.suggested_colors !== p.palette.length && p.method === 'model' ? [tr('La textura pide', 'The texture asks for'), tr(`${p.transfer.suggested_colors} colores`, `${p.transfer.suggested_colors} colours`)] : null];
  $('facts').replaceChildren(...rows.filter(Boolean).flatMap(([k, v]) => [el('span', {}, k), el('span', { 'data-look': 'content' }, v)]));
  const origin = $('family-origin');
  origin.hidden = !p.source.origin;
  origin.textContent = p.source.origin ? tr('Archivo de origen: ', 'Source file: ') + p.source.origin.uri : '';
  const variant = $('variant-origin');
  variant.hidden = !p.variant_of;
  variant.textContent = p.variant_of ? tr('Variante de: ', 'Variant of: ') + p.variant_of.uri : '';
  const sent = $('variant-destinations');
  sent.hidden = !p.deliveries?.length;
  sent.replaceChildren(...(p.deliveries || []).map((d) => el('p', { class: 'nota' }, d.ref.uri)));
  $('memory-publish').hidden = !!p.private;
}

async function publishToMemory(button, pid, exportId) {
  button.disabled = true;
  try {
    const result = await call('publish_to_memory', { project_id: pid, export_id: exportId });
    if (result.state === 'queued') toast(tr(
      'Pendiente de guardar en la memoria central. Puedes volver a intentarlo.', 'Waiting to save to central memory. You can try again.'
    ));
    else toast(tr('Guardado en la memoria central.', 'Saved to central memory.'), 'ok');
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
  }
}

async function copyAddress(uri) {
  try {
    await navigator.clipboard.writeText(uri);
    toast(tr('Dirección copiada.', 'Address copied.'), 'ok');
  } catch {
    const input = el('input', { class: 'h-campo', value: uri, readonly: true });
    await modal({ title: tr('Copiar dirección', 'Copy address'), body: input, onOpen: () => input.select() });
  }
}

const partName = (part, index) => part.label || tr('Pieza ', 'Part ') + (index + 1);

function drawPrintParts(parts) {
  $('print-parts').hidden = false;
  $('print-parts-list').replaceChildren(...parts.map((part, i) =>
    el('li', { id: 'part-' + part.id, tabindex: '-1' }, partName(part, i))));
}

$('variant-plan').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  const project = state.project;
  button.disabled = true;
  try {
    const { parts } = await call('production_parts', { project_id: project.id });
    if (state.project !== project) return;
    const destination = el('input', { class: 'h-campo', type: 'text', value: project.family_project?.uri || '' });
    const quantity = el('input', { class: 'h-campo', type: 'number', value: '1', min: '0' });
    const date = el('input', { class: 'h-campo', type: 'date', value: new Date().toLocaleDateString('sv-SE') });
    const action = await modal({ title: tr('Planificar impresión', 'Plan printing'), body: [
      el('label', { class: 'field' }, tr('Proyecto compartido', 'Shared project'), destination),
      el('label', { class: 'field' }, tr('Cantidad de figuras', 'Number of figures'), quantity),
      el('label', { class: 'field' }, tr('Fecha solicitada', 'Requested date'), date),
      el('ol', {}, parts.map((part, i) => el('li', {}, partName(part, i))))],
      buttons: [{ label: tr('Cancelar', 'Cancel'), value: null },
        { label: tr('Crear plan', 'Create plan'), value: 'send', kind: 'primary' }],
      validate: () => !destination.value.trim() ? tr('Indica el proyecto compartido.', 'Enter the shared project.') :
        !date.value ? tr('Indica la fecha de impresión.', 'Enter the print date.') : '' });
    if (!action || state.project !== project) return;
    const receipt = await call('variant_plan', { project_id: project.id, atlas_uri: destination.value.trim(),
      quantity: Number(quantity.value), requested_by: date.value });
    if (receipt.status === 'pending') toast(tr('Plan en preparación.', 'Plan in progress.'));
    else toast(tr('Plan creado.', 'Plan created.'), 'ok');
    if (state.project?.id === project.id) await refreshProject(null);
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
  }
});

$('variant-catalogue').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  const project = state.project;
  const title = tr('Catalogar modelo', 'Catalogue model');
  const atlasUri = project.family_project?.uri || await askText(title,
    tr('Dirección del proyecto compartido', 'Shared project address'), '', tr('Catalogar', 'Catalogue'));
  if (!atlasUri) return;
  button.disabled = true;
  try {
    const receipt = await call('variant_catalogue', { project_id: project.id, atlas_uri: atlasUri });
    if (receipt.status === 'pending') toast(tr('Catalogación en curso.', 'Cataloguing in progress.'));
    else toast(tr('Modelo catalogado.', 'Model catalogued.'), 'ok');
    if (state.project?.id === project.id) await refreshProject(null);
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
  }
});

$('variant-create').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  const project = state.project;
  const name = await askText(tr('Crear variante', 'Create variant'), tr('Nombre de la variante', 'Variant name'),
    project.name + tr(', variante', ', variant'), tr('Crear', 'Create'));
  if (!name) return;
  button.disabled = true;
  try {
    const variant = await call('variant_create', { project_id: project.id, name });
    if (state.project?.id === project.id) {
      selectTab('projects');
      await openProject(variant.id);
    }
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
  }
});

$('memory-publish').addEventListener('click', (event) => publishToMemory(event.currentTarget, state.project.id));
$('copy-address').addEventListener('click', () => copyAddress(state.project.uri));

async function sendExport(pid, record, button) {
  const file = el('select', { class: 'h-sel' }, record.files.filter((name) => name.toLowerCase().endsWith('.3mf'))
    .map((name) => el('option', { value: name }, name)));
  const target = el('select', { class: 'h-sel' },
    el('option', { value: 'shared' }, tr('Proyecto compartido', 'Shared project')),
    el('option', { value: 'model-library' }, tr('Biblioteca de modelos', 'Model library')));
  const address = el('input', { class: 'h-campo', placeholder: 'hoard://atlas/project/…' });
  const project = el('label', { class: 'field' }, tr('Dirección del proyecto', 'Project address'), address);
  target.addEventListener('change', () => { project.hidden = target.value !== 'shared'; });
  const action = await modal({ title: tr('Enviar exportación', 'Send export'),
    body: [el('label', { class: 'field' }, tr('Archivo', 'File'), file),
      el('label', { class: 'field' }, tr('Destino', 'Destination'), target), project],
    buttons: [{ label: tr('Cancelar', 'Cancel'), value: null },
      { label: tr('Enviar', 'Send'), value: 'send', kind: 'primary' }],
    validate: () => target.value === 'shared' && !address.value.trim()
      ? tr('Escribe la dirección del proyecto.', 'Enter the project address.') : '' });
  if (action?.value !== 'send') return;
  button.disabled = true;
  try {
    await call('family_send_export', { project_id: pid, export_id: record.uri.split('/').pop(),
      filename: file.value, destination: target.value === 'shared' ? address.value.trim() : target.value });
    toast(tr('Exportación enviada.', 'Export sent.'), 'ok');
    if (state.project?.id === pid) await refreshProject(null);
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
  }
}

function drawExports() {
  const records = state.project.exports || [];
  const pid = state.project.id;
  $('export-history').hidden = !records.length;
  $('export-list').replaceChildren(...records.map((record) => {
    const id = record.uri.split('/').pop();
    return el('li', { id: 'export-' + id, tabindex: '-1' },
      el('div', { class: 'linea' },
        el('a', { class: 'h-crece', href: '#/project/' + pid + '/export/' + id }, fmtDate(record.when)),
        record.files.some((name) => name.toLowerCase().endsWith('.3mf')) ? el('button', { type: 'button', class: 'h-btn h-btn-0 h-btn-s',
          onclick: (event) => sendExport(pid, record, event.currentTarget) }, tr('Llevar a…', 'Take to…')) : null,
        el('button', { class: 'h-btn h-btn-0 h-btn-s h-btn-i', type: 'button', 'aria-label': tr('Más', 'More'), onclick: (event) => menu(event.currentTarget, [
          [tr('Copiar dirección', 'Copy address'), () => copyAddress(record.uri)],
          state.project.private ? null : [tr('Guardar en la memoria central', 'Save to central memory'), () => publishToMemory(event.target.closest('button') || {}, pid, id)]]) }, icon('more'))),
      el('ul', {}, record.files.map((file) => el('li', {},
        el('a', { href: ['/api/projects', pid, 'exports', id, encodeURIComponent(file)].join('/') }, file)))),
      (record.deliveries || []).map((delivery) => el('p', { class: 'nota' }, delivery.filename, ' ', el('hoard-links', {}, delivery.uri))));
  }));
}

async function refreshProject(faces = 'labels') {
  if (!state.project) return;
  const current = state.project;
  const [p, data] = await Promise.all([call('project_get', { project_id: current.id }), faces ? projectFaces(current.id, faces) : null]);
  if (state.project !== current) return;
  if (data) applyFaces(data);
  await setProject(p);
}

function refreshButtons() {
  brushLabel();
  const p = state.project, busy = !!state.job, painted = !!p?.palette.length;
  const model = state.status?.model;
  $('btn-color').disabled = !p || busy || !(p.sources.length || model?.available);
  $('btn-color').title = !p || p.sources.length || model?.available ? '' : tr('Añade una referencia o enciende un modelo de visión', 'Add a reference or start a vision model');
  $('btn-clean').disabled = !p || busy || !painted;
  $('btn-compare').disabled = !painted;
  $('btn-export').disabled = !p || busy || !painted;
  $('btn-undo').disabled = !p || busy || !p.can_undo;
  // one main action at a time: colour it while it has no colour, export it once it does
  $('btn-color').classList.toggle('h-btn-1', !!p && !painted && !$('btn-color').disabled);
  $('btn-export').classList.toggle('h-btn-1', painted && !busy && !reviewing());
  for (const b of $('places').querySelectorAll('[data-ve=inspector]')) b.disabled = !p;
}

function drawResult() {
  const p = state.project, bar = $('resultbar'), model = state.status?.model;
  const right = [el('span', { class: 'h-crece' }), model ? el('span', { title: model.reason || '' }, model.available ? model.model : tr('Modelo de visión apagado', 'Vision model off')) : null];
  if (!p) { bar.replaceChildren(el('span', {}, state.library ? tr(`${nf.format(state.library.count)} figuras`, `${nf.format(state.library.count)} figures`) : ''), ...right.filter(Boolean)); return; }
  const bits = [el('span', {}, p.print_setup.size_mm.map((v) => nf.format(Math.round(v))).join(' × ') + ' mm'), el('span', {}, nf.format(p.mesh.faces) + tr(' triángulos', ' triangles'))];
  if (p.mesh.open_edges) bits.push(el('span', { class: 'falta' }, tr(`${nf.format(p.mesh.open_edges)} bordes abiertos`, `${nf.format(p.mesh.open_edges)} open edges`)));
  if (p.palette.length) {
    bits.push(p.colored_share >= 0.999 ? el('span', {}, tr('Toda pintada', 'All painted')) : el('span', { class: 'falta' }, `${nf.format(Math.round(1000 * (1 - p.colored_share)) / 10)} %` + tr(' sin pintar', ' unpainted')));
    const patches = p.colors.reduce((n, c) => n + c.patches, 0);
    if (patches > p.palette.length) bits.push(el('span', {}, nf.format(patches) + tr(' manchas', ' patches')));
  }
  if (p.method === 'model' && p.transfer && !p.transfer.good) bits.push(el('span', { class: 'falta' }, tr('El modelo no encaja bien: revisa el color', 'The model does not fit well: check the colours')));
  if (p.exports?.length) bits.push(el('a', { href: '#/project/' + p.id + '/export/' + p.exports[0].uri.split('/').pop() }, tr('Última exportación', 'Latest export')));
  bar.replaceChildren(...bits, ...right.filter(Boolean));
}

// ------------------------------------------------------------------ palette
async function loadVersions() {
  const pid = state.project?.id;
  if (!pid) return;
  const items = $('version-items');
  const status = $('version-comparison');
  status.textContent = '';
  try {
    const { versions } = await call('version_list', { project_id: pid });
    if (state.project?.id !== pid) return;
    if (!versions.length) {
      items.replaceChildren();
      return;
    }
    items.replaceChildren(...versions.map((version) => {
      const args = { project_id: pid, version_id: version.id };
      const compare = async () => {
        try {
          const result = await call('version_compare', args);
          if (state.project?.id !== pid) return;
          const changed = nf.format(result.changed_faces);
          status.textContent = version.name + ': ' + tr(`coincide el ${nf.format(Math.round(result.match * 1000) / 10)} % de la superficie, ${changed} caras cambian`, `${nf.format(Math.round(result.match * 1000) / 10)}% of the surface agrees, ${changed} faces change`)
            + (result.palette_changed ? tr(', con otra paleta', ', with another palette') : '');
        } catch (err) { fail(err); }
      };
      const restore = async () => {
        try {
          await call('version_restore', args);
          if (state.project?.id !== pid) return;
          await refreshProject('labels');
          status.textContent = tr('Versión restaurada.', 'Version restored.');
        } catch (err) { fail(err); }
      };
      return el('div', { class: 'version' }, el('span', {}, version.name, el('small', {}, fmtDate(version.created))),
        el('button', { type: 'button', class: 'h-btn h-btn-0 h-btn-s', onclick: compare }, tr('Comparar', 'Compare')),
        el('button', { type: 'button', class: 'h-btn h-btn-0 h-btn-s', onclick: restore }, tr('Restaurar', 'Restore')),
        el('button', { type: 'button', class: 'h-btn h-btn-0 h-btn-s', title: tr('Usar esta versión, coloreada a mano, para medir el coloreado por IA', 'Use this version, coloured by hand, to measure the AI colouring'), onclick: async () => {
          try { const b = await call('bench_set', args); toast(tr(`El banco tiene ${b.figures.length} figuras.`, `The bench has ${b.figures.length} figures.`), 'ok'); } catch (err) { fail(err); }
        } }, tr('Al banco', 'To the bench')));
    }));
  } catch (err) { fail(err); }
}

$('version-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const input = $('version-name');
  try {
    await call('version_save', { project_id: state.project.id, name: input.value });
    input.value = '';
    await loadVersions();
  } catch (err) { fail(err); }
});

function drawPalette() {
  const p = state.project, list = $('pal-list');
  $('pal-n').value = p.palette.length || '';
  list.replaceChildren(...(p.palette.length ? p.palette.map((c, k) => {
    const share = (p.colors[k] || { share: 0 }).share, n = k + 1;
    return el('div', { class: 'color', 'aria-current': String(k === state.color), onclick: (ev) => { if (!ev.target.closest('input, button')) pickInk(k); } },
      el('span', { title: k === 0 ? tr('El color de la pieza: lo que quede sin pintar sale así', 'The object colour: what is left unpainted comes out like this') : '' }, String(n)),
      el('input', { type: 'color', value: c.hex, 'aria-label': tr(`Color ${n}`, `Colour ${n}`), onchange: (ev) => savePalette(k, { hex: ev.target.value }) }),
      el('input', { type: 'text', value: c.name || '', maxlength: '40', 'aria-label': tr(`Nombre del color ${n}`, `Name of colour ${n}`), onfocus: () => pickInk(k, false), onchange: (ev) => savePalette(k, { name: ev.target.value.trim() || c.name }) }),
      el('span', { class: 'h-num' }, `${nf.format(Math.round(share * 1000) / 10)} %`),
      el('button', { class: 'h-btn h-btn-0 h-btn-i h-btn-s', type: 'button', 'aria-label': tr('Más', 'More'), onclick: (ev) => colorMenu(ev.currentTarget, k) }, icon('more')),
      c.where ? el('span', { class: 'donde', title: c.where }, c.where) : null);
  }) : [el('div', { class: 'h-vacio' }, el('b', {}, tr('Sin colores', 'No colours')), el('span', {}, tr('Añade una referencia y colorea, o crea la paleta a mano.', 'Add a reference and colour it, or make the palette by hand.')))]));
  $('inks').replaceChildren(...p.palette.map((c, k) => {
    const [r, g, b] = hexRgb(c.hex);
    const ink = el('button', { type: 'button', class: 'tinta', role: 'radio', 'aria-checked': String(k === state.color), title: `${c.name || c.hex} (${k + 1})`, 'aria-label': c.name || c.hex, onclick: () => pickInk(k) },
      el('span', { 'aria-hidden': 'true', style: `color:${r * 0.3 + g * 0.59 + b * 0.11 > 140 ? '#1c1d1c' : '#fff'}` }, k < 9 ? String(k + 1) : ''));
    ink.style.background = c.hex;
    return ink;
  }));
}

function pickInk(k, draw = true) {
  state.color = k;
  if (draw) { drawPalette(); if (state.tool === 'orbit') setTool('region'); }
  else document.querySelectorAll('#pal-list .color').forEach((n, i) => n.setAttribute('aria-current', String(i === k)));
}

async function savePalette(k, change) {
  const colors = state.project.palette.map((_, i) => (i === k ? change : null));
  try { await setProject(await call('palette_set', { project_id: state.project.id, colors })); } catch (err) { fail(err); }
}

async function changePalette(args) {
  try {
    const out = await call('palette_set', { project_id: state.project.id, ...args });
    state.project = out;
    await loadFaces('labels');
    await setProject(out);
  } catch (err) { fail(err); }
}

function colorMenu(button, k) {
  const p = state.project;
  menu(button, [k ? [tr('Que sea el color de la pieza', 'Make it the object colour'), () => changePalette({ base: k })] : null,
    ...p.palette.map((c, i) => (i === k ? null : [tr(`Fundir con ${c.name || c.hex}`, `Merge into ${c.name || c.hex}`), () => changePalette({ merge: [i, k] }), c.hex]))]);
}

// ------------------------------------------------------------------ references
function drawRefs() {
  const p = state.project;
  $('ref-list').replaceChildren(...p.sources.map((s) => el('div', { class: 'ref', title: s.path || s.name },
    el('button', { type: 'button', class: 'ref-preview', 'aria-label': tr('Ver referencia: ', 'View reference: ') + s.name,
      onclick: () => showRef(s) }, el('img', { loading: 'lazy', alt: '', src: '/api/projects/' + p.id + '/sources/' + s.id + '.png' })),
    el('span', {}, s.name, s.kind === 'model' ? (s.good ? tr(', encaja con la figura', ', fits the figure') : tr(', en otra pose', ', in another pose')) : ''),
    el('button', { class: 'h-btn h-btn-i h-btn-s', type: 'button', 'aria-label': tr('Quitar ', 'Remove ') + s.name, onclick: () => removeRef(s) }, icon('x')))));
}

// Lay the picture over the figure: look for the view first, show the outline on the picture, then paint.
function projectionBox(pid, s, close) {
  const side = el('select', { class: 'h-sel' }, [['', tr('Buscarla', 'Find it')], ['0', tr('De frente', 'Front')], ['45', tr('Tres cuartos, izquierda', 'Three quarters, left')], ['-45', tr('Tres cuartos, derecha', 'Three quarters, right')],
    ['90', tr('Izquierda', 'Left')], ['-90', tr('Derecha', 'Right')], ['180', tr('Por detrás', 'Back')]].map(([v, t]) => el('option', { value: v }, t)));
  const seen = el('div', { class: 'projection-result', role: 'status' });
  const args = () => ({ project_id: pid, source_id: s.id, yaw: side.value === '' ? null : Number(side.value) });
  const paint = async (button, force) => {
    button.disabled = true;
    try {
      const out = await call('source_project', { ...args(), force });
      close();
      if (state.project?.id === pid) { await refreshProject('labels'); setWhat('color'); }
      toast(tr(`La imagen ha dado color al ${Math.round(out.seen_share * 100)} % de la figura.`, `The picture coloured ${Math.round(out.seen_share * 100)}% of the figure.`)
        + (out.colors_missing_share > 0.1 ? tr(' Tiene colores que no están en la paleta: deshaz, usa antes los colores de la imagen y repite.', ' It has colours the palette lacks: undo, use the image colours first and repeat.') : ''), 'ok', 9000);
    } catch (err) { fail(err); button.disabled = false; }
  };
  const look = el('button', { type: 'button', class: 'h-btn', onclick: async () => {
    look.disabled = true;
    seen.replaceChildren(el('p', { text: tr('Buscando la vista de la figura que tiene esa silueta…', 'Looking for the view of the figure with that outline…') }));
    try {
      const out = await call('source_project', { ...args(), preview: true });
      const share = Math.round(out.camera.agreement * 100);
      seen.replaceChildren(el('img', { alt: tr('La silueta de la figura sobre la imagen', 'The outline of the figure over the picture'), src: `/api/projects/${pid}/sources/${s.id}/projection.png?v=${Date.now()}` }),
        el('p', { text: out.good ? tr(`Las siluetas coinciden al ${share} %. Se pintará lo que se ve desde ese lado; el resto se queda como está.`, `The outlines agree at ${share}%. What is seen from that side will be painted and the rest stays as it is.`)
          : tr(`Las siluetas solo coinciden al ${share} %: la imagen está en otra pose o encuadre y el color caería fuera de sitio.`, `The outlines agree at only ${share}%: the picture is in another pose or framing and its colours would land in the wrong place.`) }),
        el('button', { type: 'button', class: `h-btn${out.good ? ' h-btn-1' : ''}`, onclick: (ev) => paint(ev.currentTarget, !out.good) }, out.good ? tr('Pintar la figura', 'Paint the figure') : tr('Pintar de todos modos', 'Paint anyway')));
    } catch (err) { seen.replaceChildren(); fail(err); } finally { look.disabled = false; }
  } }, tr('Encajar con la figura', 'Fit to the figure'));
  return el('section', { class: 'projection' }, el('h3', { text: tr('Proyectar sobre la figura', 'Project onto the figure') }),
    el('div', { class: 'linea' }, el('label', { class: 'field' }, tr('Vista de la imagen', 'Side of the picture'), side), look), seen);
}

function showRef(s, arrival = false) {
  const pid = state.project.id;
  setRoute(pid, '/reference/' + s.id);
  const note = s.kind === 'model'
    ? el('hoard-links', {}, el('p', { text: s.good ? tr('El modelo coincide con la figura: su color se puede pasar directamente.',
      'The model matches the figure, so its colours can be transferred directly.') : s.note })) : null;
  const count = el('input', { type: 'number', class: 'h-campo', min: '1', max: '16',
    value: String(state.settings?.colors || 4) });
  const imagePalette = s.kind === 'image' ? el('div', { class: 'linea' },
    el('label', { class: 'field' }, tr('Colores de la paleta', 'Palette colours'), count),
    el('button', { type: 'button', class: 'h-btn', onclick: async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        await call('palette_from_image', { project_id: pid, source_id: s.id, count: Number(count.value) || 0 });
        if (state.project?.id === pid) await refreshProject('labels');
        current?.close();
        toast(tr('Paleta creada desde la imagen.', 'Palette created from the image.'), 'ok');
      } catch (err) {
        fail(err);
      } finally {
        button.disabled = false;
      }
    } }, tr('Usar colores de la imagen', 'Use image colours'))) : null;
  const projection = s.kind === 'image' ? projectionBox(pid, s, () => current?.close()) : null;
  let current;
  modal({ title: s.name, wide: true, body: [el('img', { class: 'sheet', src: '/api/projects/' + pid + '/sources/' + s.id + '.png', alt: s.name }),
    imagePalette, projection, note, s.origin?.uri ? el('hoard-links', {}, s.origin.uri) : (s.path ? el('small', { text: s.path }) : null)],
    onOpen: (dialog) => {
      current = referenceDialog = dialog;
      if (arrival) markArrival(dialog, s.name);
    } }).then(() => { if (referenceDialog === current) referenceDialog = null; });
}

async function removeRef(s) {
  try { await call('source_remove', { project_id: state.project.id, source_id: s.id }); await refreshProject(null); } catch (err) { fail(err); }
}

async function addRefPath(path) {
  $('loading').hidden = false; $('loading').textContent = tr('Colocando la referencia sobre la figura…', 'Placing the reference over the figure…');
  try {
    const s = await call('source_add', { project_id: state.project.id, path });
    if (s.kind === 'model') toast(s.good ? tr('El modelo encaja con la figura: Colorear pasará su color.', 'The model fits the figure: Colour will take its colours.') : tr('El modelo está en otra pose: sirve de referencia para la IA.', 'The model is in another pose: it is a reference for the AI.'), s.good ? 'ok' : '', 6000);
    await refreshProject(null);
  } catch (err) { fail(err); } finally { $('loading').hidden = true; }
}

async function uploadImages(files) {
  for (const f of files) {
    if (!f.type.startsWith('image/')) continue;
    try { await api(`/api/projects/${state.project.id}/sources/upload?name=${encodeURIComponent(f.name.replace(/\.[^.]+$/, '') || 'referencia')}`, { method: 'POST', raw: f, type: f.type }); }
    catch (err) { fail(err); }
  }
  await refreshProject(null);
}

async function findRefs() {
  try {
    const found = await call('source_find', { project_id: state.project.id });
    if (!found.folders.length) { toast(tr('Añade antes una carpeta de referencias en Ajustes.', 'Add a folder of references in Settings first.'), 'err'); return; }
    if (!found.candidates.length) { toast(tr(`Nada con el nombre «${found.query}» en tus carpetas.`, `Nothing named “${found.query}” in your folders.`)); return; }
    const boxes = found.candidates.map((c) => el('label', {}, el('input', { type: 'checkbox', class: 'h-cas', value: c.path }), el('b', { text: c.kind === 'model' ? tr('modelo', 'model') : tr('imagen', 'picture') }), el('span', { title: c.path, text: c.path })));
    const r = await modal({ title: tr(`Referencias para «${found.query}»`, `References for “${found.query}”`), wide: true, body: el('div', { class: 'cands' }, boxes),
      buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Añadir las marcadas', 'Add the ticked ones'), value: 'ok', kind: 'primary' }] });
    if (!r) return;
    for (const b of boxes) { const input = b.querySelector('input'); if (input.checked) await addRefPath(input.value); }
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ what the model decided
function drawDirector() {
  const d = state.project.director || {}, card = $('director-card');
  card.hidden = !(d.log && d.log.length);
  if (card.hidden) return;
  $('director-model').textContent = d.model || '';
  const pal = state.project.palette, step = (head, ...rest) => el('div', { class: 'paso', 'data-look': 'content' }, el('b', {}, head), ...rest.filter(Boolean).map((t) => el('div', {}, t)));
  $('director-log').replaceChildren(...d.log.map((e) => {
    if (e.step === 'palette') return step(e.character || tr('Paleta', 'Palette'), ...e.palette.map((c) => `${c.name}${c.where ? `: ${c.where}` : ''}`), e.left_out);
    if (e.step === 'assign') return step(tr(`${e.assigned} piezas repartidas`, `${e.assigned} parts assigned`), ...e.mixed.map((m) => tr(`Pieza ${m.region + 1}, mezclada: ${m.why}`, `Part ${m.region + 1}, mixed: ${m.why}`)), e.notes);
    if (e.step === 'split') return step(tr(`Pieza ${e.region + 1}`, `Part ${e.region + 1}`), e.result || tr(`partida en ${e.pieces}`, `split into ${e.pieces}`));
    if (e.step === 'review') return step(e.ok ? tr(`Revisión ${e.round}: conforme`, `Review ${e.round}: fine`) : tr(`Revisión ${e.round}: corrige`, `Review ${e.round}: corrected`),
      Object.entries(e.changes || {}).map(([r, c]) => tr(`pieza ${Number(r) + 1} a ${pal[c] ? pal[c].name : c}`, `part ${Number(r) + 1} to ${pal[c] ? pal[c].name : c}`)).join(', '), e.comment);
    if (e.step === 'reference') return step(tr('Imagen del personaje', 'Picture of the character'), e.name || e.note);
    if (e.step === 'idle') return step(tr('Colores sin repartir', 'Colours nobody got'), (e.colors || []).join(', '));
    if (e.step === 'unused') return step(tr('Colores que no hicieron falta', 'Colours not needed'), (e.colors || []).join(', '));
    return step(tr('Segunda mirada a las piezas pequeñas', 'A second look at the small parts'), Object.keys(e.changes || {}).length ? tr(`${Object.keys(e.changes).length} corregidas`, `${Object.keys(e.changes).length} corrected`) : e.note);
  }));
}

// ------------------------------------------------------------------ jobs
function watchJob(job) {
  state.job = job.id;
  state.jobProject = job.project_id;
  if (state.project) drawRelated(state.project);
  $('job').hidden = false;
  refreshButtons();
  const tick = async () => {
    let j;
    try { j = await call('job_status', { job_id: job.id }); } catch (err) { state.job = null; state.jobProject = null; $('job').hidden = true; if (state.project) drawRelated(state.project); refreshButtons(); fail(err); return; }
    $('job-stage').textContent = j.stage;
    $('job-fill').style.setProperty('--v', j.progress);
    if (j.state === 'queued' || j.state === 'running') { setTimeout(tick, 900); return; }
    state.job = null; state.jobProject = null; $('job').hidden = true;
    if (j.state === 'error') toast(j.error, 'err', 12000);
    else if (j.state === 'cancelled') toast(tr('Cancelado.', 'Cancelled.'));
    else {
      const r = j.result || {};
      if (r.proposal) toast(tr(`${r.changes} cambios para revisar en la figura.`, `${r.changes} changes to go through on the figure.`), 'ok', 6000);
      else toast(r.method === 'model' ? tr(`Color de «${r.source}»: ${r.colors} colores.`, `Colour from “${r.source}”: ${r.colors} colours.`) : tr(`Coloreada con ${r.colors} colores${r.character ? ` (${r.character})` : ''}.`, `Coloured with ${r.colors} colours${r.character ? ` (${r.character})` : ''}.`), 'ok', 6000);
      if (state.what === 'clay' || state.what === 'regions') setWhat('color');
    }
    if (state.project?.id === j.project_id) await refreshProject('labels').catch(fail);
    if (state.project) drawRelated(state.project);
    refreshButtons();
  };
  tick();
}

async function startColor() {
  const p = state.project, model = state.status?.model, fits = p.sources.some((s) => s.kind === 'model' && s.good);
  let mode = p.sources.length && (fits || !model?.available) ? 'auto' : 'ai';
  const count = el('input', { type: 'number', class: 'h-campo', min: '2', max: '16', step: '1', value: String(p.palette.length || state.settings.colors) });
  const wish = el('textarea', { class: 'h-campo', rows: '2', maxlength: '500', placeholder: tr('Botas rojas, sin blanco…', 'Red boots, no white…') });
  const review = el('input', { type: 'checkbox', class: 'h-int', checked: !!p.palette.length });
  const wishes = el('label', { class: 'field wide' }, el('span', {}, tr('Qué quieres', 'What you want')), wish);
  const note = el('p', {});
  const pick = (value) => {
    mode = value;
    for (const b of seg.children) b.setAttribute('aria-pressed', String(b.dataset.mode === mode));
    wishes.hidden = mode === 'auto' && fits;
    note.textContent = mode === 'auto' ? (fits ? tr('Pasa el color del modelo con texturas a la figura.', 'Takes the colour of the textured model to the figure.') : tr('Ningún modelo encaja con la figura: decide el modelo de visión mirando las referencias.', 'No model fits the figure: the vision model decides from the references.'))
      : p.sources.length ? '' : tr('Sin referencias, primero busca una imagen del personaje.', 'With no references, it first looks for a picture of the character.');
    note.hidden = !note.textContent;
  };
  const choice = (value, text, off) => el('button', { type: 'button', 'data-mode': value, disabled: off, onclick: () => pick(value) }, text);
  const seg = el('div', { class: 'h-seg', role: 'group', 'aria-label': tr('Cómo', 'How') }, choice('auto', tr('Con las referencias', 'From the references'), !p.sources.length), choice('ai', tr('Con IA', 'With AI'), !model?.available));
  pick(mode);
  const r = await modal({ title: tr('Colorear', 'Colour'), body: [seg, note, wishes, el('label', { class: 'field' }, el('span', {}, tr('Colores de impresión', 'Print colours')), count),
    el('label', { class: 'field' }, el('span', {}, tr('Revisar pieza a pieza antes de pintar', 'Go through it part by part before painting')), review)],
  buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Colorear', 'Colour'), value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try { watchJob(await call('color_start', { project_id: p.id, mode, colors: Number(count.value) || 0, wish: wish.value.trim(), review: review.checked })); } catch (err) { fail(err); }
}

function solidReport(c) {
  if (c.error) return el('p', { text: tr(`${c.name}: no se pudieron escribir los sólidos (${c.error})`, `${c.name}: the solids could not be written (${c.error})`) });
  return el('details', { open: c.solids.some((x) => !x.closed) }, el('summary', { text: `${c.name}: ${tr('sólidos por color', 'solids per colour')}, ${nf.format(c.volume_mm3)} mm³` }),
    el('table', { class: 'solids' }, el('thead', {}, el('tr', {}, [tr('Color', 'Colour'), tr('Cerrado', 'Closed'), 'mm³', tr('Grosor (mm)', 'Thickness (mm)'), tr(`Bajo ${nf.format(c.min_thickness_mm)} mm`, `Under ${nf.format(c.min_thickness_mm)} mm`)].map((t) => el('th', { scope: 'col' }, t)))),
      el('tbody', {}, c.solids.map((x) => el('tr', {}, el('th', { scope: 'row' }, x.color === c.core ? tr(`${x.color} (interior)`, `${x.color} (inside)`) : String(x.color)), el('td', {}, x.closed ? tr('sí', 'yes') : 'no'), el('td', {}, nf.format(x.volume_mm3)),
        el('td', {}, x.thickness_mm ? nf.format(x.thickness_mm.typical) : '—'), el('td', {}, x.thin_share === undefined ? '—' : `${nf.format(Math.round(x.thin_share * 1000) / 10)} %`))))),
    el('p', { class: 'nota', text: tr(`Entre todos llenan la figura con un error de volumen del ${nf.format(c.volume_error * 100)} %.`, `Together they fill the figure with a volume error of ${nf.format(c.volume_error * 100)}%.`) }));
}

async function exportDialog() {
  const p = state.project, s = state.settings || (state.settings = await call('settings_get'));
  const slicingLabel = lang === 'en' ? 'Painted 3MF for slicing with external presets' : '3MF pintado para laminar con perfiles externos';
  const kinds = [['bambu', tr('3MF pintado para Bambu Studio / OrcaSlicer', 'Painted 3MF for Bambu Studio / OrcaSlicer')], ['orca', slicingLabel], ['prusa', tr('3MF pintado para PrusaSlicer', 'Painted 3MF for PrusaSlicer')], ['color', tr('3MF de color estándar', 'Standard colour 3MF')], ['obj', tr('OBJ con un material por color', 'OBJ with one material per colour')], ['stl', tr('Un STL por color (superficies, para guías de pintura)', 'One STL per colour (surfaces, for painting guides)')],
    ['parts-bambu', tr('3MF con un sólido por color, para Bambu Studio / OrcaSlicer', '3MF with one solid per colour, for Bambu Studio / OrcaSlicer')], ['parts-prusa', tr('3MF con un sólido por color, para PrusaSlicer', '3MF with one solid per colour, for PrusaSlicer')],
    ['parts', tr('3MF estándar con un sólido cerrado por color', 'Standard 3MF with one closed solid per colour')],
    ['parts-stl', tr('Un STL cerrado por color, para imprimir por piezas y montar', 'One closed STL per colour, to print by pieces and assemble')]];
  const boxes = kinds.map(([k, label]) => el('label', { class: 'check' }, el('input', { type: 'checkbox', class: 'h-cas', value: k, checked: s.export_formats.includes(k) }), el('span', { text: label })));
  const variants = el('input', { type: 'checkbox', class: 'h-cas', checked: true });
  const repair = el('input', { type: 'checkbox', class: 'h-cas', checked: s.repair !== false });
  const split = el('input', { type: 'checkbox', class: 'h-cas' });
  const depth = el('input', { type: 'number', class: 'h-campo', min: '0.2', max: '20', step: '0.1', value: String(s.skin_depth || 2) });
  const dimensions = p.mesh.size_mm;
  const height = el('input', { type: 'number', class: 'h-campo', step: 'any', placeholder: String(dimensions[2]), value: String(p.print_setup.height_mm || '') });
  const smooth = el('select', { class: 'h-sel' }, [['', tr('Automático: en mallas gruesas', 'Automatic: on coarse meshes')], ['yes', tr('Siempre', 'Always')], ['no', tr('Nunca: seguir los triángulos', 'Never: follow the triangles')]].map(([v, t]) => el('option', { value: v }, t)));
  const loose = p.print_setup.parts.map((part) => ({ part, pick: el('select', { class: 'h-sel' }, el('option', { value: '' }, tr('No incluir', 'Leave out')),
    ...p.palette.map((c, k) => el('option', { value: String(k), selected: part.color === k }, `${k + 1}. ${c.name || c.hex}`))) }));
  const sizePreview = el('p', { class: 'nota', role: 'status' });
  const showDimensions = () => {
    const factor = Number(height.value) > 0 && dimensions[2] ? Number(height.value) / dimensions[2] : 1;
    sizePreview.textContent = tr('Sale a ', 'Comes out at ')
      + dimensions.map((value) => nf.format(Number((value * factor).toFixed(2)))).join(' × ') + ' mm';
  };
  height.addEventListener('input', showDimensions);
  showDimensions();
  const report = el('div', { class: 'files' });
  const check = el('button', { class: 'h-btn h-btn-s', type: 'button', text: tr('Comprobar si se puede imprimir', 'Check printability'), onclick: async () => {
    report.textContent = tr('Comprobando…', 'Checking…');
    try { const c = await call('print_check', { project_id: p.id, repair: true }); report.textContent = [...c.advice, ...(c.repair ? [tr('Tras reparar:', 'After repairing:'), ...c.advice_after] : []),
      tr(`Piezas sueltas: ${c.check.piece_count}`, `Loose parts: ${c.check.piece_count}`)].join('\n'); } catch (err) { report.textContent = ''; fail(err); }
  } });
  const names = p.source.variants.map((v) => v.name).join(', ');
  const r = await modal({ title: tr('Exportar', 'Export'), body: [
    el('label', { class: 'field' }, el('span', { text: tr('Altura de impresión (mm)', 'Print height (mm)') }), height), sizePreview,
    ...(loose.length ? [el('h3', { text: tr('Piezas sueltas en el mismo archivo', 'Loose pieces in the same file') }), ...loose.map(({ part, pick }) => el('label', { class: 'field' }, el('span', { text: part.name }), pick))] : []),
    el('label', { class: 'field' }, el('span', { text: tr('Alisar los bordes entre colores', 'Smooth the colour borders') }), smooth), el('div', { class: 'formatos' }, boxes),
    el('label', { class: 'check' }, repair, el('span', { text: tr('Reparar la superficie antes de escribir los sólidos por color (cerrar agujeros, girar normales, quitar motas)', 'Repair the surface before writing colour solids (close holes, orient faces, remove specks)') })),
    el('label', { class: 'check' }, split, el('span', { text: tr('Escribir también cada pieza suelta de la figura como STL', 'Also write each loose part as STL') })),
    el('label', { class: 'field' }, el('span', { text: tr('Profundidad del color en los sólidos (% del tamaño de la figura)', 'Colour depth in solids (% of figure size)') }), depth), check, report,
    p.source.variants.length ? el('label', { class: 'check' }, variants, el('span', { text: tr(`También las variantes con los mismos colores (${names})`, `The variants too, in the same colours (${names})`) })) : null,
    el('p', { text: s.export_dir ? tr(`Se guarda en ${s.export_dir}.`, `Saved in ${s.export_dir}.`) : tr('Se guarda en una carpeta «Multicolor» junto a la figura.', 'Saved in a “Multicolor” folder next to the figure.') })],
  buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Exportar', 'Export'), value: 'ok', kind: 'primary' }],
  validate: () => {
    if (height.value && !(Number(height.value) > 0)) return tr('Indica una altura mayor que cero.', 'Enter a height above zero.');
    return boxes.some((b) => b.querySelector('input').checked) ? '' : tr('Marca al menos un formato.', 'Choose at least one format.');
  } });
  if (!r) return;
  $('loading').hidden = false; $('loading').textContent = tr('Escribiendo los archivos…', 'Writing files…');
  try {
    await call('print_setup', { project_id: p.id, height_mm: Number(height.value) || 0, parts: loose.map(({ part, pick }) => ({ part: part.path, color: pick.value === '' ? null : Number(pick.value) })) });
    const out = await call('result_export', { project_id: p.id, formats: boxes.map((b) => b.querySelector('input')).filter((i) => i.checked).map((i) => i.value), variants: variants.checked,
      repair: repair.checked, split: split.checked, skin_depth: Number(depth.value) || null, height_mm: Number(height.value) || null, smooth_borders: smooth.value ? smooth.value === 'yes' : null });
    $('loading').hidden = true;
    const review = out.material_checks?.some(c => !c.verified);
    await modal({ title: review ? tr('Revisa los materiales', 'Check the materials') : tr('Exportado', 'Exported'),
      body: [materialReport(out.material_checks), el('p', { text: out.folder }), el('div', { class: 'files', text: out.files.map((f) => f.split(/[\\/]/).pop()).join('\n') }),
      out.note && !out.material_checks?.length ? el('p', { text: out.note }) : null, out.pieces.length ? el('p', { text: tr(`Piezas sueltas: ${out.pieces.join(', ')}`, `Loose parts: ${out.pieces.join(', ')}`) }) : null,
      ...out.borders.map((c) => el('p', { text: tr(`${c.name}: bordes alisados en ${nf.format(c.cut_faces)} triángulos.`, `${c.name}: borders smoothed on ${nf.format(c.cut_faces)} triangles.`) })),
      ...out.printability.map((c) => solidReport(c)), out.variants_failed.length ? el('p', { text: tr('No se pudieron leer: ', 'Could not be read: ') + out.variants_failed.map((v) => v.name).join(', ') }) : null] });
    await refreshProject(null);
  } catch (err) { fail(err); } finally { $('loading').hidden = true; }
}

// ------------------------------------------------------------------ painting in the view
function setWhat(what) {
  state.what = what;
  document.querySelectorAll('#view-seg button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.what === what)));
  repaint();
}

function setTool(tool) {
  state.tool = tool;
  document.querySelectorAll('#tool-seg button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.tool === tool)));
  $('brush-box').hidden = tool !== 'brush';
  view.setTool(tool);
}

function needColor() {
  if (state.project.palette.length) return true;
  toast(tr('Añade antes un color a la paleta.', 'Add a colour to the palette first.'), 'err');
  selectSide('palette');
  return false;
}

let stroke = null, press = null, hover = 0;

// faces of each piece, built once per cut: what the bucket lights up and fills
function pieceFaces(r) {
  if (!state.pieces || state.pieces.of !== state.regions) {
    const lists = new Map();
    for (let f = 0; f < state.regions.length; f++) { const k = state.regions[f]; if (!lists.has(k)) lists.set(k, []); lists.get(k).push(f); }
    state.pieces = { of: state.regions, lists };
  }
  return state.pieces.lists.get(r) || [];
}

function maskOf(r) {
  const mask = new Uint8Array(state.regions.length);
  for (const f of pieceFaces(r)) mask[f] = 1;
  return mask;
}

async function bucket(h, tool) {
  if (!needColor()) return;
  const pid = state.project.id, color = state.color;
  if (state.what === 'clay' || state.what === 'original') setWhat('color');
  try {
    if (tool === 'region') {
      const r = state.regions[h.face];
      for (const f of pieceFaces(r)) state.labels[f] = color;
      repaint();
      await call('paint', { project_id: pid, color, regions: [r] });
      await refreshProject(null);
    } else {
      await call('paint', { project_id: pid, color, faces: [h.face] });
      await refreshProject('labels');
    }
  } catch (err) { fail(err); await refreshProject('labels'); }
}

view.canvas.addEventListener('pointerdown', (ev) => {
  press = null;
  if (ev.button !== 0 || !state.project || state.job) return;
  if (reviewing() && proposed()) { press = { x: ev.clientX, y: ev.clientY, review: true }; return; }
  if (state.tool === 'orbit') return;
  if (state.tool !== 'brush') { press = { x: ev.clientX, y: ev.clientY, alt: ev.altKey, shift: ev.shiftKey }; return; }
  const h = view.hit(ev);
  if (!h) return;
  if (ev.altKey) { const v = state.labels[h.face]; if (v !== UNSET) { state.color = v; drawPalette(); } return; }
  if (!needColor()) return;
  if (state.what === 'clay' || state.what === 'original') setWhat('color');
  stroke = { points: [], normals: [], color: state.color, last: null };
  view.canvas.setPointerCapture(ev.pointerId);
  dab(h);
});

// a click (the pointer went up where it went down) paints; anything longer was turning the figure
view.canvas.addEventListener('pointerup', (ev) => {
  const p = press;
  press = null;
  if (!p || ev.button !== 0 || Math.hypot(ev.clientX - p.x, ev.clientY - p.y) > 5 || !state.project || state.job) return;
  const h = view.hit(ev);
  if (!h) return;
  if (p.review) { pickPiece(state.regions[h.face]); return; }
  if (p.alt) { const v = state.labels[h.face]; if (v !== UNSET) { state.color = v; drawPalette(); } return; }
  bucket(h, p.shift ? (state.tool === 'region' ? 'patch' : 'region') : state.tool);   // Shift: the other bucket, without changing tool
});

function showPiece(ev) {
  hover = 0;
  if ((state.tool !== 'region' && !proposed()) || !state.project || state.job || ev.buttons) { view.highlight(null); return; }
  const h = view.hit(ev);
  if (!h) { view.highlight(null); state.over = null; return; }
  const r = state.regions[h.face];
  if (state.over === r) return;
  state.over = r;
  view.highlight(pieceFaces(r));
}
view.canvas.addEventListener('pointerleave', () => { state.over = null; view.highlight(null); });

function dab(h) {
  const r = Number($('brush-size').value) / 100 * figureSize();
  if (stroke.last && Math.hypot(h.point[0] - stroke.last[0], h.point[1] - stroke.last[1], h.point[2] - stroke.last[2]) < r * 0.3) return;
  stroke.last = h.point;
  stroke.points.push(h.point.map((v) => Math.round(v * 1000) / 1000)); stroke.normals.push(h.normal.map((v) => Math.round(v * 1000) / 1000));
  for (const f of view.near(h.point, r, h.normal)) state.labels[f] = stroke.color;
  repaint();
}

view.canvas.addEventListener('pointermove', (ev) => {
  if (!stroke) { if ((state.tool === 'region' || proposed()) && !hover) hover = requestAnimationFrame(() => showPiece(ev)); return; }
  const h = view.hit(ev);
  if (h) dab(h);
});

async function endStroke() {
  if (!stroke) return;
  const s = stroke;
  stroke = null;
  try {
    for (let i = 0; i < s.points.length; i += 300) {
      await call('paint', { project_id: state.project.id, color: s.color, brush: { points: s.points.slice(i, i + 300), normals: s.normals.slice(i, i + 300), radius_mm: Number($('brush-size').value) / 100 * figureSize() } });
    }
    await refreshProject('labels');
  } catch (err) { fail(err); await refreshProject('labels'); }
}
view.canvas.addEventListener('pointerup', endStroke);
view.canvas.addEventListener('pointercancel', endStroke);
view.canvas.addEventListener('contextmenu', (ev) => ev.preventDefault());

const SPARE = ['#f5f5f5', '#161616', '#c12e1f', '#f4ee2a', '#1f5fc4', '#00ae42', '#ff6a13', '#f1c6a5', '#8e9089', '#5e43b7', '#9d432c', '#f55a74'];
// the figure's size (its diagonal, in its own units): what the brush and the smallest patch are a share of
function figureSize() { const m = state.project && state.project.mesh; return m ? Math.hypot(...m.size_mm) : 1; }

// ------------------------------------------------------------------ settings
// The figures coloured by hand and how well each run of the vision model did on them.
async function openBench() {
  const b = await call('bench_list');
  const rows = b.runs.map((r) => el('tr', {}, el('th', { scope: 'row' }, r.name), el('td', {}, fmtDate(r.when)), el('td', {}, `${r.measured} / ${r.figures}`), el('td', {}, r.match === null ? '—' : `${nf.format(Math.round(r.match * 1000) / 10)} %`)));
  const name = el('input', { type: 'text', class: 'h-campo', maxlength: '120', placeholder: tr('Nombre de la evaluación', 'Name of the run') });
  const r = await modal({ title: tr('Banco de coloreado', 'Colouring bench'), body: [
    el('p', { text: b.figures.length ? tr(`Figuras coloreadas a mano: ${b.figures.map((f) => f.name).join(', ')}.`, `Figures coloured by hand: ${b.figures.map((f) => f.name).join(', ')}.`)
      : tr('Guarda una versión coloreada a mano y pulsa «Al banco» en ella.', 'Save a version coloured by hand and press “To the bench” on it.') }),
    rows.length ? el('table', { class: 'solids' }, el('thead', {}, el('tr', {}, [tr('Evaluación', 'Run'), tr('Fecha', 'Date'), tr('Figuras', 'Figures'), tr('Superficie acertada', 'Surface right')].map((t) => el('th', { scope: 'col' }, t)))), el('tbody', {}, rows)) : null,
    b.figures.length ? el('label', { class: 'field' }, el('span', { text: tr('Evaluar ahora: el modelo colorea una copia de cada figura', 'Measure now: the model colours a copy of each figure') }), name) : null],
  buttons: [{ label: tr('Cerrar', 'Close'), value: null }, ...(b.figures.length ? [{ label: tr('Evaluar', 'Measure'), value: 'ok', kind: 'primary' }] : [])] });
  if (!r) return;
  try { await call('bench_run', { name: name.value.trim() }); toast(tr('Evaluación en cola.', 'Run queued.'), 'ok'); loadProjects(); } catch (err) { fail(err); }
}

async function openSettings() {
  const s = state.settings = await call('settings_get');
  const area = (value, rows = 2) => el('textarea', { class: 'h-campo', rows: String(rows) }, value.join('\n'));
  const lib = area(s.library_dirs), refs = area(s.reference_dirs), photos = area(s.photo_dirs);
  const colors = el('input', { type: 'number', class: 'h-campo', min: '2', max: '16', value: String(s.colors) });
  const detail = el('input', { type: 'number', class: 'h-campo', min: '0', max: '20', step: '0.1', value: String(s.min_patch) });
  const rounds = el('input', { type: 'number', class: 'h-campo', min: '0', max: '6', value: String(s.director_rounds) });
  const out = el('input', { type: 'text', class: 'h-campo', value: s.export_dir, placeholder: tr('Vacío: carpeta «Multicolor» junto a cada figura', 'Empty: a “Multicolor” folder next to each figure') });
  const url = el('input', { type: 'text', class: 'h-campo', value: s.llm_url, placeholder: tr('Vacío: el modelo de visión de la familia', 'Empty: the vision model of the family') });
  const model = el('input', { type: 'text', class: 'h-campo', value: s.llm_model, placeholder: tr('Modelo, si el servidor lo pide', 'Model, if the server asks for one') });
  const web = el('input', { type: 'checkbox', class: 'h-int', checked: s.web_references });
  const lines = (t) => t.value.split('\n').map((v) => v.trim()).filter(Boolean);
  const st = state.status || {};
  const r = await modal({ title: tr('Ajustes', 'Settings'), wide: true, body: [
    el('label', { class: 'field wide' }, el('span', { text: tr('Carpetas con tus figuras (STL), una por línea', 'Folders with your figures (STL), one per line') }), lib),
    el('label', { class: 'field wide' }, el('span', { text: tr('Carpetas con modelos con texturas e imágenes de referencia', 'Folders with textured models and reference pictures') }), refs),
    el('label', { class: 'field wide' }, el('span', { text: tr('Carpetas con una foto por figura, con su mismo nombre', 'Folders with a photo per figure, under the same name') }), photos),
    el('label', { class: 'field' }, el('span', { text: tr('Colores por figura', 'Colours per figure') }), colors),
    el('label', { class: 'field' }, el('span', { text: tr('Mancha más pequeña (% del tamaño de la figura)', 'Smallest patch (% of the figure size)') }), detail),
    el('label', { class: 'field' }, el('span', { text: tr('Veces que el modelo revisa su coloreado', 'Times the model reviews its colouring') }), rounds),
    el('label', { class: 'field wide' }, el('span', { text: tr('Carpeta de exportación', 'Export folder') }), out),
    el('label', { class: 'field wide' }, el('span', { title: st.model?.reason || '', text: tr('Modelo de visión', 'Vision model') + (st.model ? (st.model.available ? ` (${st.model.model})` : tr(' (apagado)', ' (off)')) : '') }), url, model),
    el('label', { class: 'check wide' }, web, el('span', { text: tr('Buscar en internet una imagen del personaje si la figura no tiene referencias', 'Look online for a picture of the character when a figure has no references') })),
    el('p', { class: 'nota', text: st.blender ? `Blender: ${st.blender}` : tr('Sin Blender no se pueden leer FBX ni .blend.', 'Without Blender, FBX and .blend cannot be read.') })],
  buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Guardar', 'Save'), value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try {
    state.settings = await call('settings_set', { changes: { library_dirs: lines(lib), reference_dirs: lines(refs), photo_dirs: lines(photos), colors: Number(colors.value),
      min_patch: Number(detail.value), web_references: web.checked, director_rounds: Number(rounds.value), export_dir: out.value.trim(), llm_url: url.value.trim(), llm_model: model.value.trim() } });
    state.status = await api('/api/status');
    toast(tr('Ajustes guardados.', 'Settings saved.'), 'ok');
    await loadLibrary(true);
    refreshButtons();
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ wiring
const arrows = (tabs, pick) => tabs.forEach((tab) => {
  tab.addEventListener('click', () => pick(tab));
  tab.addEventListener('keydown', (event) => {
    const seen = tabs.filter((t) => !t.hidden), at = seen.indexOf(tab);
    const target = { Home: seen[0], End: seen.at(-1), ArrowLeft: seen.at(at - 1), ArrowRight: seen[(at + 1) % seen.length] }[event.key];
    if (!target) return;
    event.preventDefault();
    pick(target);
    target.focus();
  });
});
function choose(tabs, chosen) {
  for (const tab of tabs) {
    const active = tab === chosen;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !active;
  }
}
const tabs = [...document.querySelectorAll('#browser [data-tab]')], sides = [...document.querySelectorAll('#right-tabs [data-side]')];
function selectTab(name) {
  choose(tabs, tabs.find((tab) => tab.dataset.tab === name));
  if (name === 'projects') loadProjects();
}
function selectSide(name) {
  const tab = sides.find((t) => t.dataset.side === name);
  if (!tab || tab.getAttribute('aria-selected') === 'true') return;
  choose(sides, tab);
  if (name === 'figure' && state.project) loadVersions();
}
arrows(tabs, (tab) => selectTab(tab.dataset.tab));
arrows(sides, (tab) => selectSide(tab.dataset.side));

// on a phone one part is seen at a time: the figures, the figure, or what is said of it
function showPlace(name, side = '') {
  $('layout').dataset.ve = name;
  if (side) selectSide(side);
  for (const b of $('places').children) b.setAttribute('aria-pressed', String(b.dataset.ve === name && (!side || b.dataset.side === side)));
}
$('places').addEventListener('click', (ev) => { const b = ev.target.closest('button'); if (b) showPlace(b.dataset.ve, b.dataset.side); });

$('angles').addEventListener('click', (ev) => { const b = ev.target.closest('button'); if (b) view.look(b.dataset.angle); });
function toggleSizes(on = !state.sizes) {
  state.sizes = on;
  $('btn-sizes').setAttribute('aria-pressed', String(on));
  store('sizes', on);
  view.setSizes(on && state.project ? state.project.print_setup.size_mm : null);
}
$('btn-sizes').addEventListener('click', () => toggleSizes());
state.sizes = !!store('sizes');
$('btn-sizes').setAttribute('aria-pressed', String(state.sizes));

function setTheme(theme) {
  if (theme === 'light') document.documentElement.dataset.theme = 'light';
  else delete document.documentElement.dataset.theme;
  store('theme', theme);
  repaint();
}
$('btn-more').addEventListener('click', (ev) => {
  const light = document.documentElement.dataset.theme === 'light';
  menu(ev.currentTarget, [...($('btn-settings').offsetParent ? [] : [[tr('Ajustes', 'Settings'), () => openSettings().catch(fail)]]), [tr('Banco de coloreado', 'Colouring bench'), () => openBench().catch(fail)],
    [tr('Procedimientos para agentes', 'Procedures for agents'), () => window.open('/api/agent/skills/page', '_blank', 'noopener')], null,
    [light ? tr('Aspecto oscuro', 'Dark look') : tr('Aspecto claro', 'Light look'), () => setTheme(light ? 'dark' : 'light')]]);
});

let searchTimer = null;
$('lib-search').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => loadLibrary(), 250); });
$('lib-group').addEventListener('change', (ev) => { state.group = ev.target.value; store('group', state.group); loadLibrary(); });
$('lib-refresh').addEventListener('click', () => loadLibrary(true));
async function pickSharedFile(projectId) {
  const title = projectId ? tr('Añadir archivo compartido', 'Add shared file') : tr('Abrir archivo compartido', 'Open shared file');
  const projects = el('select', { class: 'h-sel', disabled: true });
  const query = el('input', { type: 'search', class: 'h-campo', disabled: true });
  const status = el('p', { class: 'nota', role: 'status' });
  const list = el('div', { class: 'family-picker-results' });
  const address = el('input', { type: 'text', class: 'h-campo', placeholder: 'hoard://atlas/file/…' });
  const retry = el('button', { type: 'button', class: 'h-btn h-btn-s', hidden: true }, tr('Reintentar', 'Retry'));
  const more = el('button', { type: 'button', class: 'h-btn h-btn-s', hidden: true }, tr('Más archivos', 'More files'));
  const preferred = (projectId ? state.project?.family_project?.uri : null) || store('shared-project');
  let dialog, chosen, timer;
  let request = 0;
  let nextOffset = 0;

  async function find(offset = 0) {
    const id = ++request;
    retry.hidden = true;
    more.hidden = true;
    if (!offset) list.replaceChildren();
    if (!projects.value) return;
    status.textContent = tr('Buscando archivos…', 'Looking for files…');
    try {
      const result = await call('family_find', { project_uri: projects.value, query: query.value.trim(),
        kind: projectId ? 'reference' : 'figure', offset });
      if (id !== request || !dialog.open) return;
      for (const file of result.files) {
        list.append(el('button', { class: 'h-fila', type: 'button', onclick: () => {
          chosen = file.uri;
          store('shared-project', projects.value);
          dialog.close();
        } }, file.title, file.title === file.name ? null : el('small', {}, file.name)));
      }
      nextOffset = result.next_offset;
      more.hidden = nextOffset === null;
      status.textContent = list.childElementCount ? '' : (more.hidden
        ? tr('No hay archivos compatibles.', 'No compatible files.')
        : tr('Hay más archivos en este proyecto.', 'There are more files in this project.'));
    } catch {
      if (id !== request || !dialog.open) return;
      status.textContent = tr('No se pudieron cargar los archivos.', 'The files could not be loaded.');
      retry.hidden = false;
    }
  }

  async function loadProjects() {
    retry.hidden = true;
    status.textContent = tr('Cargando proyectos compartidos…', 'Loading shared projects…');
    try {
      const result = await call('family_find');
      if (!dialog.open) return;
      if (!result.projects.length) {
        status.textContent = tr('No hay proyectos compartidos disponibles.', 'No shared projects available.');
        return;
      }
      projects.replaceChildren(...result.projects.map((project) => el('option', { value: project.uri }, project.name)));
      if (result.projects.some((project) => project.uri === preferred)) projects.value = preferred;
      projects.disabled = false;
      query.disabled = false;
      await find();
    } catch {
      if (!dialog.open) return;
      status.textContent = tr('No se pudo cargar el catálogo de archivos compartidos.', 'The shared file catalogue could not be loaded.');
      retry.hidden = false;
    }
  }

  projects.addEventListener('change', () => { clearTimeout(timer); find(); });
  query.addEventListener('input', () => {
    clearTimeout(timer);
    request++;
    timer = setTimeout(find, 250);
  });
  retry.addEventListener('click', () => projects.disabled ? loadProjects() : find());
  more.addEventListener('click', () => find(nextOffset));

  const action = await modal({ title, body: [
    el('label', { class: 'field' }, tr('Proyecto compartido', 'Shared project'), projects),
    el('label', { class: 'field' }, tr('Buscar archivo', 'Find file'), query),
    status, retry, list, more,
    el('details', {}, el('summary', {}, tr('Usar una dirección', 'Use an address')),
      el('label', { class: 'field' }, tr('Dirección de familia', 'Family address'), address),
      el('button', { type: 'submit', class: 'h-btn h-btn-s', value: 'use' }, tr('Abrir por dirección', 'Open by address')))],
    validate: () => address.value.trim() ? '' : tr('Escribe la dirección del archivo.', 'Enter the file address.'),
    onOpen: (node) => { dialog = node; loadProjects(); }
  });
  clearTimeout(timer);
  return chosen || (action?.value === 'use' ? address.value.trim() : '');
}

async function importSharedFile(projectId = null, uri = '') {
  uri = uri || await pickSharedFile(projectId);
  if (!uri) return;
  $('loading').textContent = tr('Abriendo archivo compartido…', 'Opening shared file…');
  $('loading').hidden = false;
  try {
    const result = await call('family_import', { uri, project_id: projectId });
    if (!projectId) await openProject(result.project_id);
    else if (state.project?.id === projectId) await refreshProject(null);
  } catch (err) {
    fail(err);
  } finally {
    $('loading').hidden = true;
  }
}
$('open-more').addEventListener('click', (ev) => menu(ev.currentTarget, [
  [tr('Abrir de un proyecto compartido', 'Open from a shared project'), () => importSharedFile()],
  [tr('Lotes anteriores', 'Earlier batches'), () => $('batch-open').click()]]));
$('ref-family').addEventListener('click', () => importSharedFile(state.project?.id));
$('figure-import').addEventListener('click', () => $('figure-file').click());
$('figure-file').addEventListener('change', (event) => {
  const file = event.target.files[0];
  event.target.value = '';
  if (file) openFile(file);
});
async function openFile(file) {
  const button = $('figure-import');
  button.disabled = true;
  button.textContent = tr('Importando…', 'Importing…');
  try {
    const project = await api('/api/projects/import?name=' + encodeURIComponent(file.name), { method: 'POST', raw: file });
    selectTab('projects');
    await openProject(project.id);
    if (project.split_triangles) toast(tr(
      'Se ha aproximado la pintura subdividida a un color por triángulo.',
      'Subdivided paint was approximated to one colour per triangle.'
    ));
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
    button.textContent = tr('Abrir archivo', 'Open file');
  }
}
document.querySelectorAll('#view-seg button:not(#view-original)').forEach((b) =>
  b.addEventListener('click', () => setWhat(b.dataset.what)));
$('view-original').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  const project = state.project;
  if (!project) return;
  if (state.what === 'original') return setWhat('color');
  if (state.originalLabels) return setWhat('original');
  button.disabled = true;
  try {
    const data = await binary('/api/projects/' + project.id + '/faces/original.bin');
    if (state.project?.id !== project.id) return;
    state.originalLabels = new Uint8Array(data);
    setWhat('original');
  } catch (err) {
    fail(err);
  } finally {
    button.disabled = false;
  }
});
document.querySelectorAll('#tool-seg button').forEach((b) => b.addEventListener('click', () => setTool(b.dataset.tool)));
function brushLabel() {
  const share = Number($('brush-size').value), setup = state.project?.print_setup;
  $('brush-mm').textContent = setup?.diagonal_mm ? `${nf.format(Number((share / 100 * setup.diagonal_mm).toFixed(1)))} mm` : `${share.toFixed(1)} %`;
}
$('brush-size').addEventListener('input', brushLabel);
$('btn-undo').addEventListener('click', async () => { try { await call('paint_undo', { project_id: state.project.id }); await refreshProject('labels'); } catch (err) { fail(err); } });
$('btn-color').addEventListener('click', () => startColor());
$('empty-open').addEventListener('click', () => $('figure-file').click());
$('btn-clean').addEventListener('click', async () => {
  try { const out = await call('clean', { project_id: state.project.id }); toast(out.islands_removed ? tr(`${out.islands_removed} manchas pequeñas quitadas.`, `${out.islands_removed} small patches removed.`) : tr('Bordes rectos. No había manchas pequeñas.', 'Borders straightened. There were no small patches.'), 'ok'); await refreshProject('labels'); } catch (err) { fail(err); }
});
$('btn-compare').addEventListener('click', () => {
  const pid = state.project.id;
  const title = tr('Comparar antes y después', 'Compare before and after');
  const angle = el('select', { class: 'h-sel' },
    el('option', { value: 'iso' }, tr('Isométrica', 'Isometric')),
    el('option', { value: 'front' }, tr('Frontal', 'Front')),
    el('option', { value: 'back' }, tr('Trasera', 'Back')));
  const status = el('p', { class: 'nota', role: 'status' });
  const image = el('img', { class: 'sheet', alt: tr('Figura original y figura coloreada', 'Original figure and painted figure') });
  const draw = () => {
    status.textContent = tr('Cargando comparación…', 'Loading comparison…');
    image.src = '/api/projects/' + pid + '/look.png?what=compare&size=700&view=' + angle.value + '&stamp=' + Date.now();
  };
  angle.addEventListener('change', draw);
  image.addEventListener('load', () => { status.textContent = ''; });
  image.addEventListener('error', () => {
    status.textContent = tr('No se pudo mostrar la comparación.', 'The comparison could not be displayed.');
  });
  modal({ title, wide: true, body: [el('label', { class: 'field' }, tr('Vista', 'View'), angle),
    el('div', { class: 'lados' }, el('span', {}, tr('Original', 'Original')),
      el('span', {}, tr('Coloreada', 'Painted'))), image, status], onOpen: draw });
});
$('btn-export').addEventListener('click', exportDialog);
$('btn-settings').addEventListener('click', () => openSettings().catch(fail));
$('btn-bench').addEventListener('click', () => openBench().catch(fail));
$('job-cancel').addEventListener('click', async () => { if (state.job) { try { await call('job_cancel', { job_id: state.job }); } catch (err) { fail(err); } } });
$('pal-copy').addEventListener('click', async () => {
  const pid = state.project.id;
  try {
    const { projects } = await call('project_list');
    const choices = projects.filter((project) => project.id !== pid && project.palette.length);
    if (!choices.length) return toast(tr('Aún no hay otras paletas.', 'There are no other palettes yet.'));
    const source = el('select', { class: 'h-sel' }, choices.map((project) => el('option', { value: project.id }, project.name)));
    const match = el('select', { class: 'h-sel' },
      el('option', { value: 'nearest' }, tr('Por color más parecido', 'By nearest colour')),
      el('option', { value: 'position' }, tr('Por posición en la paleta', 'By palette slot')));
    const action = await modal({ title: tr('Usar otra paleta', 'Use another palette'),
      body: [el('label', { class: 'field' }, tr('Proyecto de origen', 'Source project'), source),
        el('label', { class: 'field' }, tr('Reasignar las caras pintadas', 'Remap painted faces'), match)],
      buttons: [{ label: tr('Cancelar', 'Cancel'), value: null },
        { label: tr('Usar paleta', 'Use palette'), value: 'apply', kind: 'primary' }] });
    if (action?.value !== 'apply' || state.project?.id !== pid) return;
    await call('palette_copy', { project_id: pid, source_project_id: source.value, match: match.value });
    if (state.project?.id === pid) await refreshProject('labels');
  } catch (err) { fail(err); }
});
$('pal-add').addEventListener('click', async () => {
  const p = state.project;
  const used = p.palette.map((c) => c.hex);
  const next = SPARE.find((h) => !used.includes(h)) || '#808080';
  try { await setProject(await call('palette_set', { project_id: p.id, colors: [...p.palette.map(() => null), { hex: next }] })); state.color = state.project.palette.length - 1; drawPalette(); } catch (err) { fail(err); }
});
$('pal-n').addEventListener('change', async (ev) => {
  const n = Number(ev.target.value), p = state.project;
  if (!n || n === p.palette.length) return;
  if (n < p.palette.length && !await confirmBox(tr(`¿Dejarla en ${n} colores?`, `Bring it down to ${n} colours?`), p.has_model_colors && p.method === 'model' ? tr('Se vuelven a elegir desde la textura del modelo.', 'They are chosen again from the texture of the model.') : tr('Se funden los más parecidos.', 'The most alike are merged.'), tr('Reducir', 'Reduce'))) { ev.target.value = p.palette.length; return; }
  try { const out = await call('palette_set', { project_id: p.id, count: n }); state.project = out; await loadFaces('labels'); await setProject(out); } catch (err) { fail(err); }
});
$('reg-detail').addEventListener('change', async (ev) => {
  $('loading').hidden = false; $('loading').textContent = tr('Cortando la figura en piezas…', 'Cutting the figure into parts…');
  try { await call('regions_set', { project_id: state.project.id, detail: Number(ev.target.value) }); await refreshProject('regions'); setWhat('regions'); } catch (err) { fail(err); } finally { $('loading').hidden = true; }
});
$('ref-find').addEventListener('click', findRefs);
$('ref-web').addEventListener('click', async () => {
  $('loading').hidden = false; $('loading').textContent = tr('Buscando una imagen del personaje…', 'Looking for a picture of the character…');
  try {
    const found = await call('source_fetch', { project_id: state.project.id });
    toast(tr(`Añadida ${found.name}. Si no es el personaje, quítala.`, `${found.name} added. Remove it if it is not the character.`), 'ok', 6000);
    await refreshProject(null);
  } catch (err) { fail(err); } finally { $('loading').hidden = true; }
});
$('ref-path').addEventListener('click', async () => {
  const input = el('input', { type: 'text', class: 'h-campo', placeholder: tr('C:\\…\\modelo.fbx, una imagen o una carpeta', 'C:\\…\\model.fbx, a picture or a folder'), autocomplete: 'off' });
  const r = await modal({ title: tr('Añadir por ruta', 'Add by path'), body: [el('p', { text: tr('Un modelo con texturas (OBJ, GLB, DAE, FBX, .blend), una imagen o una carpeta con ellos.', 'A textured model (OBJ, GLB, DAE, FBX, .blend), a picture or a folder with them.') }), input],
    buttons: [{ label: tr('Cancelar', 'Cancel'), value: null }, { label: tr('Añadir', 'Add'), value: 'ok', kind: 'primary' }], onOpen: () => input.focus(), validate: () => (input.value.trim() ? '' : tr('Escribe una ruta.', 'Type a path.')) });
  if (r) addRefPath(input.value.trim().replace(/^"|"$/g, ''));
});
$('ref-file').addEventListener('click', () => $('ref-input').click());
$('ref-input').addEventListener('change', (ev) => { uploadImages([...ev.target.files]); ev.target.value = ''; });
const drop = $('ref-drop');
const hasFiles = (ev) => [...(ev.dataTransfer?.types || [])].includes('Files');
document.addEventListener('dragover', (ev) => { if (!hasFiles(ev)) return; ev.preventDefault(); drop.classList.add('over'); });
document.addEventListener('dragleave', (ev) => { if (!ev.relatedTarget) drop.classList.remove('over'); });
document.addEventListener('drop', (ev) => {
  drop.classList.remove('over');
  if (!hasFiles(ev) || ev.defaultPrevented) return;
  ev.preventDefault();
  const files = [...ev.dataTransfer.files], figure = files.find((f) => /\.(stl|3mf|glb|gltf|obj)$/i.test(f.name));
  if (figure) openFile(figure);
  else if (state.project) { selectSide('refs'); uploadImages(files); }
  else toast(tr('Abre antes una figura: las imágenes son sus referencias.', 'Open a figure first: pictures are its references.'));
});
document.addEventListener('paste', (ev) => {
  if (!state.project || isTyping(ev)) return;
  const files = [...(ev.clipboardData ? ev.clipboardData.files : [])].filter((f) => f.type.startsWith('image/'));
  if (files.length) { ev.preventDefault(); uploadImages(files); }
});
document.addEventListener('keydown', (ev) => {
  if (isTyping(ev) || !state.project || document.querySelector('dialog[open]')) return;
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') { ev.preventDefault(); $('btn-undo').click(); return; }
  const tools = { g: 'orbit', r: 'region', m: 'patch', p: 'brush' };
  if (tools[ev.key.toLowerCase()] && !ev.ctrlKey && !ev.metaKey) setTool(tools[ev.key.toLowerCase()]);
  const n = Number(ev.key);
  if (n >= 1 && n <= state.project.palette.length) pickInk(n - 1);
});

// ------------------------------------------------------------------ Ctrl K, Space and what is dragged in from another app
const here = (things) => !!state.project && things.every((x) => x.uri === state.project.uri), idle = (things) => here(things) && !state.job;
window.hoardGestures = Object.assign(window.hoardGestures || {}, {
  ctrlK: true,
  open: (thing) => { if (!thing.uri?.startsWith('hoard://nikias/project/')) return false; openProject(thing.id); return true; },
  actions: [
    { id: 'open-file', title: { es: 'Abrir un archivo', en: 'Open a file' }, icon: 'plus', when: (things) => !things.length || here(things), keywords: 'stl 3mf glb obj importar import', run: () => $('figure-file').click() },
    { id: 'colour', title: { es: 'Colorear la figura', en: 'Colour the figure' }, keywords: 'ia pintar paint', when: (things) => idle(things) && !$('btn-color').disabled, run: () => startColor() },
    { id: 'export', title: { es: 'Exportar para imprimir', en: 'Export to print' }, icon: 'save', keywords: '3mf laminador slicer', when: (things) => idle(things) && !$('btn-export').disabled, run: exportDialog },
    { id: 'clean', title: { es: 'Limpiar bordes y manchas', en: 'Clean borders and patches' }, when: (things) => idle(things) && !$('btn-clean').disabled, run: () => $('btn-clean').click() },
    { id: 'compare', title: { es: 'Comparar antes y después', en: 'Compare before and after' }, icon: 'eye', when: (things) => here(things) && !$('btn-compare').disabled, run: () => $('btn-compare').click() },
    { id: 'undo', title: { es: 'Deshacer el último color', en: 'Undo the last colour' }, keys: 'Ctrl Z', when: (things) => here(things) && !$('btn-undo').disabled, run: () => $('btn-undo').click() },
    { id: 'sizes', title: { es: 'Ver las cotas', en: 'Show the sizes' }, keywords: 'medidas mm', when: here, run: () => toggleSizes() },
    { id: 'variant', title: { es: 'Crear una variante', en: 'Create a variant' }, icon: 'copy', when: here, run: () => $('variant-create').click() },
    { id: 'orbit', title: { es: 'Girar', en: 'Orbit' }, keys: 'G', when: here, run: () => setTool('orbit') },
    { id: 'part', title: { es: 'Pintar piezas', en: 'Paint parts' }, keys: 'R', when: here, run: () => setTool('region') },
    { id: 'patch', title: { es: 'Pintar manchas', en: 'Paint patches' }, keys: 'M', when: here, run: () => setTool('patch') },
    { id: 'brush', title: { es: 'Pincel', en: 'Brush' }, keys: 'P', when: here, run: () => setTool('brush') },
    { id: 'settings', title: { es: 'Ajustes', en: 'Settings' }, when: (things) => !things.length || here(things), run: () => openSettings().catch(fail) },
  ],
});
document.addEventListener('hoard-converted', () => { loadProjects(); if (state.project && !state.job) refreshProject(null).catch(fail); });

(async function boot() {
  try {
    [state.status, state.settings] = await Promise.all([api('/api/status'), call('settings_get')]);
  } catch (err) { fail(err); }
  refreshButtons();
  initReview({ project: () => state.project, pieceName, pieceFaces, share: (n) => state.pieceRows?.find((r) => r.id === n)?.share || 0, tab: selectSide,
    spot: (n) => { view.only(n === null ? null : maskOf(n)); repaint(); }, repaint, changed: refreshButtons, refresh: () => refreshProject('labels').catch(fail) });
  initBatches({ openProject, selection: batchSelection, library: () => state.library, group: () => state.group });
  resumeBatch(state.status);
  const job = state.status?.jobs?.find((j) => !j.kind.startsWith('batch'));
  if (job) watchJob(job);
  const library = loadLibrary();
  loadProjects();
  if (location.hash) await routeAddress();
  else if (store('last')) await openProject(store('last'));
  await library;
})();
