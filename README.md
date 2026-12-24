# Sedot

Web pengunduh video dan audio dari link media sosial. Tempel link dari **YouTube, TikTok, Facebook, X (Twitter), atau Pinterest**, pilih kualitasnya, lalu simpan sebagai **MP4** atau **MP3/M4A**.

**Demo:** https://sedot-six.vercel.app (Vercel)

## Fitur

- Satu kolom link, tombol **Tempel** dari papan klip, deteksi platform otomatis
- Pilihan kualitas video (sampai 1080p untuk YouTube) lengkap dengan perkiraan ukuran file
- Video HD YouTube otomatis digabung dengan audionya (ffmpeg, tanpa encode ulang)
- Audio saja: MP3 192 kbps atau M4A kualitas asli
- TikTok: diutamakan versi tanpa watermark kalau tersedia
- Podcast Spotify: episode yang juga diterbitkan pembuatnya lewat RSS publik bisa diunduh sebagai MP3. **Lagu tidak diunduh** karena dilindungi DRM
- Progres unduhan asli, digambarkan sebagai segelas boba 3D yang tersedot habis
- Riwayat link terakhir (disimpan di browser), mode gelap, nyaman di HP
- File dialirkan langsung ke browser, tidak disimpan di server

## Cara kerja

| Bagian | Isi |
| --- | --- |
| `public/` | Tampilan web (HTML, CSS, JS murni). `gelas.js` dibangun dari folder `gelas/` dengan `npm run build` |
| `app.py` | Backend FastAPI: `GET /api/info`, `GET /api/download`, `GET /api/health` |
| `requirements.txt` | yt-dlp (membaca link), imageio-ffmpeg (menggabung dan konversi), deno (dibutuhkan yt-dlp untuk YouTube) |

`/api/info?url=...` membaca info video dan daftar kualitas. `/api/download?url=...&opt=...` mengambil ulang link aslinya lalu mengalirkan file ke browser. Opsi `d:` langsung, `m:` gabung video + audio, `h:` HLS ke MP4, `a3:` ke MP3.

## Jalankan di komputer sendiri

Di Windows: pasang [Python](https://www.python.org/downloads/), lalu klik dua kali `Sedot.bat`. Browser terbuka sendiri di http://127.0.0.1:8000. Cara manual:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt uvicorn
uvicorn app:app --reload
```

Buka http://127.0.0.1:8000. Kalau dijalankan dari komputer sendiri, YouTube biasanya lebih lancar karena IP rumahan jarang diblokir.

## Deploy ke Vercel

Import repo ini di Vercel. Vercel otomatis mengenali FastAPI (`app.py`) dan menyajikan folder `public/` lewat CDN. Tidak perlu pengaturan tambahan.

## Mengaktifkan YouTube di Vercel (opsional, pakai cookie akun)

YouTube menolak IP server cloud dengan pesan "Sign in to confirm you're not a bot" dan menyarankan login. Sedot bisa login memakai **cookie akun YouTube milikmu sendiri** lewat environment variable. Cookie ini setara password, jadi jangan pernah dimasukkan ke repo atau dibagikan ke siapa pun.

1. **Pakai akun Google cadangan**, bukan akun utama. YouTube bisa membatasi atau memblokir akun yang dipakai untuk unduhan otomatis.
2. Buka jendela **private/incognito**, login ke youtube.com dengan akun cadangan itu.
3. Ekspor cookie dalam format Netscape `cookies.txt`, misalnya dengan ekstensi browser "Get cookies.txt LOCALLY", atau dengan yt-dlp:
   `yt-dlp --cookies-from-browser firefox --cookies cookies.txt --skip-download "https://www.youtube.com/watch?v=jNQXAC9IVRw"`
4. Tutup jendela private itu **tanpa logout**, supaya cookie-nya tidak langsung diganti YouTube.
5. Di Vercel: project **sedot** → **Settings** → **Environment Variables** → tambahkan `YOUTUBE_COOKIES` berisi seluruh isi `cookies.txt`. Kalau kolomnya tidak menerima beberapa baris, isi `YOUTUBE_COOKIES_B64` dengan versi base64-nya (`base64 -w0 cookies.txt`).
6. **Redeploy** (Deployments → titik tiga → Redeploy). Cek `/api/health`: `youtube_cookies` harus `true`.

Cookie biasanya kedaluwarsa setelah beberapa minggu. Kalau YouTube mulai menolak lagi, ulangi langkah 2 sampai 6.

## Hasil uji di Vercel

| Platform | Info | Unduh video | Unduh audio |
| --- | --- | --- | --- |
| TikTok | ya | ya, tanpa watermark | MP3, M4A |
| Facebook | ya | ya, sampai 1080p (digabung) | MP3, M4A |
| X / Twitter | ya | ya, sampai 720p | MP3 |
| Pinterest | ya | ya, HLS ke MP4 (16,9 MB dalam 2 detik) | MP3 |
| YouTube | diblokir tanpa cookie akun. Di komputer rumah jalan | perlu cookie akun, atau jalankan lokal (sampai 2160p) | perlu cookie akun, atau jalankan lokal |
| Spotify | ya | tidak | podcast dengan RSS publik saja, lagu tidak (DRM) |

## Batasan

- Hanya konten **publik** yang bisa ditonton tanpa login.
- **YouTube di versi online diblokir kecuali diberi cookie akun.** YouTube menolak alamat IP server cloud seperti Vercel dengan pesan "Sign in to confirm you're not a bot". Sedot tidak mengakali blokir itu dengan trik atau layanan pihak ketiga. Pilihannya: pasang cookie akun cadangan (lihat di atas), atau jalankan Sedot di komputer sendiri karena dari IP rumahan biasanya lancar.
- Satu unduhan dibatasi sekitar 5 menit proses di server. Video yang sangat panjang dalam kualitas tinggi bisa terputus.
- Lagu Spotify tidak didukung karena DRM. Podcast yang hanya tayang di Spotify juga tidak bisa.

## Etika

Gunakan hanya untuk konten milikmu sendiri, berlisensi bebas, atau yang sudah diizinkan pemiliknya. Hormati hak cipta kreator.
