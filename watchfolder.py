"""
Folder pengawas: berkas baru/berubah otomatis dikonversi - tanpa tkinter, tanpa kuota.

Modul murni supaya aturan \"berkas mana yang perlu diproses\" bisa dites tanpa GUI. Daftar
berkas yang sudah diproses disimpan di berkas kecil agar tidak berulang setelah program dibuka.
"""

import json
import os
import time
from pathlib import Path

MAX_SEEN = 3000          # batas ingatan berkas yang sudah diproses
SETTLE_SECONDS = 2.0     # tunggu agar berkas selesai disalin (bukan setengah jadi)


def scan(folder, recursive=True):
    """Semua berkas di folder (tanpa berkas sementara milik Office, mis. ~$dokumen.docx)."""
    root = Path(folder or "")
    if not root.is_dir():
        return []
    it = root.rglob("*") if recursive else root.glob("*")
    out = []
    for p in it:
        try:
            if not p.is_file() or p.name.startswith("~$") or p.name.startswith("."):
                continue
            out.append(p)
        except OSError:
            continue
    return out


def key_for(path):
    """Kunci unik berkas = path + waktu ubah (berkas yang berubah diproses lagi)."""
    try:
        p = Path(path)
        return "%s|%d" % (p.resolve(), int(p.stat().st_mtime))
    except OSError:
        return ""


def only_ready(files, now=None, settle=SETTLE_SECONDS):
    """Hanya berkas yang tidak sedang ditulis (mtime sudah lebih tua dari `settle`)."""
    now = time.time() if now is None else now
    out = []
    for p in files:
        try:
            if (now - p.stat().st_mtime) >= settle:
                out.append(p)
        except OSError:
            continue
    return out


def load_seen(file):
    """Baca daftar berkas yang sudah diproses; rusak/tidak ada -> himpunan kosong."""
    try:
        data = json.loads(Path(file).read_text(encoding="utf-8"))
        return set(x for x in data if isinstance(x, str))
    except (OSError, ValueError, TypeError):
        return set()


def save_seen(file, keys):
    """Simpan daftar terproses (dipotong ke MAX_SEEN terakhir) secara aman."""
    p = Path(file)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = list(keys)[-MAX_SEEN:]
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, p)