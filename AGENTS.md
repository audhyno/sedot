# Konteks proyek Sedot (untuk AI agent berikutnya)

Dokumen ini merangkum cara Sedot dibangun, keputusan teknis yang sudah diambil beserta alasannya, hasil uji, dan pekerjaan yang tersisa. Baca seluruhnya sebelum mengubah kode. Banyak hal di sini ditemukan lewat uji coba dan tidak kelihatan dari kodenya saja.

Terakhir diperbarui: 24 Desember 2026.

## Ringkasan

Sedot adalah web pengunduh video dan audio dari link media sosial. Pengguna menempel link, Sedot menampilkan judul, thumbnail, dan pilihan kualitas, lalu file dialirkan ke browser sebagai MP4, MP3, atau M4A.

| | |
| --- | --- |
| Web (publik) | https://sedot-six.vercel.app |
| Repo | https://github.com/audhyno/sedot (branch `main`) |
| Hosting | Vercel, team `dee-6b61` (`team_eRH9GmAF3hQ7lOhDuAb5e2l0`), project `sedot` (`prj_B2pOuPpNRQSBLF0nUyfj69Wme3Co`), framework preset `fastapi`, region `iad1` |
| Bahasa UI | Indonesia, gaya santai tapi sopan |

**Bagikan hanya `sedot-six.vercel.app`.** Alias `sedot-dee-6b61.vercel.app` dan `sedot-git-main-...` dilindungi Vercel Authentication (Standard Protection), jadi orang lain akan diarahkan ke halaman login.

## Aturan dari pemilik proyek

- **Setiap perubahan harus di-push ke GitHub dan ter-deploy ke Vercel.** Project sudah terhubung ke repo: setiap push ke `main` otomatis menjadi deployment production. Setelah push, cek deployment-nya sampai `READY`, lalu uji ulang.
- Identitas commit: `audhyno <177939202+audhyno@users.noreply.github.com>`. Jangan pakai email pribadi pemilik.
- Pemilik berkomunikasi dalam bahasa Indonesia santai ("gue/lo"). Jawab dengan gaya yang sama.

## Batas etika yang sudah diputuskan (jangan dilanggar)

1. **Lagu Spotify tidak diunduh.** Audio di Spotify dilindungi DRM dan tidak disentuh; jangan pula mencarikan salinannya di situs lain. Yang didukung hanya **podcast** yang juga diterbitkan pembuatnya lewat RSS publik: Sedot mencari RSS itu di direktori Apple Podcasts (nama acara dan judul episode harus sama persis), lalu mengambil MP3 dari penerbit.
2. **Blokir bot YouTube tidak diakali.** Jangan ganti-ganti `player_client` yt-dlp, memakai proxy residensial, atau trik lain untuk menembus "Sign in to confirm you're not a bot". Satu percobaan memutar player client sudah ditolak sebagai akses tanpa izin, dan kodenya sudah dihapus.
3. **Jangan memakai endpoint situs downloader pihak ketiga** (misalnya youtubeultra.com dan sejenisnya). Pemilik sempat mengusulkannya dan sudah ditolak. Alasannya: itu API tidak resmi milik orang lain yang dipakai tanpa izin, intinya tetap mengakali blokir YouTube, tidak stabil, dan link pengguna jadi lewat server yang tidak jelas.
4. **Cookie akun tidak boleh lewat chat atau masuk repo.** Cookie setara akses login. Pemilik harus menempelkannya sendiri di Environment Variables Vercel.
5. Hanya untuk konten publik. Disclaimer hak cipta tetap ada di UI dan README.

## Status per platform (diuji di Vercel production, 15 Des 2026)

