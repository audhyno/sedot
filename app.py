"""Sedot: backend pengunduh video dan audio dari link media sosial.

FastAPI + yt-dlp (membaca link) + ffmpeg (menggabungkan video HD dengan audionya,
dan mengubah audio ke MP3). Dirancang untuk Vercel Functions, tapi juga jalan lokal:

    pip install -r requirements.txt
    uvicorn app:app --reload
"""
import asyncio
import base64
import hashlib
import html
import ipaddress
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict, deque
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Folder cache harus bisa ditulis (di Vercel hanya /tmp yang bisa ditulis; di Windows pakai folder Temp pengguna)
TMP = Path(tempfile.gettempdir()) / "sedot" if os.name == "nt" else Path("/tmp")
TMP.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("DENO_DIR", str(TMP / "deno"))
os.environ.setdefault("XDG_CACHE_HOME", str(TMP))

import httpx  # noqa: E402
import yt_dlp  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Sedot", docs_url=None, redoc_url=None, openapi_url=None)

NAMA = {"youtube": "YouTube", "tiktok": "TikTok", "facebook": "Facebook", "x": "X", "pinterest": "Pinterest", "spotify": "Spotify"}
VIDEO_EXT = {"mp4", "webm", "mov", "m4v", "flv"}
AUDIO_EXT = {"m4a", "mp3", "aac", "opus", "ogg", "weba", "webm"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


# ---------- Alat bantu ----------

def platform_dari(url: str):
    """Kembalikan kunci platform kalau link berasal dari platform yang didukung."""
    try:
        u = urllib.parse.urlparse(url.strip())
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or not u.hostname:
        return None
    h = u.hostname.lower()

    def dom(d):
        return h == d or h.endswith("." + d)

    if any(dom(d) for d in ("youtube.com", "youtu.be", "youtube-nocookie.com")):
        return "youtube"
    if dom("tiktok.com"):
        return "tiktok"
    if any(dom(d) for d in ("facebook.com", "fb.watch", "fb.com")):
        return "facebook"
    if dom("x.com") or dom("twitter.com"):
        return "x"
    if dom("pin.it") or re.search(r"(^|\.)pinterest\.(com|[a-z]{2}|co\.[a-z]{2}|com\.[a-z]{2})$", h):
        return "pinterest"
    if dom("spotify.com") or dom("spotify.link"):
        return "spotify"
    return None


def ambil_link(teks: str) -> str:
    """Ambil link pertama dari teks (misalnya teks bagikan TikTok yang ada kalimatnya)."""
    m = re.search(r"https?://[^\s<>\"']+", teks or "")
    return m.group(0).rstrip(").,") if m else (teks or "").strip()


def bisa_jalan(p: str) -> str:
    """Pastikan file biner bisa dieksekusi; kalau tidak, salin ke /tmp lalu chmod."""
    if os.access(p, os.X_OK):
        return p
    dst = TMP / Path(p).name
    if not dst.exists():
        shutil.copyfile(p, dst)
    dst.chmod(0o755)
    return str(dst)


@lru_cache(maxsize=1)
def ffmpeg_path():
    try:
        import imageio_ffmpeg
        found = sorted((Path(imageio_ffmpeg.__file__).parent / "binaries").glob("ffmpeg-*"))
        found = [f for f in found if f.suffix not in (".md", ".py")]
        if found:
            return bisa_jalan(str(found[-1]))
    except Exception:
        pass
    p = shutil.which("ffmpeg")
    return bisa_jalan(p) if p else None


DENO_VERSI = "2.9.9"
DENO_TMP = TMP / "deno-bin" / "deno"
_kunci_deno = threading.Lock()


def deno_lokal():
    """Deno yang sudah ada: dari PATH, paket pip `deno`, atau hasil unduhan sebelumnya di /tmp."""
    calon = [shutil.which("deno"), str(DENO_TMP)]
    try:
        import deno as _deno
        try:
            calon.append(_deno.find_deno_bin())
        except Exception:
            pass
    except Exception:
        pass
    for c in calon:
        if c and os.path.isfile(c):
            return bisa_jalan(c)
    return None


def siapkan_deno():
    """yt-dlp butuh runtime JavaScript untuk YouTube. Vercel tidak ikut membundel biner deno dari pip,
    jadi kalau belum ada, unduh rilis resminya (sekitar 43 MB) ke /tmp sekali per instance."""
    p = deno_lokal()
    if p:
        return p
    if not (sys.platform.startswith("linux") and platform.machine() in ("x86_64", "AMD64")):
        return None
    with _kunci_deno:
        if DENO_TMP.exists():
            return str(DENO_TMP)
        nama = "deno-x86_64-unknown-linux-gnu.zip"
        sumber = [f"https://github.com/denoland/deno/releases/download/v{DENO_VERSI}/{nama}",
                  f"https://dl.deno.land/release/v{DENO_VERSI}/{nama}"]
        DENO_TMP.parent.mkdir(parents=True, exist_ok=True)
        arsip = DENO_TMP.parent / nama
        for u in sumber:
            try:
                with httpx.stream("GET", u, follow_redirects=True, timeout=httpx.Timeout(15.0, read=30.0)) as r:
                    r.raise_for_status()
                    with open(arsip, "wb") as f:
                        for c in r.iter_bytes(1 << 20):
                            f.write(c)
                with zipfile.ZipFile(arsip) as z:
                    sementara = DENO_TMP.with_suffix(".baru")
                    with z.open("deno") as src, open(sementara, "wb") as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                sementara.chmod(0o755)
                sementara.replace(DENO_TMP)
                return str(DENO_TMP)
            except Exception:
                continue
            finally:
                arsip.unlink(missing_ok=True)
    return None


def opsi_ydl(deno=None):
    o = {
        "quiet": True, "noplaylist": True, "playlist_items": "1", "skip_download": True, "cachedir": str(TMP / "yt-dlp-cache"),
        "socket_timeout": 15, "extractor_retries": 1, "check_formats": False,
        "js_runtimes": {"deno": {"path": deno}} if deno else {},
    }
    if ffmpeg_path():
        o["ffmpeg_location"] = ffmpeg_path()
    return o


class Catatan:
    """Logger yt-dlp: kumpulkan peringatan supaya penyebab gagal bisa ditampilkan di "Detail teknis"."""

    def __init__(self):
        self.pesan = []

    def debug(self, msg):
        pass

    info = debug

    def warning(self, msg):
        self.pesan.append(re.sub(r"\x1b\[[0-9;]*m", "", str(msg)).replace("WARNING: ", "")[:240])

    def error(self, msg):
        self.warning(msg)


COOKIE_YT = TMP / "sedot-youtube-cookies.txt"
_kunci_cookie = threading.Lock()


def cookie_youtube():
    """Cookie akun YouTube milik pemilik server (opsional), dari env YOUTUBE_COOKIES (isi file cookies.txt
    format Netscape) atau YOUTUBE_COOKIES_B64 (isi yang sama dalam base64). Ini cara login resmi yt-dlp,
    sesuai saran YouTube sendiri ("Sign in to confirm you're not a bot")."""
    isi = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if not isi and os.environ.get("YOUTUBE_COOKIES_B64"):
        try:
            isi = base64.b64decode(os.environ["YOUTUBE_COOKIES_B64"]).decode("utf-8", "ignore").strip()
        except Exception:
            isi = ""
    if not isi:
        return None
    with _kunci_cookie:
        if not COOKIE_YT.exists():
            isi = isi.replace("\r\n", "\n")
            if not isi.startswith("# "):
                isi = "# Netscape HTTP Cookie File\n" + isi
            COOKIE_YT.write_text(isi + "\n")
            COOKIE_YT.chmod(0o600)
    return str(COOKIE_YT)


def baca_link(url: str) -> dict:
    """Jalankan yt-dlp (blocking). Simpan header + cookie tiap format untuk dipakai saat unduh."""
    yt = platform_dari(url) == "youtube"
    deno = siapkan_deno() if yt else None
    catatan = Catatan()
    opsi = {**opsi_ydl(deno), "logger": catatan}
    if yt and cookie_youtube():
        opsi["cookiefile"] = cookie_youtube()
    ydl = yt_dlp.YoutubeDL(opsi)
    try:
        info = ydl.extract_info(url, download=False)
    except Exception as e:
        if catatan.pesan:
            e.args = (f"{e} | {' | '.join(catatan.pesan[-3:])}",)
        raise
    info["_catatan"] = catatan.pesan[-4:]
    if info.get("_type") == "playlist" and info.get("entries"):
        info = next((e for e in info["entries"] if e), info)
    for f in info.get("formats") or [info]:
        if f.get("url"):
            h = {k: v for k, v in (f.get("http_headers") or {}).items() if k.lower() != "cookie"}
            try:
                c = ydl.cookiejar.get_cookie_header(f["url"])
            except Exception:
                c = None
            if c:
                h["Cookie"] = c
            f["_hdr"] = h
    return info


def pesan_error(e: Exception, plat: str) -> str:
    s = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
    low = s.lower()
    n = NAMA.get(plat, "platform itu")
    if "confirm you" in low and "bot" in low and cookie_youtube():
        return ("YouTube masih menolak server Sedot walau sudah memakai cookie akun. Cookie-nya mungkin "
                "kedaluwarsa atau akunnya dibatasi. Ekspor ulang cookie lalu perbarui di pengaturan Vercel.")
    if "confirm you" in low and "bot" in low:
        return "YouTube menolak server online Sedot karena alamatnya milik pusat data, bukan karena linkmu salah."
    if "private" in low:
        return f"Konten {n} ini privat, jadi tidak bisa diambil."
    if "login" in low or "log in" in low or "cookies" in low or "age" in low and "restrict" in low:
        return f"Konten {n} ini hanya bisa dilihat setelah login, jadi tidak bisa diambil."
    if "unsupported url" in low:
        return "Link ini belum didukung. Pastikan itu link ke postingan yang berisi video."
    if "no video" in low or "there's no video" in low or "no media" in low:
        return "Postingan ini tidak berisi video atau audio."
    if "404" in low or "not found" in low or "unavailable" in low or "removed" in low:
        return f"Konten {n} tidak ditemukan atau sudah dihapus."
    if "geo" in low or "country" in low:
        return f"Konten {n} ini dibatasi wilayahnya."
    if "timed out" in low or "timeout" in low:
        return f"{n} terlalu lama merespons. Coba lagi."
    return f"Gagal mengambil media dari {n}. Coba lagi, atau pastikan linknya benar dan publik."


def ringkas_detail(e: Exception) -> str:
    s = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "")
    return s[:300]


