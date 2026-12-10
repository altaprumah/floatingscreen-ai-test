"""
Riwayat jawaban Floating AI (tersimpan lokal, tanpa database).

Semua jawaban (scan layar, auto scan, chat, tulis ulang) dicatat ke satu berkas JSON Lines di
folder data program. Tujuannya: jawaban lama bisa dibuka & dicari lagi setelah program ditutup —
bukan hanya hidup selama jendela terbuka.

Privasi: yang disimpan hanya teks (pertanyaan, jawaban, mode, token). **Gambar layar tidak pernah
disimpan.** Berkas bisa dihapus kapan saja lewat tombol "Hapus semua" atau manual.

Modul ini tidak bergantung pada tkinter, jadi mudah diuji.
"""

import json
import os
import secret
import threading
import time
from pathlib import Path

APP_NAME = "FloatingAI"
MAX_ENTRIES = 600                 # simpan 600 jawaban terakhir
MAX_BYTES = 3 * 1024 * 1024       # atau maksimal 3 MB, mana yang lebih dulu
ANSWER_PREVIEW = 400              # panjang cuplikan untuk daftar

_lock = threading.Lock()

# Enkripsi isi riwayat (pertanyaan & jawaban) memakai Windows DPAPI. Metadata (waktu, jenis,
# token) tetap terbaca supaya daftar riwayat ringan; hanya teks yang disandikan.
ENCRYPT = True
LOCKED_TEXT = "[tidak bisa dibuka di akun Windows ini]"


def set_encrypt(on: bool) -> bool:
    """Aktifkan/matikan enkripsi riwayat. Mengembalikan status yang benar-benar dipakai."""
    global ENCRYPT
    ENCRYPT = bool(on) and secret.available()
    return ENCRYPT


def _encode(entry: dict) -> dict:
    """Ubah entri teks menjadi bentuk tersandi (bila enkripsi aktif & tersedia)."""
    if not ENCRYPT:
        return entry
    q, a = entry.get("question", ""), entry.get("answer", "")
    if not q and not a:
        return entry
    qe, ae = secret.protect(q), secret.protect(a)
    if not qe and not ae:
        return entry                      # DPAPI menolak: simpan apa adanya, jangan hilangkan data
    out = {k: v for k, v in entry.items() if k not in ("question", "answer")}
    out["v"] = 2
    out["q_enc"] = qe or ""
    out["a_enc"] = ae or ""
    return out


def _decode(entry: dict) -> dict:
    """Buka entri tersandi menjadi teks; entri lama (plaintext) dibiarkan apa adanya."""
    if "q_enc" not in entry and "a_enc" not in entry:
        return entry
    out = dict(entry)
    out["question"] = secret.unprotect(entry.get("q_enc") or "") or ""
    out["answer"] = secret.unprotect(entry.get("a_enc") or "") or ""
    if not out["question"] and not out["answer"]:
        out["answer"] = LOCKED_TEXT
        out["locked"] = True
    return out


def _read_raw(path=None) -> list:
    """Baca entri apa adanya (tanpa didekripsi) - dipakai migrasi."""
    out = []
    try:
        with open(_path(path), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict):
                    out.append(e)
    except (FileNotFoundError, OSError):
        pass
    return out


def migrate(path=None) -> int:
    """Sandikan entri lama yang masih plaintext. Mengembalikan jumlah yang diubah."""
    if not ENCRYPT or not secret.available():
        return 0
    with _lock:
        raw = _read_raw(path)
        diubah = 0
        baru = []
        for e in raw:
            if "q_enc" in e or "a_enc" in e:
                baru.append(e)
                continue
            enc = _encode(e)
            if enc is not e:
                diubah += 1
            baru.append(enc)
        if diubah:
            _write_raw(baru, path)
        return diubah


def _write_raw(entries, path=None) -> None:
    p = _path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for e in entries[-MAX_ENTRIES:]:
            f.write(json.dumps(e, ensure_ascii=False) + chr(10))
    os.replace(tmp, p)