| Platform | Info | Unduh | Link uji |
| --- | --- | --- | --- |
| TikTok | OK | Video tanpa watermark (658 KB, `Content-Length` ikut), MP3 141 KB | `https://www.tiktok.com/@pokemonlife22/video/7059698374567611694` |
| Facebook | OK | 1080p hasil gabung DASH video + audio (7,7 MB) | `https://www.facebook.com/cnn/videos/10155529876156509/` |
| X / Twitter | OK | 720p langsung (1,4 MB), MP3 dari HLS audio (374 KB) | `https://x.com/historyinmemes/status/1790637656616943991` |
| Pinterest | OK | HLS ke MP4, 16,9 MB dalam 2,2 detik | `https://www.pinterest.com/pin/664281013778109217/` |
| Spotify | Lagu: judul + sampul. Podcast: episode dan daftar 10 episode terbaru | Podcast saja, MP3 dari RSS penerbit | `https://open.spotify.com/show/1VXcH8QHkjRcTCEd88U3ti` |
| YouTube | Di Vercel **gagal** ("Sign in to confirm you're not a bot"). Di komputer rumah OK (diuji 24 Des 2026) | Di komputer rumah OK sampai 2160p, MP3, M4A | `https://www.youtube.com/watch?v=jNQXAC9IVRw` |

Link uji X `twitter.com/starwars/status/665052190608723968` sudah mati (amplify), jadi jangan dipakai.

## Struktur file

```
app.py             Backend FastAPI: baca link, podcast Spotify, pilih format, alirkan file
public/index.html  Kerangka halaman
public/gaya.css    Gaya. Seluruh warna halaman ikut variabel --rasa, yang berganti per platform
public/app.js      Logika halaman: info, unduhan dengan progres asli, riwayat, tema
public/gelas.js    HASIL BUILD gelas boba 3D. Jangan disunting; ubah gelas/gelas.js lalu `cd gelas && npm i && npm run build`
gelas/             Sumber gelas 3D (three.js, esbuild). Hasil build ikut di-commit karena Vercel tidak membangunnya
Sedot.bat          Menjalankan Sedot di Windows dengan klik dua kali
requirements.txt   fastapi, httpx, yt-dlp[default], imageio-ffmpeg==0.6.0, deno
.python-version    3.12 (versi Python di Vercel)
README.md          Dokumentasi untuk manusia, termasuk cara memasang cookie YouTube
AGENTS.md          Dokumen ini (CLAUDE.md hanya mengimpor file ini)
```

Vercel menyajikan `public/` lewat CDN di path root (`/` → `public/index.html`). Mount `StaticFiles` di akhir `app.py` hanya untuk menjalankan lokal. Tidak ada `vercel.json`. Durasi maksimum function memakai default Fluid compute (sekitar 300 detik).

## API

Semua respons error berbentuk `{"ok": false, "error": "<pesan Indonesia untuk pengguna>", "detail": "<pesan teknis>", "kode": ""}`. `kode` bernilai `youtube_blokir` kalau YouTube menolak server.

- `GET /api/health` → `{ok, yt_dlp, ffmpeg, deno, youtube_cookies}`. Nilai `deno: false` itu normal pada instance baru, karena deno baru diunduh saat ada link YouTube.
- `GET /api/info?url=` → `{ok, platform, url, title, uploader, duration, thumbnail, width, height, video: [...], audio: [...]}`. Untuk Spotify ada field `blocked` berisi penjelasan DRM dan daftar `video`/`audio` kosong. `url` boleh berupa teks bagikan yang mengandung link, karena link pertama akan diambil.
- `GET /api/download?url=&opt=&t=` → file dialirkan dengan `Content-Disposition: attachment` (nama file UTF-8). `t` adalah token dari browser. Kalau respons sukses, server memasang cookie `sedot_dl=<t>` supaya halaman tahu unduhan sudah mulai.

Kode `opt` (divalidasi dengan regex `(d|h|a3):[\w.\-]+|m:[\w.\-]+\+[\w.\-]+`):

