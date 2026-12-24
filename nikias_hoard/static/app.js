// Nikias's Hoard studio: library, the 3-D view with one colour per face, palette, references and exports.
import * as THREE from 'three';
import { OrbitControls } from '/vendor/three/OrbitControls.js';
import { enhance } from '/api/family/uri-links.js';
import { lang, tr, translateStatic } from '/i18n.js';
import { initBatches, resumeBatch } from '/batches.js';
import { materialReport } from '/materials.js';
import { initReview, openReview, pickPiece, proposed, refreshReview } from '/review.js';
import { $, el, api, toast, fail, modal, askText, confirmBox, nf, store, isTyping, fmtDate, ApiError } from '/ui.js';

translateStatic();
const UNSET = 255;
const state = { library: null, project: null, settings: null, status: null, what: 'color', tool: 'orbit', color: 0, job: null,
  labels: null, regions: null, group: store('group') || '' };

const call = (name, args = {}) => api('/api/ui/call', { method: 'POST', body: { name, arguments: args } });
const hexRgb = (hex) => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
const lin = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };

// ------------------------------------------------------------------ 3-D view
const view = (() => {
  const host = $('viewport');
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100000);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.12;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x3a3640, 1.25));
  const key = new THREE.DirectionalLight(0xffffff, 1.9);
  scene.add(key);
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.78, metalness: 0.0, side: THREE.DoubleSide });
  const ray = new THREE.Raycaster();
  let mesh = null, colors = null, centroids = null, normals = null, faces = 0, radius = 1, dirty = true, box = null, sizes = null;

  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    dirty = true;
  }
  new ResizeObserver(resize).observe(host);
  controls.addEventListener('change', () => { dirty = true; });
  (function loop() {
    requestAnimationFrame(loop);
    controls.update();
    if (!dirty) return;
    dirty = false;
    key.position.copy(camera.position).add(new THREE.Vector3(0, 0, camera.position.length() * 0.6));
    renderer.render(scene, camera);
    drawSizes();
  })();

  // figure.bin: "NKS1", point count, face count, points (float32 xyz), faces (uint32 abc)
  function show(buffer) {
    clear();
    const head = new Uint32Array(buffer, 4, 2);
    const nv = head[0], nf_ = head[1];
    const P = new Float32Array(buffer, 12, nv * 3);
    const F = new Uint32Array(buffer, 12 + nv * 12, nf_ * 3);
    const vn = new Float32Array(nv * 3);
    const pos = new Float32Array(nf_ * 9), nor = new Float32Array(nf_ * 9);
    centroids = new Float32Array(nf_ * 3); normals = new Float32Array(nf_ * 3);
    for (let f = 0; f < nf_; f++) {
      const a = F[3 * f] * 3, b = F[3 * f + 1] * 3, c = F[3 * f + 2] * 3;
      const ux = P[b] - P[a], uy = P[b + 1] - P[a + 1], uz = P[b + 2] - P[a + 2];
      const vx = P[c] - P[a], vy = P[c + 1] - P[a + 1], vz = P[c + 2] - P[a + 2];
      const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
      vn[a] += nx; vn[a + 1] += ny; vn[a + 2] += nz; vn[b] += nx; vn[b + 1] += ny; vn[b + 2] += nz; vn[c] += nx; vn[c + 1] += ny; vn[c + 2] += nz;
      const len = Math.hypot(nx, ny, nz) || 1;
      normals[3 * f] = nx / len; normals[3 * f + 1] = ny / len; normals[3 * f + 2] = nz / len;
      for (let k = 0; k < 3; k++) centroids[3 * f + k] = (P[a + k] + P[b + k] + P[c + k]) / 3;
      pos.set(P.subarray(a, a + 3), 9 * f); pos.set(P.subarray(b, b + 3), 9 * f + 3); pos.set(P.subarray(c, c + 3), 9 * f + 6);
    }
    for (let f = 0; f < nf_; f++) {
      for (let k = 0; k < 3; k++) {
        const v = F[3 * f + k] * 3;
        const len = Math.hypot(vn[v], vn[v + 1], vn[v + 2]) || 1;
        nor[9 * f + 3 * k] = vn[v] / len; nor[9 * f + 3 * k + 1] = vn[v + 1] / len; nor[9 * f + 3 * k + 2] = vn[v + 2] / len;
      }
    }
    faces = nf_;
    colors = new Float32Array(nf_ * 9).fill(0.6);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.computeBoundingSphere();
    geo.computeBoundingBox();
    box = geo.boundingBox;
    mesh = new THREE.Mesh(geo, material);
    scene.add(mesh);
    const s = geo.boundingSphere;
    radius = s.radius;
    camera.near = s.radius / 400; camera.far = s.radius * 60;
    camera.updateProjectionMatrix();
    look('iso');
  }

  const VIEWS = { iso: [0.5, -0.78, 0.36], front: [0, -1, 0.06], side: [1, 0, 0.06], back: [0, 1, 0.06] };
  function look(name) {
    if (!mesh) return;
    const s = mesh.geometry.boundingSphere;
    controls.target.copy(s.center);
    camera.position.copy(s.center).add(new THREE.Vector3(...VIEWS[name]).normalize()
      .multiplyScalar(s.radius / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.05));
    dirty = true;
  }

  // The size it prints at: three lines on the edges of its box nearest to the viewer, in millimetres.
  function setSizes(mm) { sizes = mm; dirty = true; }
  function drawSizes() {
    const drawing = $('sizes');
    if (!sizes || !mesh) { if (drawing.childElementCount) drawing.replaceChildren(); return; }
    const { min, max } = box, gap = Math.max(max.x - min.x, max.y - min.y, max.z - min.z) * 0.06;
    const seen = camera.position.clone().sub(controls.target);
    const x = seen.x < 0 ? min.x - gap : max.x + gap, y = seen.y < 0 ? min.y - gap : max.y + gap, away = seen.x < 0 ? max.x + gap : min.x - gap;
    const at = (...p) => { const v = new THREE.Vector3(...p).project(camera); return [(v.x + 1) / 2 * host.clientWidth, (1 - v.y) / 2 * host.clientHeight]; };
    const mark = (name, props, text) => {
      const n = document.createElementNS('http://www.w3.org/2000/svg', name);
      for (const [k, v] of Object.entries(props)) n.setAttribute(k, v.toFixed(1));
      if (text) n.textContent = text;
      return n;
    };
    drawing.replaceChildren(...[[at(min.x, y, min.z), at(max.x, y, min.z), sizes[0]], [at(x, min.y, min.z), at(x, max.y, min.z), sizes[1]], [at(away, y, min.z), at(away, y, max.z), sizes[2]]]
      .filter(([a, b]) => Math.hypot(b[0] - a[0], b[1] - a[1]) > 26)
      .flatMap(([a, b, mm]) => {
        const long = Math.hypot(b[0] - a[0], b[1] - a[1]), ux = (b[0] - a[0]) / long * 5, uy = (b[1] - a[1]) / long * 5;
        return [[a, b], ...[a, b].map((p) => [[p[0] - uy, p[1] + ux], [p[0] + uy, p[1] - ux]])].map(([p, q]) => mark('line', { x1: p[0], y1: p[1], x2: q[0], y2: q[1] }))
          .concat(mark('text', { x: Math.min(Math.max((a[0] + b[0]) / 2, 34), host.clientWidth - 34), y: Math.min((a[1] + b[1]) / 2 + 4, host.clientHeight - 6) }, nf.format(Math.round(mm * 10) / 10) + ' mm'));
      }));
  }

  // table: Float32Array of linear rgb per index; value: per-face index array
  function paint(value, table, fallback) {
    if (!mesh) return;
    for (let f = 0; f < faces; f++) {
      const k = value ? value[f] * 3 : -1;
      const r = k >= 0 && k < table.length ? table[k] : fallback[0], g = k >= 0 && k < table.length ? table[k + 1] : fallback[1],
        b = k >= 0 && k < table.length ? table[k + 2] : fallback[2];
      const o = 9 * f;
      colors[o] = colors[o + 3] = colors[o + 6] = r; colors[o + 1] = colors[o + 4] = colors[o + 7] = g; colors[o + 2] = colors[o + 5] = colors[o + 8] = b;
    }
    mesh.geometry.attributes.color.needsUpdate = true;
    dirty = true;
    lit = null;
    if (litFaces) highlight(litFaces);
  }

  // the piece under the cursor, shown lighter so a click's reach is seen before clicking
  let lit = null, litFaces = null;
  function highlight(list) {
    if (!mesh) return;
    if (lit) { for (let n = 0; n < lit.faces.length; n++) colors.set(lit.saved.subarray(9 * n, 9 * n + 9), 9 * lit.faces[n]); lit = null; }
    litFaces = list && list.length ? list : null;
    if (litFaces) {
      const saved = new Float32Array(9 * litFaces.length);
      for (let n = 0; n < litFaces.length; n++) {
        const o = 9 * litFaces[n];
        saved.set(colors.subarray(o, o + 9), 9 * n);
        for (let k = 0; k < 9; k++) colors[o + k] = colors[o + k] * 0.55 + 0.45;
      }
      lit = { faces: litFaces, saved };
    }
    mesh.geometry.attributes.color.needsUpdate = true;
    dirty = true;
  }

  function hit(ev) {
    if (!mesh) return null;
    const box = renderer.domElement.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((ev.clientX - box.left) / box.width) * 2 - 1, -((ev.clientY - box.top) / box.height) * 2 + 1), camera);
    const got = ray.intersectObject(mesh, false)[0];
    return got ? { face: got.faceIndex, point: [got.point.x, got.point.y, got.point.z],
      normal: [normals[3 * got.faceIndex], normals[3 * got.faceIndex + 1], normals[3 * got.faceIndex + 2]] } : null;
  }

  // faces whose centre is within radius of the point and look the same way: what the server's brush paints
  function near(point, r, normal) {
    const out = [];
    const r2 = r * r;
    for (let f = 0; f < faces; f++) {
      const dx = centroids[3 * f] - point[0], dy = centroids[3 * f + 1] - point[1], dz = centroids[3 * f + 2] - point[2];
      if (dx * dx + dy * dy + dz * dz > r2) continue;
      if (normals[3 * f] * normal[0] + normals[3 * f + 1] * normal[1] + normals[3 * f + 2] * normal[2] <= -0.2) continue;
      out.push(f);
    }
    return out;
  }

  function setTool(tool) {
    // only the brush needs the drag for itself: with the bucket tools a click paints and a drag still turns the figure
    controls.mouseButtons = tool === 'brush' ? { LEFT: null, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }
      : { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
    host.classList.toggle('painting', tool !== 'orbit');
    if (tool !== 'region') highlight(null);
  }
  function clear() { lit = null; litFaces = null; if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); mesh = null; dirty = true; } }
  return { show, look, setSizes, paint, hit, near, highlight, setTool, clear, canvas: renderer.domElement, get radius() { return radius; }, get faces() { return faces; } };
})();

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
  const clay = [lin(206), lin(196), lin(184)], unset = [lin(150), lin(146), lin(142)];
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
    list.append(el('p', { class: 'hint' }, tr('Abre una figura o añade una carpeta de biblioteca.', 'Open a figure or add a library folder.')),
      el('button', { type: 'button', class: 'btn small', onclick: () => openSettings().catch(fail) },
        tr('Añadir carpeta', 'Add folder')));
    return;
  }
  for (const m of lib.missing) list.append(el('div', { class: 'hint' }, `No encuentro la carpeta ${m}.`));
  if (!lib.entries.length) list.append(el('div', { class: 'hint' }, tr('Ninguna figura coincide.', 'No matching figures.')));
  let group = null;
  const entries = focusEntry && !lib.entries.some((e) => e.uri === focusEntry.uri) ? [focusEntry, ...lib.entries] : lib.entries;
  for (const e of entries) {
    if (e.group !== group) { group = e.group; list.append(el('div', { class: 'group', text: group })); }
    const extra = [e.variants.length ? `${e.variants.length} variante${e.variants.length > 1 ? 's' : ''}` : '', e.parts.length ? `${e.parts.length} pieza${e.parts.length > 1 ? 's' : ''}` : ''].filter(Boolean).join(' · ');
    const item = el('button', { class: `item${state.project && state.project.source.path === e.path ? ' active' : ''}`, type: 'button', title: e.path, dataset: { figure: e.uri.split('/').pop(), hoardThing: e.project_id ? 'hoard://nikias/project/' + e.project_id : e.uri, hoardType: 'mesh', hoardTitle: e.name }, onclick: () => openEntry(e) },
      e.photo ? el('img', { class: 'thumb', loading: 'lazy', alt: '', src: `/api/library/photo?name=${encodeURIComponent(e.name)}` }) : el('span', { class: 'thumb' }),
      el('span', { class: 'name' }, e.name, el('br'), el('small', { text: extra || `${e.size_mb} MB` })),
      e.project_id ? el('span', { class: 'tag done', text: tr('abierta', 'open') }) : null);
    if ($('batch-toolbar').hidden) list.append(item);
    else list.append(el('div', { class: 'batch-choice' },
      el('input', { type: 'checkbox', checked: batchSelection.has(e.uri.split('/').pop()), 'aria-label': e.name,
        onchange: (event) => {
          const id = e.uri.split('/').pop();
          if (event.target.checked) batchSelection.add(id);
          else batchSelection.delete(id);
          $('batch-start').disabled = !batchSelection.size;
        } }), item));
  }
  if (lib.count > lib.entries.length) list.append(el('div', { class: 'hint' }, `Se muestran ${lib.entries.length} de ${nf.format(lib.count)}: afina la búsqueda.`));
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
    list.replaceChildren(el('div', { class: 'hint' }, words.length ? tr('No hay proyectos que coincidan.', 'No matching projects.')
      : tr('Todavía no has abierto ninguna figura.', 'You have not opened a figure yet.')));
    return;
  }
  list.replaceChildren(...rows.map((p) => {
    const caption = [p.group, p.palette.length ? p.palette.length + tr(' colores', ' colours') : tr('sin colorear', 'unpainted'),
      p.variant ? tr('Variante', 'Variant') : p.received ? tr('Malla recibida', 'Received mesh') : ''].filter(Boolean).join(' · ');
    return el('div', { dataset: { project: p.id, hoardThing: 'hoard://nikias/project/' + p.id, hoardType: 'mesh', hoardTitle: p.name }, class: 'item' + (state.project?.id === p.id ? ' active' : '') },
      el('button', { class: 'item', type: 'button', onclick: () => openProject(p.id, { focusStudio: true }) },
        el('span', { class: 'name' }, p.name, el('br'), el('small', {}, caption))),
      el('button', { class: 'btn small danger', type: 'button', title: tr('Borrar el proyecto', 'Delete project'),
        onclick: () => removeProject(p) }, '×'));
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
  } catch {
    if (request !== projectListRequest) return;
    status.textContent = tr('No se pudieron cargar los proyectos.', 'Projects could not be loaded.');
    $('projects-retry').hidden = false;
  }
}
$('projects-retry').addEventListener('click', loadProjects);
$('project-search').addEventListener('input', drawProjects);

async function removeProject(p) {
  if (!await confirmBox('Borrar proyecto', `Se borra el coloreado de «${p.name}». El STL y lo exportado no se tocan.`, 'Borrar', true)) return;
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
  openReview(null);
  view.clear();
  $('layout').classList.remove('has-project');
  $('right').hidden = true;
  $('view-original').hidden = true;
  $('browse-jump').hidden = true;
  $('palette-jump').hidden = true;
  $('empty').hidden = false;
  $('project-title').textContent = '';
  $('related-card').hidden = true;
  $('related-jump').hidden = true;
  $('related').removeAttribute('uri');
  $('related').removeAttribute('item-title');
  $('export-history').hidden = true;
  $('print-parts').hidden = true;
  $('project-actions').hidden = true;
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
      view.show(buffer);
      applyFaces(faces);
      state.over = null;
    }
    await setProject(p);
    if (entry) {
      entry.project_id = p.id;
      if (state.library) drawLibrary();
    }
    if (p.palette.length && state.tool === 'orbit') setTool('region');
    if (!arrival) {
      if (focusStudio && matchMedia('(max-width: 760px)').matches) {
        $('studio').focus({ preventScroll: true });
        $('studio').scrollIntoView({ block: 'start', behavior: 'instant' });
      }
      return;
    }
    if (ref) {
      showRef(ref, true);
    } else if (record) {
      $('export-history').open = true;
      markArrival(document.getElementById('export-' + record.uri.split('/').pop()), p.name + ' · ' + fmtDate(record.when));
    } else if (pieces) {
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
      anchor.after(el('button', { type: 'button', class: 'btn small',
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
$('related-jump').addEventListener('click', () => scrollToItem(related.shadowRoot?.querySelector('.head') || $('related-card')));

// ------------------------------------------------------------------ project
async function setProject(p) {
  if (state.sizes) view.setSizes(p.print_setup?.size_mm);
  if (state.project?.id !== p.id) {
    state.originalLabels = null;
    if (state.what === 'original') setWhat('color');
    $('versions').open = false;
    $('print-parts').hidden = true;
  }
  state.project = p;
  $('view-original').hidden = !Array.isArray(p.original_palette);
  store('last', p.id);
  if (projectRoute.exec(location.hash)?.[1] !== p.id) setRoute(p.id);
  drawRelated(p);
  openReview(p);
  if (state.color >= p.palette.length) state.color = 0;
  $('layout').classList.add('has-project');
  $('project-title').textContent = [p.name, p.source.group].filter(Boolean).join(' · ');
  $('project-actions').hidden = false;
  $('memory-publish').hidden = !!p.private;
  const destinations = $('variant-destinations');
  const deliveries = p.deliveries || [];
  destinations.hidden = !deliveries.length;
  destinations.replaceChildren(...deliveries.map(({ kind, ref }) =>
    el('div', {}, kind === 'plan_from_parts' ? tr('Plan · ', 'Plan · ') : tr('Catálogo · ', 'Catalogue · '), ref.uri)));
  const origin = $('family-origin');
  const sourceRef = p.origin || p.source.origin;
  origin.hidden = !sourceRef?.uri;
  const variant = $('variant-origin');
  variant.hidden = !p.variant_of;
  variant.replaceChildren(p.variant_of ? tr('Variante de · ', 'Variant of · ') + p.variant_of.uri : '');
  origin.replaceChildren(sourceRef?.uri ? tr('Origen · ', 'Source · ') + sourceRef.uri : '');
  $('empty').hidden = true;
  $('right').hidden = false;
  $('browse-jump').hidden = false;
  $('palette-jump').hidden = false;
  repaint();
  drawPalette(); drawRefs(); drawDirector(); drawResult(); drawExports(); refreshButtons();
  $('reg-detail').value = String(p.detail || 3);
  $('reg-count').textContent = p.regions + tr(' regiones', ' regions');
  $('received-regions').replaceChildren(...(p.region_keys || []).map((region, index) => {
    const name = region.label || region.key || tr('Resto de la malla', 'Remaining mesh');
    return el('li', {}, el('button', { type: 'button', class: 'btn small',
      title: tr('Pintar con el color activo', 'Paint with the active colour'),
      'aria-label': tr('Pintar ', 'Paint ') + name, onclick: async (event) => {
        if (!needColor()) return;
        const button = event.currentTarget;
        button.disabled = true;
        try {
          await call('paint', { project_id: p.id, color: state.color, regions: [index] });
          if (state.project?.id === p.id) {
            if (state.what === 'original' || state.what === 'clay') setWhat('color');
            await refreshProject('labels');
          }
        } catch (err) {
          fail(err);
        } finally {
          button.disabled = false;
        }
      } }, (index + 1) + ' · ' + name));
  }));
  document.querySelectorAll('#project-list [data-project]').forEach((row) =>
    row.classList.toggle('active', row.dataset.project === p.id));
  document.querySelectorAll('#lib-list .item').forEach((n) => n.classList.toggle('active', n.title === p.source.path));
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
    const input = el('input', { class: 'input', value: uri, readonly: true });
    await modal({ title: tr('Copiar dirección', 'Copy address'), body: input, onOpen: () => input.select() });
  }
}

const partName = (part, index) => part.label || tr('Pieza ', 'Part ') + (index + 1);

function drawPrintParts(parts) {
  const box = $('print-parts');
  box.hidden = false;
  box.open = true;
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
    const destination = el('input', { class: 'input', type: 'text', value: project.family_project?.uri || '' });
    const quantity = el('input', { class: 'input', type: 'number', value: '1', min: '0' });
    const date = el('input', { class: 'input', type: 'date', value: new Date().toLocaleDateString('sv-SE') });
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
    project.name + tr(' · variante', ' · variant'), tr('Crear', 'Create'));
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
  const file = el('select', { class: 'input' }, record.files.filter((name) => name.toLowerCase().endsWith('.3mf'))
    .map((name) => el('option', { value: name }, name)));
  const target = el('select', { class: 'input' },
    el('option', { value: 'shared' }, tr('Proyecto compartido', 'Shared project')),
    el('option', { value: 'model-library' }, tr('Biblioteca de modelos', 'Model library')));
  const address = el('input', { class: 'input', placeholder: 'hoard://atlas/project/…' });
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
    return el('li', { id: 'export-' + id, tabindex: '-1', dataset: { hoardThing: record.uri, hoardType: 'mesh', hoardTitle: tr('Exportación ', 'Export ') + fmtDate(record.when) } },
      el('div', { class: 'row export-actions' },
        el('a', { href: '#/project/' + pid + '/export/' + id }, fmtDate(record.when)),
        el('button', { class: 'btn small', type: 'button', onclick: () => copyAddress(record.uri) }, tr('Copiar dirección', 'Copy address')),
        state.project.private ? null : el('button', { class: 'btn small', type: 'button',
          onclick: (event) => publishToMemory(event.currentTarget, pid, id) }, tr('Guardar en memoria central', 'Save to central memory')),
        record.files.some((name) => name.toLowerCase().endsWith('.3mf')) ? el('button', { type: 'button', class: 'btn small',
          onclick: (event) => sendExport(pid, record, event.currentTarget) }, tr('Enviar exportación', 'Send export')) : null),
      el('ul', {}, record.files.map((file) => el('li', {},
        el('a', { href: ['/api/projects', pid, 'exports', id, encodeURIComponent(file)].join('/') }, file)))),
      (record.deliveries || []).map((delivery) => el('p', {}, delivery.filename, ' · ', el('hoard-links', {}, delivery.uri))));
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
  const p = state.project, busy = !!state.job;
  const model = state.status && state.status.model && state.status.model.available;
  $('btn-color').disabled = !p || busy || !p.sources.length;
  $('btn-color-ai').disabled = !p || busy || !model;
  $('btn-color-ai').title = model ? 'El modelo de visión lee las referencias, elige la paleta, reparte los colores por regiones y revisa su resultado'
    : `No hay modelo de visión disponible${state.status && state.status.model ? `: ${state.status.model.reason || ''}` : ''}`;
  $('btn-clean').disabled = !p || busy || !p.palette.length;
  $('btn-compare').disabled = !p || !p.palette.length;
  $('btn-export').disabled = !p || busy || !p.palette.length;
  $('btn-undo').disabled = !p || busy || !p.can_undo;
}

function drawResult() {
  const p = state.project, bar = $('resultbar');
  if (!p) { bar.replaceChildren(); return; }
  const m = p.mesh;
  const bits = [el('span', {}, el('b', { text: nf.format(m.faces) }), tr(' triángulos', ' triangles')), el('span', {}, tr('proporción ', 'proportions '), el('b', { text: m.size_mm.map((v) => (v / Math.max(...m.size_mm)).toFixed(2)).join(' × ') }))];
  if (m.open_edges) bits.push(el('span', { class: 'warn', text: `${nf.format(m.open_edges)} bordes abiertos` }));
  if (p.palette.length) {
    bits.push(el('span', { class: p.colored_share >= 0.999 ? 'ok' : 'warn', text: p.colored_share >= 0.999 ? tr('Toda la figura tiene color', 'The whole figure is painted') : `${(100 * (1 - p.colored_share)).toFixed(1)} %` + tr(' sin colorear', ' unpainted') }));
    const tiny = p.colors.filter((c) => c.patches > 1).map((c) => `${p.palette[c.index].name}: ${c.patches}` + tr(' manchas', ' patches'));
    if (tiny.length) bits.push(el('span', { text: tiny.join(' · ') }));
  }
  if (p.method === 'model' && p.transfer) {
    bits.push(el('span', { class: p.transfer.good ? 'ok' : 'warn', text: p.transfer.good ? `Color pasado del modelo (encaje ${(p.transfer.fit * 100).toFixed(2)} %)` : `El modelo no encaja bien (${(p.transfer.fit * 100).toFixed(1)} %): revisa el resultado` }));
    if (p.transfer.suggested_colors && p.transfer.suggested_colors !== p.palette.length) bits.push(el('span', { text: `La textura pide ${p.transfer.suggested_colors} colores` }));
  }
  if (p.exports?.length) {
    const latest = p.exports[0];
    const id = latest.uri.split('/').pop();
    bits.push(el('a', { href: '#/project/' + p.id + '/export/' + id }, tr('Última exportación', 'Latest export')));
  }
  bar.replaceChildren(...bits);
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
      items.replaceChildren(el('p', { class: 'hint' }, tr('Todavía no hay versiones.', 'No versions yet.')));
      return;
    }
    items.replaceChildren(...versions.map((version) => {
      const args = { project_id: pid, version_id: version.id };
      const compare = async () => {
        try {
          const result = await call('version_compare', args);
          if (state.project?.id !== pid) return;
          const changed = nf.format(result.changed_faces);
          status.textContent = version.name + ' · ' + tr(`coincide el ${nf.format(Math.round(result.match * 1000) / 10)} % de la superficie · ${changed} caras con otra asignación`, `${nf.format(Math.round(result.match * 1000) / 10)}% of the surface agrees · ${changed} faces assigned differently`)
            + (result.palette_changed ? tr(' · Paleta distinta', ' · Different palette') : '');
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
      return el('div', { class: 'batch-item' }, el('span', {}, version.name), el('small', {}, fmtDate(version.created)),
        el('button', { type: 'button', class: 'btn small', onclick: compare }, tr('Comparar', 'Compare')),
        el('button', { type: 'button', class: 'btn small', onclick: restore }, tr('Restaurar', 'Restore')),
        el('button', { type: 'button', class: 'btn small', title: tr('Usar esta versión, coloreada a mano, para medir el coloreado por IA', 'Use this version, coloured by hand, to measure the AI colouring'), onclick: async () => {
          try { const b = await call('bench_set', args); toast(tr(`El banco tiene ${b.figures.length} figuras.`, `The bench has ${b.figures.length} figures.`), 'ok'); } catch (err) { fail(err); }
        } }, tr('Al banco', 'To the bench')));
    }));
  } catch (err) { fail(err); }
}

$('versions').addEventListener('toggle', () => { if ($('versions').open) loadVersions(); });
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
  $('pal-count').textContent = p.palette.length ? p.palette.length + tr(' colores · el 1 es el de la pieza', ' colours · slot 1 is the base') : '';
  $('pal-n').value = p.palette.length || '';
  if (!p.palette.length) {
    list.replaceChildren(el('div', { class: 'hint' }, 'Sin colores todavía. Añade referencias y pulsa Colorear, o crea la paleta a mano con «Añadir color».'));
    return;
  }
  list.replaceChildren(...p.palette.map((c, k) => {
    const st = p.colors[k] || { share: 0 };
    const name = el('input', { type: 'text', value: c.name || '', maxlength: '40', 'aria-label': `Nombre del color ${k + 1}`,
      onchange: (ev) => savePalette(k, { name: ev.target.value.trim() || c.name }) });
    return el('div', { class: `swatch${k === state.color ? ' active' : ''}`, onclick: (ev) => { if (ev.target.tagName !== 'INPUT' && ev.target.tagName !== 'BUTTON') { state.color = k; drawPalette(); } } },
      el('span', { class: 'num', title: 'Color activo para pintar', text: String(k + 1) }),
      el('input', { type: 'color', value: c.hex, 'aria-label': `Color ${k + 1}`, onchange: (ev) => savePalette(k, { hex: ev.target.value }) }),
      el('span', { class: 'sname' }, name, c.where ? el('span', { class: 'spool', title: c.where, text: c.where }) : null),
      el('span', { class: 'share', text: `${(100 * st.share).toFixed(1)} %` }),
      el('button', { class: 'btn small more', type: 'button', title: 'Fundir con otro color o hacerlo el de la pieza', onclick: () => colorMenu(k) }, '⋯'));
  }));
}

async function savePalette(k, change) {
  const colors = state.project.palette.map((_, i) => (i === k ? change : null));
  try { await setProject(await call('palette_set', { project_id: state.project.id, colors })); } catch (err) { fail(err); }
}

async function colorMenu(k) {
  const p = state.project, c = p.palette[k];
  const others = p.palette.map((o, i) => ({ o, i })).filter((x) => x.i !== k);
  const into = el('select', { class: 'input', name: 'into' }, el('option', { value: '' }, 'No fundir'), ...others.map((x) => el('option', { value: String(x.i) }, `${x.i + 1} · ${x.o.name}`)));
  const base = el('input', { type: 'checkbox', name: 'base', disabled: k === 0, checked: k === 0 });
  const r = await modal({ title: `Color ${k + 1} · ${c.name}`, body: el('div', { class: 'menu' },
    el('label', { class: 'field' }, el('span', { text: 'Fundir con (este desaparece)' }), into),
    el('label', { class: 'check' }, base, el('span', { text: 'Es el color de la pieza (color 1)' }))),
  buttons: [{ label: 'Cancelar', value: null }, { label: 'Aplicar', value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try {
    let out = null;
    if (into.value !== '') out = await call('palette_set', { project_id: p.id, merge: [Number(into.value), k] });
    else if (base.checked && k !== 0) out = await call('palette_set', { project_id: p.id, base: k });
    if (out) { state.project = out; await loadFaces('labels'); await setProject(out); }
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ references
function drawRefs() {
  const p = state.project;
  $('ref-count').textContent = p.sources.length ? `${p.sources.length}` : '';
  $('ref-list').replaceChildren(...p.sources.map((s) => el('div', { class: 'ref', title: s.path || s.name, dataset: { hoardThing: `hoard://nikias/reference/${p.id}/${s.id}`, hoardType: s.kind === 'model' ? 'mesh' : 'image', hoardTitle: s.name } },
    el('button', { type: 'button', class: 'ref-preview', 'aria-label': tr('Ver referencia: ', 'View reference: ') + s.name,
      onclick: () => showRef(s) }, el('img', { loading: 'lazy', alt: '', src: '/api/projects/' + p.id + '/sources/' + s.id + '.png' })),
    s.kind === 'model' ? el('span', { class: `badge ${s.good ? 'good' : 'poor'}`, text: s.good ? `encaja ${(s.fit * 100).toFixed(1)} %` : `otra pose ${(s.fit * 100).toFixed(1)} %` }) : null,
    el('button', { class: 'x', type: 'button', title: 'Quitar esta referencia', onclick: () => removeRef(s) }, '×'))));
}

// Lay the picture over the figure: look for the view first, show the outline on the picture, then paint.
function projectionBox(pid, s, close) {
  const side = el('select', { class: 'input' }, [['', tr('Buscarla', 'Find it')], ['0', tr('De frente', 'Front')], ['45', tr('Tres cuartos, izquierda', 'Three quarters, left')], ['-45', tr('Tres cuartos, derecha', 'Three quarters, right')],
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
  const look = el('button', { type: 'button', class: 'btn', onclick: async () => {
    look.disabled = true;
    seen.replaceChildren(el('p', { text: tr('Buscando la vista de la figura que tiene esa silueta…', 'Looking for the view of the figure with that outline…') }));
    try {
      const out = await call('source_project', { ...args(), preview: true });
      const share = Math.round(out.camera.agreement * 100);
      seen.replaceChildren(el('img', { alt: tr('La silueta de la figura sobre la imagen', 'The outline of the figure over the picture'), src: `/api/projects/${pid}/sources/${s.id}/projection.png?v=${Date.now()}` }),
        el('p', { text: out.good ? tr(`Las siluetas coinciden al ${share} %. Se pintará lo que se ve desde ese lado; el resto se queda como está.`, `The outlines agree at ${share}%. What is seen from that side will be painted and the rest stays as it is.`)
          : tr(`Las siluetas solo coinciden al ${share} %: la imagen está en otra pose o encuadre y el color caería fuera de sitio.`, `The outlines agree at only ${share}%: the picture is in another pose or framing and its colours would land in the wrong place.`) }),
        el('button', { type: 'button', class: `btn${out.good ? ' primary' : ''}`, onclick: (ev) => paint(ev.currentTarget, !out.good) }, out.good ? tr('Pintar la figura', 'Paint the figure') : tr('Pintar de todos modos', 'Paint anyway')));
    } catch (err) { seen.replaceChildren(); fail(err); } finally { look.disabled = false; }
  } }, tr('Encajar con la figura', 'Fit to the figure'));
  return el('section', { class: 'projection' }, el('h3', { text: tr('Proyectar sobre la figura', 'Project onto the figure') }),
    el('div', { class: 'row' }, el('label', { class: 'field' }, tr('Vista de la imagen', 'Side of the picture'), side), look), seen);
}

function showRef(s, arrival = false) {
  const pid = state.project.id;
  setRoute(pid, '/reference/' + s.id);
  const note = s.kind === 'model'
    ? el('hoard-links', {}, el('p', { text: s.good ? tr('El modelo coincide con la figura: su color se puede pasar directamente.',
      'The model matches the figure, so its colours can be transferred directly.') : s.note })) : null;
  const count = el('input', { type: 'number', class: 'input', min: '1', max: '16',
    value: String(state.settings?.colors || 4) });
  const imagePalette = s.kind === 'image' ? el('div', { class: 'row image-palette' },
    el('label', { class: 'field' }, tr('Colores de la paleta', 'Palette colours'), count),
    el('button', { type: 'button', class: 'btn', onclick: async (event) => {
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
  $('loading').hidden = false; $('loading').textContent = 'Leyendo la referencia y colocándola sobre la figura…';
  try {
    const s = await call('source_add', { project_id: state.project.id, path });
    if (s.kind === 'model') toast(s.good ? 'El modelo encaja con la figura: Colorear pasará su color.' : 'El modelo está en otra pose: servirá de referencia para la IA.', s.good ? 'ok' : '', 6000);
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
    if (!found.folders.length) { toast('No hay carpetas de referencias: añádelas en Ajustes.', 'err'); return; }
    if (!found.candidates.length) { toast(`Nada con el nombre «${found.query}» en tus carpetas de referencias.`); return; }
    const boxes = found.candidates.map((c) => el('label', {}, el('input', { type: 'checkbox', value: c.path }), el('b', { text: c.kind === 'model' ? 'modelo' : 'imagen' }), el('span', { title: c.path, text: c.path })));
    const r = await modal({ title: `Referencias para «${found.query}»`, wide: true, body: el('div', { class: 'cands' }, boxes),
      buttons: [{ label: 'Cancelar', value: null }, { label: 'Añadir las marcadas', value: 'ok', kind: 'primary' }] });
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
  const pal = state.project.palette;
  const rows = d.log.map((e) => {
    if (e.step === 'palette') return el('div', { class: 'dstep' }, el('b', { text: e.character || 'Paleta' }), el('div', { class: 'dchg', text: e.palette.map((c) => `${c.name}${c.where ? `: ${c.where}` : ''}`).join(' · ') }), e.left_out ? el('div', { class: 'dchg', text: e.left_out }) : null);
    if (e.step === 'assign') return el('div', { class: 'dstep' }, el('b', { text: `${e.assigned} regiones repartidas` }), e.mixed.length ? el('div', { class: 'dchg', text: `Mezcladas: ${e.mixed.map((m) => `${m.region} (${m.why})`).join(' · ')}` }) : null, e.notes ? el('div', { class: 'dchg', text: e.notes }) : null);
    if (e.step === 'split') return el('div', { class: 'dstep' }, el('b', { text: `Región ${e.region}` }), el('div', { class: 'dchg', text: e.result || `partida en ${e.pieces} trozos` }));
    return el('div', { class: 'dstep' }, el('b', { text: `Revisión ${e.round}: ${e.ok ? 'conforme' : 'corrige'}` }),
      Object.keys(e.changes || {}).length ? el('div', { class: 'dchg', text: Object.entries(e.changes).map(([r, c]) => `región ${r} → ${pal[c] ? pal[c].name : c}`).join(' · ') }) : null,
      e.comment ? el('div', { class: 'dchg', text: e.comment }) : null);
  });
  $('director-log').replaceChildren(...rows);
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
    $('job-fill').style.width = `${Math.round(100 * j.progress)}%`;
    if (j.state === 'queued' || j.state === 'running') { setTimeout(tick, 900); return; }
    state.job = null; state.jobProject = null; $('job').hidden = true;
    if (j.state === 'error') toast(j.error, 'err', 12000);
    else if (j.state === 'cancelled') toast('Trabajo cancelado.');
    else {
      const r = j.result || {};
      if (r.proposal) toast(tr('Propuesta lista: revísala antes de pintar.', 'Proposal ready: go through it before painting.'), 'ok', 6000);
      else toast(r.method === 'model' ? `Color pasado del modelo «${r.source}»: ${r.colors} colores.` : `Coloreada por el modelo: ${r.colors} colores${r.character ? ` (${r.character})` : ''}.`, 'ok', 6000);
      if (state.what === 'clay' || state.what === 'regions') setWhat('color');
    }
    if (state.project?.id === j.project_id) await refreshProject('labels').catch(fail);
    if (state.project) { drawRelated(state.project); refreshReview(); }
    refreshButtons();
  };
  tick();
}

async function startColor(mode) {
  const p = state.project;
  const count = el('input', { type: 'number', class: 'input', min: '2', max: '16', step: '1', value: String(p.palette.length || state.settings.colors) });
  const wish = el('textarea', { class: 'input', rows: '2', maxlength: '500', placeholder: 'Opcional: «botas rojas», «sin blanco, no tengo»…' });
  const body = [el('label', { class: 'field' }, el('span', { text: 'Colores de impresión' }), count)];
  if (mode === 'ai') body.push(el('label', { class: 'field wide' }, el('span', { text: p.sources.length ? 'Qué quieres del coloreado' : 'Sin referencias: se buscará una imagen del personaje antes de colorear. Qué quieres del coloreado' }), wish));
  const review = el('input', { type: 'checkbox', checked: !!p.palette.length });
  body.push(el('label', { class: 'check' }, review, el('span', { text: tr('Revisar pieza a pieza antes de pintar', 'Go through it part by part before painting') })));
  if (mode !== 'ai' && !p.sources.some((s) => s.kind === 'model' && s.good)) body.push(el('p', { text: 'Ningún modelo de las referencias encaja con la figura: lo coloreará el modelo de visión a partir de ellas.' }));
  if (p.palette.length) body.push(el('p', { text: 'Sustituye el coloreado actual (Deshacer lo recupera).' }));
  const r = await modal({ title: mode === 'ai' ? 'Colorear con IA' : 'Colorear', body, buttons: [{ label: 'Cancelar', value: null }, { label: 'Colorear', value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try { watchJob(await call('color_start', { project_id: p.id, mode, colors: Number(count.value) || 0, wish: wish.value.trim(), review: review.checked })); } catch (err) { fail(err); }
}

function solidReport(c) {
  if (c.error) return el('p', { text: tr(`${c.name}: no se pudieron escribir los sólidos (${c.error})`, `${c.name}: the solids could not be written (${c.error})`) });
  return el('details', { open: c.solids.some((x) => !x.closed) }, el('summary', { text: `${c.name} · ${tr('sólidos por color', 'solids per colour')} · ${nf.format(c.volume_mm3)} mm³` }),
    el('table', { class: 'solids' }, el('thead', {}, el('tr', {}, [tr('Color', 'Colour'), tr('Cerrado', 'Closed'), 'mm³', tr('Grosor (mm)', 'Thickness (mm)'), tr(`Bajo ${nf.format(c.min_thickness_mm)} mm`, `Under ${nf.format(c.min_thickness_mm)} mm`)].map((t) => el('th', { scope: 'col' }, t)))),
      el('tbody', {}, c.solids.map((x) => el('tr', {}, el('th', { scope: 'row' }, x.color === c.core ? tr(`${x.color} (interior)`, `${x.color} (inside)`) : String(x.color)), el('td', {}, x.closed ? tr('sí', 'yes') : 'no'), el('td', {}, nf.format(x.volume_mm3)),
        el('td', {}, x.thickness_mm ? nf.format(x.thickness_mm.typical) : '—'), el('td', {}, x.thin_share === undefined ? '—' : `${nf.format(Math.round(x.thin_share * 1000) / 10)} %`))))),
    el('p', { class: 'hint', text: tr(`Entre todos llenan la figura con un error de volumen del ${nf.format(c.volume_error * 100)} %.`, `Together they fill the figure with a volume error of ${nf.format(c.volume_error * 100)}%.`) }));
}

async function exportDialog() {
  const p = state.project, s = state.settings || (state.settings = await call('settings_get'));
  const slicingLabel = lang === 'en' ? 'Painted 3MF for slicing with external presets' : '3MF pintado para laminar con perfiles externos';
  const kinds = [['bambu', '3MF pintado para Bambu Studio / OrcaSlicer'], ['orca', slicingLabel], ['prusa', '3MF pintado para PrusaSlicer'], ['color', tr('3MF de color estándar', 'Standard colour 3MF')], ['obj', tr('OBJ con un material por color', 'OBJ with one material per colour')], ['stl', tr('Un STL por color (superficies, para guías de pintura)', 'One STL per colour (surfaces, for painting guides)')],
    ['parts-bambu', '3MF con un sólido cerrado por color, como piezas de un objeto de Bambu Studio / OrcaSlicer'], ['parts-prusa', '3MF con un sólido cerrado por color, como volúmenes de un objeto de PrusaSlicer'],
    ['parts', tr('3MF estándar con un sólido cerrado por color', 'Standard 3MF with one closed solid per colour')],
    ['parts-stl', tr('Un STL cerrado por color, para imprimir por piezas y montar', 'One closed STL per colour, to print by pieces and assemble')]];
  const boxes = kinds.map(([k, label]) => el('label', { class: 'check' }, el('input', { type: 'checkbox', value: k, checked: s.export_formats.includes(k) }), el('span', { text: label })));
  const variants = el('input', { type: 'checkbox', checked: true });
  const repair = el('input', { type: 'checkbox', checked: s.repair !== false });
  const split = el('input', { type: 'checkbox' });
  const depth = el('input', { type: 'number', class: 'input', min: '0.2', max: '20', step: '0.1', value: String(s.skin_depth || 2) });
  const dimensions = p.mesh.size_mm;
  const height = el('input', { type: 'number', class: 'input', step: 'any', placeholder: String(dimensions[2]), value: String(p.print_setup.height_mm || '') });
  const smooth = el('select', { class: 'input' }, [['', tr('Automático: en mallas gruesas', 'Automatic: on coarse meshes')], ['yes', tr('Siempre', 'Always')], ['no', tr('Nunca: seguir los triángulos', 'Never: follow the triangles')]].map(([v, t]) => el('option', { value: v }, t)));
  const loose = p.print_setup.parts.map((part) => ({ part, pick: el('select', { class: 'input' }, el('option', { value: '' }, tr('No incluir', 'Leave out')),
    ...p.palette.map((c, k) => el('option', { value: String(k), selected: part.color === k }, `${k + 1} · ${c.name || c.hex}`))) }));
  const sizePreview = el('p', { class: 'hint', role: 'status' });
  const showDimensions = () => {
    const factor = Number(height.value) > 0 && dimensions[2] ? Number(height.value) / dimensions[2] : 1;
    sizePreview.textContent = tr('Dimensiones de salida · ', 'Output size · ')
      + dimensions.map((value) => nf.format(Number((value * factor).toFixed(2)))).join(' × ') + ' mm';
  };
  height.addEventListener('input', showDimensions);
  showDimensions();
  const report = el('div', { class: 'files' });
  const check = el('button', { class: 'btn small', type: 'button', text: tr('Comprobar si se puede imprimir', 'Check printability'), onclick: async () => {
    report.textContent = tr('Comprobando…', 'Checking…');
    try { const c = await call('print_check', { project_id: p.id, repair: true }); report.textContent = [...c.advice, ...(c.repair ? ['Tras reparar:', ...c.advice_after] : []),
      `Piezas sueltas: ${c.check.piece_count}`].join('\n'); } catch (err) { report.textContent = ''; fail(err); }
  } });
  const names = p.source.variants.map((v) => v.name).join(', ');
  const r = await modal({ title: tr('Exportar', 'Export'), body: [
    el('label', { class: 'field' }, el('span', { text: tr('Altura de impresión (mm)', 'Print height (mm)') }), height), sizePreview,
    ...(loose.length ? [el('h3', { text: tr('Piezas sueltas en el mismo archivo', 'Loose pieces in the same file') }), ...loose.map(({ part, pick }) => el('label', { class: 'field' }, el('span', { text: part.name }), pick))] : []),
    el('label', { class: 'field' }, el('span', { text: tr('Alisar los bordes entre colores', 'Smooth the colour borders') }), smooth), ...boxes,
    el('label', { class: 'check' }, repair, el('span', { text: tr('Reparar la superficie antes de escribir los sólidos por color (cerrar agujeros, girar normales, quitar motas)', 'Repair the surface before writing colour solids (close holes, orient faces, remove specks)') })),
    el('label', { class: 'check' }, split, el('span', { text: tr('Escribir también cada pieza suelta de la figura como STL', 'Also write each loose part as STL') })),
    el('label', { class: 'field' }, el('span', { text: tr('Profundidad del color en los sólidos (% del tamaño de la figura)', 'Colour depth in solids (% of figure size)') }), depth), check, report,
    p.source.variants.length ? el('label', { class: 'check' }, variants, el('span', { text: `También las variantes con los mismos colores (${names})` })) : null,
    el('p', { text: s.export_dir ? `Se guarda en ${s.export_dir}.` : 'Se guarda en una carpeta «Multicolor» junto a la figura.' })],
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
      out.note && !out.material_checks?.length ? el('p', { text: out.note }) : null, out.pieces.length ? el('p', { text: `Piezas sueltas: ${out.pieces.join(', ')}` }) : null,
      ...out.borders.map((c) => el('p', { text: tr(`${c.name}: bordes alisados en ${nf.format(c.cut_faces)} triángulos.`, `${c.name}: borders smoothed on ${nf.format(c.cut_faces)} triangles.`) })),
      ...out.printability.map((c) => solidReport(c)), out.variants_failed.length ? el('p', { text: `No se pudieron leer: ${out.variants_failed.map((v) => v.name).join(', ')}` }) : null] });
    await refreshProject(null);
  } catch (err) { fail(err); } finally { $('loading').hidden = true; }
}

// ------------------------------------------------------------------ painting in the view
function setWhat(what) {
  state.what = what;
  $('view-original').setAttribute('aria-pressed', String(what === 'original'));
  document.querySelectorAll('#view-seg button').forEach((b) => b.classList.toggle('active', b.dataset.what === what));
  repaint();
}

function setTool(tool) {
  state.tool = tool;
  document.querySelectorAll('#tool-seg button').forEach((b) => b.classList.toggle('active', b.dataset.tool === tool));
  $('brush-box').hidden = tool !== 'brush';
  $('view-info').textContent = { orbit: '', region: tr('Clic: pinta la pieza · arrastrar: girar · 1-9: color · Alt + clic: coger el color', 'Click to paint a part · drag to orbit · 1–9 select colours · Alt+click samples colour'),
    patch: 'Clic: pinta la mancha · arrastrar: girar · Alt + clic: coger el color', brush: 'Botón derecho: girar · Alt + clic: coger el color' }[tool];
  view.setTool(tool);
}

function needColor() {
  if (state.project.palette.length) return true;
  toast('Primero hace falta al menos un color en la paleta.', 'err');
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
  if (ev.button !== 0 || state.tool === 'orbit' || !state.project || state.job) return;
  if (state.tool !== 'brush' || proposed()) { press = { x: ev.clientX, y: ev.clientY, alt: ev.altKey, shift: ev.shiftKey }; return; }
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
  if (proposed()) { pickPiece(state.regions[h.face]); return; }   // nothing is painted over what is only proposed
  if (p.alt) { const v = state.labels[h.face]; if (v !== UNSET) { state.color = v; drawPalette(); } return; }
  bucket(h, p.shift ? (state.tool === 'region' ? 'patch' : 'region') : state.tool);   // Shift: the other bucket, without changing tool
});

function showPiece(ev) {
  hover = 0;
  if (state.tool !== 'region' || !state.project || state.job || ev.buttons) { view.highlight(null); return; }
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
  if (!stroke) { if (state.tool === 'region' && !hover) hover = requestAnimationFrame(() => showPiece(ev)); return; }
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
  const name = el('input', { type: 'text', class: 'input', maxlength: '120', placeholder: tr('Nombre de la evaluación', 'Name of the run') });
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
  const area = (value, rows = 2) => el('textarea', { class: 'input', rows: String(rows) }, value.join('\n'));
  const lib = area(s.library_dirs), refs = area(s.reference_dirs), photos = area(s.photo_dirs);
  const colors = el('input', { type: 'number', class: 'input', min: '2', max: '16', value: String(s.colors) });
  const detail = el('input', { type: 'number', class: 'input', min: '0', max: '20', step: '0.1', value: String(s.min_patch) });
  const rounds = el('input', { type: 'number', class: 'input', min: '0', max: '6', value: String(s.director_rounds) });
  const out = el('input', { type: 'text', class: 'input', value: s.export_dir, placeholder: 'Vacío: carpeta «Multicolor» junto a cada figura' });
  const url = el('input', { type: 'text', class: 'input', value: s.llm_url, placeholder: 'Vacío: el modelo de visión de la familia' });
  const model = el('input', { type: 'text', class: 'input', value: s.llm_model, placeholder: 'Modelo (si el servidor lo pide)' });
  const web = el('input', { type: 'checkbox', checked: s.web_references });
  const lines = (t) => t.value.split('\n').map((v) => v.trim()).filter(Boolean);
  const st = state.status || {};
  const r = await modal({ title: 'Ajustes', wide: true, body: [
    el('label', { class: 'field wide' }, el('span', { text: 'Carpetas con tus figuras (STL), una por línea' }), lib),
    el('label', { class: 'field wide' }, el('span', { text: 'Carpetas donde buscar modelos con texturas e imágenes de referencia' }), refs),
    el('label', { class: 'field wide' }, el('span', { text: 'Carpetas con una foto por figura (mismo nombre)' }), photos),
    el('label', { class: 'field' }, el('span', { text: 'Colores por figura' }), colors),
    el('label', { class: 'field' }, el('span', { text: 'Mancha de color más pequeña (% del tamaño de la figura)' }), detail),
    el('label', { class: 'field' }, el('span', { text: 'Veces que el modelo revisa su coloreado' }), rounds),
    el('label', { class: 'field wide' }, el('span', { text: 'Carpeta de exportación' }), out),
    el('label', { class: 'field wide' }, el('span', { text: `Modelo de visión${st.model ? (st.model.available ? ` · ahora: ${st.model.model}` : ` · no disponible: ${st.model.reason}`) : ''}` }), url, model),
    el('label', { class: 'check wide' }, web, el('span', { text: 'Si una figura no tiene referencias, buscar en internet una imagen del personaje' })),
    el('small', { text: st.blender ? `Blender: ${st.blender}` : 'Blender no encontrado: hace falta para leer FBX y .blend.' })],
  buttons: [{ label: 'Cancelar', value: null }, { label: 'Guardar', value: 'ok', kind: 'primary' }] });
  if (!r) return;
  try {
    state.settings = await call('settings_set', { changes: { library_dirs: lines(lib), reference_dirs: lines(refs), photo_dirs: lines(photos), colors: Number(colors.value),
      min_patch: Number(detail.value), web_references: web.checked, director_rounds: Number(rounds.value), export_dir: out.value.trim(), llm_url: url.value.trim(), llm_model: model.value.trim() } });
    state.status = await api('/api/status');
    toast('Ajustes guardados.', 'ok');
    await loadLibrary(true);
    refreshButtons();
  } catch (err) { fail(err); }
}

// ------------------------------------------------------------------ wiring
const tabs = [...document.querySelectorAll('.tab')];
function selectTab(name, focus = false) {
  for (const tab of tabs) {
    const active = tab.dataset.tab === name;
    tab.classList.toggle('active', active);
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !active;
    if (active && focus) scrollToItem(tab);
  }
  if (name === 'projects') loadProjects();
}
for (const tab of tabs) {
  tab.addEventListener('click', () => selectTab(tab.dataset.tab));
  tab.addEventListener('keydown', (event) => {
    const target = { Home: tabs[0], End: tabs.at(-1), ArrowLeft: tabs.find((b) => b !== tab),
      ArrowRight: tabs.find((b) => b !== tab) }[event.key];
    if (!target) return;
    event.preventDefault();
    selectTab(target.dataset.tab, true);
  });
}
$('browse-jump').addEventListener('click', () => {
  scrollToItem(tabs.find((tab) => tab.getAttribute('aria-selected') === 'true'));
});
$('palette-jump').addEventListener('click', () => scrollToItem($('palette-card')));

let searchTimer = null;
$('lib-search').addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = setTimeout(() => loadLibrary(), 250); });
$('lib-group').addEventListener('change', (ev) => { state.group = ev.target.value; store('group', state.group); loadLibrary(); });
$('lib-refresh').addEventListener('click', () => loadLibrary(true));
async function pickSharedFile(projectId) {
  const title = projectId ? tr('Añadir archivo compartido', 'Add shared file') : tr('Abrir archivo compartido', 'Open shared file');
  const projects = el('select', { class: 'input', disabled: true });
  const query = el('input', { type: 'search', class: 'input', disabled: true });
  const status = el('p', { class: 'hint', role: 'status' });
  const list = el('div', { class: 'family-picker-results' });
  const address = el('input', { type: 'text', class: 'input', placeholder: 'hoard://atlas/file/…' });
  const retry = el('button', { type: 'button', class: 'btn small', hidden: true }, tr('Reintentar', 'Retry'));
  const more = el('button', { type: 'button', class: 'btn small', hidden: true }, tr('Más archivos', 'More files'));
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
        list.append(el('button', { class: 'btn', type: 'button', onclick: () => {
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
      el('button', { type: 'submit', class: 'btn small', value: 'use' }, tr('Abrir por dirección', 'Open by address')))],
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
$('family-import').addEventListener('click', () => importSharedFile());
$('ref-family').addEventListener('click', () => importSharedFile(state.project?.id));
$('figure-import').addEventListener('click', () => $('figure-file').click());
$('figure-file').addEventListener('change', (event) => {
  const file = event.target.files[0];
  event.target.value = '';
  if (file) importFigure(file);
});
async function importFigure(file) {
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
    button.textContent = tr('Importar figura', 'Import figure');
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
  $('brush-mm').textContent = `${share.toFixed(1)} %${setup?.height_mm ? ` · ${nf.format(Number((share / 100 * setup.diagonal_mm).toFixed(1)))} mm` : ''}`;
}
$('brush-size').addEventListener('input', brushLabel);
$('btn-undo').addEventListener('click', async () => { try { await call('paint_undo', { project_id: state.project.id }); await refreshProject('labels'); } catch (err) { fail(err); } });
$('btn-color').addEventListener('click', () => startColor('auto'));
$('btn-color-ai').addEventListener('click', () => startColor('ai'));
$('btn-clean').addEventListener('click', async () => {
  try { const out = await call('clean', { project_id: state.project.id }); toast(out.islands_removed ? `${out.islands_removed} manchas pequeñas absorbidas.` : 'Bordes enderezados; no había manchas pequeñas.', 'ok'); await refreshProject('labels'); } catch (err) { fail(err); }
});
$('btn-compare').addEventListener('click', () => {
  const pid = state.project.id;
  const title = tr('Comparar antes y después', 'Compare before and after');
  const angle = el('select', { class: 'input' },
    el('option', { value: 'iso' }, tr('Isométrica', 'Isometric')),
    el('option', { value: 'front' }, tr('Frontal', 'Front')),
    el('option', { value: 'back' }, tr('Trasera', 'Back')));
  const status = el('p', { class: 'hint', role: 'status' });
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
    el('div', { class: 'comparison-labels' }, el('span', {}, tr('Original', 'Original')),
      el('span', {}, tr('Coloreada', 'Painted'))), image, status], onOpen: draw });
});
$('btn-export').addEventListener('click', exportDialog);
$('btn-settings').addEventListener('click', () => openSettings().catch(fail));
$('btn-bench').addEventListener('click', () => openBench().catch(fail));
$('btn-skills').addEventListener('click', () => window.open('/api/agent/skills/page', '_blank', 'noopener'));
$('job-cancel').addEventListener('click', async () => { if (state.job) { try { await call('job_cancel', { job_id: state.job }); } catch (err) { fail(err); } } });
$('pal-copy').addEventListener('click', async () => {
  const pid = state.project.id;
  try {
    const { projects } = await call('project_list');
    const choices = projects.filter((project) => project.id !== pid && project.palette.length);
    if (!choices.length) return toast(tr('Aún no hay otras paletas.', 'There are no other palettes yet.'));
    const source = el('select', { class: 'input' }, choices.map((project) => el('option', { value: project.id }, project.name)));
    const match = el('select', { class: 'input' },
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
  if (n < p.palette.length && !await confirmBox('Menos colores', p.has_model_colors && p.method === 'model' ? `Se vuelven a elegir ${n} colores desde la textura del modelo.` : `Los colores más parecidos se funden hasta quedar ${n}.`, 'Reducir')) { ev.target.value = p.palette.length; return; }
  try { const out = await call('palette_set', { project_id: p.id, count: n }); state.project = out; await loadFaces('labels'); await setProject(out); } catch (err) { fail(err); }
});
$('reg-detail').addEventListener('change', async (ev) => {
  $('loading').hidden = false; $('loading').textContent = 'Cortando la figura en regiones…';
  try { await call('regions_set', { project_id: state.project.id, detail: Number(ev.target.value) }); await refreshProject('regions'); setWhat('regions'); } catch (err) { fail(err); } finally { $('loading').hidden = true; }
});
$('ref-find').addEventListener('click', findRefs);
$('ref-web').addEventListener('click', async () => {
  $('loading').hidden = false; $('loading').textContent = 'Buscando una imagen del personaje…';
  try {
    const found = await call('source_fetch', { project_id: state.project.id });
    toast(`Referencia añadida: ${found.name}. Si no es el personaje, quítala.`, 'ok', 6000);
    await refreshProject(null);
  } catch (err) { fail(err); } finally { $('loading').hidden = true; }
});
$('ref-path').addEventListener('click', async () => {
  const input = el('input', { type: 'text', class: 'input', placeholder: 'C:\\…\\modelo.fbx, una imagen o una carpeta', autocomplete: 'off' });
  const r = await modal({ title: 'Añadir referencia por ruta', body: [el('p', { text: 'Un modelo con texturas (OBJ, GLB, DAE, FBX, .blend), una imagen o una carpeta que los tenga.' }), input],
    buttons: [{ label: 'Cancelar', value: null }, { label: 'Añadir', value: 'ok', kind: 'primary' }], onOpen: () => input.focus(), validate: () => (input.value.trim() ? '' : 'Escribe una ruta.') });
  if (r) addRefPath(input.value.trim().replace(/^"|"$/g, ''));
});
$('ref-file').addEventListener('click', () => $('ref-input').click());
$('ref-input').addEventListener('change', (ev) => { uploadImages([...ev.target.files]); ev.target.value = ''; });
const drop = $('ref-drop');
['dragenter', 'dragover'].forEach((n) => drop.addEventListener(n, (ev) => { ev.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach((n) => drop.addEventListener(n, (ev) => { ev.preventDefault(); drop.classList.remove('over'); }));
// a figure dropped anywhere is opened; pictures are references of the one that is open
document.addEventListener('dragover', (ev) => { if ([...(ev.dataTransfer?.types || [])].includes('Files')) ev.preventDefault(); });
document.addEventListener('drop', (ev) => {
  const files = [...(ev.dataTransfer?.files || [])];
  if (!files.length || ev.defaultPrevented || document.querySelector('dialog[open]')) return;
  ev.preventDefault();
  const figure = files.find((f) => /\.(stl|3mf|glb|obj)$/i.test(f.name));
  if (figure) importFigure(figure);
  else if (state.project) uploadImages(files);
  else toast(tr('Abre antes una figura: las imágenes son sus referencias.', 'Open a figure first: pictures are its references.'));
});
$('view-from').addEventListener('change', (ev) => { if (ev.target.value) view.look(ev.target.value); ev.target.value = ''; });
function toggleSizes(on) {
  state.sizes = on;
  store('sizes', on);
  $('btn-sizes').setAttribute('aria-pressed', String(on));
  view.setSizes(on ? state.project?.print_setup?.size_mm : null);
}
$('btn-sizes').addEventListener('click', () => toggleSizes(!state.sizes));
toggleSizes(!!store('sizes'));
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
  if (n >= 1 && n <= state.project.palette.length) { state.color = n - 1; drawPalette(); }
});

(async function boot() {
  try {
    [state.status, state.settings] = await Promise.all([api('/api/status'), call('settings_get')]);
  } catch (err) { fail(err); }
  refreshButtons();
  initBatches({ openProject, selection: batchSelection, library: () => state.library, group: () => state.group });
  resumeBatch(state.status);
  const job = state.status?.jobs?.find((j) => !j.kind.startsWith('batch'));
  if (job) watchJob(job);
  const library = loadLibrary();
  if (location.hash) await routeAddress();
  else if (store('last')) await openProject(store('last'));
  await library;
})();

// ------------------------------------------------------------------ what is still to be decided
initReview({ project: () => state.project, repaint, pieceName: (n) => state.project?.region_keys?.[n]?.label || tr('Pieza ', 'Part ') + (n + 1),
  share: (n) => (state.regions ? pieceFaces(n).length : 0), light: (n) => view.highlight(n === null || !state.regions ? null : pieceFaces(n)),
  refresh: () => refreshProject('both').catch(fail) });
