"""
Pembaruan otomatis Floating AI dari GitHub Releases (hanya pustaka standar).

Alur: cek rilis terbaru -> unduh FloatingAI.exe ke samping program lama -> verifikasi SHA-256 ->
ganti file (program yang sedang berjalan boleh di-rename di Windows) -> jalankan versi baru.

Keamanan: file yang diunduh hanya dipasang jika SHA-256-nya cocok dengan checksum rilis. Itu melindungi
dari unduhan rusak, tetapi bukan dari akun GitHub yang diretas; file belum ditandatangani digital.

Catatan: GitHub API tanpa login hanya bisa membaca repo PUBLIK. Untuk repo private, cek update gagal.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API_BASE = "https://api.github.com"
EXE_NAME = "FloatingAI.exe"
SHA_NAME = "FloatingAI.exe.sha256.txt"
USER_AGENT = "FloatingAI-Updater"


class UpdateError(Exception):
    """Kegagalan pembaruan dengan pesan yang bisa langsung ditampilkan ke pengguna."""


@dataclass
class ReleaseInfo:
    tag: str
    notes: str
    html_url: str
    exe_url: str | None
    exe_size: int
    sha256: str | None          # dari kolom digest GitHub (jika ada)
    sha_url: str | None         # file FloatingAI.exe.sha256.txt di rilis


def parse_version(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _open(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/vnd.github+json, */*"})
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_latest(repo: str, current_version: str, timeout: float = 10):
    """ReleaseInfo jika ada rilis lebih baru dari current_version, selain itu None. Melempar exception jika gagal."""
    with _open(f"{API_BASE}/repos/{repo}/releases/latest", timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    tag = data.get("tag_name") or ""
    if not tag or parse_version(tag) <= parse_version(current_version):
        return None
    assets = {a.get("name"): a for a in data.get("assets", [])}
    exe, sha_asset = assets.get(EXE_NAME), assets.get(SHA_NAME)
    digest = (exe or {}).get("digest") or ""
    return ReleaseInfo(
        tag=tag, notes=(data.get("body") or "").strip(),
        html_url=data.get("html_url") or f"https://github.com/{repo}/releases",
        exe_url=(exe or {}).get("browser_download_url"), exe_size=int((exe or {}).get("size") or 0),
        sha256=digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
        sha_url=(sha_asset or {}).get("browser_download_url"))


def resolve_sha256(info: ReleaseInfo, timeout: float = 15) -> str:
    if info.sha256:
        return info.sha256
    if info.sha_url:
        with _open(info.sha_url, timeout) as r:
            m = re.search(r"\b[0-9a-fA-F]{64}\b", r.read(4096).decode("utf-8", "replace"))
        if m:
            return m.group(0).lower()
    raise UpdateError("Checksum rilis tidak ditemukan, jadi update dibatalkan demi keamanan.")


def download(url: str, dest: Path, expected_sha256: str, progress=None, cancel=None,
             timeout: float = 30, expected_size: int = 0) -> Path:
    """Unduh ke dest dengan verifikasi SHA-256. File sementara selalu dibersihkan jika gagal."""
    if not str(url or "").lower().startswith("https://"):
        raise UpdateError("Alamat unduhan bukan HTTPS, jadi update dibatalkan demi keamanan.")
    dest = Path(dest)
    part = dest.with_name(dest.name + ".part")
    h, done = hashlib.sha256(), 0
    try:
        with _open(url, timeout) as r, open(part, "wb") as out:
            total = int(r.headers.get("Content-Length") or 0)
            while True:
                if cancel and cancel():
                    raise UpdateError("Pembaruan dibatalkan.")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if expected_size and done != expected_size:
            raise UpdateError("Ukuran file unduhan tidak sesuai rilis, jadi tidak dipasang.")
        if h.hexdigest().lower() != expected_sha256.lower():
            raise UpdateError("Checksum file unduhan tidak cocok, jadi tidak dipasang. Coba lagi nanti.")
        os.replace(part, dest)
        return dest
    except BaseException:
        part.unlink(missing_ok=True)
        raise


# ---------- pemasangan ----------
def can_self_update() -> bool:
    """Hanya .exe hasil build di Windows yang bisa mengganti dirinya sendiri."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def current_exe() -> Path:
    return Path(sys.executable)


def dir_writable(folder: Path) -> bool:
    try:
        with tempfile.NamedTemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(256 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def apply_update(new_exe: Path, current: Path, expected_sha256: str = None) -> Path:
    """Ganti current dengan new_exe. Program yang sedang berjalan boleh di-rename di Windows,
    jadi file lama dipindah ke *.old (dihapus saat start berikutnya). Jika gagal, dikembalikan.

    Bila `expected_sha256` diberikan, isi file diperiksa ulang tepat sebelum dipasang
    (menutup celah file ditukar setelah verifikasi unduhan).
    """
    new_exe, current = Path(new_exe), Path(current)
    if expected_sha256 and _sha256_of(new_exe) != expected_sha256.lower():
        raise UpdateError("File pembaruan berubah sebelum dipasang (checksum tidak cocok).")
    old = current.with_name(f"{current.name}.{time.time_ns()}.old")
    os.replace(current, old)
    try:
        os.replace(new_exe, current)
    except OSError:
        os.replace(old, current)                    # kembalikan versi lama
        raise
    return old


def cleanup_old(current: Path) -> int:
    """Hapus sisa file *.old dari update sebelumnya. Mengembalikan jumlah yang terhapus."""
    n = 0
    for p in Path(current).parent.glob(Path(current).name + "*.old"):
        try:
            p.unlink()
            n += 1
        except OSError:
            pass
    for p in Path(current).parent.glob(Path(current).stem + "*.new*"):       # sisa unduhan yang gagal
        try:
            p.unlink()
        except OSError:
            pass
    return n


def relaunch(exe: Path, args=("--after-update",)) -> None:
    """Jalankan exe baru terpisah dari proses ini. Lingkungan PyInstaller dibersihkan agar versi baru
    mengekstrak dirinya sendiri, bukan memakai folder sementara milik proses lama."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI") and k != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([str(exe), *args], env=env, close_fds=True, creationflags=flags,
                     cwd=str(Path(exe).parent))