def kode_error(e: Exception) -> str:
    """Kode singkat supaya halaman bisa menampilkan jalan keluar yang tepat."""
    low = str(e).lower()
    return "youtube_blokir" if "confirm you" in low and "bot" in low else ""


def galat(status: int, pesan: str, detail: str = "", kode: str = ""):
    return JSONResponse({"ok": False, "error": pesan, "detail": detail, "kode": kode}, status_code=status)


# Pembatas sederhana per alamat IP (per instance) supaya tidak disalahgunakan
_jejak = defaultdict(deque)


def kebanyakan(request: Request, batas=40, jendela=600) -> bool:
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    q, now = _jejak[ip], time.time()
    while q and now - q[0] > jendela:
        q.popleft()
    q.append(now)
    return len(q) > batas


# ---------- Memilih format ----------

def ada_video(f):
    vc = f.get("vcodec")
    return vc != "none" and (vc is not None or bool(f.get("height")) or f.get("ext") in VIDEO_EXT)


def ada_audio(f):
    ac = f.get("acodec")
    if ac == "none":
        return False
    if ac:
        return True
    return ada_video(f) or f.get("vcodec") == "none" or f.get("ext") in AUDIO_EXT


def langsung(f):
    return f.get("protocol", "https") in ("https", "http")


def hls(f):
    return f.get("protocol") in ("m3u8", "m3u8_native")