| Kode | Arti | Cara kerja |
| --- | --- | --- |
| `d:<format_id>` | Langsung | httpx stream. Untuk `*.googlevideo.com` diambil per 10 MB dengan header Range (`POTONGAN`) supaya tidak diperlambat |
| `h:<format_id>` | HLS ke MP4 | `ffmpeg -c copy -bsf:a aac_adtstoasc` lalu fragmented MP4 ke stdout |
| `m:<video_id>+<audio_id>` | Gabung | ffmpeg dengan 2 input, `-map 0:v:0 -map 1:a:0 -c copy` lalu fragmented MP4 |
| `p:<hash>` | Episode podcast | MP3 dari RSS penerbit. `klien_publik()` menolak alamat jaringan dalam di setiap redirect, karena isi RSS ditulis orang lain |
| `a3:<format_id>` | MP3 | `ffmpeg -vn -c:a libmp3lame -b:a 192k -f mp3` |

## Alur penting

1. `/api/info` menjalankan `baca_link()` (yt-dlp `extract_info(download=False)`) di thread dengan timeout 55 detik, lalu `susun_pilihan()` memilih maksimal 5 opsi video dan 2 opsi audio.
2. `/api/download` **mengekstrak ulang** link-nya, lalu mencari `format_id` yang diminta. Ini disengaja: URL YouTube terikat ke IP yang mengekstrak, dan cara ini tidak butuh secret untuk menandatangani URL. Konsekuensinya, unduhan baru mulai 3–15 detik setelah tombol ditekan.
3. Header HTTP dan cookie setiap format disimpan di `f["_hdr"]` (diambil dari `ydl.cookiejar.get_cookie_header(url)`), lalu diteruskan ke httpx atau ke ffmpeg (`-user_agent`, `-headers`). File TikTok biasanya hanya mau dikirim kalau cookie dari halaman videonya ikut.
4. Sebelum mengirim respons, `alirkan_ffmpeg` membaca 64 KB pertama dari ffmpeg (timeout 50 detik). Kalau ffmpeg gagal, server masih bisa membalas JSON error, bukan file rusak.
5. Di browser, file dibaca lewat `fetch` supaya progresnya asli, lalu disimpan sebagai blob. Tanpa `Content-Length` (hasil ffmpeg), progres memakai perkiraan ukuran dan ditahan di 97%. File di atas 600 MB diserahkan langsung ke browser.
6. Kalau ffmpeg gagal di tengah, server memutus koneksi supaya file terpotong tidak dianggap selesai.
7. Gelas 3D adalah hiasan: `mode('cari'|'unduh'|'macet'|'diam')` dan `isi(0..1)` dipanggil dari `app.js`. Halaman tetap berfungsi tanpa WebGL.

## Logika pemilihan format (`susun_pilihan`)

- Label resolusi diambil dari **sisi terpendek** (`tinggi()`), jadi video tegak 576x1024 tertulis "576p", bukan "1024p".
- Format tanpa info resolusi diberi kunci negatif (`kunci_tinggi`): `hd` → -1 (label "HD"), `sd` → -2 ("SD"), lainnya → -3 ("Video"). Format ini dibuang kalau sudah ada minimal 2 opsi dengan resolusi nyata.
- Kalau ada versi tanpa watermark, versi bertanda air (TikTok `download`) disembunyikan.
- Satu opsi per resolusi. Urutan prioritas: format langsung, lalu HLS, lalu gabung `m:` (video-only MP4 + audio m4a terbaik). Setelah itu tanpa watermark, codec avc/h264, lalu `tbr` tertinggi.
- Audio: MP3 dari audio-only terbaik (atau format gabungan terkecil kalau tidak ada), dan M4A asli kalau tersedia.
- Perkiraan ukuran: `filesize`, lalu `filesize_approx`, lalu `tbr × durasi`. Perkiraan dari `tbr` bisa meleset jauh (X 720p diperkirakan 4,2 MB, aslinya 1,4 MB). UI menampilkannya dengan tanda "±".

## Jebakan teknis yang sudah dipecahkan

