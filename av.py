"""
Alat bantu audio/video untuk Floating AI (memakai ffmpeg/ffprobe bila tersedia).

Dipakai fitur konversi video (mp4/mkv/mov/...) menjadi transkrip + rangkuman, dan bisa juga
untuk mengambil contoh gambar dari video tanpa audio. Semua perintah dijalankan sebagai daftar
argumen (tanpa shell) sehingga nama file tidak bisa disalahgunakan sebagai perintah.

Modul ini tidak bergantung pada tkinter.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".ts",
             ".mpg", ".mpeg", ".3gp"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".flac", ".wma"}

MAX_SECONDS = 5400          # 90 menit: batas aman agar audio tidak melampaui batas request
SAMPLE_FRAMES = 12          # jumlah gambar contoh bila video tidak punya suara


def _no_window() -> int:
    return 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW


def _which(name: str):
    found = shutil.which(name)
    if found:
        return found
    if sys.platform != "win32":
        return None
    # winget/scoop/chocolatey tidak selalu masuk PATH saat .exe dijalankan dari Explorer
    bases = [os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"),
             os.environ.get("ProgramData"), r"C:\ffmpeg"]
    raw = []
    for base in bases:
        if not base:
            continue
        raw += [Path(base).glob(f"Microsoft/WinGet/Packages/**/{name}.exe"),
                Path(base).glob(f"**/{name}.exe")]
    for pattern in raw:
        for hit in pattern:
            return str(hit)
    return None


def find_ffmpeg():
    return _which("ffmpeg")


def find_ffprobe():
    return _which("ffprobe")


def available() -> bool:
    """True bila ffmpeg dan ffprobe siap dipakai."""
    return bool(find_ffmpeg() and find_ffprobe())


def _run(cmd, timeout: float) -> subprocess.CompletedProcess:
    """Jalankan perintah tanpa jendela. `cmd` selalu berupa daftar (tanpa shell)."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          creationflags=_no_window())


def probe(path) -> dict:
    """Info ringkas video: durasi, ada suara?, ukuran. Aman dipanggil walau ffprobe tidak ada."""
    info = {"duration": 0.0, "audio": False, "width": 0, "height": 0, "ok": False}
    exe = find_ffprobe()
    if not exe:
        return info
    try:
        p = _run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                  str(path)], 60)
        if p.returncode != 0:
            return info
        data = json.loads(p.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return info
    streams = data.get("streams") or []
    info["ok"] = True
    info["duration"] = float((data.get("format") or {}).get("duration") or 0.0)
    info["audio"] = any(s.get("codec_type") == "audio" for s in streams)
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video:
        info["width"] = int(video.get("width") or 0)
        info["height"] = int(video.get("height") or 0)
    if not info["duration"]:
        for s in streams:                                    # sebagian .mkv/.ts tanpa format durasi
            info["duration"] = float(s.get("duration") or 0.0)
            if info["duration"]:
                break
    return info


def extract_audio(src, out, limit: float = MAX_SECONDS, bitrate: str = "48k") -> Path:
    """Ambil suara saja menjadi MP3 mono 16 kHz (kecil, cukup untuk transkripsi)."""
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("ffmpeg tidak ditemukan.")
    out = Path(out)
    _run([exe, "-y", "-nostdin", "-i", str(src), "-t", str(int(limit)), "-vn",
          "-ac", "1", "-ar", "16000", "-b:a", bitrate, str(out)], 900)
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError("Gagal mengambil suara dari video (ffmpeg).")
    return out


def extract_frames(src, folder, limit: float = MAX_SECONDS, count: int = SAMPLE_FRAMES,
                   width: int = 1280) -> list:
    """Ambil `count` gambar tersebar merata (untuk video tanpa suara / presentasi)."""
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("ffmpeg tidak ditemukan.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    dur = probe(src).get("duration") or 0
    span = min(limit, dur) if dur else limit
    fps = max(1.0 / max(1.0, span / max(1, count)), 0.001)
    _run([exe, "-y", "-nostdin", "-i", str(src), "-t", str(int(span)),
          "-vf", f"fps={fps:.6f},scale='min({width},iw)':-2",
          "-q:v", "3", str(folder / "frame_%03d.jpg")], 900)
    return sorted(folder.glob("frame_*.jpg"))


def is_video(path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXT


def is_audio(path) -> bool:
    return Path(path).suffix.lower() in AUDIO_EXT


def with_tempdir(fn):
    """Jalankan fn(tmp: Path) di folder sementara yang selalu dibersihkan (data rapat/video)."""
    with tempfile.TemporaryDirectory(prefix="floatingai-av-") as tmp:
        return fn(Path(tmp))