def kompatibel(f):
    vc = (f.get("vcodec") or "").lower()
    return 0 if (vc.startswith(("avc", "h264")) or not vc) else -1


def bertanda_air(f):
    return "watermark" in f"{f.get('format_note', '')} {f.get('format_id', '')}".lower()


def tinggi(f):
    """Resolusi ala "720p" diambil dari sisi terpendek, supaya video tegak (TikTok/Shorts) tidak tertulis 1280p."""
    h, w = f.get("height") or 0, f.get("width") or 0
    return min(h, w) if h and w else h


def kunci_tinggi(f):
    t = tinggi(f)
    if t:
        return t
    return {"hd": -1, "sd": -2}.get((f.get("format_id") or "").lower(), -3)


def label_tinggi(t):
    return f"{t}p" if t > 0 else {-1: "HD", -2: "SD"}.get(t, "Video")


def perkiraan_ukuran(f, durasi):
    if f.get("filesize"):
        return int(f["filesize"])
    if f.get("filesize_approx"):
        return int(f["filesize_approx"])
    if f.get("tbr") and durasi:
        return int(f["tbr"] * 1000 / 8 * durasi)
    return None


def mutu_audio(a):
    """Stereo didahulukan: trek 5.1 YouTube bitrate-nya tinggi, tapi sering bisu di HP."""
    return (langsung(a), "drc" not in str(a.get("format_id")), (a.get("audio_channels") or 2) <= 2, a.get("language_preference") or 0, a.get("abr") or a.get("tbr") or 0)