1. **Batas ukuran function 250 MB.** imageio-ffmpeg 0.8.2 membawa ffmpeg 9.0.2 sebesar 172 MB, terlalu besar. Dipakai `imageio-ffmpeg==0.6.0` (ffmpeg 7.0.2 statis, 79 MB, punya libmp3lame dan aac). Seluruh dependensi terpasang sekitar 211 MB. Hati-hati menambah dependensi besar.
2. **ffmpeg statis crash (segfault) saat membaca MPEG-TS/HLS.** Penyebabnya, iconv di glibc statis memuat modul `gconv` milik sistem yang versinya berbeda. Solusinya, ffmpeg dijalankan dengan env `GCONV_PATH=/tmp/sedot-tanpa-gconv` (folder yang tidak ada). Jangan hapus baris ini.
3. **HLS ke MP4 butuh `-bsf:a aac_adtstoasc`** (audio ADTS di TS).
4. **Vercel tidak membundel biner `deno` dari paket pip** (biner itu ada di `.venv/bin`, bukan di site-packages). yt-dlp butuh runtime JavaScript untuk YouTube. Jadi `siapkan_deno()` mengunduh rilis resmi deno v2.9.9 (`deno-x86_64-unknown-linux-gnu.zip`, 43 MB, dari GitHub releases dengan cadangan dl.deno.land) ke `/tmp/deno-bin/deno`, sekali per instance, hanya untuk link YouTube dan hanya di Linux x86_64. Paket pip `deno` tetap ada di requirements supaya bisa jalan lokal.
5. **Jangan pakai `ignore_no_formats_error`.** Opsi itu menelan error bot YouTube sehingga yang muncul hanya "tidak ada format". Peringatan yt-dlp dikumpulkan lewat logger `Catatan` dan ditampilkan di "Detail teknis".
6. **Streaming respons di atas 4,5 MB berjalan di Vercel Python** (StreamingResponse, sudah diuji sampai 16,9 MB). Vercel mengompres respons `application/octet-stream`. Jadi kalau menguji dengan data nol, byte yang diterima akan kecil sekali karena terkompresi, bukan terpotong.
7. **Folder yang bisa ditulis hanya `/tmp`.** `DENO_DIR`, `XDG_CACHE_HOME`, dan cache yt-dlp diarahkan ke sana.
8. Biner yang kehilangan izin eksekusi disalin ke `/tmp` lalu di-`chmod` (`bisa_jalan()`).
9. **ffmpeg dijalankan dengan `subprocess.Popen` + thread, bukan subprocess asyncio.** `uvicorn --reload` di Windows memakai event loop yang tidak mendukungnya.
10. **ffmpeg membaca googlevideo lewat `Perantara`** (server kecil di 127.0.0.1 yang mengambil per 10 MB dengan Range). Tanpa itu, video 42 MB butuh lebih dari 150 detik; dengan itu 14 detik.
11. Audio stereo didahulukan (`mutu_audio`). Trek 5.1 YouTube bitrate-nya lebih tinggi tapi bisa bisu di HP.
12. Pembatas laju: 40 permintaan per 10 menit per IP (`x-forwarded-for`). Hitungannya di memori dan per instance, jadi bukan pembatas global.

## YouTube: status dan pekerjaan yang tersisa

