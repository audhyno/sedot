const $ = s => document.querySelector(s);
const NAMA = {youtube: 'YouTube', tiktok: 'TikTok', facebook: 'Facebook', x: 'X', pinterest: 'Pinterest', spotify: 'Spotify'};
// warna halaman, warna teh, warna teh di dasar gelas
const RASA = {
  '': ['#ff9a3d', '#f0801f', '#a93c06'], youtube: ['#ff7f88', '#ef3f55', '#9c0f2a'], tiktok: ['#a9a4ff', '#7a6cf0', '#3a2a9c'],
  facebook: ['#7fb6ff', '#3f86ee', '#123f9a'], x: ['#cbc5c1', '#8b827d', '#38302d'], pinterest: ['#ff9280', '#f04a3c', '#8f1420'],
  spotify: ['#93d070', '#5aa83a', '#23601a'],
};
const LOKAL = ['127.0.0.1', 'localhost'].includes(location.hostname);
const MAKS_BLOB = 600 * 1048576; // di atas ini, unduhan diserahkan ke browser supaya memori HP tidak habis
const K_RIWAYAT = 'sedot-riwayat-v1', K_TEMA = 'sedot-tema';

const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? '' : v);
  }
  n.append(...kids.flat().filter(c => c != null && c !== false));
  return n;
};
const NS = 'http://www.w3.org/2000/svg';
const ikon = k => { const s = document.createElementNS(NS, 'svg'), g = document.createElementNS(NS, 'use'); s.setAttribute('class', 'ik'); s.setAttribute('aria-hidden', 'true'); g.setAttribute('href', '#i-' + k); s.append(g); return s; };
const simpan = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };
const muat = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
let tTimer;
const toast = m => { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(tTimer); tTimer = setTimeout(() => t.classList.remove('on'), 3200); };
const durasi = s => { if (!s) return ''; s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
const mb = b => { const m = b / 1048576; return m >= 1000 ? (m / 1024).toLocaleString('id-ID', {maximumFractionDigits: 1}) + ' GB' : m.toLocaleString('id-ID', {maximumFractionDigits: m < 10 ? 1 : 0}) + ' MB'; };
const ambilLink = t => { const m = (t || '').match(/https?:\/\/[^\s<>"']+/); return m ? m[0].replace(/[).,]+$/, '') : (t || '').trim(); };
function platform(url) {
  let h; try { const u = new URL(url); if (!/^https?:$/.test(u.protocol)) return null; h = u.hostname.toLowerCase(); } catch { return null; }
  const dom = d => h === d || h.endsWith('.' + d);
  if (['youtube.com', 'youtu.be', 'youtube-nocookie.com'].some(dom)) return 'youtube';
  if (dom('tiktok.com')) return 'tiktok';
  if (['facebook.com', 'fb.watch', 'fb.com'].some(dom)) return 'facebook';
  if (dom('x.com') || dom('twitter.com')) return 'x';
  if (dom('pin.it') || /(^|\.)pinterest\.(com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$/.test(h)) return 'pinterest';
  if (dom('spotify.com') || dom('spotify.link')) return 'spotify';
  return null;
}

// ---------- gelas 3D (hiasan: halaman tetap jalan tanpa WebGL) ----------
let gelas = null;
const antre = {};
const G = (f, ...a) => { antre[f] = a; if (gelas) gelas[f](...a); };
import('/gelas.js').then(m => {
  gelas = m.buatGelas($('#gelas'), {diam: matchMedia('(prefers-reduced-motion: reduce)').matches});
  for (const f of ['rasa', 'mode', 'isi', 'pesan']) if (antre[f]) gelas[f](...antre[f]);
  $('#gelas').classList.add('siap');
}).catch(e => { console.warn('Gelas 3D tidak bisa dibuka:', e); $('.panggung').hidden = true; });

let rasaKini;
function rasa(p) {
  p = p || '';
  if (p === rasaKini) return; rasaKini = p;
  const [hal, teh, tua] = RASA[p];
  document.documentElement.style.setProperty('--rasa', hal);
  $('meta[name=theme-color]').content = hal;
  G('rasa', teh, tua);
}

// ---------- tema ----------
const akar = document.documentElement;
const setTema = t => { akar.dataset.tema = t; $('#tema').setAttribute('aria-pressed', t === 'gelap'); };
setTema(akar.dataset.tema);
$('#tema').onclick = () => { const t = akar.dataset.tema === 'gelap' ? 'terang' : 'gelap'; setTema(t); simpan(K_TEMA, t); };
if (LOKAL) { $('#yt-ket').parentNode.remove(); $('#laptop').hidden = true; $('nav a[href="#laptop"]').hidden = true; }

// ---------- kolom link ----------
const inp = $('#url'), hasil = $('#hasil');
function tandai() {
  const p = platform(ambilLink(inp.value));
  if (p) $('#biji').dataset.p = p; else delete $('#biji').dataset.p;
  $('#kolom').classList.toggle('isi', !!inp.value);
  if (!unduhan) rasa(p);
}
inp.addEventListener('input', tandai);
$('#hapus').onclick = () => { inp.value = ''; tandai(); inp.focus(); };
$('#tempel').onclick = async () => {
  try {
    const t = await navigator.clipboard.readText();
    if (!t.trim()) return toast('Papan klip kosong. Salin link videonya dulu.');
    inp.value = ambilLink(t); tandai(); $('#form').requestSubmit();
  } catch { inp.focus(); toast('Browser tidak mengizinkan akses papan klip. Tempel manual di kolomnya.'); }
};

let mencari = null, unduhan = null;
$('#form').addEventListener('submit', e => {
  e.preventDefault();
  if (unduhan) return toast('Tunggu unduhan ini selesai, atau batalkan dulu.');
  const url = ambilLink(inp.value);
  if (!url) { inp.focus(); return toast('Tempel link videonya dulu.'); }
  inp.value = url; tandai();
  if (!platform(url)) return gagal({error: 'Link ini bukan dari platform yang didukung. Pakai link YouTube, TikTok, Facebook, X, Pinterest, atau podcast Spotify.'}, url, false);
  cari(url);
});

async function cari(url) {
  if (unduhan) return toast('Tunggu unduhan ini selesai, atau batalkan dulu.');
  mencari?.abort();
  const ctl = mencari = new AbortController(), p = platform(url);
  inp.value = url; tandai();
  $('#kirim').disabled = true; document.body.classList.add('ada');
  G('mode', 'cari'); G('pesan', {atas: NAMA[p], judul: 'Sedang dibuatkan', bawah: 'Tunggu sebentar'});
  hasil.replaceChildren(el('div', {class: 'kartu muat', 'aria-busy': 'true'}, 'Membaca link ' + NAMA[p] + '…'));
  keHasil();
  const sp = new URL(location.href); sp.searchParams.set('url', url); sp.hash = ''; history.replaceState(null, '', sp);
  try {
    const r = await fetch('/api/info?url=' + encodeURIComponent(url), {signal: ctl.signal});
    const d = await r.json().catch(() => ({ok: false, error: r.status === 504 ? 'Server terlalu lama merespons. Coba lagi.' : `Server sedang bermasalah (${r.status}). Coba lagi sebentar lagi.`}));
    if (ctl !== mencari) return;
    if (d.ok) { tampil(d); catat(d); } else gagal(d, url, true);
  } catch (e) {
    if (e.name !== 'AbortError') gagal({error: 'Tidak bisa terhubung ke server. Periksa koneksi internetmu.'}, url, true);
  } finally {
    if (ctl === mencari) { $('#kirim').disabled = false; mencari = null; }
  }
}
function keHasil() { if (matchMedia('(max-width:860px)').matches) scrollTo({top: 0, behavior: 'smooth'}); }

function gagal(d, url, ulang) {
  document.body.classList.add('ada');
  G('mode', 'macet'); G('pesan', {atas: NAMA[platform(url)] || 'Pesanan', judul: 'Bobanya nyangkut', bawah: 'Lihat keterangannya'});
  const blokir = d.kode === 'youtube_blokir' && !LOKAL;
  hasil.replaceChildren(el('div', {class: 'kartu gagalan', role: 'alert'},
    el('h2', {}, blokir ? 'YouTube hanya bisa dari laptop' : 'Belum berhasil'),
    el('p', {}, d.error || 'Terjadi kesalahan.', blokir ? ' Jalankan Sedot di laptopmu, lalu tempel link yang sama di sana.' : ''),
    el('div', {class: 'baris'},
      blokir && el('a', {class: 'utama', href: '#laptop'}, 'Cara pasang'),
      blokir && el('a', {class: 'polos', href: 'http://127.0.0.1:8000/?url=' + encodeURIComponent(url)}, 'Sudah terpasang, buka'),
      ulang && !blokir && el('button', {class: 'utama', type: 'button', onclick: () => cari(url)}, 'Coba lagi')),
    d.detail && el('details', {}, el('summary', {}, 'Detail teknis'), el('code', {}, d.detail))));
}

function tampil(d) {
  G('mode', 'diam'); rasa(d.platform);
  G('pesan', {atas: NAMA[d.platform], judul: d.title, bawah: [d.uploader, durasi(d.duration)].filter(Boolean).join(', ')});
  const foto = el('div', {class: 'foto'}, ikon(d.platform));
  if (d.thumbnail) { const g = el('img', {src: d.thumbnail, alt: '', referrerpolicy: 'no-referrer', decoding: 'async'}); g.onerror = () => g.remove(); foto.append(g); }
  const kartu = el('article', {class: 'kartu'}, el('div', {class: 'kepala'}, foto,
    el('div', {}, el('h2', {}, d.title), el('p', {}, [d.uploader, durasi(d.duration)].filter(Boolean).join(', ')))));
  hasil.replaceChildren(kartu);
  if (d.blocked) {
    kartu.append(el('p', {class: 'kabar'}, d.blocked), el('div', {class: 'aksi'}, el('a', {class: 'utama', href: d.url, target: '_blank', rel: 'noopener'}, 'Buka di Spotify')));
    return;
  }
  let pilih = null;
  const tombol = el('button', {class: 'utama', type: 'button'}), batal = el('button', {class: 'batal', type: 'button', hidden: true}, 'Batal'), kabar = el('p', {class: 'kabar', role: 'status', hidden: true});
  const label = () => { tombol.replaceChildren(el('span', {}, d.jenis === 'show' ? 'Sedot episode ini' : 'Sedot ' + pilih.label)); };
  const grup = (judul, daftar, panjang) => daftar.length && el('fieldset', {}, el('legend', {}, judul), el('div', {class: 'ukuran' + (panjang ? ' daftar' : '')}, daftar.map(o => {
    const r = el('input', {type: 'radio', name: 'mutu', onchange: () => { pilih = o; if (!unduhan) label(); }});
    if (!pilih) { pilih = o; r.checked = true; }
    const ket = panjang ? [durasi(o.duration), o.size && mb(o.size)] : [o.size ? 'sekitar ' + mb(o.size) : o.note || o.ext.toUpperCase(), o.watermark && 'ada watermark'];
    return el('label', {}, r, el('b', {}, o.label), el('small', {}, ket.filter(Boolean).join(', ')));
  })));
  const show = d.jenis === 'show';
  kartu.append(...[grup('Video', d.video), grup(show ? 'Episode terbaru' : 'Suara saja', d.audio, show)].filter(Boolean), el('div', {class: 'aksi'}, tombol, batal), kabar);
  label();
  tombol.onclick = () => { if (!unduhan) unduh(d, pilih, {tombol, batal, kabar, label, kartu}); };
}

// ---------- unduh ----------
// File dibaca lewat fetch supaya progresnya asli, lalu disimpan. File sangat besar diserahkan ke browser.
async function unduh(d, o, ui) {
  const alamat = '/api/download?url=' + encodeURIComponent(d.url) + '&opt=' + encodeURIComponent(o.id);
  const katakan = (t, buruk) => { ui.kabar.hidden = !t; ui.kabar.textContent = t; ui.kabar.classList.toggle('gagal', !!buruk); };
  const kata = t => ui.tombol.replaceChildren(el('span', {}, t));
  if ((o.size || 0) > MAKS_BLOB) {
    el('a', {href: alamat, download: ''}).click();
    return katakan('File ini besar, jadi diunduh langsung oleh browser. Lihat progresnya di panel unduhan, biasanya mulai dalam 10 detik.');
  }
  const ctl = unduhan = new AbortController();
  const radio = ui.kartu.querySelectorAll('input[type=radio]');
  radio.forEach(r => { r.disabled = true; });
  ui.batal.hidden = false; ui.batal.onclick = () => ctl.abort();
  ui.tombol.classList.add('jalan'); ui.tombol.style.setProperty('--maju', 0);
  katakan(''); kata('Menyiapkan file…');
  G('mode', 'unduh'); G('isi', 1);
  try {
    const r = await fetch(alamat, {signal: ctl.signal});
    if (!r.ok) throw Object.assign(new Error(), {pesan: (await r.json().catch(() => ({}))).error});
    const pasti = +r.headers.get('content-length') || 0, total = pasti || o.size || 0;
    const nama = decodeURIComponent((r.headers.get('content-disposition') || '').match(/filename\*=UTF-8''([^;]+)/)?.[1] || 'sedot.' + o.ext);
    const baca = r.body.getReader(), bagian = [];
    let masuk = 0, lalu = 0;
    for (;;) {
      const {done, value} = await baca.read();
      if (done) break;
      bagian.push(value); masuk += value.length;
      const kini = performance.now();
      if (kini - lalu < 120) continue;
      lalu = kini;
      // ukuran perkiraan bisa meleset, jadi jangan pernah menulis 100% sebelum benar-benar selesai
      const maju = total ? Math.min(masuk / total, pasti ? 1 : .97) : 1 - Math.exp(-masuk / 2e7);
      ui.tombol.style.setProperty('--maju', maju.toFixed(3));
      kata(total ? `${Math.floor(maju * 100)}%, ${mb(masuk)}` : mb(masuk));
      G('isi', 1 - maju);
    }
    if (!masuk || (pasti && masuk < pasti)) throw Object.assign(new Error(), {pesan: 'Sambungan terputus sebelum file selesai. Coba lagi.'});
    const url = URL.createObjectURL(new Blob(bagian, {type: r.headers.get('content-type') || ''}));
    const a = el('a', {href: url, download: nama}); document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    ui.tombol.style.setProperty('--maju', 1); G('isi', 0);
    kata('Habis tersedot'); katakan(`${nama} (${mb(masuk)}) ada di folder unduhanmu.`);
    await new Promise(s => setTimeout(s, 1900));
    G('mode', 'diam');
  } catch (e) {
    const batal = e.name === 'AbortError';
    G('mode', batal ? 'diam' : 'macet');
    katakan(batal ? 'Unduhan dibatalkan.' : e.pesan || 'Unduhan terputus. Coba lagi, atau pilih kualitas lain.', !batal);
  } finally {
    unduhan = null;
    radio.forEach(r => { r.disabled = false; });
    ui.batal.hidden = true; ui.tombol.classList.remove('jalan'); ui.tombol.style.removeProperty('--maju'); ui.label();
  }
}
addEventListener('beforeunload', e => { if (unduhan) e.preventDefault(); });

// ---------- riwayat ----------
function catat(d) {
  const r = muat(K_RIWAYAT, []).filter(x => x.url !== d.url);
  r.unshift({url: d.url, title: d.title, platform: d.platform, t: Date.now()});
  simpan(K_RIWAYAT, r.slice(0, 8)); gambarRiwayat();
}
function gambarRiwayat() {
  const r = muat(K_RIWAYAT, []).filter(x => NAMA[x.platform]), kotak = $('#riwayat');
  if (!r.length) return kotak.replaceChildren();
  kotak.replaceChildren(
    el('div', {class: 'rk'}, el('h2', {}, 'Terakhir dicari'), el('button', {class: 'batal', type: 'button', onclick: () => { simpan(K_RIWAYAT, []); gambarRiwayat(); }}, 'Hapus')),
    el('ul', {}, r.map(x => el('li', {}, el('button', {type: 'button', onclick: () => cari(x.url)}, el('span', {class: 'biji'}, ikon(x.platform)), el('span', {}, x.title || x.url))))));
}
gambarRiwayat();

rasa('');
const awal = ambilLink(new URLSearchParams(location.search).get('url'));
if (awal) { inp.value = awal; tandai(); if (platform(awal)) cari(awal); }