def susun_pilihan(info: dict) -> dict:
    fmts = [f for f in (info.get("formats") or [info]) if f.get("url")]
    durasi = info.get("duration")
    ff = bool(ffmpeg_path())

    gabung = [f for f in fmts if ada_video(f) and ada_audio(f) and (langsung(f) or (hls(f) and ff))]
    vid_saja = [f for f in fmts if ada_video(f) and not ada_audio(f) and langsung(f) and f.get("ext") == "mp4"]
    aud_saja = [f for f in fmts if ada_audio(f) and not ada_video(f) and (langsung(f) or (hls(f) and ff))]
    aud_m4a = sorted([a for a in aud_saja if langsung(a) and a.get("ext") in ("m4a", "mp4")], key=mutu_audio)

    calon = {}  # tinggi -> (skor, opsi)

    def tawar(tinggi, skor, opsi):
        if tinggi not in calon or skor > calon[tinggi][0]:
            calon[tinggi] = (skor, opsi)

    for f in gabung:
        t = kunci_tinggi(f)
        skor = (2 if langsung(f) else 1, 0 if bertanda_air(f) else 1, kompatibel(f), f.get("tbr") or 0)
        tawar(t, skor, {
            "id": ("d:" if langsung(f) else "h:") + f["format_id"], "ext": "mp4" if hls(f) else (f.get("ext") or "mp4"),
            "size": perkiraan_ukuran(f, durasi), "watermark": bertanda_air(f),
        })
    if ff and aud_m4a:
        a = aud_m4a[-1]
        for v in vid_saja:
            t = kunci_tinggi(v)
            skor = (0, 1, kompatibel(v), v.get("tbr") or 0)
            ukuran = (perkiraan_ukuran(v, durasi) or 0) + (perkiraan_ukuran(a, durasi) or 0)
            tawar(t, skor, {"id": f"m:{v['format_id']}+{a['format_id']}", "ext": "mp4", "size": ukuran or None, "watermark": False})

    # Format tanpa info resolusi (mis. "sd"/"hd" Facebook, "download" TikTok) diberi kunci negatif
    nyata = [t for t in calon if t > 0]
    if len(nyata) >= 2:
        calon = {t: v for t, v in calon.items() if t > 0}
    pilihan = [calon[t][1] | {"label": label_tinggi(t), "hd": t >= 720 or t == -1} for t in sorted(calon, reverse=True)]
    if any(not o["watermark"] for o in pilihan):
        pilihan = [o for o in pilihan if not o["watermark"]]
    video = pilihan[:5]

    audio = []
    if ff:
        sumber = aud_saja and max(aud_saja, key=mutu_audio)
        if not sumber and gabung:
            sumber = min(gabung, key=lambda f: perkiraan_ukuran(f, durasi) or 1e18)
        if sumber:
            audio.append({"id": "a3:" + sumber["format_id"], "label": "MP3", "note": "192 kbps", "ext": "mp3",
                          "size": int(192000 / 8 * durasi) if durasi else None})
    if aud_m4a:
        a = aud_m4a[-1]
        kb = round(a.get("abr") or a.get("tbr") or 0)
        audio.append({"id": "d:" + a["format_id"], "label": "M4A", "note": f"{kb} kbps asli" if kb else "kualitas asli",
                      "ext": "m4a", "size": perkiraan_ukuran(a, durasi)})
    return {"video": video, "audio": audio}


def gambar_mini(info):
    if info.get("thumbnail"):
        return info["thumbnail"]
    th = [t for t in (info.get("thumbnails") or []) if t.get("url")]
    return th[-1]["url"] if th else None


# ---------- Mengalirkan file ke browser ----------

def nama_file(judul: str, ext: str) -> str:
    j = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", judul or "sedot")
    j = re.sub(r"\s+", " ", j).strip()[:80].strip(" .") or "sedot"
    return f"{j}.{ext}"


def disposisi(nama: str) -> str:
    ascii_ = re.sub(r"[^A-Za-z0-9 ._()-]+", "", nama).strip() or "sedot"
    return f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{urllib.parse.quote(nama)}"


POTONGAN = 10 * 1024 * 1024


def perlu_dipotong(url: str) -> bool:
    """YouTube (googlevideo) memperlambat unduhan tanpa Range, jadi diambil per 10 MB."""
    h = urllib.parse.urlparse(url).hostname or ""
    return h == "googlevideo.com" or h.endswith(".googlevideo.com")


TIPE = {"mp4": "video/mp4", "webm": "video/webm", "mp3": "audio/mpeg", "m4a": "audio/mp4", "mov": "video/quicktime"}


async def alirkan_langsung(f: dict, nama: str, client=None):
    hdr = {"User-Agent": UA, **f.get("_hdr", {})}
    url = f["url"]
    client = client or httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(20.0, read=60.0))
    total = f.get("filesize")
    potong = perlu_dipotong(url)
    try:
        if potong:  # YouTube membatasi unduhan tanpa Range; ambil per 10 MB
            r = await client.send(client.build_request("GET", url, headers={**hdr, "Range": "bytes=0-0"}), stream=True)
            await r.aclose()
            m = re.search(r"/(\d+)$", r.headers.get("content-range", ""))
            total = int(m.group(1)) if m else total
            if r.status_code >= 400 or not total:
                potong = False
        if not potong:
            r = await client.send(client.build_request("GET", url, headers=hdr), stream=True)
            if r.status_code >= 400:
                await r.aclose()
                raise httpx.HTTPStatusError(str(r.status_code), request=r.request, response=r)
    except Exception as e:
        await client.aclose()
        return galat(502, "Server sumber menolak permintaan unduhan. Coba kualitas lain atau ulangi.", str(e)[:200])

    headers = {"Content-Disposition": disposisi(nama), "Cache-Control": "no-store"}
    if potong:
        headers["Content-Length"] = str(total)
    elif r.headers.get("content-length") and not r.headers.get("content-encoding"):
        headers["Content-Length"] = r.headers["content-length"]

    async def isi():
        try:
            if potong:
                pos, langkah = 0, POTONGAN
                while pos < total:
                    akhir = min(pos + langkah, total) - 1
                    async with client.stream("GET", url, headers={**hdr, "Range": f"bytes={pos}-{akhir}"}) as rr:
                        rr.raise_for_status()
                        async for c in rr.aiter_raw(65536):
                            pos += len(c)
                            yield c
            else:
                async for c in r.aiter_raw(65536):
                    yield c
        finally:
            if not potong:
                await r.aclose()
            await client.aclose()

    ext = nama.rsplit(".", 1)[-1]
    return StreamingResponse(isi(), media_type=TIPE.get(ext, "application/octet-stream"), headers=headers)


