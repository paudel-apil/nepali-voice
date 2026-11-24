/* आवाज background: a cinematic 3D "Himalayan night" behind the call page.
 *
 * A wireframe Himalaya with snow-lit peaks under a rising moon and stars, floating chrome and
 * crystal objects, and a chrome gyroscope ring that frames the orb wherever the layout puts
 * it. The lights follow the call state like the aurora (styles.css): listening = blue,
 * thinking = violet, speaking = crimson.
 *
 * Decorative only: if WebGL or the module fails, the CSS aurora underneath stays. With reduced
 * motion the scene is drawn still and re-drawn only when the state or size changes. Rendering
 * pauses while the tab is hidden.
 *
 * three.js is pinned and integrity-checked by the <link rel="modulepreload"> in index.html.
 */
import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js";

const canvas = document.getElementById("bg3d");
const orbEl = document.getElementById("orb");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const small = () => window.innerWidth < 640;

// Key / rim light colours per call state.
const PALETTE = {
  idle: [0x6b7bff, 0xff3d7f],
  connecting: [0x7b6bff, 0x45c4ff],
  waiting: [0x7b6bff, 0x45c4ff],
  initializing: [0x7b6bff, 0x45c4ff],
  listening: [0x45c4ff, 0x3d6bff],
  thinking: [0x9b5cff, 0xff4fd8],
  speaking: [0xff2e55, 0xffa040],
  reconnecting: [0xffb547, 0x9b5cff],
  ended: [0x5a6080, 0x3a3f58],
  error: [0xff4d5e, 0x7a1428],
};

