// The figure in 3-D: one colour per face, the piece under the cursor, the sizes it prints at and the fixed views.
import * as THREE from 'three';
import { OrbitControls } from '/vendor/three/OrbitControls.js';
import { $ } from '/ui.js';

export const lin = (v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const VIEWS = { iso: [-0.5, -0.78, 0.36], front: [0, -1, 0.06], left: [1, 0, 0.06], back: [0, 1, 0.06], top: [0, -0.02, 1] };

export const view = (() => {
  const host = $('viewport');
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  host.prepend(renderer.domElement);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(28, 1, 0.1, 100000);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true; controls.dampingFactor = 0.14;
  const sky = new THREE.HemisphereLight(0xffffff, 0x55524e, 1.15);
  const key = new THREE.DirectionalLight(0xfff6ea, 2.1), rim = new THREE.DirectionalLight(0xdfe8ff, 0.7);
  scene.add(sky, key, rim, key.target, rim.target);
  const material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.74, metalness: 0, side: THREE.DoubleSide });
  const ray = new THREE.Raycaster();
  let mesh = null, colors = null, centroids = null, normals = null, faces = 0, radius = 1, dirty = true, box = null, spot = null, fly = null;

  // where the figure touches the table: a soft dark patch, so it stands on something
  const patch = (() => {
    const c = document.createElement('canvas'); c.width = c.height = 256;
    const g = c.getContext('2d'), r = g.createRadialGradient(128, 128, 8, 128, 128, 126);
    r.addColorStop(0, 'rgba(0,0,0,.55)'); r.addColorStop(.45, 'rgba(0,0,0,.26)'); r.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = r; g.fillRect(0, 0, 256, 256);
    const m = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
    m.visible = false; m.renderOrder = -1; scene.add(m);
    return m;
  })();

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
  controls.addEventListener('start', () => { fly = null; });
  function loop(now) {
    requestAnimationFrame(loop);
    if (fly) {
      const k = Math.min((now - fly.t0) / fly.ms, 1), e = 1 - (1 - k) ** 3;
      camera.position.lerpVectors(fly.from, fly.to, e); controls.target.lerpVectors(fly.aim0, fly.aim, e);
      // keep the distance while turning, so the figure does not come close half way
      const d = fly.d0 + (fly.d1 - fly.d0) * e;
      camera.position.sub(controls.target).setLength(d).add(controls.target);
      if (k >= 1) fly = null;
      dirty = true;
    }
    controls.update();
    if (!dirty) return;
    dirty = false;
    const out = camera.position.clone().sub(controls.target), side = new THREE.Vector3().crossVectors(camera.up, out).normalize();
    key.target.position.copy(controls.target); rim.target.position.copy(controls.target);
    key.position.copy(camera.position).addScaledVector(side, -out.length() * 0.45).add(new THREE.Vector3(0, 0, out.length() * 0.7));
    rim.position.copy(controls.target).addScaledVector(out, -0.8).add(new THREE.Vector3(0, 0, out.length() * 0.9));
    renderer.render(scene, camera);
    drawSizes();
    host.dispatchEvent(new CustomEvent('view'));
  }
  requestAnimationFrame(loop);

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
    geo.computeBoundingSphere(); geo.computeBoundingBox();
    mesh = new THREE.Mesh(geo, material);
    scene.add(mesh);
    box = geo.boundingBox;
    radius = geo.boundingSphere.radius;
    const size = box.getSize(new THREE.Vector3());
    patch.position.set((box.min.x + box.max.x) / 2, (box.min.y + box.max.y) / 2, box.min.z - size.z * 0.002);
    patch.scale.set(size.x * 1.7, size.y * 1.8, 1); patch.visible = true;
    camera.near = radius / 400; camera.far = radius * 60;
    look('iso', true);
  }

  const middle = () => box.getCenter(new THREE.Vector3());
  // far enough for the whole box to fit from any side, with the figure at about three quarters of the height
  function distance() {
    const s = box.getSize(new THREE.Vector3()), flat = Math.hypot(s.x, s.y), t = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
    return Math.max(s.z / 2 / t / 0.74, flat / 2 / t / camera.aspect / 0.84) + flat / 2;
  }
  function goTo(dir, aim, d, now = false) {
    const to = dir.clone().normalize().multiplyScalar(d).add(aim);
    if (now || still()) { fly = null; camera.position.copy(to); controls.target.copy(aim); camera.updateProjectionMatrix(); dirty = true; return; }
    fly = { t0: performance.now(), ms: 200, from: camera.position.clone(), to, aim0: controls.target.clone(), aim, d0: camera.position.distanceTo(controls.target), d1: d };
  }
  function look(name, now = false) { if (mesh) goTo(new THREE.Vector3(...VIEWS[name]), middle(), distance(), now); }

  // turn towards a piece: from where most of it faces, without losing the figure
  function face(list) {
    if (!mesh || !list?.length) return;
    const c = new THREE.Vector3(), n = new THREE.Vector3();
    for (const f of list) { c.x += centroids[3 * f]; c.y += centroids[3 * f + 1]; c.z += centroids[3 * f + 2]; n.x += normals[3 * f]; n.y += normals[3 * f + 1]; n.z += normals[3 * f + 2]; }
    c.divideScalar(list.length);
    const out = c.clone().sub(middle()); out.z *= 0.35;
    const dir = n.length() > list.length * 0.12 ? n.normalize().add(out.normalize().multiplyScalar(0.8)) : out.normalize();
    dir.z = Math.min(Math.max(dir.z, -0.25), 0.6);
    if (dir.length() < 0.05) dir.set(...VIEWS.iso);
    goTo(dir, middle().lerp(c, 0.35), distance() * 0.86);
  }
  function centre(list) {
    const c = [0, 0, 0];
    for (const f of list) for (let k = 0; k < 3; k++) c[k] += centroids[3 * f + k];
    return c.map((v) => v / list.length);
  }
  function screen(point) {
    const v = new THREE.Vector3(...point).project(camera);
    return { x: (v.x + 1) / 2 * host.clientWidth, y: (1 - v.y) / 2 * host.clientHeight, ahead: v.z < 1 };
  }

  // table: Float32Array of linear rgb per index; value: per-face index array. Faces outside `spot` are toned down.
  function paint(value, table, fallback) {
    if (!mesh) return;
    const light = document.documentElement.dataset.theme === 'light', quiet = light ? 0.62 : 0.055;
    patch.material.opacity = light ? 0.42 : 1;
    for (let f = 0; f < faces; f++) {
      const k = value ? value[f] * 3 : -1, known = k >= 0 && k < table.length;
      let r = known ? table[k] : fallback[0], g = known ? table[k + 1] : fallback[1], b = known ? table[k + 2] : fallback[2];
      if (spot && !spot[f]) { const y = (r * 0.21 + g * 0.72 + b * 0.07) * 0.22 + quiet; r = y + (r - y) * 0.03; g = y + (g - y) * 0.03; b = y + (b - y) * 0.03; }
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
        for (let k = 0; k < 9; k++) colors[o + k] = colors[o + k] * 0.62 + 0.38;
      }
      lit = { faces: litFaces, saved };
    }
    mesh.geometry.attributes.color.needsUpdate = true;
    dirty = true;
  }

  function hit(ev) {
    if (!mesh) return null;
    const at = renderer.domElement.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((ev.clientX - at.left) / at.width) * 2 - 1, -((ev.clientY - at.top) / at.height) * 2 + 1), camera);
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

  // ---- sizes: three lines on the edges of the box nearest to the viewer, in millimetres of the printed figure
  const drawing = $('sizes');
  let sizes = null;
  function setSizes(mm) { sizes = mm; dirty = true; if (!mm) drawing.replaceChildren(); }
  function drawSizes() {
    if (!sizes || !mesh) { if (drawing.childElementCount) drawing.replaceChildren(); return; }
    const { min, max } = box, s = box.getSize(new THREE.Vector3()), gap = Math.max(s.x, s.y, s.z) * 0.07;
    const seen = camera.position.clone().sub(controls.target), nx = seen.x < 0 ? min.x - gap : max.x + gap, ny = seen.y < 0 ? min.y - gap : max.y + gap;
    const fx = seen.x < 0 ? max.x + gap : min.x - gap;
    const rows = [[[min.x, ny, min.z], [max.x, ny, min.z], [min.x, ny + (ny < min.y ? gap : -gap) * 0.9, min.z], [max.x, ny + (ny < min.y ? gap : -gap) * 0.9, min.z], sizes[0]],
      [[nx, min.y, min.z], [nx, max.y, min.z], [nx + (nx < min.x ? gap : -gap) * 0.9, min.y, min.z], [nx + (nx < min.x ? gap : -gap) * 0.9, max.y, min.z], sizes[1]],
      [[fx, ny, min.z], [fx, ny, max.z], [fx + (fx < min.x ? gap : -gap) * 0.9, ny, min.z], [fx + (fx < min.x ? gap : -gap) * 0.9, ny, max.z], sizes[2]]];
    const NS = 'http://www.w3.org/2000/svg';
    const line = (a, b, faint) => { const n = document.createElementNS(NS, 'line'); for (const [k, v] of [['x1', a.x], ['y1', a.y], ['x2', b.x], ['y2', b.y]]) n.setAttribute(k, v.toFixed(1)); if (faint) n.setAttribute('class', 'guia'); return n; };
    const out = [];
    for (const [a, b, ga, gb, mm] of rows) {
      const A = screen(a), B = screen(b), long = Math.hypot(B.x - A.x, B.y - A.y);
      if (long < 26) continue;
      const ux = (B.x - A.x) / long, uy = (B.y - A.y) / long;
      out.push(line(A, B), line(A, screen(ga), true), line(B, screen(gb), true));
      for (const p of [A, B]) out.push(line({ x: p.x - uy * 4, y: p.y + ux * 4 }, { x: p.x + uy * 4, y: p.y - ux * 4 }));
      const t = document.createElementNS(NS, 'text');
      t.setAttribute('x', ((A.x + B.x) / 2).toFixed(1)); t.setAttribute('y', ((A.y + B.y) / 2 + 4).toFixed(1));
      t.textContent = `${mm.toLocaleString(document.documentElement.lang, { maximumFractionDigits: 1 })} mm`;
      out.push(t);
    }
    drawing.replaceChildren(...out);
  }

  function setTool(tool) {
    // only the brush needs the drag for itself: with the bucket tools a click paints and a drag still turns the figure
    controls.mouseButtons = tool === 'brush' ? { LEFT: null, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }
      : { LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
    controls.touches = tool === 'brush' ? { ONE: null, TWO: THREE.TOUCH.DOLLY_ROTATE } : { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };
    host.classList.toggle('painting', tool !== 'orbit');
    if (tool !== 'region') highlight(null);
  }
  function clear() { lit = null; litFaces = null; spot = null; patch.visible = false; if (mesh) { scene.remove(mesh); mesh.geometry.dispose(); mesh = null; } dirty = true; }
  return { show, paint, hit, near, highlight, setTool, clear, look, face, centre, screen, setSizes, host, canvas: renderer.domElement,
    only(mask) { spot = mask; }, get radius() { return radius; }, get faces() { return faces; } };
})();
