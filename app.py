"""Sedot: backend pengunduh video dan audio dari link media sosial.

FastAPI + yt-dlp (membaca link) + ffmpeg (menggabungkan video HD dengan audionya,
dan mengubah audio ke MP3). Dirancang untuk Vercel Functions, tapi juga jalan lokal:

    pip install -r requirements.txt
    uvicorn app:app --reload
"""
import asyncio
import os
import re
import shutil
import threading
import time
import urllib.parse
import zipfile
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path

# Folder cache harus bisa ditulis (di Vercel hanya /tmp yang bisa ditulis)
os.environ.setdefault("DENO_DIR", "/tmp/deno")
os.environ.setdefault("XDG_CACHE_HOME", "/tmp")

import httpx  # noqa: E402
import yt_dlp  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse  # noqa: E402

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
    dst = Path("/tmp") / Path(p).name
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
DENO_TMP = Path("/tmp/deno-bin/deno")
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
        "quiet": True, "noplaylist": True, "skip_download": True, "cachedir": "/tmp/yt-dlp-cache",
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


def baca_link(url: str) -> dict:
    """Jalankan yt-dlp (blocking). Simpan header + cookie tiap format untuk dipakai saat unduh."""
    deno = siapkan_deno() if platform_dari(url) == "youtube" else None
    catatan = Catatan()
    ydl = yt_dlp.YoutubeDL({**opsi_ydl(deno), "logger": catatan})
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
    if "confirm you" in low and "bot" in low:
        return "YouTube sedang memblokir server ini karena dikira bot. Ini sering terjadi pada server cloud. Coba lagi beberapa saat lagi."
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


def galat(status: int, pesan: str, detail: str = ""):
    return JSONResponse({"ok": False, "error": pesan, "detail": detail}, status_code=status)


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


def susun_pilihan(info: dict) -> dict:
    fmts = [f for f in (info.get("formats") or [info]) if f.get("url")]
    durasi = info.get("duration")
    ff = bool(ffmpeg_path())

    gabung = [f for f in fmts if ada_video(f) and ada_audio(f) and (langsung(f) or (hls(f) and ff))]
    vid_saja = [f for f in fmts if ada_video(f) and not ada_audio(f) and langsung(f) and f.get("ext") == "mp4"]
    aud_saja = [f for f in fmts if ada_audio(f) and not ada_video(f) and (langsung(f) or (hls(f) and ff))]
    aud_m4a = sorted([a for a in aud_saja if langsung(a) and a.get("ext") in ("m4a", "mp4")], key=lambda a: a.get("abr") or a.get("tbr") or 0)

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
        sumber = aud_saja and max(aud_saja, key=lambda a: a.get("abr") or a.get("tbr") or 0)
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


async def alirkan_langsung(f: dict, nama: str):
    hdr = {"User-Agent": UA, **f.get("_hdr", {})}
    url = f["url"]
    client = httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(20.0, read=60.0))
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


