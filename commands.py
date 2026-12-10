"""
Katalog perintah untuk Command Palette (Ctrl+Alt+K): satu pintu untuk semua aksi.

Modul murni (tanpa tkinter) supaya pencariannya bisa dites dengan cepat.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    key: str                 # id aksi untuk App.run_command
    label: str
    group: str = "Aksi"
    keywords: str = ""
    hint: str = ""


AKSI = (
    ("ask", "Scan layar penuh", "scan jawab tanya layar screenshot potret", "Ctrl+Alt+A"),
    ("ask_area", "Scan area layar", "scan area pilih sebagian", "Ctrl+Alt+S"),
    ("autoscan", "Auto scan (mulai / stop)", "auto pindai gulir realtime", "Ctrl+Alt+W"),
    ("chat", "Buka Chat", "chat tanya file lampiran gambar", "Ctrl+Alt+T"),
    ("meeting", "Rekam rapat (Meet / Zoom)", "rapat meet zoom rekam rangkum catatan", ""),
    ("rewrite", "Tulis ulang teks", "parafrase humanize perbaiki tulis", "Ctrl+Alt+R"),
    ("convert", "Buka Konversi", "konversi ubah pdf word gambar video", "Ctrl+Alt+C"),
    ("history", "Riwayat jawaban", "riwayat history catatan simpan", ""),
    ("settings", "Pengaturan", "pengaturan setelan api key model tema hotkey", ""),
    ("check_update", "Cek pembaruan", "update pembaruan versi baru", ""),
    ("changelog", "Apa yang baru", "changelog versi baru catatan rilis", ""),
    ("guide", "Panduan penggunaan", "panduan bantuan onboarding cara pakai", ""),
    ("hide", "Sembunyikan jendela", "sembunyi tutup hide", ""),
    ("quit", "Keluar aplikasi", "keluar quit exit tutup program", ""),
)


def build_commands(convert_tools=None):
    """Daftar perintah: aksi utama + satu entri per alat konversi (bila diberikan)."""
    out = [Command(k, label, "Aksi", kw, hint) for k, label, kw, hint in AKSI]
    for tool in convert_tools or []:
        key = getattr(tool, "key", "")
        label = getattr(tool, "label", "")
        out.append(Command("convert:" + key, "Konversi: " + label, "Konversi",
                           (key + " " + label).lower(), ""))
    return out


def _score(cmd, tokens):
    """Skor kecocokan; None bila ada token yang tidak ditemukan sama sekali."""
    label = cmd.label.lower()
    kw = cmd.keywords.lower()
    kata = label.replace(":", " ").split()
    total = 0
    for t in tokens:
        if label.startswith(t):
            s = 6
        elif any(w.startswith(t) for w in kata):
            s = 4
        elif t in kw:
            s = 3
        elif t in label:
            s = 2
        else:
            return None
        total += s
    return total


def search(commands, query, limit=8):
    """Cari perintah: semua kata pada kueri harus cocok; hasil terbaik lebih dulu."""
    tokens = [t for t in (query or "").lower().split() if t]
    if not tokens:
        return list(commands)[:limit]
    hasil = []
    for i, cmd in enumerate(commands):
        sk = _score(cmd, tokens)
        if sk is not None:
            hasil.append((-sk, i, cmd))
    hasil.sort(key=lambda x: (x[0], x[1]))
    return [c for _sk, _i, c in hasil[:limit]]