class Perantara(BaseHTTPRequestHandler):
    """Server kecil di 127.0.0.1 khusus untuk ffmpeg. ffmpeg membaca googlevideo dalam satu permintaan panjang,
    yang diperlambat YouTube sampai setara kecepatan tonton. Di sini file diambil per 10 MB dengan Range."""

    daftar = {}  # token acak -> (url, header)
    server = None
    kunci = threading.Lock()
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        sumber = self.daftar.get(self.path.strip("/"))
        if not sumber:
            return self.send_error(404)
        url, hdr = sumber
        m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        pos, total, mulai = int(m.group(1)) if m else 0, None, False
        batas = int(m.group(2)) if m and m.group(2) else None
        try:
            with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(20.0, read=60.0)) as c:
                while total is None or pos < total:
                    akhir = pos + POTONGAN - 1
                    with c.stream("GET", url, headers={**hdr, "Range": f"bytes={pos}-{akhir}"}) as r:
                        ukuran = re.search(r"/(\d+)$", r.headers.get("content-range", ""))
                        if r.status_code != 206 or not ukuran:
                            if not mulai:
                                self.send_error(416 if r.status_code == 416 else 502)
                            return
                        if not mulai:
                            penuh = int(ukuran.group(1))
                            total = min(penuh, batas + 1) if batas is not None else penuh
                            self.send_response(206 if m else 200)
                            self.send_header("Accept-Ranges", "bytes")
                            self.send_header("Content-Length", str(total - pos))
                            if m:
                                self.send_header("Content-Range", f"bytes {pos}-{total - 1}/{penuh}")
                            self.end_headers()
                            mulai = True
                        for b in r.iter_raw(65536):
                            b = b[:total - pos]
                            self.wfile.write(b)
                            pos += len(b)
                            if pos >= total:
                                break
        except (OSError, httpx.HTTPError):
            pass  # ffmpeg menutup sambungan, atau sumber putus (ffmpeg akan menyambung ulang dari posisi terakhir)

    @classmethod
    def buat(cls, url, hdr):
        with cls.kunci:
            if not cls.server:
                cls.server = ThreadingHTTPServer(("127.0.0.1", 0), cls)
                cls.server.daemon_threads = True
                threading.Thread(target=cls.server.serve_forever, daemon=True).start()
            while len(cls.daftar) > 100:
                cls.daftar.pop(next(iter(cls.daftar)))
            token = secrets.token_urlsafe(18)
            cls.daftar[token] = (url, hdr)
        return f"http://127.0.0.1:{cls.server.server_port}/{token}"


def masukan(f: dict):
    if langsung(f) and perlu_dipotong(f["url"]):
        return ["-reconnect", "1", "-reconnect_delay_max", "4",
                "-i", Perantara.buat(f["url"], {"User-Agent": UA, **f.get("_hdr", {})})]
    hdr = {"User-Agent": UA, **f.get("_hdr", {})}
    baris = "".join(f"{k}: {v}\r\n" for k, v in hdr.items() if k.lower() != "user-agent")
    a = ["-user_agent", hdr["User-Agent"]]
    if baris:
        a += ["-headers", baris]
    if langsung(f):
        a += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "4"]
    return a + ["-i", f["url"]]