function start() {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.outputColorSpace = THREE.SRGBColorSpace;

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x05060d, 0.012);
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 400);
  camera.position.set(0, 2.2, 18);

  // ------------------------------------------------------------ environment (reflections)
  // A tiny studio rendered once into a PMREM: dark dome, coloured softboxes. No addons needed.
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = new THREE.Scene();
  env.add(new THREE.Mesh(
    new THREE.SphereGeometry(50, 32, 16),
    new THREE.MeshBasicMaterial({ color: 0x0b0d1a, side: THREE.BackSide }),
  ));
  const softbox = (color, w, h, pos) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide }));
    m.position.set(...pos);
    m.lookAt(0, 0, 0);
    env.add(m);
  };
  softbox(0xffffff, 30, 6, [0, 30, 10]);
  softbox(0xff2e55, 14, 24, [-34, 4, 6]);
  softbox(0x3d7bff, 14, 24, [34, 2, -6]);
  softbox(0x9b5cff, 20, 8, [0, -10, -34]);
  scene.environment = pmrem.fromScene(env, 0.04).texture;
  pmrem.dispose();

  // ------------------------------------------------------------ lights
  const key = new THREE.PointLight(0x6b7bff, 260, 90, 1.6);
  key.position.set(-10, 8, 10);
  const rim = new THREE.PointLight(0xff3d7f, 220, 90, 1.6);
  rim.position.set(12, -2, -4);
  scene.add(key, rim, new THREE.AmbientLight(0x202540, 0.6));

  // ------------------------------------------------------------ sky: stars + moon
  const starCount = small() ? 700 : 1600;
  const starPos = new Float32Array(starCount * 3);
  for (let i = 0; i < starCount; i++) {
    const r = 150 + Math.random() * 60;
    const th = Math.random() * Math.PI * 2;
    const ph = Math.acos(Math.random() * 0.9); // upper sky only
    starPos[i * 3] = r * Math.sin(ph) * Math.cos(th);
    starPos[i * 3 + 1] = r * Math.cos(ph) - 10;
    starPos[i * 3 + 2] = -Math.abs(r * Math.sin(ph) * Math.sin(th)) - 20;
  }
  const starGeo = new THREE.BufferGeometry();
  starGeo.setAttribute("position", new THREE.BufferAttribute(starPos, 3));
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({
    color: 0xdfe6ff, size: 0.55, sizeAttenuation: true, transparent: true, opacity: 0.8, fog: false, depthWrite: false,
  }));
  scene.add(stars);

  const glowTexture = (inner, outer) => {
    const c = document.createElement("canvas");
    c.width = c.height = 256;
    const g = c.getContext("2d");
    const grad = g.createRadialGradient(128, 128, 0, 128, 128, 128);
    grad.addColorStop(0, inner);
    grad.addColorStop(0.22, inner);
    grad.addColorStop(0.24, outer);
    grad.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = grad;
    g.fillRect(0, 0, 256, 256);
    const t = new THREE.CanvasTexture(c);
    t.colorSpace = THREE.SRGBColorSpace;
    return t;
  };
  const moon = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTexture("rgba(255,236,226,1)", "rgba(255,110,140,0.3)"),
    transparent: true, depthWrite: false, fog: false, opacity: 0.85,
  }));
  moon.scale.set(78, 78, 1);
  moon.position.set(26, 16, -170);
  scene.add(moon);

  // ------------------------------------------------------------ the Himalaya
  // Ridged value noise, peaks rising towards the back; drawn as a glowing wireframe over a
  // dark solid copy that hides the stars and moon behind the range.
  const hash = (x, y) => {
    const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
    return s - Math.floor(s);
  };
  const vnoise = (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
    const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = hash(xi, yi), b = hash(xi + 1, yi), c = hash(xi, yi + 1), d = hash(xi + 1, yi + 1);
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
  };
  const ridged = (x, y) => {
    let sum = 0, amp = 1, f = 1, norm = 0;
    for (let o = 0; o < 5; o++) {
      const n = 1 - Math.abs(vnoise(x * f, y * f) * 2 - 1);
      sum += n * n * amp;
      norm += amp;
      amp *= 0.5;
      f *= 2.03;
    }
    return sum / norm;
  };
  const W = 260, D = 110;
  const segX = small() ? 110 : 190, segZ = small() ? 44 : 70;
  const terrainGeo = new THREE.PlaneGeometry(W, D, segX, segZ);
  terrainGeo.rotateX(-Math.PI / 2);
  const tp = terrainGeo.attributes.position;
  const heights = new Float32Array(tp.count);
  const depthFade = new Float32Array(tp.count); // 0 at the front edge, 1 at the range
  let maxH = 0;
  for (let i = 0; i < tp.count; i++) {
    const x = tp.getX(i), z = tp.getZ(i);
    const back = THREE.MathUtils.smoothstep(-z, -D * 0.2, D * 0.5); // 0 front .. 1 back
    const valley = 1 - Math.exp(-((x * x) / 900)) * 0.55 * (1 - back); // open valley in front
    const h = ridged(x * 0.028 + 7.3, z * 0.028 + 2.1) * (4 + back * 40) * valley;
    tp.setY(i, h);
    heights[i] = h;
    depthFade[i] = THREE.MathUtils.smoothstep(-z, -D * 0.5, D * 0.15);
    maxH = Math.max(maxH, h);
  }
  terrainGeo.computeVertexNormals();
  const terrainColors = new Float32Array(tp.count * 3);
  terrainGeo.setAttribute("color", new THREE.BufferAttribute(terrainColors, 3));

  const terrain = new THREE.Group();
  terrain.position.set(0, -17, -88);
  const solid = new THREE.Mesh(terrainGeo, new THREE.MeshBasicMaterial({
    color: 0x04050b, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1,
  }));
  const wire = new THREE.Mesh(terrainGeo, new THREE.MeshBasicMaterial({
    vertexColors: true, wireframe: true, transparent: true, opacity: 0.6, depthWrite: false,
  }));
  terrain.add(solid, wire);
  scene.add(terrain);

  const snow = new THREE.Color(0xeef2ff);
  const tmp = new THREE.Color();
  function paintTerrain(base) {
    for (let i = 0; i < tp.count; i++) {
      const t = heights[i] / maxH;
      // Valleys glow in the state colour, the top third turns to snow.
      tmp.copy(base).multiplyScalar(0.5 + t * 1.2).lerp(snow, THREE.MathUtils.smoothstep(t, 0.4, 0.85));
      tmp.multiplyScalar(0.08 + depthFade[i] * 0.92); // the foreground grid fades to black
      terrainColors[i * 3] = tmp.r;
      terrainColors[i * 3 + 1] = tmp.g;
      terrainColors[i * 3 + 2] = tmp.b;
    }
    terrainGeo.attributes.color.needsUpdate = true;
  }

  // ------------------------------------------------------------ floating objects
  const chrome = new THREE.MeshPhysicalMaterial({
    color: 0xd9dcef, metalness: 1, roughness: 0.12, clearcoat: 1, clearcoatRoughness: 0.1, envMapIntensity: 1.4,
  });
  const iridescent = new THREE.MeshPhysicalMaterial({
    color: 0x1a1d33, metalness: 0.85, roughness: 0.18, iridescence: 1, iridescenceIOR: 1.6,
    iridescenceThicknessRange: [200, 900], clearcoat: 1, envMapIntensity: 1.6,
  });
  const crystal = new THREE.MeshPhysicalMaterial({
    color: 0x9fb4ff, metalness: 0.1, roughness: 0.05, flatShading: true, clearcoat: 1,
    envMapIntensity: 2, transparent: true, opacity: 0.85,
  });

  const floaters = [];
  const addFloater = (mesh, pos, spin, bob) => {
    mesh.position.set(...pos);
    mesh.userData = { base: new THREE.Vector3(...pos), spin, bob, phase: Math.random() * 10 };
    scene.add(mesh);
    floaters.push(mesh);
  };
  addFloater(new THREE.Mesh(new THREE.IcosahedronGeometry(1.7, 0), crystal), [-11.5, 4, -6], [0.12, 0.2, 0], 0.5);
  addFloater(new THREE.Mesh(new THREE.TorusKnotGeometry(1.1, 0.32, 220, 32, 2, 3), iridescent), small() ? [5.5, -7, -12] : [7.2, -4.2, -9], [0.05, 0.16, 0.04], 0.5);
  addFloater(new THREE.Mesh(new THREE.OctahedronGeometry(0.8, 0), crystal), [-12.5, -5.5, -4], [0.3, 0.1, 0.2], 0.4);
  addFloater(new THREE.Mesh(new THREE.SphereGeometry(0.45, 48, 32), chrome), [-15.5, 0.6, -5], [0, 0, 0], 0.35);
  addFloater(new THREE.Mesh(new THREE.SphereGeometry(0.28, 32, 24), chrome), small() ? [-3.5, -6.5, -2] : [-1.2, 8.2, -6], [0, 0, 0], 0.3);
  if (!small()) {
    addFloater(new THREE.Mesh(new THREE.TorusGeometry(0.8, 0.07, 24, 96), chrome), [2.4, 6.6, -10], [0.2, 0.35, 0], 0.5);
    addFloater(new THREE.Mesh(new THREE.DodecahedronGeometry(1.1, 0), iridescent), [16, 5.5, -18], [0.1, 0.15, 0.05], 0.5);
  }

  // ------------------------------------------------------------ gyroscope around the orb
  const gyro = new THREE.Group();
  const ringOuter = new THREE.Mesh(new THREE.TorusGeometry(1, 0.022, 24, 200), chrome);
  const glowMat = new THREE.MeshBasicMaterial({ color: 0x6b7bff, transparent: true, opacity: 0.85 });
  const ringGlow = new THREE.Mesh(new THREE.TorusGeometry(0.93, 0.008, 12, 200), glowMat);
  const ringTilt = new THREE.Mesh(new THREE.TorusGeometry(1.08, 0.012, 16, 200), chrome);
  ringTilt.rotation.x = Math.PI / 2.4;
  gyro.add(ringOuter, ringGlow, ringTilt);
  scene.add(gyro);

  // Dust drifting in front of everything.
  const dustCount = small() ? 120 : 260;
  const dustPos = new Float32Array(dustCount * 3);
  for (let i = 0; i < dustCount; i++) {
    dustPos[i * 3] = (Math.random() - 0.5) * 40;
    dustPos[i * 3 + 1] = (Math.random() - 0.5) * 24;
    dustPos[i * 3 + 2] = Math.random() * 14 - 6;
  }
  const dustGeo = new THREE.BufferGeometry();
  dustGeo.setAttribute("position", new THREE.BufferAttribute(dustPos, 3));
  const dustMat = new THREE.PointsMaterial({ color: 0xffffff, size: 0.06, transparent: true, opacity: 0.45, depthWrite: false });
  const dust = new THREE.Points(dustGeo, dustMat);
  scene.add(dust);

  // ------------------------------------------------------------ state + input
  const cur = { key: new THREE.Color(0x6b7bff), rim: new THREE.Color(0xff3d7f) };
  const target = { key: new THREE.Color(0x6b7bff), rim: new THREE.Color(0xff3d7f) };
  let state = document.body.dataset.state || "idle";
  const setTarget = () => {
    state = document.body.dataset.state || "idle";
    const [k, r] = PALETTE[state] || PALETTE.idle;
    target.key.setHex(k);
    target.rim.setHex(r);
    if (reducedMotion.matches) {
      cur.key.copy(target.key);
      cur.rim.copy(target.rim);
      applyColors();
      draw(0);
    }
  };
  function applyColors() {
    key.color.copy(cur.key);
    rim.color.copy(cur.rim);
    glowMat.color.copy(cur.key);
    paintTerrain(cur.key);
  }
  new MutationObserver(setTarget).observe(document.body, { attributes: true, attributeFilter: ["data-state"] });

  const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener("pointermove", (e) => {
    pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
    pointer.ty = (e.clientY / window.innerHeight) * 2 - 1;
  }, { passive: true });

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, small() ? 1.5 : 1.75);
    renderer.setPixelRatio(dpr);
    renderer.setSize(window.innerWidth, window.innerHeight, false);
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    if (reducedMotion.matches) draw(0);
  }
  window.addEventListener("resize", resize);

  // Put the gyroscope on the orb: project the orb's screen centre onto the plane z = 0.
  const ray = new THREE.Vector3();
  const edge = new THREE.Vector3();
  /** The point on the plane z = 0 under a screen pixel. */
  function onPlane(px, py, out) {
    ray.set((px / window.innerWidth) * 2 - 1, -(py / window.innerHeight) * 2 + 1, 0.5).unproject(camera);
    ray.sub(camera.position).normalize();
    return out.copy(camera.position).addScaledVector(ray, -camera.position.z / ray.z);
  }
  function placeGyro() {
    const r = orbEl?.getBoundingClientRect();
    if (!r || !r.width) {
      gyro.visible = false;
      return;
    }
    gyro.visible = true;
    const cy = r.top + r.height / 2;
    onPlane(r.left + r.width / 2, cy, gyro.position);
    onPlane(r.right, cy, edge);
    // The orb canvas's edge sits just outside its spectrum ring: hug it.
    gyro.scale.setScalar(edge.distanceTo(gyro.position) * (small() ? 0.8 : 0.92));
  }

  // ------------------------------------------------------------ loop
  let last = performance.now();
  let time = 0;
  function draw(dt) {
    time += dt;
    // Ease the lights towards the state's colours; repaint the terrain only while they move.
    const k = Math.min(1, dt * 2.5);
    const moving = Math.abs(cur.key.r - target.key.r) + Math.abs(cur.key.g - target.key.g) +
      Math.abs(cur.key.b - target.key.b) + Math.abs(cur.rim.r - target.rim.r) > 0.003;
    if (dt > 0 && moving) {
      cur.key.lerp(target.key, k);
      cur.rim.lerp(target.rim, k);
      applyColors();
    }
    const busy = state === "speaking" ? 1.8 : state === "thinking" ? 1.4 : 1;

    pointer.x += (pointer.tx - pointer.x) * Math.min(1, dt * 2);
    pointer.y += (pointer.ty - pointer.y) * Math.min(1, dt * 2);
    camera.position.x = Math.sin(time * 0.05) * 1.6 + pointer.x * 1.2;
    camera.position.y = 2.2 + Math.sin(time * 0.07) * 0.5 - pointer.y * 0.7;
    camera.lookAt(0, 0.5, -20);

    for (const m of floaters) {
      const { base, spin, bob, phase } = m.userData;
      m.rotation.x += spin[0] * dt * busy;
      m.rotation.y += spin[1] * dt * busy;
      m.rotation.z += spin[2] * dt * busy;
      m.position.y = base.y + Math.sin(time * 0.6 + phase) * bob;
    }
    ringOuter.rotation.y = Math.sin(time * 0.3) * 0.25;
    ringGlow.rotation.z += dt * 0.6 * busy;
    ringTilt.rotation.z += dt * 0.25 * busy;
    ringTilt.rotation.y = time * 0.15 * busy;
    stars.rotation.y = time * 0.004;
    dust.rotation.y = time * 0.01;
    dust.position.y = Math.sin(time * 0.1) * 0.4;
    moon.material.opacity = 0.82 + Math.sin(time * 0.3) * 0.04;

    placeGyro();
    renderer.render(scene, camera);
  }

  let raf = 0;
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    draw(dt);
    raf = requestAnimationFrame(frame);
  }
  function play() {
    if (raf || reducedMotion.matches || document.hidden) return;
    last = performance.now();
    raf = requestAnimationFrame(frame);
  }
  function pause() {
    cancelAnimationFrame(raf);
    raf = 0;
  }
  document.addEventListener("visibilitychange", () => (document.hidden ? pause() : play()));
  reducedMotion.addEventListener("change", () => {
    pause();
    if (reducedMotion.matches) draw(0);
    else play();
  });

  resize();
  setTarget();
  cur.key.copy(target.key);
  cur.rim.copy(target.rim);
  applyColors();
  draw(0);
  play();
  document.documentElement.classList.add("has-3d");
}

try {
  if (canvas) start();
} catch (err) {
  console.warn("3D background disabled:", err);
  canvas?.remove();
}
