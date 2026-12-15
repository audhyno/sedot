# Sedot

Web pengunduh video dan audio dari link media sosial. Tempel link dari **YouTube, TikTok, Facebook, X (Twitter), atau Pinterest**, pilih kualitasnya, lalu simpan sebagai **MP4** atau **MP3/M4A**.

**Demo:** https://sedot-six.vercel.app (Vercel)

## Fitur

- Satu kolom link, tombol **Tempel** dari papan klip, deteksi platform otomatis
- Pilihan kualitas video (sampai 1080p untuk YouTube) lengkap dengan perkiraan ukuran file
- Video HD YouTube otomatis digabung dengan audionya (ffmpeg, tanpa encode ulang)
- Audio saja: MP3 192 kbps atau M4A kualitas asli
- TikTok: diutamakan versi tanpa watermark kalau tersedia
- Link Spotify dikenali dan ditampilkan info lagunya, tapi **tidak diunduh** karena dilindungi DRM
- Riwayat link terakhir (disimpan di browser), mode gelap, nyaman di HP
- File dialirkan langsung ke browser, tidak disimpan di server

## Cara kerja

| Bagian | Isi |
| --- | --- |
| `public/index.html` | Tampilan web (HTML, CSS, JS murni) |
| `app.py` | Backend FastAPI: `GET /api/info`, `GET /api/download`, `GET /api/health` |
| `requirements.txt` | yt-dlp (membaca link), imageio-ffmpeg (menggabung dan konversi), deno (dibutuhkan yt-dlp untuk YouTube) |

`/api/info?url=...` membaca info video dan daftar kualitas. `/api/download?url=...&opt=...` mengambil ulang link aslinya lalu mengalirkan file ke browser. Opsi `d:` langsung, `m:` gabung video + audio, `h:` HLS ke MP4, `a3:` ke MP3.

## Jalankan di komputer sendiri

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt uvicorn
uvicorn app:app --reload
```

Buka http://127.0.0.1:8000. Kalau dijalankan dari komputer sendiri, YouTube biasanya lebih lancar karena IP rumahan jarang diblokir.

## Deploy ke Vercel

Import repo ini di Vercel. Vercel otomatis mengenali FastAPI (`app.py`) dan menyajikan folder `public/` lewat CDN. Tidak perlu pengaturan tambahan.

## Hasil uji di Vercel

| Platform | Info | Unduh video | Unduh audio |
| --- | --- | --- | --- |
| TikTok | ya | ya, tanpa watermark | MP3, M4A |
| Facebook | ya | ya, sampai 1080p (digabung) | MP3, M4A |
| X / Twitter | ya | ya, sampai 720p | MP3 |
| Pinterest | ya | ya, HLS ke MP4 (16,9 MB dalam 2 detik) | MP3 |
| YouTube | diblokir YouTube di server cloud | jalan di komputer sendiri | jalan di komputer sendiri |
| Spotify | judul dan sampul saja | tidak (DRM) | tidak (DRM) |

## Batasan

- Hanya konten **publik** yang bisa ditonton tanpa login.
- **YouTube di versi online hampir selalu diblokir.** YouTube menolak alamat IP server cloud seperti Vercel dengan pesan "Sign in to confirm you're not a bot". Sedot tidak mengakali blokir itu. Untuk YouTube, jalankan Sedot di komputer sendiri (lihat di atas): dari IP rumahan biasanya lancar.
- Satu unduhan dibatasi sekitar 5 menit proses di server. Video yang sangat panjang dalam kualitas tinggi bisa terputus.
- Spotify tidak didukung karena DRM.

## Etika

Gunakan hanya untuk konten milikmu sendiri, berlisensi bebas, atau yang sudah diizinkan pemiliknya. Hormati hak cipta kreator.