async def alirkan_ffmpeg(args: list, nama: str):
    exe = ffmpeg_path()
    if not exe:
        return galat(500, "ffmpeg tidak tersedia di server ini.")
    # ffmpeg statis + modul gconv milik sistem = crash saat membaca MPEG-TS (HLS). Arahkan ke folder kosong.
    env = {**os.environ, "GCONV_PATH": str(TMP / "sedot-tanpa-gconv")}
    # Popen + thread, bukan subprocess asyncio: event loop `uvicorn --reload` di Windows tidak mendukungnya
    proc = subprocess.Popen([exe, "-hide_banner", "-loglevel", "error", "-nostdin", *args], env=env, bufsize=0,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    catatan = []

    def kuras():  # stderr dikuras terus supaya ffmpeg tidak macet
        catatan.append(proc.stderr.read().decode(errors="ignore")[-300:])
        proc.stderr.close()

    penguras = threading.Thread(target=kuras, daemon=True)
    penguras.start()

    def tutup():
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        penguras.join(2)
        proc.stdout.close()

    baca = asyncio.create_task(asyncio.to_thread(proc.stdout.read, 65536))
    try:
        awal = await asyncio.wait_for(asyncio.shield(baca), timeout=50)
    except asyncio.TimeoutError:
        proc.kill()
        await baca
        await asyncio.to_thread(tutup)
        return galat(504, "Server sumber terlalu lama mengirim data. Coba lagi.")
    if not awal:
        await asyncio.to_thread(proc.wait)
        await asyncio.to_thread(tutup)
        return galat(502, "Gagal memproses media. Coba kualitas lain.", "".join(catatan))

    async def isi():
        try:
            yield awal
            while c := await asyncio.to_thread(proc.stdout.read, 65536):
                yield c
            if await asyncio.to_thread(proc.wait) != 0:  # putuskan koneksi, supaya file terpotong tidak dianggap selesai
                raise RuntimeError("ffmpeg berhenti di tengah")
        finally:
            if proc.poll() is None:
                proc.kill()
            threading.Thread(target=tutup, daemon=True).start()

    ext = nama.rsplit(".", 1)[-1]
    return StreamingResponse(isi(), media_type=TIPE.get(ext, "application/octet-stream"),
                             headers={"Content-Disposition": disposisi(nama), "Cache-Control": "no-store"})


FRAG = ["-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1"]


# ---------- Spotify ----------
# Audio di Spotify dienkripsi DRM dan tidak disentuh sama sekali. Tapi kebanyakan podcast juga diterbitkan
# pembuatnya lewat RSS publik (file MP3 biasa, memang untuk diunduh aplikasi podcast). Sedot mencari RSS itu
# lewat direktori Apple Podcasts, lalu mengambil episodenya langsung dari penerbit.

RSS_MAKS = 25 * 1024 * 1024
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


async def hanya_publik(req: httpx.Request):
    """Alamat di RSS ditulis orang lain, jadi tolak yang mengarah ke jaringan dalam (dicek di setiap redirect)."""
    if req.url.scheme not in ("http", "https"):
        raise httpx.RequestError("skema tidak didukung", request=req)
    alamat = await asyncio.to_thread(socket.getaddrinfo, req.url.host, None)
    if not alamat or any(not ipaddress.ip_address(x[4][0].split("%")[0]).is_global for x in alamat):
        raise httpx.RequestError("alamat bukan publik", request=req)


def klien_publik(baca=30.0):
    return httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(12.0, read=baca),
                             headers={"User-Agent": UA}, event_hooks={"request": [hanya_publik]})


def ratakan(s: str) -> str:
    return " ".join(re.findall(r"\w+", html.unescape(s or "").lower()))


def meta_og(teks: str, nama: str) -> str:
    m = re.search(r'<meta property="og:' + nama + r'" content="([^"]*)"', teks)
    return html.unescape(m.group(1)) if m else ""


def detik(s):
    try:
        n = 0
        for b in (s or "").strip().split(":"):
            n = n * 60 + int(float(b))
        return n or None
    except ValueError:
        return None