def masukan(f: dict):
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
    env = {**os.environ, "GCONV_PATH": "/tmp/sedot-tanpa-gconv"}
    proc = await asyncio.create_subprocess_exec(
        exe, "-hide_banner", "-loglevel", "error", "-nostdin", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
    try:
        awal = await asyncio.wait_for(proc.stdout.read(65536), timeout=50)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return galat(504, "Server sumber terlalu lama mengirim data. Coba lagi.")
    if not awal:
        err = (await proc.stderr.read()).decode(errors="ignore")[-300:]
        await proc.wait()
        return galat(502, "Gagal memproses media. Coba kualitas lain.", err)

    async def isi():
        try:
            yield awal
            while True:
                c = await proc.stdout.read(65536)
                if not c:
                    break
                yield c
        finally:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

    ext = nama.rsplit(".", 1)[-1]
    return StreamingResponse(isi(), media_type=TIPE.get(ext, "application/octet-stream"),
                             headers={"Content-Disposition": disposisi(nama), "Cache-Control": "no-store"})


FRAG = ["-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1"]


# ---------- Rute ----------

@app.get("/api/health")
def health():
    return {"ok": True, "yt_dlp": yt_dlp.version.__version__, "ffmpeg": bool(ffmpeg_path()), "deno": bool(deno_lokal())}


@app.get("/api/info")
async def info(request: Request, url: str = ""):
    url = ambil_link(url)
    plat = platform_dari(url)
    if not plat:
        return galat(400, "Link tidak dikenali. Tempel link dari YouTube, TikTok, Facebook, X atau Pinterest.")
    if kebanyakan(request):
        return galat(429, "Terlalu banyak permintaan. Tunggu beberapa menit lalu coba lagi.")

    if plat == "spotify":
        data = {}
        try:
            async with httpx.AsyncClient(timeout=10, headers={"User-Agent": UA}) as c:
                r = await c.get("https://open.spotify.com/oembed", params={"url": url})
                if r.status_code == 200:
                    data = r.json()
        except Exception:
            pass
        return {"ok": True, "platform": "spotify", "url": url, "title": data.get("title") or "Konten Spotify",
                "thumbnail": data.get("thumbnail_url"), "uploader": None, "duration": None, "video": [], "audio": [],
                "blocked": "Musik dan podcast Spotify dilindungi DRM (enkripsi hak cipta), jadi Sedot tidak bisa dan tidak akan mengunduhnya. Dengarkan langsung di Spotify, atau pakai fitur unduh offline Spotify Premium."}

    try:
        data = await asyncio.wait_for(asyncio.to_thread(baca_link, url), timeout=55)
    except asyncio.TimeoutError:
        return galat(504, f"{NAMA[plat]} terlalu lama merespons. Coba lagi.")
    except Exception as e:
        return galat(422, pesan_error(e, plat), ringkas_detail(e))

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
    if not plat or plat == "spotify":
        return galat(400, "Link tidak didukung.")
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
                                 "-metadata", f"title={judul[:120]}", "-f", "mp3", "pipe:1"], nama_file(judul, "mp3"))


@app.get("/")
def beranda():
    p = ROOT / "public" / "index.html"
    return FileResponse(p) if p.exists() else RedirectResponse("/index.html")


# ---------- SEMENTARA: uji ukuran respons streaming di Vercel (akan dihapus) ----------

@app.get("/api/_nol")
async def _nol(mb: int = 1):
    mb = max(1, min(mb, 40))

    async def g():
        blok = b"\0" * 65536
        for _ in range(mb * 16):
            yield blok
    return StreamingResponse(g(), media_type="application/octet-stream")


@app.get("/api/_uji")
async def _uji(request: Request, path: str = "/api/_nol?mb=20"):
    if not path.startswith("/api/") or path.startswith("/api/_uji"):
        return galat(400, "path tidak valid")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    n, t, st, hd = 0, time.time(), None, {}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=120.0)) as c:
            async with c.stream("GET", f"https://{host}{path}") as r:
                st = r.status_code
                hd = {k: v for k, v in r.headers.items() if k in ("content-length", "content-type", "content-disposition", "transfer-encoding") or k.startswith("x-vercel")}
                async for ch in r.aiter_raw():
                    n += len(ch)
        err = None
    except Exception as e:
        err = repr(e)[:300]
    return {"host": host, "status": st, "bytes": n, "secs": round(time.time() - t, 1), "headers": hd, "error": err}


@app.get("/api/_yt")
def _yt(v: str = "jNQXAC9IVRw", klien: str = "default"):
    hasil = {}
    for k in klien.split(";"):
        o = {**opsi_ydl(siapkan_deno()), "logger": Catatan()}
        if k != "default":
            o["extractor_args"] = {"youtube": {"player_client": k.split(",")}}
        t = time.time()
        try:
            i = yt_dlp.YoutubeDL(o).extract_info(f"https://www.youtube.com/watch?v={v}", download=False)
            fm = [f for f in i.get("formats") or [] if f.get("url")]
            hasil[k] = {"ok": True, "formats": len(fm), "tinggi": sorted({f.get("height") or 0 for f in fm})[-3:], "detik": round(time.time() - t, 1)}
        except Exception as e:
            hasil[k] = {"ok": False, "err": str(e)[:160], "detik": round(time.time() - t, 1)}
    return hasil