def default_path() -> Path:
    base = Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / APP_NAME
    return base / "history.jsonl"


def _path(path=None) -> Path:
    return Path(path) if path else default_path()


def _read(path=None) -> list:
    """Baca semua entri (paling lama dulu). Baris rusak dilewati, bukan menggagalkan semuanya."""
    out = []
    try:
        with open(_path(path), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict):
                    e = _decode(e)
                    if e.get("answer") or e.get("question") or e.get("locked"):
                        out.append(e)
    except FileNotFoundError:
        pass
    except OSError:
        pass
    return out


def _write(entries, path=None) -> None:
    p = _path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        for e in entries[-MAX_ENTRIES:]:
            f.write(json.dumps(_encode(e), ensure_ascii=False) + "\n")
    os.replace(tmp, p)


def add(kind: str, question: str = "", answer: str = "", mode: str = "",
        tokens: int = 0, path=None) -> dict:
    """Catat satu jawaban. Mengembalikan entri yang disimpan."""
    entry = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "epoch": int(time.time()),
        "kind": kind,
        "mode": mode or "",
        "question": (question or "").strip()[:4000],
        "answer": (answer or "").strip()[:20000],
        "tokens": int(tokens or 0),
    }
    if not entry["answer"]:
        return entry
    p = _path(path)
    with _lock:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(_encode(entry), ensure_ascii=False) + "\n")
        except OSError:
            return entry
        # rotasi: jaga ukuran & jumlah entri tetap wajar
        try:
            if p.stat().st_size > MAX_BYTES:
                _write(_read(path), path)
        except OSError:
            pass
    return entry


def all_entries(path=None) -> list:
    """Semua entri, terbaru lebih dulu."""
    with _lock:
        return list(reversed(_read(path)))


def search(query: str = "", kind: str = "", limit: int = 200, path=None) -> list:
    """Cari di pertanyaan & jawaban (tanpa peduli huruf besar/kecil). Terbaru lebih dulu."""
    q = (query or "").strip().lower()
    out = []
    for e in all_entries(path):
        if kind and e.get("kind") != kind:
            continue
        if q and q not in (e.get("question", "") + " " + e.get("answer", "")).lower():
            continue
        out.append(e)
        if len(out) >= limit:
            break
    return out


def count(path=None) -> int:
    with _lock:
        return len(_read(path))


def clear(path=None) -> int:
    """Hapus seluruh riwayat. Mengembalikan jumlah entri yang dihapus."""
    with _lock:
        n = len(_read(path))
        try:
            _path(path).unlink(missing_ok=True)
        except OSError:
            pass
        return n


def delete_entry(entry: dict, path=None) -> bool:
    """Hapus satu entri riwayat yang cocok. Mengembalikan True bila ada yang terhapus."""
    if not isinstance(entry, dict):
        return False
    with _lock:
        entries = _read(path)
        target = None
        for i in range(len(entries) - 1, -1, -1):
            e = entries[i]
            if (e.get("ts") == entry.get("ts")
                    and e.get("kind") == entry.get("kind")
                    and e.get("question", "") == entry.get("question", "")
                    and e.get("answer", "") == entry.get("answer", "")):
                target = i
                break
        if target is None:
            return False
        del entries[target]
        if entries:
            _write(entries, path)
        else:
            try:
                _path(path).unlink(missing_ok=True)
            except OSError:
                pass
        return True


def preview(text: str, n: int = ANSWER_PREVIEW) -> str:
    """Satu baris cuplikan untuk daftar riwayat."""
    flat = " ".join((text or "").split())
    return flat if len(flat) <= n else flat[:n].rstrip() + "…"


def label(kind: str) -> str:
    return {"scan": "Scan layar", "area": "Scan area", "autoscan": "Auto scan",
            "chat": "Chat", "rewrite": "Tulis ulang", "catat": "Catatan"}.get(kind, kind or "—")