async def baca_spotify(url: str) -> dict:
    """Judul, sampul, dan jenis konten dari halaman publik Spotify."""
    async with httpx.AsyncClient(timeout=12, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as c:
        if (urllib.parse.urlparse(url).hostname or "").endswith("spotify.link"):
            r = await c.get(url)
            url = str(r.url)
        m = re.search(r"/(track|album|playlist|artist|episode|show)/([A-Za-z0-9]{22})", url)
        if not m:
            return {}
        jenis, asli = m.group(1), f"https://open.spotify.com/{m.group(1)}/{m.group(2)}"
        hal, oe = await asyncio.gather(c.get(asli), c.get("https://open.spotify.com/oembed", params={"url": asli}),
                                       return_exceptions=True)
    teks = hal.text if isinstance(hal, httpx.Response) and hal.status_code == 200 else ""
    try:
        oe = oe.json() if isinstance(oe, httpx.Response) and oe.status_code == 200 else {}
    except ValueError:
        oe = {}
    ket = meta_og(teks, "description")
    return {"jenis": jenis, "url": asli, "judul": meta_og(teks, "title") or oe.get("title") or "",
            "sampul": meta_og(teks, "image") or oe.get("thumbnail_url"), "ket": ket}


async def cari_rss(c: httpx.AsyncClient, acara: str) -> list:
    """Alamat RSS untuk acara yang namanya persis sama."""
    r = await c.get("https://itunes.apple.com/search", params={"media": "podcast", "entity": "podcast", "limit": 15, "term": acara})
    r.raise_for_status()
    cocok = [x["feedUrl"] for x in r.json().get("results", [])
             if x.get("feedUrl") and ratakan(x.get("collectionName")) == ratakan(acara)]
    return list(dict.fromkeys(cocok))[:3]


async def baca_rss(c: httpx.AsyncClient, alamat: str) -> list:
    isi = bytearray()
    async with c.stream("GET", alamat) as r:
        r.raise_for_status()
        async for b in r.aiter_bytes():
            isi += b
            if len(isi) > RSS_MAKS:
                raise ValueError("RSS terlalu besar")
    hasil = []
    for it in (await asyncio.to_thread(ET.fromstring, bytes(isi))).iter("item"):
        enc = it.find("enclosure")
        u = enc.get("url") if enc is not None else None
        if not u or not (enc.get("type") or "audio").startswith("audio"):
            continue
        kunci = (it.findtext("guid") or u).strip()
        ukuran = enc.get("length") or ""
        hasil.append({"id": hashlib.sha1(kunci.encode()).hexdigest()[:12], "url": u.strip(),
                      "judul": html.unescape((it.findtext("title") or "").strip()),
                      "durasi": detik(it.findtext(ITUNES + "duration")),
                      "ukuran": int(ukuran) if ukuran.isdigit() and int(ukuran) > 100000 else None,
                      "ext": "m4a" if "mp4" in (enc.get("type") or "") or "m4a" in (enc.get("type") or "") else "mp3"})
    return hasil


async def cari_podcast(sp: dict) -> tuple:
    """(nama acara, daftar episode) dari RSS publik; daftar kosong kalau podcast ini tidak punya."""
    acara = sp["judul"] if sp["jenis"] == "show" else sp["ket"].split(" · ")[0].strip()
    if not acara:
        return "", []
    async with klien_publik() as c:
        for alamat in await cari_rss(c, acara):
            try:
                eps = await baca_rss(c, alamat)
            except Exception:
                continue
            if sp["jenis"] == "episode":
                eps = [e for e in eps if ratakan(e["judul"]) == ratakan(sp["judul"])][:1]
            if eps:
                return acara, eps[:10]
    return acara, []


async def info_spotify(url: str):
    try:
        sp = await baca_spotify(url)
    except Exception as e:
        return galat(502, "Spotify tidak merespons. Coba lagi.", str(e)[:200])
    if not sp.get("judul"):
        return galat(422, "Konten Spotify ini tidak ditemukan. Periksa lagi linknya.")
    dasar = {"ok": True, "platform": "spotify", "jenis": sp["jenis"], "url": sp["url"], "title": sp["judul"],
             "thumbnail": sp["sampul"], "uploader": None, "duration": None, "video": [], "audio": []}
    if sp["jenis"] not in ("episode", "show"):
        dasar["uploader"] = sp["ket"].split(" · ")[0] if sp["jenis"] == "track" and " · " in sp["ket"] else None
        return dasar | {"blocked": "Lagu di Spotify dikunci DRM, jadi Sedot tidak mengunduhnya. "
                                   "Yang bisa disedot dari Spotify adalah podcast yang diterbitkan bebas oleh pembuatnya."}
    try:
        acara, eps = await asyncio.wait_for(cari_podcast(sp), timeout=45)
    except Exception as e:
        return galat(502, "Direktori podcast sedang tidak bisa dihubungi. Coba lagi.", str(e)[:200])
    if not eps:
        return dasar | {"uploader": acara or None,
                        "blocked": "Podcast ini tidak ditemukan di RSS publik. Kemungkinan hanya tayang di Spotify, jadi tidak bisa diunduh."}
    if sp["jenis"] == "episode":
        dasar |= {"uploader": acara, "duration": eps[0]["durasi"]}
    return dasar | {"audio": [{"id": "p:" + e["id"], "ext": e["ext"], "size": e["ukuran"],
                               "label": e["ext"].upper() if sp["jenis"] == "episode" else e["judul"],
                               "note": "file asli penerbit" if sp["jenis"] == "episode" else None,
                               "duration": e["durasi"]} for e in eps]}


async def unduh_podcast(url: str, kode: str):
    try:
        sp = await baca_spotify(url)
        _, eps = await asyncio.wait_for(cari_podcast(sp), timeout=45) if sp.get("jenis") in ("episode", "show") else ("", [])
    except Exception as e:
        return galat(502, "Podcast ini sedang tidak bisa diambil. Coba lagi.", str(e)[:200])
    ep = next((e for e in eps if e["id"] == kode), None)
    if not ep:
        return galat(410, "Episode ini sudah tidak tersedia. Muat ulang info linknya.")
    return await alirkan_langsung({"url": ep["url"]}, nama_file(ep["judul"], ep["ext"]), klien_publik(60.0))


# ---------- Rute ----------

@app.get("/api/health")
def health():
    return {"ok": True, "yt_dlp": yt_dlp.version.__version__, "ffmpeg": bool(ffmpeg_path()), "deno": bool(deno_lokal()),
            "youtube_cookies": bool(os.environ.get("YOUTUBE_COOKIES") or os.environ.get("YOUTUBE_COOKIES_B64"))}


@app.get("/api/info")
async def info(request: Request, url: str = ""):
    url = ambil_link(url)
    plat = platform_dari(url)
    if not plat:
        return galat(400, "Link tidak dikenali. Tempel link dari YouTube, TikTok, Facebook, X atau Pinterest.")
    if kebanyakan(request):
        return galat(429, "Terlalu banyak permintaan. Tunggu beberapa menit lalu coba lagi.")

    if plat == "spotify":
        return await info_spotify(url)

    try:
        data = await asyncio.wait_for(asyncio.to_thread(baca_link, url), timeout=55)
    except asyncio.TimeoutError:
        return galat(504, f"{NAMA[plat]} terlalu lama merespons. Coba lagi.")
    except Exception as e:
        return galat(422, pesan_error(e, plat), ringkas_detail(e), kode_error(e))

    pilihan = susun_pilihan(data)
    if not pilihan["video"] and not pilihan["audio"]:
        return galat(422, "Tidak ada video atau audio yang bisa diunduh dari link ini.", " | ".join(data.get("_catatan") or [])[:400])
    return {"ok": True, "platform": plat, "url": url, "title": data.get("title") or data.get("description") or NAMA[plat],
            "uploader": data.get("uploader") or data.get("channel") or data.get("uploader_id"),
            "duration": data.get("duration"), "thumbnail": gambar_mini(data),
            "width": data.get("width"), "height": data.get("height"), **pilihan}


@app.get("/api/download")
async def download(request: Request, url: str = "", opt: str = "", t: str = ""):
    """Unduh. `t` = token dari browser; dikirim balik lewat cookie supaya halaman tahu unduhan sudah mulai."""
    res = await _download(request, url, opt)
    if isinstance(res, StreamingResponse) and re.fullmatch(r"[a-z0-9]{6,24}", t):
        res.set_cookie("sedot_dl", t, max_age=120, path="/", samesite="lax")
    return res


async def _download(request: Request, url: str, opt: str):
    url = ambil_link(url)
    plat = platform_dari(url)
    if not plat:
        return galat(400, "Link tidak didukung.")
    if plat == "spotify":
        if not re.fullmatch(r"p:[0-9a-f]{12}", opt):
            return galat(400, "Lagu Spotify tidak bisa diunduh.")
        if kebanyakan(request):
            return galat(429, "Terlalu banyak permintaan. Tunggu beberapa menit lalu coba lagi.")
        return await unduh_podcast(url, opt[2:])
    if not re.fullmatch(r"(d|h|a3):[\w.\-]+|m:[\w.\-]+\+[\w.\-]+", opt):
        return galat(400, "Pilihan format tidak valid.")
    if kebanyakan(request):
        return galat(429, "Terlalu banyak permintaan. Tunggu beberapa menit lalu coba lagi.")
    try:
        data = await asyncio.wait_for(asyncio.to_thread(baca_link, url), timeout=55)
    except Exception as e:
        return galat(422, pesan_error(e, plat), ringkas_detail(e))

    fmts = {f.get("format_id"): f for f in (data.get("formats") or [data]) if f.get("url")}
    jenis, _, sisa = opt.partition(":")
    judul = data.get("title") or NAMA[plat]

    def cari(fid):
        return fmts.get(fid)

    if jenis == "d":
        f = cari(sisa)
        if not f:
            return galat(410, "Format ini sudah tidak tersedia. Muat ulang info videonya.")
        return await alirkan_langsung(f, nama_file(judul, f.get("ext") or "mp4"))
    if jenis == "h":
        f = cari(sisa)
        if not f:
            return galat(410, "Format ini sudah tidak tersedia. Muat ulang info videonya.")
        return await alirkan_ffmpeg([*masukan(f), "-c", "copy", "-bsf:a", "aac_adtstoasc", *FRAG], nama_file(judul, "mp4"))
    if jenis == "m":
        vid, _, aud = sisa.partition("+")
        v, a = cari(vid), cari(aud)
        if not v or not a:
            return galat(410, "Format ini sudah tidak tersedia. Muat ulang info videonya.")
        return await alirkan_ffmpeg([*masukan(v), *masukan(a), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", *FRAG],
                                    nama_file(judul, "mp4"))
    f = cari(sisa)
    if not f:
        return galat(410, "Format ini sudah tidak tersedia. Muat ulang info videonya.")
    return await alirkan_ffmpeg([*masukan(f), "-vn", "-c:a", "libmp3lame", "-b:a", "192k",
                                 "-metadata", f"title={judul[:120]}",
                                 "-metadata", f"artist={(data.get('uploader') or data.get('channel') or '')[:120]}", "-f", "mp3", "pipe:1"], nama_file(judul, "mp3"))


# Di Vercel folder public/ disajikan CDN; mount ini untuk menjalankan lokal. Harus paling akhir.
if (ROOT / "public").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "public", html=True))