- Di Vercel, YouTube menolak dengan "Sign in to confirm you're not a bot". Pesan error yang ramah pengguna sudah ada di `pesan_error()`.
- Solusi resmi yang sudah dipasang di kode: **cookie akun YouTube milik pemilik** lewat env `YOUTUBE_COOKIES` (isi `cookies.txt` format Netscape) atau `YOUTUBE_COOKIES_B64`. `cookie_youtube()` menulisnya ke `/tmp/sedot-youtube-cookies.txt` (izin 600) dan memakainya hanya untuk link YouTube. Kalau cookie sudah terpasang tapi masih diblokir, muncul pesan "cookie mungkin kedaluwarsa".
- **Menunggu pemilik:** mengekspor cookie dari akun Google cadangan (ekstensi "Get cookies.txt LOCALLY", login di jendela incognito, ekspor, tutup tanpa logout), lalu menempelkannya di Vercel → Settings → Environment Variables. Langkah lengkapnya ada di README. Agent tidak bisa dan tidak boleh melakukan bagian ini.
- Setelah pemilik bilang cookie sudah dipasang:
  1. Redeploy (`create_deployment` dengan `deploymentId` deployment terakhir), karena env var baru hanya berlaku setelah deploy ulang.
  2. Pastikan `/api/health` menunjukkan `youtube_cookies: true`.
  3. Uji `/api/info` dengan link YouTube di atas, lalu uji opsi `m:` (gabung HD), `d:` (M4A, jalur Range per 10 MB), dan `a3:` (MP3).
  4. Laporkan hasilnya apa adanya. Dengan cookie, yt-dlp memakai client default untuk akun yang login (`tv_downgraded`, `web`). Jangan memaksa client lain untuk mengakali blokir.
- Alternatif tanpa cookie: jalankan Sedot di komputer sendiri (IP rumahan biasanya tidak diblokir).

## Cara menguji

**Lokal** (container ini tidak bisa mengakses situs media sosial, jadi uji pakai media buatan):

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt uvicorn
uvicorn app:app --reload   # http://127.0.0.1:8000
```

Pola uji yang dipakai selama pengembangan:

- Buat file contoh dengan ffmpeg dari imageio-ffmpeg: `testsrc` + `sine` untuk MP4 progresif, video-only 720p, audio-only m4a, dan playlist HLS (`-f hls`).
- Sajikan file itu dengan server HTTP yang **mendukung Range**. `python -m http.server` tidak mendukung Range, sehingga ffmpeg gagal membaca MP4/M4A yang moov-nya di akhir file. Itu kesalahan pengujian, bukan bug Sedot.
- Ganti `app.baca_link` dengan fungsi palsu yang mengembalikan info dict berisi URL lokal, lalu panggil semua kode `opt` lewat `fastapi.testclient.TestClient`. Periksa hasilnya dengan `ffmpeg -i` (stream video dan audio, durasi).
- Uji UI dengan Playwright (Chromium sudah terpasang): alur tempel dari clipboard, hasil, unduh (event `download` dan status "Diunduh"), error, Spotify, mode gelap, iPhone 13 tanpa overflow horizontal.

**Production** (lewat Vercel MCP):

- `web_fetch_vercel_url` untuk `/api/health` dan `/api/info?url=...`. Selalu pakai domain `sedot-six.vercel.app`.
- Jangan ambil `/api/download` langsung lewat MCP: respons biner yang besar memutus koneksi MCP. Dulu dipakai endpoint sementara yang meminta file ke dirinya sendiri lewat URL publik lalu menghitung byte. Kalau perlu lagi, tambahkan sementara, uji, lalu **hapus lagi** sebelum selesai.
- Log runtime: `get_runtime_logs` dengan project id di atas. Status build: `list_deployment_events` dengan `builds: 1`.

## Ide lanjutan (belum dikerjakan)

- Perkiraan ukuran yang lebih akurat untuk format yang hanya punya `tbr`.
- Proxy thumbnail kalau ada CDN yang menolak hotlink (saat ini hanya ada gambar pengganti berwarna platform).
- Instagram dan platform lain belum didukung karena tidak diminta. Kalau ditambah, perbarui `platform_dari()` di backend dan `platform()` di frontend secara bersamaan.
- Video yang sangat panjang bisa terputus oleh batas durasi function (sekitar 300 detik).

## Proyek lain milik pemilik (konteks)

Dibangun di sesi yang sama dengan pola yang sama (HTML statis satu file, repo `audhyno/<nama>`, auto-deploy Vercel): fokus-pomodoro (https://fokus-pomodoro-amber.vercel.app), patungan (https://patungan-red.vercel.app), qr-code (https://qr-code-two-gold.vercel.app), kartu-hafalan (https://kartu-hafalan-mu.vercel.app).
