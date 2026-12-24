// Gelas boba 3D: isi gelas, boba, dan sedotannya mengikuti keadaan halaman.
import * as THREE from 'three';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

const DASAR = -1.6, BIBIR = 1.6, PENUH = 1.18, N = 58, RB = .165;
const jari = y => .92 + (y - DASAR) / (BIBIR - DASAR) * .4;
const SED_A = new THREE.Vector3(-.32, -1.42, .18), SED_B = new THREE.Vector3(.62, 3.45, -.1);
const campur = (a, b, t) => a + (b - a) * t;

export function buatGelas(kanvas, { diam = false } = {}) {
  const r = new THREE.WebGLRenderer({ canvas: kanvas, alpha: true, antialias: true, powerPreference: 'low-power' });
  r.toneMapping = THREE.ACESFilmicToneMapping;
  r.toneMappingExposure = 1.08;
  const adegan = new THREE.Scene(), kamera = new THREE.PerspectiveCamera(28, 1, .1, 40);
  const pm = new THREE.PMREMGenerator(r);
  adegan.environment = pm.fromScene(new RoomEnvironment(), .03).texture;
  const lampu = new THREE.DirectionalLight(0xffffff, 2.2);
  lampu.position.set(-3, 5, 5);
  adegan.add(lampu);
  const gelas = new THREE.Group();
  adegan.add(gelas);

  // ---------- cairan ----------
  const u = {
    waktu: { value: 0 }, tinggi: { value: DASAR }, miring: { value: new THREE.Vector2() }, riak: { value: 0 },
    teh: { value: new THREE.Color('#f0801f') }, tua: { value: new THREE.Color('#a93c06') }, susu: { value: new THREE.Color('#fff3df') },
  };
  const DERAU = `
    float h(vec3 p){ p=fract(p*.3183099+.1); p*=17.; return fract(p.x*p.y*p.z*(p.x+p.y+p.z)); }
    float n(vec3 x){ vec3 i=floor(x), f=fract(x); f=f*f*(3.-2.*f);
      return mix(mix(mix(h(i),h(i+vec3(1,0,0)),f.x),mix(h(i+vec3(0,1,0)),h(i+vec3(1,1,0)),f.x),f.y),
                 mix(mix(h(i+vec3(0,0,1)),h(i+vec3(1,0,1)),f.x),mix(h(i+vec3(0,1,1)),h(i+vec3(1,1,1)),f.x),f.y),f.z); }
    float fbm(vec3 p){ float a=.5, s=0.; for(int i=0;i<4;i++){ s+=a*n(p); p=p*2.03+7.1; a*=.5; } return s; }`;
  const bahanCair = new THREE.ShaderMaterial({
    uniforms: u, transparent: true, depthWrite: false,
    vertexShader: `varying vec3 vP, vN, vV; void main(){ vP=position; vN=normalMatrix*normal; vec4 m=modelViewMatrix*vec4(position,1.); vV=-m.xyz; gl_Position=projectionMatrix*m; }`,
    fragmentShader: `
      uniform float waktu, tinggi, riak; uniform vec2 miring; uniform vec3 teh, tua, susu; varying vec3 vP, vN, vV;
      ${DERAU}
      void main(){
        float batas = tinggi + dot(vP.xz, miring) + sin(vP.x*5.+waktu*5.)*riak;
        if (vP.y > batas) discard;
        float dalam = batas - vP.y;
        vec3 q = vec3(vP.x*1.15, vP.y*.62 + waktu*.035, vP.z*1.15);
        vec3 w = vec3(fbm(q+vec3(0.,waktu*.05,0.)), fbm(q+5.2), fbm(q+9.7));
        float s = fbm(q*1.2 + w*2.6);
        float kabut = smoothstep(.47,.64, s + (.17 - dalam*.10));
        vec3 dasar = mix(teh, tua, smoothstep(.3,2.9,dalam));
        vec3 c = mix(dasar, susu, kabut*.86);
        if (!gl_FrontFacing) { gl_FragColor = vec4(mix(teh, susu, .45 + .35*s), 1.); }
        else {
          vec3 N = normalize(vN), V = normalize(vV), L = normalize(vec3(-.5,.75,.7));
          float d = .62 + .5*max(dot(N,L),0.), tepi = pow(1.-max(dot(N,V),0.),2.5);
          c = c*d + teh*tepi*.22;
          c += pow(max(dot(reflect(-L,N),V),0.),40.)*.25;
          c = mix(c, susu, smoothstep(.09,.0,dalam)*.6);
          gl_FragColor = vec4(c, .84);
        }
        #include <colorspace_fragment>
      }`,
  });
  const badan = (sela, atas) => new THREE.CylinderGeometry(jari(atas) - sela, jari(DASAR) - sela, atas - DASAR - .04, 72, 1);
  // sisi belakang (permukaan minuman) digambar lebih dulu daripada sisi depan
  const gCair = badan(.095, BIBIR).translate(0, (BIBIR + DASAR) / 2, 0);
  for (const [sisi, urut] of [[THREE.BackSide, 1], [THREE.FrontSide, 2]]) {
    const b = bahanCair.clone(); b.uniforms = u; b.side = sisi;
    const m = new THREE.Mesh(gCair, b); m.renderOrder = urut; gelas.add(m);
  }

  // ---------- gelas dan tutup ----------
  const kaca = (o, sisi) => new THREE.MeshPhysicalMaterial({
    color: 0xffffff, transparent: true, opacity: o, roughness: .04, metalness: 0, clearcoat: 1, clearcoatRoughness: .03,
    envMapIntensity: 1.5, side: sisi, depthWrite: false });
  const dinding = new THREE.CylinderGeometry(jari(BIBIR), jari(DASAR), BIBIR - DASAR, 72, 1, true);
  const kubah = new THREE.SphereGeometry(1.33, 64, 24, 0, Math.PI * 2, 0, Math.PI / 2);
  kubah.scale(1, .6, 1); kubah.translate(0, BIBIR, 0);
  for (const g of [dinding, kubah]) {
    const b = new THREE.Mesh(g, kaca(.1, THREE.BackSide)); b.renderOrder = 0; gelas.add(b);
    const d = new THREE.Mesh(g, kaca(.17, THREE.FrontSide)); d.renderOrder = 3; gelas.add(d);
  }
  const bBibir = new THREE.MeshPhysicalMaterial({ color: 0xffffff, transparent: true, opacity: .62, roughness: .15, clearcoat: 1 });
  for (const [y, rr, t] of [[BIBIR, 1.335, .05], [DASAR, .9, .04]]) {
    const c = new THREE.Mesh(new THREE.TorusGeometry(rr, t, 14, 90), bBibir);
    c.rotation.x = Math.PI / 2; c.position.y = y; c.renderOrder = 4; gelas.add(c);
  }

  // ---------- sedotan ----------
  const arah = SED_B.clone().sub(SED_A), panjang = arah.length(), putar = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), arah.clone().normalize());
  const bSed = new THREE.MeshPhysicalMaterial({ color: '#ffffff', transparent: true, opacity: .2, roughness: .12, clearcoat: 1, side: THREE.DoubleSide, depthWrite: false });
  const sedotan = new THREE.Group();
  sedotan.position.copy(SED_A); sedotan.quaternion.copy(putar); gelas.add(sedotan);
  const pipa = new THREE.Mesh(new THREE.CylinderGeometry(.225, .225, panjang, 32, 1, true).translate(0, panjang / 2, 0), bSed);
  sedotan.add(pipa);
  const bGaris = new THREE.MeshStandardMaterial({ color: '#f0801f', roughness: .3 });
  class Ulir extends THREE.Curve { constructor(f) { super(); this.f = f; } getPoint(t, o = new THREE.Vector3()) { const a = this.f + t * 26; return o.set(Math.cos(a) * .228, t * panjang, Math.sin(a) * .228); } }
  const garis = new THREE.Mesh(new THREE.TubeGeometry(new Ulir(0), 260, .034, 8), bGaris);
  sedotan.add(garis);
  const isiSed = new THREE.Mesh(new THREE.CylinderGeometry(.18, .18, 1, 24).translate(0, .5, 0), new THREE.MeshStandardMaterial({ color: '#f0801f', roughness: .35, transparent: true, opacity: .5, depthWrite: false }));
  sedotan.add(isiSed);

  // ---------- boba ----------
  const boba = new THREE.InstancedMesh(new THREE.SphereGeometry(1, 24, 18),
    new THREE.MeshPhysicalMaterial({ color: '#2a0f08', roughness: .22, clearcoat: 1, clearcoatRoughness: .12, envMapIntensity: .9 }), N);
  boba.frustumCulled = false;
  gelas.add(boba);
  const B = Array.from({ length: N }, (_, i) => ({
    p: new THREE.Vector3(Math.sin(i * 2.4) * .6, DASAR + .3 + i * .045, Math.cos(i * 2.4) * .6), v: new THREE.Vector3(), r: RB * (.9 + (i * 37 % 10) * .018), s: -1, ada: true }));

  // ---------- stiker pesanan ----------
  const kv = document.createElement('canvas'); kv.width = 760; kv.height = 530;
  const cx = kv.getContext('2d'), tek = new THREE.CanvasTexture(kv);
  tek.colorSpace = THREE.SRGBColorSpace; tek.anisotropy = 8;
  const y0 = -.86, y1 = .22, busur = 1.32;
  const stiker = new THREE.Mesh(new THREE.CylinderGeometry(jari(y1) + .012, jari(y0) + .012, y1 - y0, 40, 1, true, -busur / 2, busur).translate(0, (y0 + y1) / 2, 0),
    new THREE.MeshStandardMaterial({ map: tek, roughness: .7, transparent: true }));
  stiker.renderOrder = 5; stiker.rotation.y = -.12;
  gelas.add(stiker);
  let pesanan = { atas: 'Pesanan', judul: 'Belum ada link', bawah: 'Tempel dulu di kolom' };
  function gambarStiker() {
    const w = kv.width, t = kv.height;
    cx.clearRect(0, 0, w, t);
    cx.fillStyle = '#fff'; cx.beginPath(); cx.roundRect(6, 6, w - 12, t - 12, 46); cx.fill();
    cx.fillStyle = '#2b120b'; cx.textBaseline = 'alphabetic';
    cx.font = '700 44px "Instrument Sans", sans-serif'; cx.fillText(pesanan.atas, 52, 92, w - 104);
    cx.fillRect(52, 120, w - 104, 5);
    cx.font = '800 78px "Sour Gummy", sans-serif';
    const kata = (pesanan.judul || '').split(/\s+/), baris = [''];
    for (const k of kata) {
      const c = (baris.at(-1) + ' ' + k).trim();
      if (cx.measureText(c).width > w - 104 && baris.at(-1)) baris.push(k); else baris[baris.length - 1] = c;
    }
    if (baris.length > 3) { baris.length = 3; baris[2] = baris[2].replace(/.{2}$/, '') + '…'; }
    baris.forEach((b, i) => cx.fillText(b, 52, 212 + i * 80, w - 104));
    cx.font = '600 46px "Instrument Sans", sans-serif'; cx.fillText(pesanan.bawah || '', 52, t - 48, w - 104);
    tek.needsUpdate = true;
  }
  gambarStiker();
  document.fonts?.load('800 78px "Sour Gummy"').then(() => { gambarStiker(); if (diam) lukis(); }).catch(() => {});

  // ---------- gerak ----------
  let mode = 'diam', isi = 1, isiKini = diam ? 1 : 0, sed = 0, hisap = 0, jeda = 0, wkt = 0, macet = 0;
  const tuju = { teh: u.teh.value.clone(), tua: u.tua.value.clone() }, tunjuk = { x: 0, y: 0 }, rot = { x: 0, y: 0, vx: 0, vy: 0 };
  const M = new THREE.Matrix4(), d = new THREE.Vector3(), Q = new THREE.Quaternion(), S = new THREE.Vector3();

  function gerakBoba(dt) {
    const permukaan = u.tinggi.value;
    const aktif = mode === 'cari' || mode === 'unduh';
    jeda -= dt;
    if (aktif && jeda <= 0 && sed > .6) {
      // ambil boba terdekat dengan mulut sedotan
      let pilih = null, jr = 9;
      for (const b of B) if (b.ada && b.s < 0) { const q = b.p.distanceTo(SED_A); if (q < jr) { jr = q; pilih = b; } }
      const sisa = B.filter(b => b.ada && b.s < 0).length;
      if (pilih && (mode === 'cari' || sisa > N * isi)) { pilih.s = 0; pilih.dari = pilih.p.clone(); jeda = mode === 'cari' ? .2 : .07; }
    }
    for (const b of B) {
      if (!b.ada) {
        if (mode !== 'unduh') { b.ada = true; b.s = -1; const a = Math.random() * 6.28; b.p.set(Math.cos(a) * .5, BIBIR + Math.random() * .4, Math.sin(a) * .5); b.v.set(0, -1, 0); }
        continue;
      }
      if (b.s >= 0) {
        if (mode === 'macet') { b.p.x += Math.sin(wkt * 60 + b.r * 99) * .002; continue; }
        b.s += dt * (b.s < .05 ? .4 : .62);
        if (b.s < .05) b.p.lerpVectors(b.dari, SED_A, b.s / .05); else b.p.copy(SED_A).addScaledVector(arah, (b.s - .05) / .95);
        if (b.s >= .99) { b.ada = false; b.s = -1; }
        continue;
      }
      const basah = b.p.y < permukaan;
      b.v.y -= (basah ? 2.6 : 9) * dt;
      b.v.multiplyScalar(Math.exp(-(basah ? 2.4 : .3) * dt));
      if (aktif && basah) { d.copy(SED_A).sub(b.p); const q = d.length(); if (q < 1.3) b.v.addScaledVector(d, dt * 1.6 / (q + .2)); }
      b.v.x += (rot.vy * .9) * dt * (basah ? 1 : .2);
      b.p.addScaledVector(b.v, dt);
    }
    for (let k = 0; k < 3; k++) {
      for (let i = 0; i < N; i++) {
        const a = B[i]; if (!a.ada || a.s >= 0) continue;
        for (let j = i + 1; j < N; j++) {
          const b = B[j]; if (!b.ada || b.s >= 0) continue;
          d.subVectors(a.p, b.p); const m = a.r + b.r, q = d.lengthSq();
          if (q < m * m && q > 1e-6) { const l = Math.sqrt(q); d.multiplyScalar((m - l) / l * .5); a.p.add(d); b.p.sub(d); a.v.addScaledVector(d, 3); b.v.addScaledVector(d, -3); }
        }
        if (a.p.y < DASAR + a.r + .04) { a.p.y = DASAR + a.r + .04; a.v.y *= -.15; a.v.x *= .9; a.v.z *= .9; }
        const maks = jari(a.p.y) - a.r - .035, h = Math.hypot(a.p.x, a.p.z);
        if (h > maks) { a.p.x *= maks / h; a.p.z *= maks / h; a.v.x *= .7; a.v.z *= .7; }
      }
    }
  }

  function langkah(dt) {
    wkt += dt; u.waktu.value = wkt;
    const l = 1 - Math.exp(-dt * 3);
    u.teh.value.lerp(tuju.teh, l); u.tua.value.lerp(tuju.tua, l);
    bGaris.color.copy(u.tua.value); isiSed.material.color.copy(u.teh.value);
    isiKini = campur(isiKini, isi, 1 - Math.exp(-dt * (mode === 'unduh' ? 3 : 2.2)));
    u.tinggi.value = campur(DASAR + .02, PENUH, isiKini);
    const aktif = mode === 'cari' || mode === 'unduh' || mode === 'macet';
    hisap = campur(hisap, aktif ? 1 : 0, 1 - Math.exp(-dt * 4));
    const muka = Math.max(0, (u.tinggi.value - SED_A.y) / (SED_B.y - SED_A.y));
    sed = campur(sed, aktif ? 1 : muka, 1 - Math.exp(-dt * 3.2));
    isiSed.scale.y = Math.max(.001, sed * panjang * .995);
    // gelas menengok ke penunjuk; cairan tertinggal di belakangnya
    if (mode === 'macet') macet = Math.max(0, macet - dt * 1.4);
    const gx = tunjuk.y * .09, gy = tunjuk.x * .32 + Math.sin(wkt * .5) * .05;
    rot.vx += ((gx - rot.x) * 26 - rot.vx * 6) * dt; rot.vy += ((gy - rot.y) * 26 - rot.vy * 6) * dt;
    rot.x += rot.vx * dt; rot.y += rot.vy * dt;
    gelas.rotation.set(rot.x, rot.y, -rot.vy * .05 + Math.sin(wkt * 46) * .03 * macet);
    u.miring.value.set(rot.vy * .16 + Math.sin(wkt * 1.3) * .012, -rot.vx * .3);
    u.riak.value = .006 + hisap * .012 + Math.min(.03, Math.abs(rot.vy) * .02);
    gerakBoba(dt);
  }
  function lukis() {
    B.forEach((b, i) => { const k = b.ada ? b.r * Math.min(1, Math.max(0, (.99 - b.s) * 12)) : 0; boba.setMatrixAt(i, M.compose(b.p, Q, S.setScalar(k || 1e-5))); });
    boba.instanceMatrix.needsUpdate = true;
    r.render(adegan, kamera);
  }
  function ukur() {
    const w = kanvas.clientWidth, h = kanvas.clientHeight; if (!w || !h) return;
    r.setPixelRatio(Math.min(devicePixelRatio || 1, 1.75)); r.setSize(w, h, false);
    kamera.aspect = w / h;
    kamera.position.set(0, 1.9, Math.max(11.4, 6.6 / kamera.aspect)); kamera.lookAt(0, .82, 0);
    kamera.updateProjectionMatrix();
    if (diam) lukis();
  }
  let tampak = true, akhir = 0, jalan = 0;
  function detak(t) {
    jalan = 0;
    if (!tampak || document.hidden) return;
    let dt = Math.min(.05, (t - akhir) / 1000 || .016); akhir = t;
    for (; dt > 0; dt -= .017) langkah(Math.min(dt, .017));
    lukis(); mulai();
  }
  const mulai = () => { if (!diam && !jalan) jalan = requestAnimationFrame(detak); };
  const seketika = () => { for (let i = 0; i < 90; i++) langkah(.017); lukis(); };
  new ResizeObserver(ukur).observe(kanvas);
  new IntersectionObserver(e => { tampak = e.at(-1).isIntersecting; mulai(); }).observe(kanvas);
  document.addEventListener('visibilitychange', mulai);
  if (!diam) addEventListener('pointermove', e => { tunjuk.x = e.clientX / innerWidth * 2 - 1; tunjuk.y = e.clientY / innerHeight * 2 - 1; }, { passive: true });
  for (let i = 0; i < 160; i++) gerakBoba(.017);
  ukur();
  if (diam) seketika(); else mulai();

  return {
    rasa(teh, tua) { tuju.teh.set(teh); tuju.tua.set(tua); if (diam) seketika(); },
    mode(m) { mode = m; if (m === 'macet') macet = 1; if (m !== 'unduh') isi = 1; if (diam) seketika(); },
    isi(v) { isi = Math.max(.0, Math.min(1, v)); if (diam) { isiKini = isi; seketika(); } },
    pesan(p) { pesanan = p; gambarStiker(); if (diam) lukis(); },
  };
}
