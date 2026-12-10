"""
Floating AI Assistant v2
------------------------
Tekan hotkey -> screenshot layar -> Gemini -> jawaban tampil di jendela melayang.

Fitur v2:
  * Ikon system tray (klik kiri = tampil/sembunyi, klik kanan = menu)
  * Jendela Pengaturan (API key, model, hotkey, tampilan) - tanpa edit kode
  * Mode jawaban: Direct / Jelaskan / Terjemah (klik chip mode atau hotkey)
  * Jendela bisa digeser & diubah ukurannya, posisi/ukuran diingat
  * Tombol Salin, ukuran font A-/A+, auto-hide, animasi memproses
  * Bisa jalan otomatis saat Windows start, hanya 1 instance
  * Bisa dibuild jadi .exe tanpa terminal (lihat build.bat)

Jalankan dari terminal:  python floating_ai.py
Data & log tersimpan di: %APPDATA%\\FloatingAI\\ (config.json, app.log)
"""

import ctypes
import json
import logging
import os
import queue
import re
import socket
import sys
import threading
import time
import tkinter as tk
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import pystray
from PIL import Image, ImageDraw, ImageFont
from pynput import keyboard, mouse

import converters as cv
import ai
import av
import capture
import changelog
import commands
import context_detect
import knowledge
import meeting
import privacy
import quota
import rewrite as rw
import secret
import store
import theme
import ui
import updater
import watchfolder
from winutil import (apply_window_glass, enable_dpi_awareness, pretty_hotkey,
                     set_no_capture, trim_memory)

# ============================== KONSTANTA ==============================
__version__ = "3.24.0"
# Repo GitHub tempat rilis dipublikasikan (dipakai fitur "Cek update").
GITHUB_REPO = "altaprumah/floatingscreen-ai-test"

APP_NAME = "FloatingAI"
APP_DIR = Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / APP_NAME
CONFIG_PATH = APP_DIR / "config.json"
LOCK_PORT = 47653

FONT = "Segoe UI"
BG = BAR = FIELD = BORDER = FG = MUTED = ACCENT = ON_ACCENT = GREEN = AMBER = RED = HOVER = ACCENT_HOVER = ""


def sync_theme(key: str = None):
    """Pilih tema (atau pakai yang aktif) lalu perbarui konstanta warna global yang dipakai seluruh UI."""
    global BG, BAR, FIELD, BORDER, FG, MUTED, ACCENT, ON_ACCENT, GREEN, AMBER, RED, HOVER, ACCENT_HOVER
    p = theme.set_theme(key) if key else theme.cur
    BG, BAR, FIELD, BORDER = p.bg, p.surface, p.field, p.border
    FG, MUTED, ACCENT, ON_ACCENT = p.fg, p.muted, p.accent, p.on_accent
    GREEN, AMBER, RED = p.green, p.amber, p.red
    HOVER, ACCENT_HOVER = p.hover, p.accent_hover
    return p


sync_theme("matte")

DEFAULTS = {
    "api_key": "",
    "api_key_enc": "",
    "model": "",
    # Permintaan cadangan saat server lambat: memangkas macet 40-60 detik, tetapi memakai
    # kuota ekstra pada permintaan yang lambat. Bisa dimatikan di Pengaturan.
    "ai_hedge": True,
    "mode": "direct",
    "hotkey_ask": "<ctrl>+<alt>+a",
    "hotkey_toggle": "<ctrl>+<alt>+h",
    "hotkey_mode": "<ctrl>+<alt>+m",
    "hotkey_area": "<ctrl>+<alt>+s",
    "hotkey_convert": "<ctrl>+<alt>+c",
    "hotkey_rewrite": "<ctrl>+<alt>+r",
    "hotkey_autoscan": "<ctrl>+<alt>+w",
    "hotkey_palette": "<ctrl>+<alt>+k",
    "hotkey_chat": "<ctrl>+<alt>+t",
    "convert_autosave": False,
    "convert_tool": "md",
    "auto_scan_mode": "realtime",
    "auto_scan_delay": 0.5,
    "auto_scan_max": 10,
    "capture_window": True,
    # Rapat (Google Meet / Zoom): potret layar berkala -> teks -> rangkuman.
    "meeting_auto": False,
    "meeting_interval": 10.0,
    "meeting_keywords": meeting.keywords_text(meeting.DEFAULT_KEYWORDS),
    "meeting_folder": "",
    # Konversi otomatis: berkas baru di satu folder langsung diubah (tanpa kuota).
    "watch_enabled": False,
    "watch_folder": "",
    "watch_tool": "md",
    "watch_interval": 5.0,
    "tier": ai.DEFAULT_TIER,
    "tokens_used": 0,
    "quota_daily": 0,
    "quota_used_today": 0,
    "quota_date": "",
    "save_history": True,
    "history_encrypt": True,
    "privacy_mask_zones": [],
    "privacy_mask_enabled": True,
    "privacy_mask_style": "solid",
    "privacy_redact_text": True,
    "smart_context": True,
    "kb_folder": "",
    "kb_enabled": False,
    "kb_use_on_scan": True,
    "rewrite_mode": "parafrase",
    "rewrite_style": "standar",
    "rewrite_lang": "auto",
    "hotkey_quit": "<ctrl>+<alt>+q",
    "alpha": 0.90,
    "blur_enabled": True,
    "font_size": 11,
    "auto_copy": False,
    "auto_hide_seconds": 0,
    "autostart": False,
    "check_updates": True,
    "auto_update": False,
    "last_seen_version": "",
    "skip_version": "",
    "theme": "matte",
    "onboarded": False,
    "win_w": None, "win_h": None, "win_x": None, "win_y": None,
}

# Semua kunci hotkey yang bisa diubah pengguna (dipakai untuk validasi jumlah & reset ke default).
HOTKEY_KEYS = ("hotkey_ask", "hotkey_area", "hotkey_convert", "hotkey_rewrite",
               "hotkey_autoscan", "hotkey_chat", "hotkey_toggle", "hotkey_mode",
               "hotkey_palette", "hotkey_quit")

# Model bawaan versi lama (tiga tingkat Hemat/Standar/Tinggi). Versi ini hanya memakai
# satu tingkat (Standar), jadi nilai lama di config otomatis diganti model Standar.
LEGACY_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.5-pro",
                 "gemini-3.5-flash-preview")

# Model bawaan yang dipakai semua fitur. Bila config menyimpan nama ini, nilainya dikosongkan
# supaya bawaan di `ai.py` yang berlaku (satu sumber kebenaran).
DEFAULT_MODELS = (ai.model_for(ai.DEFAULT_TIER),)

MODES = {
    "direct": ("Direct", (
        "Ini adalah screenshot layar saya. Temukan pertanyaan atau soal yang tampil "
        "di layar, lalu berikan JAWABAN LANGSUNG saja, tanpa penjelasan, tanpa alasan, "
        "tanpa kalimat pembuka atau penutup. Gunakan bahasa yang sama dengan soalnya. "
        "Aturan format: "
        "(1) pilihan ganda: tulis huruf dan isi pilihan yang benar saja, misalnya 'B. Router'; "
        "(2) isian singkat atau hitungan: tulis hasil akhirnya saja; "
        "(3) benar/salah atau ya/tidak: tulis satu kata jawabannya; "
        "(4) esai: jawab padat maksimal 2-3 kalimat; "
        "(5) jika ada beberapa soal, jawab satu baris per soal dengan nomornya. "
        "Jika tidak ada pertanyaan yang terlihat, tulis: 'Tidak ada pertanyaan terdeteksi.'")),
    "jelaskan": ("Jelaskan", (
        "Ini adalah screenshot layar saya. Temukan pertanyaan atau soal yang tampil "
        "di layar. Jawab dengan format:\nJawaban: <jawaban singkat>\n"
        "Penjelasan: <penjelasan jelas maksimal 4 kalimat>\n"
        "Gunakan bahasa yang sama dengan soalnya. Jika ada beberapa soal, ulangi format "
        "untuk tiap nomor. Jika tidak ada pertanyaan, jelaskan singkat isi layar.")),
    "terjemah": ("Terjemah", (
        "Ini adalah screenshot layar saya. Terjemahkan SELURUH teks utama yang terlihat "
        "(termasuk pertanyaan dan semua pilihan jawabannya) ke Bahasa Indonesia. "
        "Pertahankan istilah teknis, perintah, singkatan, dan kode dalam bahasa aslinya "
        "(misalnya 'show spanning-tree vlan 33', STP, VLAN). "
        "Tulis HANYA hasil terjemahan dalam Bahasa Indonesia; JANGAN menyalin atau "
        "menampilkan ulang teks aslinya. Jika teksnya sudah berbahasa Indonesia, "
        "terjemahkan ke Bahasa Inggris.")),
}

MODE_HINTS = {
    "direct": "Jawaban singkat saja, tanpa penjelasan.",
    "jelaskan": "Jawaban disertai penjelasan singkat.",
    "terjemah": "Menerjemahkan teks di layar ke Bahasa Indonesia.",
}

events: "queue.Queue[tuple]" = queue.Queue()


def post(ev: tuple) -> None:
    """Kirim kejadian ke jendela utama dari thread mana pun (diambil oleh App.poll)."""
    events.put(ev)
SCALE = 1.0


def px(n: float) -> int:
    return int(round(n * SCALE))


NO_MD = " Tulis dengan teks biasa, tanpa format markdown (tanpa tanda ** atau # atau `)."


FOLLOWUP_PREFIX = (
    "Pertanyaan lanjutan dari saya tentang layar tadi. Abaikan aturan 'jawaban langsung' "
    "sebelumnya; jawab dengan jelas dan ringkas dalam bahasa yang sama dengan "
    "pertanyaanku. Pertanyaan: ")

# Perintah untuk fitur "Catat": ubah satu jawaban menjadi catatan belajar yang rapi.
CATAT_PROMPT = (
    "Ubah materi berikut menjadi CATATAN BELAJAR yang ringkas dan mudah diingat, dalam Bahasa "
    "Indonesia. Gunakan format Markdown sederhana:\n"
    "- Satu judul singkat (## ...).\n"
    "- Poin-poin kunci (maksimal 8 poin, tiap poin satu baris, diawali '- ').\n"
    "- Bagian '**Istilah penting**' berisi 2-5 istilah beserta arti singkat.\n"
    "- Bagian '**Ingat**' berisi 1-3 hal yang paling sering keluar di ujian.\n"
    "Jangan menambah informasi yang tidak ada di materi. Jangan bertele-tele.")


def clean_markdown(text: str) -> str:
    """Bersihkan sisa markdown agar tampil rapi di jendela teks biasa."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^(\s*)[*-]\s+", r"\1• ", text, flags=re.M)
    return text.strip()


# ============================== LOGGING ==============================
def setup_logging():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(APP_DIR / "app.log", maxBytes=200_000,
                                  backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root_log = logging.getLogger()
    root_log.setLevel(logging.INFO)
    root_log.addHandler(handler)
    sys.excepthook = lambda *a: logging.error("Uncaught", exc_info=a)


log = logging.getLogger("floatingai")


# ============================== KONFIGURASI ==============================
class Config:
    def __init__(self):
        self.data = dict(DEFAULTS)
        self.existed = CONFIG_PATH.exists()      # True = program ini pernah dipakai sebelumnya
        self.load()

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    def load(self):
        try:
            raw = json.loads(CONFIG_PATH.read_text("utf-8"))
            self.data.update({k: v for k, v in raw.items() if k in DEFAULTS})
        except FileNotFoundError:
            pass
        except Exception:  # noqa: BLE001
            log.exception("Gagal membaca config, memakai default")
        self._decrypt_key()
        self._migrate()

    def _decrypt_key(self):
        """Buka API key yang disandikan DPAPI (Windows). Gagal -> minta diisi ulang."""
        enc = (self.data.get("api_key_enc") or "").strip()
        if not enc or (self.data.get("api_key") or "").strip():
            return
        key = secret.unprotect(enc)
        if key:
            self.data["api_key"] = key
        else:
            log.info("API key tersimpan tidak bisa dibuka di akun Windows ini; isi ulang di Pengaturan.")

    def _migrate(self):
        """Samakan config lama dengan versi ini (satu tingkat, satu model Gemini Flash 3.5 Lite)."""
        if self.data.get("tier") not in ai.TIERS:       # hemat/tinggi dari versi lama
            self.data["tier"] = ai.DEFAULT_TIER
        model = (self.data.get("model") or "").strip()
        if model in LEGACY_MODELS or model in DEFAULT_MODELS:
            self.data["model"] = ""                     # kosong = pakai model bawaan
        else:
            self.data["model"] = model                  # pilihan sendiri tetap dihormati
        # Kuota harian direset otomatis saat hari berganti.
        terpakai, hari = quota.reset_jika_ganti_hari(self.data)
        self.data["quota_used_today"] = terpakai
        self.data["quota_date"] = hari

    def save(self):
        """Simpan config; API key ditulis dalam bentuk tersandi (DPAPI) bila tersedia."""
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            data = dict(self.data)
            key = (data.get("api_key") or "").strip()
            enc = secret.protect(key) if key else None
            if enc:
                data["api_key"] = ""                    # jangan pernah tulis kunci sebagai teks biasa
                data["api_key_enc"] = enc
            elif not key:
                data["api_key_enc"] = ""
            tmp = CONFIG_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2), "utf-8")
            os.replace(tmp, CONFIG_PATH)
        except Exception:  # noqa: BLE001
            log.exception("Gagal menyimpan config")

    def api_key(self) -> str:
        """API key dari config, atau dari variabel lingkungan bila config kosong."""
        key = (self.data["api_key"] or "").strip()
        if key:
            return key
        for name in ("GEMINI_API_KEY", "AI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            val = os.environ.get(name, "").strip()
            if val:
                return val
        return ""


# ============================== UTILITAS ==============================
def acquire_single_instance(wait: float = 0.0):
    """Ambil kunci satu-instance. wait > 0: coba lagi selama itu (dipakai setelah update)."""
    deadline = time.time() + wait
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", LOCK_PORT))
            s.listen(1)
            return s
        except OSError:
            s.close()
            if time.time() >= deadline:
                return None
            time.sleep(0.3)


def set_autostart(enabled: bool):
    """Daftarkan / hapus program dari startup Windows (registry HKCU)."""
    if sys.platform != "win32":
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Run",
                         0, winreg.KEY_SET_VALUE)
    try:
        if enabled:
            if getattr(sys, "frozen", False):
                cmd = f'"{sys.executable}"'
            else:
                pyw = Path(sys.executable).with_name("pythonw.exe")
                exe = pyw if pyw.exists() else Path(sys.executable)
                cmd = f'"{exe}" "{Path(__file__).resolve()}"'
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)


def _rgba(c: str) -> tuple:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), 255


def make_icon_image(size: int = 64) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((1, 1, size - 2, size - 2), radius=size // 4,
                        fill=_rgba(theme.cur.accent))
    font = None
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, int(size * 0.48))
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    try:
        d.text((size / 2, size / 2), "AI", fill=_rgba(theme.cur.on_accent), font=font, anchor="mm")
    except ValueError:
        d.text((size * 0.3, size * 0.3), "AI", fill=_rgba(theme.cur.on_accent), font=font)
    return img


def make_icon_file(path: str = "icon.ico"):
    make_icon_image(256).save(path, sizes=[(16, 16), (32, 32), (48, 48),
                                           (64, 64), (128, 128), (256, 256)])


def _draw_icon(kind: str, color: str, size: int) -> Image.Image:
    """Gambar ikon sederhana lewat kode (supersampling agar tepinya halus)."""
    K = 4
    S = 96 * K
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def pts(*p):
        return [(x * K, y * K) for x, y in p]

    def line(*p, w=7):
        d.line(pts(*p), fill=color, width=w * K, joint="curve")

    def poly(*p):
        d.polygon(pts(*p), fill=color)

    if kind == "scan":          # bingkai bidik + kilau
        m, L = 10, 26
        for sx, sy in ((m, m), (96 - m, m), (m, 96 - m), (96 - m, 96 - m)):
            dx = 1 if sx < 48 else -1
            dy = 1 if sy < 48 else -1
            line((sx, sy + dy * L), (sx, sy), (sx + dx * L, sy))
        poly((48, 26), (55, 41), (70, 48), (55, 55), (48, 70), (41, 55), (26, 48), (41, 41))
    elif kind == "area":        # kotak putus-putus + kursor
        x0, y0, x1, y1 = 12, 16, 84, 68
        for x in range(x0, x1, 16):
            line((x, y0), (min(x + 9, x1), y0), w=6)
            line((x, y1), (min(x + 9, x1), y1), w=6)
        for y in range(y0, y1, 16):
            line((x0, y), (x0, min(y + 9, y1)), w=6)
            line((x1, y), (x1, min(y + 9, y1)), w=6)
        poly((50, 44), (50, 88), (61, 78), (69, 92), (77, 88), (69, 74), (83, 74))
    elif kind == "convert":     # dua panah berlawanan
        line((14, 34), (66, 34), w=8)
        poly((64, 18), (88, 34), (64, 50))
        line((82, 64), (30, 64), w=8)
        poly((32, 48), (8, 64), (32, 80))
    elif kind == "rewrite":     # pensil + garis tulisan
        poly((37, 73), (80, 30), (68, 18), (25, 61))
        poly((37, 73), (25, 61), (16, 82))
        line((42, 88), (84, 88), w=6)
    elif kind == "close":       # tanda silang
        line((24, 24), (72, 72), w=10)
        line((72, 24), (24, 72), w=10)
    elif kind == "gear":        # roda gigi (pengaturan)
        import math
        cx = cy = 48
        d.ellipse([(cx - 25) * K, (cy - 25) * K, (cx + 25) * K, (cy + 25) * K], fill=color)
        for k in range(8):
            a = math.radians(k * 45)
            ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
            poly((cx + ux * 20 + vx * 8, cy + uy * 20 + vy * 8), (cx + ux * 38 + vx * 8, cy + uy * 38 + vy * 8),
                 (cx + ux * 38 - vx * 8, cy + uy * 38 - vy * 8), (cx + ux * 20 - vx * 8, cy + uy * 20 - vy * 8))
        d.ellipse([(cx - 11) * K, (cy - 11) * K, (cx + 11) * K, (cy + 11) * K], fill=(0, 0, 0, 0))
    elif kind == "chat":        # balon percakapan
        d.rounded_rectangle([10 * K, 14 * K, 86 * K, 66 * K], radius=14 * K,
                            outline=color, width=6 * K)
        poly((30, 64), (30, 86), (52, 64))
        for x in (30, 48, 66):
            d.ellipse([(x - 4) * K, (34) * K, (x + 4) * K, (42) * K], fill=color)
    elif kind == "history":     # jam + panah (riwayat)
        d.ellipse([14 * K, 14 * K, 82 * K, 82 * K], outline=color, width=6 * K)
        line((48, 30), (48, 50), (64, 60), w=7)
    elif kind == "drop":        # panah turun ke nampan
        line((48, 10), (48, 52), w=10)
        poly((26, 42), (48, 68), (70, 42))
        line((16, 60), (16, 84), (80, 84), (80, 60), w=8)
    return img.resize((size, size), Image.LANCZOS)


_ICON_CACHE = {}


def icon_photo(kind: str, color: str, size: int):
    """Ikon (PhotoImage) per jenis/warna/ukuran; disimpan agar tidak hilang oleh garbage collector."""
    key = (kind, color, size)
    if key not in _ICON_CACHE:
        from PIL import ImageTk
        _ICON_CACHE[key] = ImageTk.PhotoImage(_draw_icon(kind, color, size))
    return _ICON_CACHE[key]


def grab_screen() -> Image.Image:
    """Screenshot monitor utama dalam resolusi asli."""
    import mss                      # ditunda: hanya dimuat saat pertama kali dipakai
    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def prepare_image(img: Image.Image) -> Image.Image:
    img = img.copy()
    img.thumbnail((1280, 720))      # cukup tajam untuk teks, jauh lebih cepat dikirim
    return img


def screen_key(img: Image.Image) -> str:
    """Sidik jari murah isi layar, untuk cache jawaban (layar identik tidak dikirim ulang)."""
    import hashlib
    return hashlib.sha1(img.convert("L").resize((24, 24)).tobytes()).hexdigest()


def friendly_error(e: Exception) -> str:
    s = str(e)
    low = s.lower()
    name = "Gemini"
    if "API_KEY_INVALID" in s or "invalid_api_key" in low or "invalid key" in low \
            or ("api key" in low and "valid" in low) or "unauthorized" in low:
        return "API key tidak valid untuk Gemini. Periksa lagi di Pengaturan (tombol roda gigi)."
    if "BLOCKED" in s:
        return ("Permintaan diblokir oleh penyedia (kebijakan keamanan).\n"
                "Ubah isi layar/teks lalu coba lagi.")
    if "PERMISSION_DENIED" in s or "insufficient_quota" in low or "billing" in low:
        if "free tier" in low:
            return ("Google menolak: free tier Gemini tidak tersedia untuk project API key ini.\n"
                    "Ini pembatasan pada akun/project Google, bukan kerusakan program. Coba berurutan:\n"
                    "1. Verifikasi usia akun Google (Info pribadi, bagian tanggal lahir), lalu buat API key "
                    "baru di aistudio.google.com/apikey\n"
                    "2. Buka halaman Rate Limit di AI Studio. Jika project bertanda \"Free tier "
                    "unavailable\", akunnya perlu ditinjau Google\n"
                    "3. Pakai akun Google lain, atau aktifkan billing/kredit di "
                    "aistudio.google.com/billing")
        m = re.search(r"'message': '([^']+)'", s)
        return (f"Akses ditolak oleh {name} (403 PERMISSION_DENIED).\n"
                "Periksa API key, saldo/kredit, dan izin project.\n"
                f"Detail: {(m.group(1) if m else s)[:200]}")
    if "404" in s and ("NOT_FOUND" in s or "model" in low):
        return (f"Model tidak ditemukan di {name}.\n"
                "Ganti nama model di Pengaturan (tombol roda gigi) atau pilih tingkat lain.")
    if "limit: 0" in low:
        return ("Kuota gratis untuk model ini 0 pada API key-mu (kemungkinan model ini tidak "
                "termasuk free tier).\nCoba ganti model atau tingkat di Pengaturan.")
    if ("per day" in low or "perday" in low or "free_tier" in low) and (
            "429" in s or "RESOURCE_EXHAUSTED" in s or "quota" in low):
        sisa = re.search(r"retry in (\d+h\d+m)", low)
        kapan = f" Coba lagi sekitar {sisa.group(1)} lagi." if sisa else ""
        return (f"Kuota harian gratis {name} sudah habis (free tier dibatasi beberapa permintaan "
                f"per hari).{kapan}\nKurangi pemakaian (mis. matikan auto scan) atau aktifkan "
                "billing di aistudio.google.com/billing agar kuota bertambah.")
    if "429" in s or "RESOURCE_EXHAUSTED" in s or "rate limit" in low:
        return f"Kuota/permintaan {name} habis atau terlalu sering.\nTunggu sebentar lalu coba lagi."
    if "503" in s or "UNAVAILABLE" in s or "overloaded" in low:
        return f"Server {name} sedang sibuk. Coba lagi sebentar lagi."
    if "does not support image" in low or "image" in low and "not supported" in low:
        return f"Model di {name} tidak bisa membaca gambar.\nPilih model lain (yang mendukung gambar) di Pengaturan."
    if "INVALID_ARGUMENT" in s or "invalid argument" in low:
        return ("Google menolak permintaan (400 INVALID_ARGUMENT).\n"
                "Penyebab paling umum: nama model tidak dikenal atau setelan model tidak didukung.\n"
                "Coba kosongkan kolom Model di Pengaturan lalu Simpan (otomatis memakai "
                f"{ai.model_for(ai.DEFAULT_TIER)}), kemudian klik Tes koneksi.")
    if any(k in low for k in ("connect", "timeout", "resolve", "network", "getaddrinfo",
                              "connection refused", "remote end closed", "reset by peer")):
        return (f"Tidak bisa terhubung ke {name}.\n"
                "1. Periksa koneksi internet.\n"
                "2. Bila memakai endpoint sendiri/Ollama, pastikan servernya hidup dan Base URL benar.\n"
                "3. Klik Tes koneksi di Pengaturan untuk memastikan setelan penyedia.")
    return f"Terjadi kesalahan:\n{s[:400]}"


API_KEY_NOTE = (
    "Tidak. Langganan Google AI (Plus/Pro/Ultra) hanya berlaku di aplikasi Gemini dan situs AI Studio, "
    "sedangkan pemakaian API ditagih terpisah. Jadi langganan itu tidak diperlukan dan juga tidak membuka "
    "akses API. Akun yang memenuhi syarat biasanya mendapat free tier (gratis, kuota terbatas). Jika muncul "
    "pesan \"free tier is not available\", akunmu belum mendapat free tier: coba akun Google lain, atau isi "
    "kredit lewat bagian Billing di AI Studio (berbayar sesuai pemakaian). Syarat dan harga ditentukan Google dan "
    "bisa berubah. Jaga kerahasiaan API key-mu.")


def start_connection_test(spec: dict) -> None:
    """Uji API key & penyedia di thread terpisah; hasilnya dikirim sebagai kejadian ("test_result", ok, pesan)."""
    def run():
        known = False
        try:
            c = ai.Client(**spec)
            next(iter(c.models.list()), None)          # apakah key dikenali Google?
            known = True
            model = c.ping()
            post(("test_result", True, f"Terhubung ✓ ({model})"))
        except Exception as e:  # noqa: BLE001
            log.exception("Tes koneksi gagal")
            msg = friendly_error(e)
            if known:
                msg = "API key dikenali ✓, tetapi pemanggilan model ditolak.\n" + msg
            post(("test_result", False, msg))
    threading.Thread(target=run, daemon=True).start()


# ============================== HOTKEY ==============================
class Hotkeys:
    def __init__(self):
        self.listener = None

    def apply(self, mapping: dict):
        self.stop()
        self.listener = keyboard.GlobalHotKeys(mapping)
        self.listener.start()

    def stop(self):
        if self.listener:
            try:
                self.listener.stop()
            except Exception:  # noqa: BLE001
                pass
            self.listener = None


class HotkeyEntry(tk.Entry):
    """Kolom perekam hotkey: klik lalu tekan kombinasi tombol."""
    ALT_MASK = 0x20000 if sys.platform == "win32" else 0x8
    IGNORE = {"Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R",
              "Caps_Lock", "Num_Lock", "Win_L", "Win_R", "Meta_L", "Meta_R",
              "Super_L", "Super_R", "ISO_Level3_Shift"}
    SPECIAL = {"space": "<space>", "Return": "<enter>", "Tab": "<tab>",
               "Escape": "<esc>", "BackSpace": "<backspace>", "Delete": "<delete>",
               "Insert": "<insert>", "Home": "<home>", "End": "<end>",
               "Prior": "<page_up>", "Next": "<page_down>", "Left": "<left>",
               "Right": "<right>", "Up": "<up>", "Down": "<down>"}

    def __init__(self, master, value: str):
        self._var = tk.StringVar()
        super().__init__(master, textvariable=self._var, state="readonly", width=24,
                         readonlybackground=FIELD, fg=FG, relief="flat",
                         highlightthickness=1, highlightbackground=BAR,
                         highlightcolor=ACCENT, font=(FONT, 10), cursor="hand2")
        self.value = value
        self._var.set(pretty_hotkey(value))
        self.bind("<KeyPress>", self._on_key)
        self.bind("<Button-1>", lambda e: self.focus_set())

    def _on_key(self, e):
        if e.keysym in self.IGNORE:
            return "break"
        mods = []
        if e.state & 0x4:
            mods.append("<ctrl>")
        if e.state & self.ALT_MASK:
            mods.append("<alt>")
        if e.state & 0x1:
            mods.append("<shift>")
        if e.keysym in self.SPECIAL:
            key = self.SPECIAL[e.keysym]
        elif len(e.keysym) == 1:
            key = e.keysym.lower()
        elif e.keysym.upper().startswith("F") and e.keysym[1:].isdigit():
            key = f"<{e.keysym.lower()}>"
        else:
            return "break"
        if not mods:
            old = self._var.get()
            self._var.set("Sertakan Ctrl / Alt / Shift")
            self.after(1000, lambda: self._var.set(old))
            return "break"
        self.value = "+".join(mods + [key])
        self._var.set(pretty_hotkey(self.value))
        return "break"


# ============================== AUTO SCAN (PINDAI SAAT MENGGULIR) ==============================
class ScrollWatcher:
    """Pantau roda mouse di seluruh sistem, lalu panggil on_idle() setelah pengguna berhenti menggulir.

    Cara kerja: setiap kali roda mouse berputar, waktu terakhir dicatat. Bila tidak ada gulir lagi
    selama `delay` detik, on_idle() dipanggil satu kali. Gulir berikutnya memicu panggilan baru.

    Catatan: kelas ini hanya memantau *kejadian gulir* — tidak membaca isi layar dan tidak menyimpan
    apa pun. Screenshot diambil oleh pemanggil (App) di memori, tidak pernah ditulis ke disk.
    """

    def __init__(self, on_idle, delay: float = 2.0, poll: float = 0.08):
        self.on_idle = on_idle
        self.delay = max(0.5, float(delay))
        self.poll = poll
        self._listener = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._last = 0.0
        self._dirty = False
        self._paused = False

    # ---------- siklus hidup ----------
    def start(self):
        self.stop()
        self._stop.clear()
        self._dirty = self._paused = False
        self._last = time.monotonic()
        try:
            self._listener = mouse.Listener(on_scroll=self._on_scroll)
            self._listener.start()
        except Exception:  # noqa: BLE001
            log.exception("Pemantau gulir tidak bisa dijalankan")
            self._listener = None
            return False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:  # noqa: BLE001
                pass
            self._listener = None
        self._thread = None

    @property
    def running(self) -> bool:
        return self._listener is not None and not self._stop.is_set()

    def pause(self, flag: bool = True):
        """Saat gambar sedang diambil/diproses, gulir yang terjadi diabaikan agar tidak menumpuk."""
        with self._lock:
            self._paused = bool(flag)
            self._dirty = False

    # ---------- kejadian ----------
    def _on_scroll(self, _x, _y, _dx, _dy):
        with self._lock:
            self._last = time.monotonic()
            self._dirty = True

    def _run(self):
        while not self._stop.is_set():
            time.sleep(self.poll)
            with self._lock:
                fire = (self._dirty and not self._paused
                        and (time.monotonic() - self._last) >= self.delay)
                if fire:
                    self._dirty = False
            if fire:
                try:
                    self.on_idle()
                except Exception:  # noqa: BLE001
                    log.exception("Auto scan gagal dijalankan")


class ScreenWatcher:
    """Deteksi perubahan layar secara realtime, tanpa menunggu gulir.

    Tiap `interval` detik layar dipotret kecil (hanya untuk dibandingkan), diperkecil ke 32×32
    abu-abu, lalu dibandingkan dengan frame sebelumnya. Bila berubah cukup banyak, frame dianggap
    "baru"; setelah layar tenang selama `settle` detik, on_change(frame) dipanggil **sekali**.

    Area jendela program sendiri (`get_ignore_rect`) dinetralkan supaya jawaban yang muncul tidak
    memicu pindai baru (mencegah loop). Tidak ada apa pun yang ditulis ke disk.
    """

    def __init__(self, on_change, interval: float = 0.35, settle: float = 0.5,
                 threshold: float = 5.0, get_ignore_rect=None):
        self.on_change = on_change
        self.interval = max(0.15, float(interval))
        self.settle = max(0.15, float(settle))
        self.threshold = float(threshold)
        self.get_ignore_rect = get_ignore_rect
        self._thread = None
        self._stop = threading.Event()
        self._paused = False
        self._lock = threading.Lock()
        self._last_sig = b""
        self._fired_sig = b""
        self._pending = None
        self._changed_at = 0.0
        self._dirty = False

    # ---------- siklus hidup ----------
    def start(self):
        self.stop()
        self._stop.clear()
        self._paused = False
        self._last_sig = self._fired_sig = b""
        self._pending = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop.set()
        self._thread = None
        self._pending = None

    @property
    def running(self) -> bool:
        return self._thread is not None and not self._stop.is_set()

    def pause(self, flag: bool = True):
        with self._lock:
            self._paused = bool(flag)
            self._pending = None
            if flag:
                self._dirty = False

    # ---------- perbandingan frame (tanpa objek gambar, hemat CPU) ----------
    def _sig(self, shot) -> bytes:
        """Tanda tangan murah: sampel ~32×32 piksel langsung dari buffer BGRA mentah.

        Tidak membuat objek PIL sama sekali, jadi biayanya < 1 ms walaupun layarnya 4K.
        Area jendela program (`get_ignore_rect`) dinetralkan agar jawaban yang muncul
        tidak memicu pindai baru.
        """
        bgra, (w, h) = shot.bgra, shot.size
        step_x, step_y = max(1, w // 32), max(1, h // 32)
        rect = self.get_ignore_rect() if self.get_ignore_rect else None
        out = bytearray()
        for y in range(0, h, step_y):
            row = y * w * 4
            for x in range(0, w, step_x):
                if rect and rect[0] <= x < rect[2] and rect[1] <= y < rect[3]:
                    out.append(128)
                    continue
                i = row + x * 4
                out.append((bgra[i] + bgra[i + 1] + bgra[i + 2]) // 3)
        return bytes(out)

    @staticmethod
    def _diff(a: bytes, b: bytes) -> float:
        if not a or not b or len(a) != len(b):
            return 999.0
        return sum(abs(x - y) for x, y in zip(a, b)) / len(a)

    def _run(self):
        import mss
        try:
            with mss.mss() as sct:
                mon = sct.monitors[1]
                while not self._stop.is_set():
                    t0 = time.monotonic()
                    try:
                        shot = sct.grab(mon)
                    except Exception:  # noqa: BLE001
                        time.sleep(0.5)
                        continue
                    sig = self._sig(shot)
                    now = time.monotonic()
                    moved = self._diff(sig, self._last_sig) if self._last_sig else 999.0
                    self._last_sig = sig
                    with self._lock:
                        paused = self._paused
                    if moved >= self.threshold:
                        self._changed_at = now
                        if paused:
                            self._dirty = True          # berubah saat memproses: pindai setelah selesai
                        else:
                            self._pending = shot            # simpan kandidat terbaru
                    elif not paused and self._dirty:
                        self._dirty = False
                        self._pending = shot
                        self._changed_at = now
                    elif self._pending is not None and now - self._changed_at >= self.settle:
                        fire, self._pending = self._pending, None
                        if self._diff(sig, self._fired_sig) >= self.threshold:
                            self._fired_sig = sig
                            if not paused:
                                try:
                                    self.on_change(fire)
                                except Exception:  # noqa: BLE001
                                    log.exception("Auto scan realtime gagal dijalankan")
                    time.sleep(max(0.05, self.interval - (time.monotonic() - t0)))
        except Exception:  # noqa: BLE001
            log.exception("Pemantau layar realtime berhenti")


# ============================== PILIH AREA ==============================
class AreaSelector:
    """Layar penuh berisi screenshot beku; seret mouse untuk memilih area."""

    def __init__(self, app: "App", raw: Image.Image, on_done):
        from PIL import ImageEnhance, ImageTk   # impor lambat: hanya saat dipakai
        self.app, self.on_done = app, on_done
        self.start = None
        self.rect = self.label = None
        self.done = False
        W, H = raw.size
        self.W, self.H = W, H
        import mss
        with mss.mss() as sct:
            mon = sct.monitors[1]

        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{W}x{H}+{mon['left']}+{mon['top']}")
        self.photo = ImageTk.PhotoImage(ImageEnhance.Brightness(raw).enhance(0.45))
        self.canvas = tk.Canvas(self.win, width=W, height=H, highlightthickness=0, bd=0,
                                cursor="crosshair")
        self.canvas.pack()
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.create_text(W // 2, px(40), fill="white", font=(FONT, 14, "bold"),
                                text="Seret untuk memilih area  ·  Esc atau klik kanan = batal")
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", lambda e: self._finish(None))
        self.win.bind("<Escape>", lambda e: self._finish(None))
        self.win.lift()
        self.win.focus_force()
        self.canvas.focus_set()

    def _press(self, e):
        self.start = (e.x, e.y)
        self.rect = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline=ACCENT, width=2)
        self.label = self.canvas.create_text(e.x, e.y - 6, anchor="sw", fill=ACCENT,
                                             font=(FONT, 10, "bold"), text="")

    def _drag(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        self.canvas.coords(self.rect, x0, y0, e.x, e.y)
        self.canvas.coords(self.label, min(x0, e.x), min(y0, e.y) - 6)
        self.canvas.itemconfig(self.label, text=f"{abs(e.x - x0)} × {abs(e.y - y0)}")

    def _release(self, e):
        if not self.start:
            return
        x0, y0 = self.start
        x1, y1 = e.x, e.y
        left, right = sorted((max(0, min(x0, self.W)), max(0, min(x1, self.W))))
        top, bottom = sorted((max(0, min(y0, self.H)), max(0, min(y1, self.H))))
        if right - left < 12 or bottom - top < 12:
            self._finish(None)
        else:
            self._finish((left, top, right, bottom))

    def _finish(self, box):
        if self.done:
            return
        self.done = True
        self.photo = None                # lepas gambar layar beku dari memori (tidak pernah ke disk)
        self.win.destroy()
        self.app.root.after(30, lambda: self.on_done(box))


# ============================== CONVERTER ==============================
class ConverterPanel(tk.Frame):
    """Seret-lepas file, pilih tujuan konversi (ala iLovePDF), hasil tersimpan di samping file asli."""
    ORDER = ("copy", "save", "open", "clear")

    def __init__(self, master, app: "App", drop_icon):
        super().__init__(master, bg=BG)
        self.app = app
        self.drop_icon = drop_icon
        self.full_text = ""
        self.results = []
        self.outputs = []
        self.skipped = 0
        self.zone_color = MUTED
        self.dnd_ok = False
        self.hint_lbl = None

        self.zone = tk.Canvas(self, height=px(96), bg=BG, highlightthickness=0, cursor="hand2")
        self.zone.pack(fill="x", padx=px(10), pady=(px(8), px(4)))
        self.zone.bind("<Configure>", lambda e: self._draw_zone())
        self.zone.bind("<Button-1>", lambda e: self.pick())
        self.zone.bind("<Enter>", lambda e: self._set_zone(ACCENT))
        self.zone.bind("<Leave>", lambda e: self._set_zone(MUTED))

        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", padx=px(10), pady=(px(2), 0))
        tk.Label(row, text="UBAH KE", bg=BG, fg=MUTED, font=(FONT, 8, "bold")).pack(anchor="w")
        cur = cv.TOOLS_BY_KEY.get(app.cfg["convert_tool"], cv.TOOLS[0])
        self.sel = ui.Select(row, [(t.key, t.label, t.hint) for t in cv.TOOLS],
                             value=cur.key, command=self._on_tool, size=10, pady=9)
        self.sel.pack(fill="x", pady=(px(3), 0))

        self.opts = tk.Frame(self, bg=BG)
        self.opts.pack(fill="x", padx=px(10), pady=(px(2), 0))
        self.v_ai = tk.BooleanVar(value=False)
        self.v_save = tk.BooleanVar(value=bool(app.cfg["convert_autosave"]))
        self.v_pages = tk.StringVar()

        self.status = tk.Label(self, bg=BG, fg=MUTED, font=(FONT, 9), anchor="w",
                               justify="left", wraplength=px(380))
        self.status.pack(fill="x", padx=px(10), pady=(px(4), 0))
        self.bind("<Configure>", self._on_resize)

        act = tk.Frame(self, bg=BG)
        act.pack(side="bottom", fill="x", padx=px(10), pady=(0, px(6)))
        self.btns = {}
        for name, text, cmd in (("copy", "Salin", self.copy), ("save", "Simpan .md…", self.save),
                                ("open", "Buka folder", self.open_out), ("clear", "Bersihkan", self.clear)):
            self.btns[name] = ui.Pill(act, text, cmd, kind="ghost" if name == "clear" else "secondary",
                                      size=9, pady=5)
        self.act = act

        self.text = ScrolledText(self, wrap="word", bg=FIELD, fg=FG, relief="flat",
                                 borderwidth=0, highlightthickness=0, padx=px(8), pady=px(6),
                                 font=("Consolas", 10), height=4)
        self.text.pack(fill="both", expand=True, padx=px(10), pady=px(4))
        self.text.configure(state="disabled")

        if getattr(app, "dnd", False):
            try:
                from tkinterdnd2 import DND_FILES
                for w in (self, self.zone, self.text):
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self._on_drop)
                    w.dnd_bind("<<DropEnter>>", self._on_enter)
                    w.dnd_bind("<<DropLeave>>", self._on_leave)
                self.dnd_ok = True
            except Exception:  # noqa: BLE001
                log.exception("Registrasi drag & drop gagal")
        self._render_opts()
        self._render_actions()
        self.set_status(self._idle(), MUTED)

    # ---------- alat terpilih ----------
    def current_tool(self):
        return cv.TOOLS_BY_KEY.get(self.sel.get(), cv.TOOLS[0])

    def _on_tool(self, key=None):
        t = self.current_tool()
        self.app.cfg["convert_tool"] = t.key
        self.app.cfg.save()
        self._render_opts()
        self._render_actions()
        self._draw_zone()
        self.set_status(self._idle(), MUTED)

    def _on_resize(self, e):
        wl = max(120, e.width - px(24))
        self.status.config(wraplength=wl)
        if self.hint_lbl is not None and self.hint_lbl.winfo_exists():
            self.hint_lbl.config(wraplength=wl)

    def _render_opts(self):
        for w in self.opts.winfo_children():
            w.destroy()
        self.hint_lbl = None
        t = self.current_tool()
        if t.hint:
            self.hint_lbl = tk.Label(self.opts, text=t.hint, bg=BG, fg=MUTED, font=(FONT, 8),
                                     anchor="w", justify="left", wraplength=px(380))
            self.hint_lbl.pack(fill="x")
        if "pages" in t.opts:
            fr = tk.Frame(self.opts, bg=BG)
            fr.pack(fill="x", pady=(px(2), 0))
            tk.Label(fr, text="Halaman:", bg=BG, fg=FG, font=(FONT, 9)).pack(side="left")
            tk.Entry(fr, textvariable=self.v_pages, width=18, bg=FIELD, fg=FG, insertbackground=FG,
                     relief="flat", highlightthickness=1, highlightbackground=BAR,
                     highlightcolor=ACCENT, font=(FONT, 10)).pack(side="left", padx=px(8))
        for key, text, var in (("ai", "Pakai AI (PDF scan / hasil lebih rapi)", self.v_ai),
                               ("autosave", "Simpan otomatis di samping file asli", self.v_save)):
            if key in t.opts:
                ui.Check(self.opts, text, var, size=9, bg=BG, fg=FG).pack(anchor="w", pady=px(1))

    def _render_actions(self):
        t = self.current_tool()
        if t.kind == "text":
            want = ["copy", "save"] + (["open"] if self.outputs else []) + ["clear"]
        else:
            want = ["open", "clear"]
        for name in self.ORDER:
            self.btns[name].pack_forget()
        for name in self.ORDER:
            if name in want:
                self.btns[name].pack(side="left", padx=(0, px(6)))

    # ---------- tampilan ----------
    def _idle(self) -> str:
        t = self.current_tool()
        return f"Seret file ({t.accepts_label}) ke kotak di atas."

    def _set_zone(self, color: str):
        self.zone_color = color
        self._draw_zone()

    def _draw_zone(self):
        c = self.zone
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 30 or h < 30:
            return
        ui.round_rect(c, 2, 2, w - 2, h - 2, px(12), fill=FIELD, outline=self.zone_color, width=1)
        c.create_rectangle(px(8), px(8), w - px(8), h - px(8), outline=self.zone_color, dash=(5, 4), width=1)
        c.create_image(w // 2, h // 2 - px(20), image=self.drop_icon)
        hint = ("Seret file ke sini, atau klik untuk memilih" if self.dnd_ok
                else "Klik untuk memilih file")
        c.create_text(w // 2, h // 2 + px(14), text=hint, fill=FG, font=(FONT, 10, "bold"))
        c.create_text(w // 2, h // 2 + px(32), fill=MUTED, font=(FONT, 8),
                      text=f"Untuk: {self.current_tool().accepts_label}")

    def set_status(self, msg: str, color: str = None):
        self.status.config(text=msg, fg=color or MUTED)

    def _set_text(self, content: str):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.configure(state="disabled")

    # ---------- masukan file ----------
    def _on_enter(self, e):
        self._set_zone(ACCENT)
        return e.action

    def _on_leave(self, e):
        self._set_zone(MUTED)
        return e.action

    def _on_drop(self, e):
        self._set_zone(MUTED)
        self.handle_files(list(self.tk.splitlist(e.data)))
        return e.action

    def pick(self):
        t = self.current_tool()
        top = self.winfo_toplevel()
        top.attributes("-topmost", False)
        try:
            paths = filedialog.askopenfilenames(
                parent=top, title=f"Pilih file: {t.label}",
                filetypes=[("File yang didukung", " ".join(f"*{x}" for x in sorted(t.accepts))),
                           ("Semua file", "*.*")])
        finally:
            top.attributes("-topmost", True)
        if paths:
            self.handle_files(list(paths))

    def handle_files(self, paths):
        t = self.current_tool()
        files = [Path(p) for p in paths if Path(p).is_file()]
        ok = [p for p in files if p.suffix.lower() in t.accepts]
        skipped = len(paths) - len(ok)
        if not ok:
            self.set_status(f"\"{t.label}\" hanya untuk: {t.accepts_label}.", RED)
            return
        pages = self.v_pages.get().strip()
        if "pages" in t.opts and not pages:
            self.set_status("Isi dulu nomor halaman, misalnya 1-3,5", AMBER)
            return
        self.app.convert_files(t, ok, {"ai": bool(self.v_ai.get()), "autosave": bool(self.v_save.get()),
                                       "pages": pages}, skipped)

    # ---------- proses & hasil ----------
    def begin(self, n: int, skipped: int = 0):
        self.skipped = skipped
        self.full_text = ""
        self.results = []
        self.outputs = []
        self._set_text("")
        self._render_actions()
        self.set_status(f"Memproses {n} file…", AMBER)

    @staticmethod
    def _describe(r) -> str:
        if r.error:
            return f"⚠ {r.src.name}: {r.error}"
        parts = []
        if r.files:
            parts.append("→ " + (", ".join(f.name for f in r.files) if len(r.files) <= 3
                                 else f"{len(r.files)} file"))
        if r.note:
            parts.append(r.note)
        return f"✓ {r.src.name}" + (" " + " · ".join(parts) if parts else "")

    def show_results(self, results, took: float):
        self.results = results
        ok = [r for r in results if r.error is None]
        bad = [r for r in results if r.error is not None]
        texts = [r for r in ok if r.text is not None]
        self.outputs = [f for r in ok for f in r.files]
        if texts:
            full = (texts[0].text if len(results) == 1 else
                    "\n\n---\n\n".join(f"# {r.src.name}\n\n{r.text}" for r in texts))
            preview = full
            if bad:
                errs = "\n".join(self._describe(r) for r in bad)
                preview = (preview + "\n\n---\n\n" if preview else "") + errs
        else:
            full = ""
            preview = "\n".join(self._describe(r) for r in results)
        self.full_text = full
        limit = 200_000
        self._set_text(preview if len(preview) <= limit else
                       preview[:limit] + "\n\n… (pratinjau dipotong; Salin/Simpan memakai teks lengkap)")

        parts = [f"✓ {len(ok)} selesai"] if ok else []
        if bad:
            parts.append(f"{len(bad)} gagal")
        if self.skipped:
            parts.append(f"{self.skipped} dilewati (jenis file tidak cocok)")
        parts.append(f"{took:.1f} dtk")
        if self.outputs:
            parts.append("disimpan: " + (self.outputs[0].name if len(self.outputs) == 1
                                         else "hasil ada di samping file asli"))
        self.set_status(" · ".join(parts), GREEN if ok and not bad else (AMBER if ok else RED))
        self._render_actions()

    # ---------- aksi ----------
    def copy(self):
        if not self.full_text:
            self.set_status("Belum ada hasil untuk disalin.", AMBER)
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(self.full_text)
        self.app.root.update()
        self.set_status("Markdown tersalin ke clipboard ✓", GREEN)

    def open_out(self):
        if not self.outputs:
            self.set_status("Belum ada file hasil.", AMBER)
            return
        try:
            cv.open_folder(self.outputs[0])
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal membuka folder")
            self.set_status(f"Gagal membuka folder: {e}", RED)

    def save(self):
        ok = [r for r in self.results if r.error is None and r.text is not None]
        if not ok:
            self.set_status("Belum ada hasil untuk disimpan.", AMBER)
            return
        top = self.winfo_toplevel()
        top.attributes("-topmost", False)
        try:
            if len(ok) == 1:
                r = ok[0]
                target = filedialog.asksaveasfilename(
                    parent=top, title="Simpan Markdown", initialdir=str(r.src.parent),
                    initialfile=r.src.stem + ".md", defaultextension=".md",
                    filetypes=[("Markdown", "*.md"), ("Semua file", "*.*")])
                if target:
                    Path(target).write_text(r.text, encoding="utf-8")
                    self.set_status(f"Tersimpan: {target}", GREEN)
            else:
                folder = filedialog.askdirectory(parent=top, title="Pilih folder tujuan")
                if folder:
                    for r in ok:
                        cv.write_md(r.src, r.text, folder)
                    self.set_status(f"{len(ok)} file .md tersimpan di {folder}", GREEN)
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal menyimpan hasil konversi")
            self.set_status(f"Gagal menyimpan: {e}", RED)
        finally:
            top.attributes("-topmost", True)

    def clear(self):
        self.full_text, self.results, self.outputs, self.skipped = "", [], [], 0
        self._set_text("")
        self._render_actions()
        self.set_status(self._idle(), MUTED)


# ============================== CHAT (kirim file) ==============================
class ChatPanel(tk.Frame):
    """Percakapan dengan Gemini, bisa melampirkan file (gambar, PDF, dokumen, teks).

    Berbeda dari tab Tanya AI: di sini kamu mengetik pertanyaan sendiri dan boleh mengirim
    beberapa file sekaligus. Isi dokumen dibaca lokal lalu dikirim sebagai teks; gambar & PDF
    dikirim apa adanya agar bisa "dilihat" model.
    """

    MAX_FILES = 6
    FILE_CHARS = 24_000          # batas teks per file yang dikirim

    def __init__(self, master, app: "App"):
        super().__init__(master, bg=BG)
        self.app = app
        self.files = []
        self._streaming = False
        self._stream_start = None
        self._t0 = time.monotonic()
        self._phase = ""

        self.text = ScrolledText(self, wrap="word", bg=FIELD, fg=FG, relief="flat",
                                 borderwidth=0, highlightthickness=1, highlightbackground=BORDER,
                                 padx=px(10), pady=px(8), font=(FONT, 10), height=8)
        self.text.pack(fill="both", expand=True, padx=px(10), pady=(px(8), 0))
        self.text.configure(state="disabled")
        self._style()

        frow = tk.Frame(self, bg=BG)
        frow.pack(fill="x", padx=px(10), pady=(px(6), 0))
        self.chips_wrap = tk.Frame(frow, bg=BG)
        self.chips_wrap.pack(side="left", fill="x", expand=True)
        self.files_lbl = tk.Label(self.chips_wrap, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w",
                                  justify="left", wraplength=px(240))
        b_area = ui.Pill(frow, "+ Area", self.capture_area, kind="ghost", size=8, pady=3, padx=8)
        b_area.pack(side="right", padx=(px(4), 0))
        ui.tooltip(b_area, "Pilih area layar dan lampirkan ke chat (tanpa simpan ke disk)")
        b_pick = ui.Pill(frow, "+ File", self.pick, kind="secondary", size=8, pady=3, padx=9)
        b_pick.pack(side="right")
        ui.tooltip(b_pick, "Lampirkan gambar, PDF, Word, Excel, atau teks (atau Ctrl+V gambar)")

        box = tk.Frame(self, bg=BG)
        box.pack(fill="x", padx=px(10), pady=(px(4), 0))
        self.inp = tk.Text(box, height=3, wrap="word", bg=FIELD, fg=FG, insertbackground=FG,
                           relief="flat", highlightthickness=1, highlightbackground=BORDER,
                           highlightcolor=ACCENT, padx=px(8), pady=px(6), font=(FONT, 10))
        self.inp.pack(fill="x")
        self.inp.bind("<Control-Return>", lambda e: (self.send(), "break")[1])
        self.inp.bind("<Control-v>", self._on_paste)
        self.inp.bind("<Control-V>", self._on_paste)
        self.inp.bind("<Return>", self._on_return)

        brow = tk.Frame(self, bg=BG)
        brow.pack(fill="x", padx=px(10), pady=(px(5), px(8)))
        self.btn_send = ui.Pill(brow, "Kirim  ▶", self.send, kind="primary", size=10, pady=7)
        self.btn_send.pack(side="left")
        self.btn_stop = ui.Pill(brow, "Stop", self.app.cancel_chat, kind="secondary", size=9, pady=6)
        b_save = ui.Pill(brow, "Simpan", self.save_transcript, kind="ghost", size=9, pady=6, padx=9)
        b_save.pack(side="left", padx=(px(4), 0))
        ui.tooltip(b_save, "Simpan transkrip percakapan sebagai file Markdown (.md)")
        ui.Pill(brow, "Bersihkan", self.clear, kind="ghost", size=9, pady=6).pack(
            side="left", padx=(px(2), 0))
        self.status = tk.Label(brow, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w",
                               justify="left", wraplength=px(200))
        self.status.pack(side="left", padx=px(8), fill="x", expand=True)
        self.bind("<Configure>", lambda e: self._on_resize(e.width))

        if getattr(app, "dnd", False):
            try:
                from tkinterdnd2 import DND_FILES
                for w in (self, self.text, self.inp):
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:  # noqa: BLE001
                log.exception("Drag & drop chat gagal")
        self._refresh_files()
        self._welcome()
    # ---------- gaya & ukuran ----------
    def _style(self):
        size = int(self.app.cfg["font_size"])
        self.text.tag_configure("me", foreground=ACCENT, font=(FONT, size, "bold"),
                                spacing1=px(6), spacing3=px(2))
        self.text.tag_configure("ai", foreground=FG, font=(FONT, size), spacing3=px(6))
        self.text.tag_configure("sys", foreground=MUTED, font=(FONT, max(8, size - 1)),
                                spacing3=px(6), lmargin1=px(2))
        setup_rich_tags(self.text, size)

    def _on_resize(self, width):
        if self.files_lbl.winfo_exists():
            self.files_lbl.config(wraplength=max(120, width - px(160)))
        if self.status.winfo_exists():
            self.status.config(wraplength=max(100, width - px(260)))

    def _on_return(self, e):
        if e.state & 0x1:            # Shift+Enter = baris baru
            return None
        self.send()
        return "break"

    def _on_paste(self, _e=None):
        """Tempel gambar dari clipboard (jika ada); teks biasa tetap diproses default."""
        try:
            from PIL import ImageGrab
            clip = ImageGrab.grabclipboard()
        except Exception:  # noqa: BLE001
            clip = None
        if isinstance(clip, Image.Image):
            self.add_image(clip, time.strftime("clipboard-%H%M%S.png"))
            return "break"
        if isinstance(clip, list) and clip:
            self.add_files(clip)
            return "break"
        return None

    # ---------- lampiran ----------
    @staticmethod
    def _item_name(item) -> str:
        return item["name"] if isinstance(item, dict) else item.name

    def capture_area(self):
        self.app.capture_area_for_chat()

    def add_image(self, img: Image.Image, name: str):
        if len(self.files) >= self.MAX_FILES:
            self.set_status(f"Maksimal {self.MAX_FILES} lampiran sekali kirim.", AMBER)
            return
        cp = img.copy()
        cp.thumbnail((1600, 1600))
        self.files.append({"name": name, "image": cp.convert("RGB")})
        self._refresh_files()
        self.set_status(f"Gambar {name} siap dikirim.", GREEN)

    def remove_file(self, idx: int):
        if 0 <= idx < len(self.files):
            item = self.files.pop(idx)
            if isinstance(item, dict) and item.get("image"):
                try:
                    item["image"].close()
                except Exception:  # noqa: BLE001
                    pass
            self._refresh_files()

    def _on_drop(self, e):
        try:
            paths = list(self.tk.splitlist(e.data))
        except Exception:  # noqa: BLE001
            paths = [a or b for a, b in re.findall(r"\{([^}]*)\}|(\S+)", e.data)]
        self.add_files(paths)

    def pick(self):
        top = self.winfo_toplevel()
        top.attributes("-topmost", False)
        try:
            paths = filedialog.askopenfilenames(
                parent=top, title="Lampirkan file",
                filetypes=[("Yang didukung", cv.DIALOG_PATTERN), ("Semua file", "*.*")])
        finally:
            top.attributes("-topmost", True)
        self.add_files(paths)

    def add_files(self, paths):
        added, skipped = 0, []
        for p in paths:
            path = Path(p)
            if not path.is_file():
                continue
            if path.suffix.lower() not in cv.SUPPORTED:
                skipped.append(path.name)
                continue
            if any(not isinstance(f, dict) and f == path for f in self.files):
                continue
            if len(self.files) >= self.MAX_FILES:
                self.set_status(f"Maksimal {self.MAX_FILES} lampiran sekali kirim.", AMBER)
                break
            self.files.append(path)
            added += 1
        self._refresh_files()
        if skipped:
            self.set_status("Dilewati (jenis tidak didukung): " + ", ".join(skipped[:3]), AMBER)
        elif added:
            self.set_status(f"{added} file siap. Tulis pertanyaan lalu Kirim.", GREEN)

    def _refresh_files(self):
        for w in self.chips_wrap.winfo_children():
            if w is not self.files_lbl:
                w.destroy()
        if not self.files:
            self.files_lbl.config(text="Seret file, + File, + Area, atau Ctrl+V gambar", fg=MUTED)
            self.files_lbl.pack(side="left", fill="x", expand=True)
            return
        self.files_lbl.pack_forget()
        for idx, item in enumerate(self.files):
            name = self._item_name(item)
            short = name if len(name) <= 16 else name[:13] + "…"
            chip = tk.Frame(self.chips_wrap, bg=BAR, highlightthickness=1, highlightbackground=BORDER)
            chip.pack(side="left", padx=(0, px(4)), pady=px(1))
            tk.Label(chip, text=short, bg=BAR, fg=FG, font=(FONT, 8), padx=px(6), pady=px(2)).pack(side="left")
            xbtn = tk.Label(chip, text="×", bg=BAR, fg=MUTED, font=(FONT, 9, "bold"),
                            padx=px(5), pady=px(1), cursor="hand2")
            xbtn.pack(side="left")
            xbtn.bind("<Enter>", lambda _e, b=xbtn: b.config(fg=RED))
            xbtn.bind("<Leave>", lambda _e, b=xbtn: b.config(fg=MUTED))
            xbtn.bind("<ButtonRelease-1>", lambda _e, i=idx: self.remove_file(i))
            ui.tooltip(chip, name)

    def clear_files(self):
        for item in self.files:
            if isinstance(item, dict) and item.get("image"):
                try:
                    item["image"].close()
                except Exception:  # noqa: BLE001
                    pass
        self.files = []
        self._refresh_files()

    # ---------- percakapan ----------
    def append(self, role: str, content: str):
        self.text.configure(state="normal")
        prefix = {"me": "Kamu: ", "ai": "AI: ", "sys": ""}[role]
        self.text.insert("end", prefix + content + "\n\n", role)
        self.text.configure(state="disabled")
        self.text.see("end")

    def begin(self, question: str, files):
        self._style()
        names = ("  [lampiran: " + ", ".join(self._item_name(p) for p in files) + "]") if files else ""
        self.append("me", question + names)
        self.btn_send.config(state="disabled")
        if not self.btn_stop.winfo_manager():
            self.btn_stop.pack(side="left", padx=(px(6), 0), after=self.btn_send)
        self.set_status("Menjawab…", AMBER)
        # siapkan tempat jawaban yang akan diisi bertahap
        self.text.configure(state="normal")
        self.text.insert("end", "AI: ", "me")
        self._stream_start = self.text.index("end-1c")
        self._streaming = True
        self._t0, self._phase = time.monotonic(), "Menghubungi Gemini…"
        self.text.configure(state="disabled")
        self.text.see("end")
        self._tick()

    def _tick(self):
        """Penghitung waktu berjalan: menunggu lama tidak lagi terasa seperti hang."""
        if not getattr(self, "_streaming", False):
            return
        try:
            self.set_status(f"{self._phase} · {time.monotonic() - self._t0:.1f} dtk", AMBER)
            self.after(200, self._tick)
        except tk.TclError:
            return

    def set_phase(self, phase: str):
        """Fase permintaan (menghubungi / menunggu / menulis) — dikirim worker lewat event."""
        self._phase = phase

    def append_stream(self, piece: str):
        """Tambahkan potongan jawaban AI ke transkrip (dipanggil dari event loop)."""
        if not piece:
            return
        if not getattr(self, "_streaming", False):
            self.begin("", [])
        self.text.configure(state="normal")
        self.text.insert("end", piece, "ai")
        self.text.configure(state="disabled")
        self.text.see("end")

    def show_answer(self, text: str, ok: bool, elapsed: float, usage=None, raw: str = None,
                    cancelled: bool = False):
        self.btn_send.config(state="normal")
        if self.btn_stop.winfo_manager():
            self.btn_stop.pack_forget()
        self.text.configure(state="normal")
        if getattr(self, "_streaming", False) and getattr(self, "_stream_start", None):
            self.text.delete(self._stream_start, "end")   # ganti teks mentah dengan versi rapi
        self._streaming = False
        if ok:
            render_rich(self.text, raw or text or "", base_tag="ai", clear=False)
            self.text.insert("end", "\n", "ai")
        else:
            self.text.insert("end", (text or "") + "\n\n", "sys")
        self.text.configure(state="disabled")
        self.text.see("end")
        if cancelled:
            self.set_status("Dihentikan.", AMBER)
        elif ok:
            n = int((usage or {}).get("total") or 0)
            tok = f" · {ai.fmt_tokens(n)} token" if n else ""
            self.set_status(f"Selesai · {elapsed:.1f} dtk{tok}", GREEN)
        else:
            self.set_status("Gagal", RED)

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self.clear_files()
        self.app.reset_chat()
        self._welcome()
        self.set_status("Percakapan baru.", MUTED)

    def _welcome(self):
        self.text.configure(state="normal")
        self.text.insert("end", "Mode Chat\n", "me")
        self.text.insert("end",
                         "Tanya apa saja dengan lampiran gambar, PDF, Word, PowerPoint, Excel, "
                         "CSV, JSON, atau teks. Gunakan + File, + Area, seret file, atau Ctrl+V gambar.\n"
                         "Enter = kirim · Shift+Enter = baris baru.\n\n", "sys")
        self.text.configure(state="disabled")

    def save_transcript(self):
        content = self.transcript().strip()
        if not content:
            self.set_status("Belum ada percakapan untuk disimpan.", AMBER)
            return
        top = self.winfo_toplevel()
        top.attributes("-topmost", False)
        try:
            target = filedialog.asksaveasfilename(
                parent=top, title="Simpan transkrip chat", defaultextension=".md",
                initialfile=time.strftime("chat-%Y%m%d-%H%M") + ".md",
                filetypes=[("Markdown", "*.md"), ("Semua file", "*.*")])
            if target:
                Path(target).write_text(content + "\n", encoding="utf-8")
                self.set_status(f"Tersimpan: {Path(target).name} ✓", GREEN)
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal menyimpan transkrip chat")
            self.set_status(f"Gagal menyimpan: {e}", RED)
        finally:
            top.attributes("-topmost", True)

    def set_status(self, msg: str, color=None):
        self.status.config(text=msg, fg=color or MUTED)

    def transcript(self) -> str:
        return self.text.get("1.0", "end-1c")

    def send(self):
        if not self.btn_send.cget("state") == "normal":
            return
        text = self.inp.get("1.0", "end").strip()
        if not text and not self.files:
            self.set_status("Tulis pertanyaan atau lampirkan file dulu.", AMBER)
            return
        self.inp.delete("1.0", "end")
        items = list(self.files)
        self.files = []
        self._refresh_files()
        self.app.send_chat(text or "Tolong jelaskan isi lampiran ini.", items)


# ============================== TULIS ULANG ==============================
class MeetingPanel(tk.Frame):
    """Rekam rapat (Google Meet / Zoom): potret layar berkala -> teks -> catatan Markdown.

    Potret hanya dikirim ketika jendela rapat sedang aktif; hasilnya diringkas saat rapat
    selesai. Semua gambar diproses di memori (tidak pernah ditulis ke disk).
    """

    def __init__(self, master, app: "App"):
        super().__init__(master, bg=BG)
        self.app = app
        self._summary = ""
        self._files = []

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=px(10), pady=(px(8), px(2)))
        self.btn = ui.Pill(head, "Mulai rekam", self.app.toggle_meeting, kind="primary",
                           size=11, pady=8)
        self.btn.pack(side="left")
        self.status = tk.Label(head, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w",
                               justify="left", wraplength=px(300))
        self.status.pack(side="left", padx=px(8), fill="x", expand=True)

        self.hint = tk.Label(
            self,
            text=("Selama rapat berjalan, layar dipotret berkala dan AI mengambil teks rapat yang "
                  "terlihat (caption/slide). Saat rapat selesai, semuanya dirangkum menjadi "
                  "catatan Markdown. Gambar tidak disimpan ke disk."),
            bg=BG, fg=MUTED, font=(FONT, 8), anchor="w", justify="left", wraplength=px(420))
        self.hint.pack(fill="x", padx=px(10), pady=(px(2), px(4)))

        self.text = ScrolledText(self, wrap="word", bg=FIELD, fg=FG, relief="flat",
                                 borderwidth=0, highlightthickness=0, padx=px(10), pady=px(8),
                                 font=(FONT, 9), height=8)
        self.text.pack(fill="both", expand=True, padx=px(10))
        self.text.configure(state="disabled")
        setup_rich_tags(self.text, int(app.cfg["font_size"]))

        brow = tk.Frame(self, bg=BG)
        brow.pack(fill="x", padx=px(10), pady=(px(5), px(8)))
        ui.Pill(brow, "Buka folder", self.open_folder, kind="ghost", size=9, pady=6).pack(side="left")
        ui.Pill(brow, "Salin", self.copy_all, kind="ghost", size=9, pady=6).pack(
            side="left", padx=(px(4), 0))
        self.btn_now = ui.Pill(brow, "Rangkum sekarang", self.app.stop_meeting_now,
                               kind="secondary", size=9, pady=6)
        self.btn_now.pack(side="right")
        self.set_status("Siap. Tekan Mulai rekam saat rapat dimulai.", MUTED)
        self._welcome()

    # ---------- tampilan ----------
    def _welcome(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "Catatan rapat\n", "h2")
        self.text.insert("end", "Belum ada rekaman.\n", "ai")
        self.text.configure(state="disabled")

    def set_status(self, msg: str, color=None):
        self.status.config(text=msg, fg=color or MUTED)

    def set_running(self, on: bool):
        try:
            self.btn.config(text="Hentikan" if on else "Mulai rekam",
                            kind="secondary" if on else "primary")
        except tk.TclError:
            pass

    def begin(self):
        self._summary, self._files = "", []
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "Merekam rapat…\n", "h2")
        self.text.configure(state="disabled")
        self.set_running(True)
        self.set_status("Merekam · menunggu teks rapat…", AMBER)

    def append(self, blank: str, added: int):
        """Tampilkan progres: jumlah baris baru + cuplikan terakhir."""
        if not added:
            return
        self.set_status(f"Merekam · {self.app.meeting_line_count()} baris terekam", AMBER)

    def finish(self, ok: bool, text: str, files=None):
        self.set_running(False)
        self._files = list(files or [])
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if ok:
            self._summary = text
            self.text.insert("end", "Catatan rapat\n", "h2")
            render_rich(self.text, text, base_tag="ai", clear=False)
            if self._files:
                self.text.insert("end", "\n\nTersimpan: " + ", ".join(Path(f).name for f in self._files),
                                 "sys")
            self.set_status("Selesai · catatan tersimpan", GREEN)
        else:
            self._summary = ""
            self.text.insert("end", text or "Gagal membuat rangkuman.", "sys")
            self.set_status("Gagal membuat rangkuman", RED)
        self.text.configure(state="disabled")
        self.text.see("end")

    # ---------- aksi ----------
    def copy_all(self):
        body = self._summary or self.text.get("1.0", "end").strip()
        if not body:
            return
        self.clipboard_clear()
        self.clipboard_append(body)
        self.set_status("Disalin ke clipboard.", GREEN)

    def open_folder(self):
        folder = Path(self.app.cfg["meeting_folder"] or meeting.default_folder())
        folder.mkdir(parents=True, exist_ok=True)
        cv.open_folder(folder)


class RewritePanel(tk.Frame):
    """Parafrase / Humanize: tempel teks, pilih gaya, dapatkan versi tulis ulang."""

    def __init__(self, master, app: "App"):
        super().__init__(master, bg=BG)
        self.app = app
        self.result = ""
        c = app.cfg

        top = tk.Frame(self, bg=BG)
        top.pack(fill="x", padx=px(10), pady=(px(8), 0))
        tk.Label(top, text="Mode", bg=BG, fg=MUTED, font=(FONT, 8)).pack(anchor="w", pady=(0, px(2)))
        mode_key = c["rewrite_mode"] if c["rewrite_mode"] in rw.MODES else "parafrase"
        self.v_mode = tk.StringVar(value=rw.MODES[mode_key][0])
        style_key = c["rewrite_style"] if c["rewrite_style"] in rw.STYLES else "standar"
        lang_key = c["rewrite_lang"] if c["rewrite_lang"] in rw.LANGS else "auto"
        self.mode_seg = ui.Segmented(top, [(k, v[0]) for k, v in rw.MODES.items()], mode_key,
                                     command=self._on_mode)
        self.mode_seg.pack(fill="x")

        opts = tk.Frame(self, bg=BG)
        opts.pack(fill="x", padx=px(10), pady=(px(6), 0))
        for col, (label, table, cur_key) in enumerate((("Gaya", rw.STYLES, style_key),
                                                       ("Bahasa hasil", rw.LANGS, lang_key))):
            fr = tk.Frame(opts, bg=BG)
            fr.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else px(6), 0))
            opts.columnconfigure(col, weight=1, uniform="c")
            tk.Label(fr, text=label, bg=BG, fg=MUTED, font=(FONT, 8)).pack(anchor="w")
            sel = ui.Select(fr, [(k, v[0], v[1]) for k, v in table.items()], value=cur_key,
                            command=lambda _v: self._on_opts(), size=9, pady=7)
            sel.pack(fill="x")
            if col == 0:
                self.sel_style = sel
            else:
                self.sel_lang = sel

        self.hint = tk.Label(self, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w", justify="left",
                             wraplength=px(380))
        self.hint.pack(fill="x", padx=px(10), pady=(px(4), 0))
        self.bind("<Configure>", lambda e: self.hint.config(wraplength=max(120, e.width - px(24))))

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=px(10), pady=(px(6), px(2)))
        tk.Label(head, text="Teks asli", bg=BG, fg=FG, font=(FONT, 9, "bold")).pack(side="left")
        self._small(head, "Hapus", self.clear_input)
        self._small(head, "Tempel", self.paste)
        self.inp = ScrolledText(self, wrap="word", bg=FIELD, fg=FG, insertbackground=FG, relief="flat",
                                borderwidth=0, highlightthickness=1, highlightbackground=BAR,
                                highlightcolor=ACCENT, padx=px(8), pady=px(6), font=(FONT, 10),
                                height=7, undo=True)
        self.inp.pack(fill="x", padx=px(10))
        self.inp.bind("<Button-1>", self._focus_input)
        self.inp.bind("<Control-Return>", lambda e: (self.run(), "break")[1])

        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", padx=px(10), pady=px(6))
        self.btn_run = ui.Pill(row, "Tulis ulang  ▶", self.run, kind="primary", size=10, pady=7)
        self.btn_run.pack(side="left")
        self.status = tk.Label(row, bg=BG, fg=MUTED, font=(FONT, 9), anchor="w", justify="left",
                               wraplength=px(250))
        self.status.pack(side="left", padx=px(10), fill="x", expand=True)

        head2 = tk.Frame(self, bg=BG)
        head2.pack(fill="x", padx=px(10), pady=(0, px(2)))
        tk.Label(head2, text="Hasil", bg=BG, fg=FG, font=(FONT, 9, "bold")).pack(side="left")
        self._small(head2, "Jadikan teks asli", self.use_as_input)
        self._small(head2, "Salin", self.copy)
        self.out = ScrolledText(self, wrap="word", bg=FIELD, fg=FG, relief="flat", borderwidth=0,
                                highlightthickness=0, padx=px(8), pady=px(6), font=(FONT, 10), height=5)
        self.out.pack(fill="both", expand=True, padx=px(10), pady=(0, px(8)))
        self.out.configure(state="disabled")
        self._on_opts(save=False)

    # ---------- bantu ----------
    def _small(self, parent, text, cmd):
        ui.Pill(parent, text, cmd, kind="secondary", size=8, pady=3, padx=9).pack(side="right", padx=(px(6), 0))

    def _on_mode(self, key: str):
        self.v_mode.set(rw.MODES[key][0])
        self._on_opts()

    def _focus_input(self, _e=None):
        self.winfo_toplevel().focus_force()
        self.inp.focus_force()

    def _on_opts(self, save: bool = True):
        mode = rw.label_to_key(rw.MODES, self.v_mode.get(), "parafrase")
        self.mode_seg.set(mode)
        self.hint.config(text=rw.MODES[mode][1])
        if save:
            c = self.app.cfg
            c["rewrite_mode"] = mode
            c["rewrite_style"] = self.sel_style.get()
            c["rewrite_lang"] = self.sel_lang.get()
            c.save()

    def set_status(self, msg: str, color: str = None):
        self.status.config(text=msg, fg=color or MUTED)

    def _set_out(self, content: str, color: str = None):
        self.out.configure(state="normal", fg=color or FG)
        self.out.delete("1.0", "end")
        self.out.insert("1.0", content)
        self.out.configure(state="disabled")

    # ---------- masukan ----------
    def prefill_from_clipboard(self):
        """Dipanggil saat panel dibuka lewat hotkey: salin teks dulu, lalu tekan hotkey."""
        if self.inp.get("1.0", "end").strip():
            return
        try:
            clip = (self.app.root.clipboard_get() or "").strip()
        except tk.TclError:
            return
        if clip:
            self.inp.insert("1.0", clip[:rw.MAX_TOTAL_CHARS])
            self.set_status("Teks dari clipboard dimasukkan.", MUTED)

    def paste(self):
        try:
            clip = (self.app.root.clipboard_get() or "").strip()
        except tk.TclError:
            clip = ""
        if not clip:
            self.set_status("Clipboard kosong.", AMBER)
            return
        self.inp.delete("1.0", "end")
        self.inp.insert("1.0", clip[:rw.MAX_TOTAL_CHARS])
        self.set_status(f"{rw.word_count(clip)} kata ditempel.", MUTED)

    def clear_input(self):
        self.inp.delete("1.0", "end")
        self.set_status("", MUTED)

    # ---------- proses ----------
    def run(self):
        text = self.inp.get("1.0", "end").strip()
        if not text:
            self.set_status("Isi atau tempel teks dulu.", AMBER)
            return
        self._on_opts()
        self.app.rewrite_text(text,
                              rw.label_to_key(rw.MODES, self.v_mode.get(), "parafrase"),
                              self.sel_style.get(), self.sel_lang.get())

    def begin(self):
        self.result = ""
        self._set_out("")
        self.btn_run.config(state="disabled")
        self.set_status("Memproses…", AMBER)

    def set_progress(self, i: int, n: int):
        if n > 1:
            self.set_status(f"Memproses bagian {i} dari {n}…", AMBER)

    def show_result(self, text: str, ok: bool, took: float, win: int = 0, wout: int = 0):
        self.btn_run.config(state="normal")
        if ok:
            self.result = text
            self._set_out(text)
            self.set_status(f"✓ {win} kata → {wout} kata · {took:.1f} dtk", GREEN)
        else:
            self.result = ""
            self._set_out(text, RED)
            self.set_status("Gagal", RED)

    # ---------- aksi ----------
    def copy(self):
        if not self.result:
            self.set_status("Belum ada hasil untuk disalin.", AMBER)
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(self.result)
        self.app.root.update()
        self.set_status("Hasil tersalin ke clipboard ✓", GREEN)

    def use_as_input(self):
        if not self.result:
            self.set_status("Belum ada hasil.", AMBER)
            return
        self.inp.delete("1.0", "end")
        self.inp.insert("1.0", self.result)
        self.result = ""
        self._set_out("")
        self.set_status("Hasil dijadikan teks asli. Pilih mode lalu tulis ulang lagi.", MUTED)


# ============================== DIALOG: CHANGELOG & UPDATE ==============================
def setup_note_tags(w, size: int = 10):
    w.tag_configure("ver", foreground=ACCENT, font=(FONT, size + 3, "bold"), spacing1=px(10), spacing3=px(2))
    w.tag_configure("date", foreground=MUTED, font=(FONT, size - 1))
    w.tag_configure("h", foreground=FG, font=(FONT, size, "bold"), spacing1=px(8), spacing3=px(2))
    w.tag_configure("li", lmargin1=px(8), lmargin2=px(22), spacing3=px(2))
    w.tag_configure("p", spacing3=px(3))


def setup_rich_tags(w, size: int = 10):
    """Tag tampilan Markdown ringan (heading, tebal, kode inline, blok kode, butir)."""
    w.tag_configure("rh", foreground=ACCENT, font=(FONT, size + 1, "bold"), spacing1=px(6), spacing3=px(2))
    w.tag_configure("rb", font=(FONT, size, "bold"))
    w.tag_configure("rc", font=("Consolas", max(9, size - 1)), background=BAR, foreground=ACCENT)
    w.tag_configure("rcode", font=("Consolas", max(9, size - 1)), background=BAR, foreground=FG,
                    lmargin1=px(10), lmargin2=px(10), rmargin=px(10), spacing1=px(2), spacing3=px(2))
    w.tag_configure("rli", lmargin1=px(8), lmargin2=px(20), spacing3=px(2))


def _insert_inline(w, text: str, base_tag: str):
    """Sisipkan satu baris dengan sorotan **tebal** dan `kode`."""
    pos = 0
    for m in re.finditer(r"(\*\*[^*]+\*\*|`[^`]+`)", text):
        if m.start() > pos:
            w.insert("end", text[pos:m.start()], base_tag)
        tok = m.group(0)
        if tok.startswith("**"):
            w.insert("end", tok[2:-2], (base_tag, "rb") if base_tag else "rb")
        else:
            w.insert("end", tok[1:-1], "rc")
        pos = m.end()
    if pos < len(text):
        w.insert("end", text[pos:], base_tag)


def render_rich(w, md: str, base_tag: str = "a", clear: bool = True):
    """Render Markdown ringan (heading, blok kode ```...```, butir, **tebal**, `kode`) ke widget Text."""
    if clear:
        w.delete("1.0", "end")
    lines = (md or "").splitlines()
    in_code = False
    for i, raw in enumerate(lines):
        s = raw.rstrip()
        if s.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            w.insert("end", raw + "\n", "rcode")
            continue
        m_h = re.match(r"^\s{0,3}#{1,6}\s+(.*)$", s)
        if m_h:
            _insert_inline(w, m_h.group(1).strip(), "rh")
            w.insert("end", "\n", "rh")
            continue
        m_li = re.match(r"^(\s*)[*-]\s+(.*)$", s)
        if m_li:
            indent = "  " * (len(m_li.group(1)) // 2)
            w.insert("end", f"{indent}• ", (base_tag, "rli") if base_tag else "rli")
            _insert_inline(w, m_li.group(2), base_tag)
            w.insert("end", "\n", (base_tag, "rli") if base_tag else "rli")
            continue
        _insert_inline(w, s, base_tag)
        if i < len(lines) - 1:
            w.insert("end", "\n", base_tag)


def render_notes(w, md: str):
    """Tampilkan Markdown sederhana (judul ###, butir -, **tebal**) ke widget Text."""
    for line in md.splitlines():
        t = line.rstrip()
        if not t.strip():
            continue
        t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
        t = re.sub(r"`([^`]*)`", r"\1", t)
        m = re.match(r"^#{2,6}\s+(.*)$", t)
        if m:
            w.insert("end", m.group(1) + "\n", "h")
        elif re.match(r"^\s*[-*]\s+", t):
            w.insert("end", "•  " + re.sub(r"^\s*[-*]\s+", "", t) + "\n", "li")
        else:
            w.insert("end", t.strip() + "\n", "p")


def _dialog(app: "App", title: str, w_px: int, h_px: int):
    win = tk.Toplevel(app.root)
    win.title(title)
    win.configure(bg=BG)
    win.attributes("-topmost", True)
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    W, H = px(w_px), min(px(h_px), int(sh * 0.85))
    win.geometry(f"{W}x{H}+{(sw - W) // 2}+{max(0, (sh - H) // 3)}")
    apply_window_glass(win, blur=False, border_hex=BORDER)
    return win


def _btn(parent, text, cmd, primary=False):
    return ui.Pill(parent, text, cmd, kind="primary" if primary else "secondary", size=10, pady=8, padx=18)


class ChangelogDialog:
    """Daftar perubahan. Terbuka otomatis hanya saat pertama kali setelah update; selain itu atas permintaan."""

    def __init__(self, app: "App", entries: list, title: str):
        self.app = app
        self.win = w = _dialog(app, "Floating AI — Perubahan", 520, 500)
        w.protocol("WM_DELETE_WINDOW", self.close)
        tk.Label(w, text=title, bg=BG, fg=FG, font=(FONT, 13, "bold"), anchor="w").pack(
            fill="x", padx=px(16), pady=(px(14), px(6)))
        foot = tk.Frame(w, bg=BG)
        foot.pack(side="bottom", fill="x", padx=px(16), pady=px(12))
        _btn(foot, "Tutup", self.close, primary=True).pack(side="right")
        self.text = ScrolledText(w, wrap="word", bg=FIELD, fg=FG, relief="flat", borderwidth=0,
                                 highlightthickness=0, padx=px(12), pady=px(8), font=(FONT, 10))
        self.text.pack(fill="both", expand=True, padx=px(16))
        setup_note_tags(self.text)
        for e in entries:
            self.text.insert("end", f"Versi {e.version}", "ver")
            if e.date:
                self.text.insert("end", f"   {e.date}", "date")
            self.text.insert("end", "\n")
            render_notes(self.text, e.body)
        if not entries:
            self.text.insert("end", "Belum ada catatan perubahan.", "p")
        self.text.configure(state="disabled")

    def close(self):
        self.app.changelog_win = None
        self.win.destroy()


class UpdateDialog:
    """Pembaruan tersedia: catatan rilis, tombol Perbarui sekarang / Nanti / Lewati, dan progres unduhan."""

    def __init__(self, app: "App", info):
        self.app, self.info = app, info
        self.can = updater.can_self_update() and bool(info.exe_url)
        self.win = w = _dialog(app, "Floating AI — Pembaruan", 520, 500)
        w.protocol("WM_DELETE_WINDOW", self.close)
        tk.Label(w, text="Pembaruan tersedia", bg=BG, fg=ACCENT, font=(FONT, 13, "bold"),
                 anchor="w").pack(fill="x", padx=px(16), pady=(px(14), 0))
        tk.Label(w, text=f"Versi {info.tag} siap diunduh (kamu memakai v{__version__}).", bg=BG, fg=FG,
                 font=(FONT, 10), anchor="w").pack(fill="x", padx=px(16), pady=(0, px(6)))

        foot = tk.Frame(w, bg=BG)
        foot.pack(side="bottom", fill="x", padx=px(16), pady=px(12))
        self.btn_main = _btn(foot, "Perbarui sekarang" if self.can else "Buka halaman rilis",
                             self.on_update, primary=True)
        self.btn_main.pack(side="right")
        self.btn_later = _btn(foot, "Nanti", self.close)
        self.btn_later.pack(side="right", padx=px(8))
        self.btn_skip = _btn(foot, "Lewati versi ini", self.on_skip)
        self.btn_skip.pack(side="left")

        self.status = tk.Label(w, text="" if self.can else
                               "Pembaruan otomatis hanya untuk program .exe di Windows. "
                               "Unduh versi baru dari halaman rilis.",
                               bg=BG, fg=MUTED, font=(FONT, 9), anchor="w", justify="left",
                               wraplength=px(480))
        self.status.pack(side="bottom", fill="x", padx=px(16))
        self.pbar = ttk.Progressbar(w, mode="determinate", maximum=100)

        self.text = ScrolledText(w, wrap="word", bg=FIELD, fg=FG, relief="flat", borderwidth=0,
                                 highlightthickness=0, padx=px(12), pady=px(8), font=(FONT, 10))
        self.text.pack(fill="both", expand=True, padx=px(16), pady=(0, px(8)))
        setup_note_tags(self.text)
        if info.notes:
            render_notes(self.text, info.notes)
        else:
            self.text.insert("end", "Rilis ini tidak menyertakan catatan perubahan.", "p")
        self.text.configure(state="disabled")

    def _set_buttons(self, enabled: bool):
        for b in (self.btn_main, self.btn_later, self.btn_skip):
            b.config(state="normal" if enabled else "disabled")

    def begin(self):
        self._set_buttons(False)
        self.status.config(text="Menyiapkan unduhan…", fg=AMBER)

    def on_update(self):
        if not self.can:
            webbrowser.open(self.info.html_url)
            self.close()
            return
        self.begin()
        self.app.start_update(self.info, self)

    def on_skip(self):
        self.app.cfg["skip_version"] = self.info.tag
        self.app.cfg.save()
        self.close()

    def set_progress(self, done: int, total: int):
        if not self.pbar.winfo_ismapped():
            self.pbar.pack(side="bottom", fill="x", padx=px(16), pady=(0, px(4)))
        mb = 1024 * 1024
        if total:
            self.pbar["value"] = done * 100 / total
            self.status.config(text=f"Mengunduh… {done / mb:.1f} / {total / mb:.1f} MB", fg=AMBER)
        else:
            self.status.config(text=f"Mengunduh… {done / mb:.1f} MB", fg=AMBER)

    def installing(self):
        self.pbar["value"] = 100
        self.status.config(text="Memasang dan memulai ulang…", fg=GREEN)

    def fail(self, msg: str):
        self._set_buttons(True)
        self.btn_main.config(text="Coba lagi" if self.can else "Buka halaman rilis")
        self.status.config(text=msg, fg=RED)

    def close(self):
        self.app.update_dialog = None
        self.win.destroy()


class OnboardingDialog:
    """Panduan untuk pengguna baru: kenalan, memasang API key Google AI Studio, cara pakai, selesai."""
    N = 4

    def __init__(self, app: "App"):
        self.app, self.page = app, 0
        self.win = w = _dialog(app, "Panduan Floating AI", 640, 560)
        w.protocol("WM_DELETE_WINDOW", self.finish)
        self.v_key = tk.StringVar(value=app.cfg["api_key"] or "")
        self.v_show = tk.BooleanVar(value=False)
        self.test_lbl = None

        foot = tk.Frame(w, bg=BG)
        foot.pack(side="bottom", fill="x", padx=px(24), pady=px(16))
        self.btn_next = _btn(foot, "Lanjut", self.next, primary=True)
        self.btn_next.pack(side="right")
        self.btn_back = _btn(foot, "Kembali", self.back)
        self.btn_back.pack(side="right", padx=px(8))
        self.btn_skip = ui.Pill(foot, "Lewati", self.finish, kind="ghost", size=10, pady=8, padx=14)
        self.btn_skip.pack(side="left")
        self.dots = tk.Canvas(foot, height=px(12), width=px(self.N * 20), bg=BG, highlightthickness=0)
        self.dots.pack(side="left", expand=True)
        self.body = tk.Frame(w, bg=BG)
        self.body.pack(fill="both", expand=True, padx=px(28), pady=(px(20), px(4)))
        self.show(0)

    # ---------- bantu ----------
    def _h(self, text):
        tk.Label(self.body, text=text, bg=BG, fg=FG, font=(FONT, 16, "bold"), anchor="w").pack(
            fill="x", pady=(0, px(8)))

    def _p(self, text, color=None, size=10, pady=(0, px(8))):
        tk.Label(self.body, text=text, bg=BG, fg=color or FG, font=(FONT, size), anchor="w", justify="left",
                 wraplength=px(580)).pack(fill="x", pady=pady)

    def _card(self, icon_kind, title, desc):
        f = tk.Frame(self.body, bg=BAR)
        f.pack(fill="x", pady=px(4))
        img = icon_photo(icon_kind, ACCENT, px(30))
        lb = tk.Label(f, image=img, bg=BAR)
        lb.image = img
        lb.pack(side="left", padx=px(14), pady=px(10))
        tf = tk.Frame(f, bg=BAR)
        tf.pack(side="left", fill="x", expand=True, pady=px(8), padx=(0, px(10)))
        tk.Label(tf, text=title, bg=BAR, fg=FG, font=(FONT, 10, "bold"), anchor="w").pack(fill="x")
        tk.Label(tf, text=desc, bg=BAR, fg=MUTED, font=(FONT, 9), anchor="w", justify="left",
                 wraplength=px(470)).pack(fill="x")

    # ---------- halaman ----------
    def _page_welcome(self):
        self._h("Selamat datang di Floating AI")
        self._p("Asisten AI berkaca transparan yang melayang di layarmu. Tekan hotkey, dan hasilnya "
                "muncul tanpa berpindah aplikasi.", MUTED)
        self._card("scan", "Tanya AI & Auto Scan", "Scan seluruh layar, pilih area, atau aktifkan Auto "
                   "Scan realtime. Jawaban menyesuaikan aplikasi yang sedang kamu buka.")
        self._card("chat", "Tab Chat & Referensi Lokal", "Diskusi sambil melampirkan file/screenshot, "
                   "atau sambungkan ke folder catatan/PDF lokal milikmu.")
        self._card("convert", "Konversi & Tulis Ulang", "Ubah PDF/Word/gambar secara lokal ala iLovePDF, "
                   "dan parafrase atau humanize tulisan dengan proteksi privasi.")
        self._p("Program berjalan di system tray (ikon dekat jam). Klik ikonnya untuk menampilkan atau "
                "menyembunyikan jendela.", MUTED, 9, pady=(px(10), 0))

    def _page_key(self):
        self._h("Siapkan API key Gemini")
        self._p("Program ini memakai Gemini API milik akun Google-mu sendiri. Ikuti langkah berikut "
                "(sekitar 3 menit):", MUTED, pady=(0, px(4)))
        for t in ("1.  Klik tombol di bawah untuk membuka Google AI Studio, lalu masuk dengan akun Google.",
                  "2.  Pilih \"Create API key\" (Buat kunci API), pilih atau buat project, lalu salin kuncinya.",
                  "3.  Tempel kuncinya di kolom di bawah, lalu klik \"Tes koneksi\"."):
            self._p(t, pady=(0, px(2)))
        ui.Pill(self.body, "Buka Google AI Studio",
                lambda: webbrowser.open("https://aistudio.google.com/apikey"),
                kind="primary", size=10, pady=8, padx=18).pack(anchor="w", pady=(px(8), px(8)))
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x")
        self.e_key = tk.Entry(row, textvariable=self.v_key, show="•", bg=FIELD, fg=FG, insertbackground=FG,
                              relief="flat", font=(FONT, 10), highlightthickness=1,
                              highlightbackground=BORDER, highlightcolor=ACCENT)
        self.e_key.pack(side="left", fill="x", expand=True, ipady=px(6))
        ui.Pill(row, "Tes koneksi", self._test, kind="secondary", size=9, pady=7).pack(side="left", padx=(px(6), 0))
        row2 = tk.Frame(self.body, bg=BG)
        row2.pack(fill="x", pady=(px(4), 0))
        ui.Check(row2, "Tampilkan API key", self.v_show,
                 command=lambda: self.e_key.config(show="" if self.v_show.get() else "•"),
                 size=9, bg=BG, fg=FG).pack(side="left")
        self.test_lbl = tk.Label(row2, text="", bg=BG, fg=MUTED, font=(FONT, 9), anchor="w", justify="left",
                                 wraplength=px(300))
        self.test_lbl.pack(side="left", padx=px(10))
        box = tk.Frame(self.body, bg=BAR)
        box.pack(fill="x", pady=(px(10), 0))
        tk.Frame(box, bg=ACCENT, width=px(4)).pack(side="left", fill="y")
        tf = tk.Frame(box, bg=BAR)
        tf.pack(side="left", fill="x", expand=True, padx=px(12), pady=px(8))
        tk.Label(tf, text="Perlu langganan Gemini Plus / Pro?", bg=BAR, fg=FG, font=(FONT, 9, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(tf, text=API_KEY_NOTE, bg=BAR, fg=MUTED, font=(FONT, 9), anchor="w", justify="left",
                 wraplength=px(530)).pack(fill="x", pady=(px(2), 0))

    def _page_howto(self):
        c = self.app.cfg
        self._h("Cara memakainya")
        self._card("scan", "Tab Tanya AI", "Pilih Mode jawaban (Direct, Jelaskan, atau Terjemah), lalu klik "
                                           "Scan layar atau Scan area. Tanya lanjutan lewat kolom di bawah jawaban.")
        self._card("chat", "Tab Chat", "Tanya apa saja sambil melampirkan file, + Area layar, atau Ctrl+V gambar.")
        self._card("convert", "Tab Konversi & Tulis ulang", "Seret file ke kotak Konversi, atau tempel teks untuk "
                                                            "Parafrase/Humanize dengan sensor data sensitif otomatis.")
        tk.Label(self.body, text="Hotkey (bisa diubah di Pengaturan)", bg=BG, fg=MUTED, font=(FONT, 8),
                 anchor="w").pack(fill="x", pady=(px(10), px(2)))
        grid = tk.Frame(self.body, bg=BG)
        grid.pack(fill="x")
        rows = (("Scan layar", "hotkey_ask"), ("Scan area", "hotkey_area"),
                ("Auto scan", "hotkey_autoscan"), ("Buka chat", "hotkey_chat"),
                ("Buka konversi", "hotkey_convert"), ("Buka tulis ulang", "hotkey_rewrite"),
                ("Tampil / sembunyi", "hotkey_toggle"), ("Ganti mode", "hotkey_mode"))
        for i, (label, key) in enumerate(rows):
            r, col = i % 4, i // 4
            tk.Label(grid, text=label, bg=BG, fg=FG, font=(FONT, 9), anchor="w", width=17).grid(
                row=r, column=col * 2, sticky="w", pady=1)
            tk.Label(grid, text=pretty_hotkey(c[key]), bg=BG, fg=ACCENT, font=(FONT, 9, "bold"),
                     anchor="w", width=13).grid(row=r, column=col * 2 + 1, sticky="w", pady=1)

    def _page_done(self):
        self._h("Siap digunakan!")
        has_key = bool(self.app.cfg.api_key())
        if not has_key:
            self._p("API key belum diisi. Buka Pengaturan (tombol roda gigi di pojok kanan atas jendela) untuk mengisinya sebelum mulai.",
                    AMBER, pady=(0, px(10)))
        for t in ("Ganti tema warna di Pengaturan (tombol roda gigi di pojok kanan atas jendela).",
                  "Panduan ini bisa dibuka lagi lewat tombol ? di jendela atau menu ikon tray.",
                  "Program memeriksa pembaruan otomatis; kamu bisa mematikannya di Pengaturan.",
                  "Jangan bagikan API key-mu ke siapa pun."):
            self._p("•  " + t, pady=(0, px(4)))

    # ---------- navigasi ----------
    def show(self, n: int):
        self.page = n
        for ch in self.body.winfo_children():
            ch.destroy()
        self.test_lbl = None
        (self._page_welcome, self._page_key, self._page_howto, self._page_done)[n]()
        last = n == self.N - 1
        self.btn_next.config(text="Mulai" if last else "Lanjut")
        self.btn_back.config(state="disabled" if n == 0 else "normal")
        self.btn_skip.pack_forget()
        if not last:
            self.btn_skip.pack(side="left", before=self.dots)
        self.dots.delete("all")
        for i in range(self.N):
            x = px(10) + i * px(20)
            self.dots.create_oval(x - px(4), px(2), x + px(4), px(10),
                                  fill=ACCENT if i == n else BORDER, outline="")

    def next(self):
        if self.page == 1:
            self._save_key()
        if self.page == self.N - 1:
            self.finish()
        else:
            self.show(self.page + 1)

    def back(self):
        if self.page > 0:
            self.show(self.page - 1)

    def _save_key(self):
        key = self.v_key.get().strip()
        if key:
            self.app.cfg["api_key"] = key
            self.app.cfg.save()

    def _test(self):
        key = self.v_key.get().strip() or os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            self.set_test(False, "Tempel API key dulu.")
            return
        self.set_test(None, "Menguji…")
        start_connection_test({"api_key": key, "tier": ai.DEFAULT_TIER,
                               "model": self.app.cfg["model"]})

    def set_test(self, ok, msg: str):
        if self.test_lbl is None or not self.test_lbl.winfo_exists():
            return
        self.test_lbl.config(text=msg, fg=AMBER if ok is None else (GREEN if ok else RED))
        if ok:
            self._save_key()

    def finish(self):
        self._save_key()
        self.app.cfg["onboarded"] = True
        self.app.cfg.save()
        self.app.onboarding = None
        self.win.destroy()
        self.app.overlay.show()
        self.app.overlay.show_view("ai")


# ============================== OVERLAY ==============================
class Overlay:
    MIN_W, MIN_H = 380, 420
    DEF_W, DEF_H = 460, 560
    NAV = (("ai", "Tanya", "scan"), ("chat", "Chat", "chat"), ("convert", "Konversi", "convert"),
           ("meeting", "Rapat", "chat"), ("rewrite", "Tulis", "rewrite"))

    def __init__(self, app: "App"):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", float(app.cfg["alpha"]))
        self.win.configure(bg=BORDER)  # garis tepi 1px
        self._drag = (0, 0)
        self._fade_job = self._dots_job = self._hide_job = self._copy_job = None
        self._processing = False
        self.answer = ""
        self.raw_answer = ""
        self.answer_ready = False
        self.view = "ai"
        self._glass_applied = False
        self._build()
        self._place()
        self.no_capture = set_no_capture(self.win)   # True = tidak ikut ter-screenshot
        apply_window_glass(self.win, blur=bool(app.cfg["blur_enabled"]), border_hex=BORDER)
        self.set_text(self.ready_text())
        self.set_status("Siap", MUTED)
        self.update_mode()
        self.update_hints()
        self.refresh_engine()
        self.refresh_privacy()
        self.refresh_kb_toggle()

    # ---------- bangun UI ----------
    def _build(self):
        inner = tk.Frame(self.win, bg=BG)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        # --- header: nama program + badge konteks + tombol bantuan / riwayat / pengaturan / tutup ---
        header = tk.Frame(inner, bg=BAR)
        header.pack(fill="x")
        d = px(9)
        self.dot = tk.Canvas(header, width=d, height=d, bg=BAR, highlightthickness=0)
        self.dot.pack(side="left", padx=(px(12), px(8)))
        self.dot_item = self.dot.create_oval(1, 1, d - 1, d - 1, fill=GREEN, outline="")
        title = tk.Label(header, text="Floating AI", bg=BAR, fg=FG, font=(FONT, 11, "bold"))
        title.pack(side="left", pady=px(7))
        self.ctx_badge = tk.Label(header, text="", bg=BAR, fg=ACCENT, font=(FONT, 8, "bold"))
        for text, ic, cmd, tip in (
            ("", "close", self.hide, "Sembunyikan jendela"),
            ("", "gear", self.app.open_settings, "Pengaturan"),
            ("", "history", self.app.show_history, "Riwayat jawaban & Catat"),
            ("?", None, self.app.show_onboarding, "Panduan penggunaan"),
        ):
            b = ui.Pill(header, text, cmd, kind="ghost", icon_kind=ic, size=11 if text else 10,
                        padx=9, pady=4, radius=8)
            b.pack(side="right", padx=(0, px(3)), pady=px(4))
            ui.tooltip(b, tip)
        for w in (header, title, self.dot, self.ctx_badge):
            w.bind("<Button-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", lambda e: self.persist())

        # --- navigasi: empat tab ---
        navw = tk.Frame(inner, bg=BG)
        navw.pack(fill="x", padx=px(10), pady=(px(8), px(4)))
        self.nav = ui.Segmented(navw, [(k, label) for k, label, _ in self.NAV], "ai", command=self.show_view,
                                icons={k: ic for k, _, ic in self.NAV}, size=10, pady=6)
        self.nav.pack(fill="x")

        # --- footer: status ringkas + lencana privasi + token + grip ---
        foot = tk.Frame(inner, bg=BG)
        foot.pack(side="bottom", fill="x")
        tk.Frame(foot, bg=BORDER, height=1).pack(side="top", fill="x")
        self.status = tk.Label(foot, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w")
        self.status.pack(side="left", padx=(px(10), px(6)), pady=px(4), fill="x", expand=True)
        grip = tk.Label(foot, text="◢", bg=BG, fg=MUTED,
                        cursor="size_nw_se" if sys.platform == "win32" else "bottom_right_corner")
        grip.pack(side="right", padx=(px(2), px(4)))
        grip.bind("<B1-Motion>", self._resize)
        grip.bind("<ButtonRelease-1>", lambda e: self.persist())
        self.token_lbl = tk.Label(foot, bg=BG, fg=MUTED, font=(FONT, 8), anchor="e")
        self.token_lbl.pack(side="right", padx=(0, px(4)))
        ui.tooltip(self.token_lbl, self._token_tooltip)
        self.privacy_lbl = tk.Label(foot, bg=BG, fg=GREEN, font=(FONT, 8, "bold"), anchor="e")
        self.privacy_lbl.pack(side="right", padx=(0, px(6)))
        ui.tooltip(self.privacy_lbl, self._privacy_tooltip)
        self.set_tokens(0, 0)

        self.body = tk.Frame(inner, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.ai_view = tk.Frame(self.body, bg=BG)
        self.chatp = ChatPanel(self.body, self.app)
        self.conv = ConverterPanel(self.body, self.app, icon_photo("drop", MUTED, int(px(26) * 1.4)))
        self.meeting = MeetingPanel(self.body, self.app)
        self.rw = RewritePanel(self.body, self.app)
        self._build_ai(self.ai_view)

        self.show_view("ai")
        self.win.bind("<Enter>", lambda e: self._cancel_autohide())
        self.win.bind("<Leave>", self._on_leave)
        self.win.bind("<Escape>", self._on_escape)

    def _build_ai(self, v):
        pad = px(10)
        # tombol aksi utama
        act = tk.Frame(v, bg=BG)
        act.pack(fill="x", padx=pad, pady=(px(4), 0))
        act.columnconfigure(0, weight=1, uniform="a")
        act.columnconfigure(1, weight=1, uniform="a")
        self.btn_scan = ui.Pill(act, "Scan layar", lambda: self.app.start_ask(), kind="primary",
                                icon_kind="scan", size=11, pady=9)
        self.btn_scan.grid(row=0, column=0, sticky="ew", padx=(0, px(4)))
        self.btn_area = ui.Pill(act, "Scan area", lambda: self.app.start_ask(area=True), kind="secondary",
                                icon_kind="area", size=11, pady=9)
        self.btn_area.grid(row=0, column=1, sticky="ew", padx=(px(4), 0))
        self.hint_scan = tk.Label(act, bg=BG, fg=MUTED, font=(FONT, 8))
        self.hint_scan.grid(row=1, column=0, pady=(px(1), 0))
        self.hint_area = tk.Label(act, bg=BG, fg=MUTED, font=(FONT, 8))
        self.hint_area.grid(row=1, column=1, pady=(px(1), 0))

        # auto scan: pindai layar otomatis (ringkas saat diam, tampilkan panduan hanya saat aktif)
        self.btn_autoscan = ui.Pill(act, "Auto scan", self.app.toggle_autoscan,
                                    kind="secondary", icon_kind="scan", size=9, pady=5)
        self.btn_autoscan.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        self.autoscan_lbl = tk.Label(act, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w", justify="left")

        # pilihan mode: judul + hint dalam satu baris untuk menghemat ruang jawaban
        mrow = tk.Frame(v, bg=BG)
        mrow.pack(fill="x", padx=pad, pady=(px(8), 0))
        mhead = tk.Frame(mrow, bg=BG)
        mhead.pack(fill="x", pady=(0, px(2)))
        tk.Label(mhead, text="Mode", bg=BG, fg=MUTED, font=(FONT, 8, "bold")).pack(side="left")
        self.mode_hint = tk.Label(mhead, bg=BG, fg=MUTED, font=(FONT, 8), anchor="e")
        self.mode_hint.pack(side="right")
        self.mode_seg = ui.Segmented(mrow, [(k, MODES[k][0]) for k in MODES], self.app.cfg["mode"],
                                     command=lambda k: self.app.set_mode(k), size=10, pady=5)
        self.mode_seg.pack(fill="x")

        # toggle cepat referensi lokal (hanya tampil bila fitur tersedia)
        self.v_kb_scan = tk.BooleanVar(value=bool(self.app.cfg["kb_use_on_scan"]))
        self.kb_chk = ui.Check(mrow, "Pakai referensi folder lokal", self.v_kb_scan,
                               command=self._toggle_kb_scan, size=8, fg=MUTED, bg=BG)
        if self.app.kb_ready():
            self.kb_chk.pack(fill="x", pady=(px(4), 0))

        # judul area jawaban + alat kecil
        arow = tk.Frame(v, bg=BG)
        arow.pack(fill="x", padx=pad, pady=(px(7), px(3)))
        tk.Label(arow, text="Jawaban", bg=BG, fg=FG, font=(FONT, 9, "bold")).pack(side="left")
        self.copy_btn = ui.Pill(arow, "Salin", self.copy_answer, kind="secondary", size=8, pady=3, padx=10)
        self.copy_btn.pack(side="right")
        self.extract_btn = ui.Pill(arow, "Ekstrak", self.extract_answer, kind="ghost",
                                   size=8, pady=3, padx=8)
        self.extract_btn.pack(side="right", padx=(0, px(4)))
        ui.tooltip(self.extract_btn, "Salin hanya blok kode atau rumus dari jawaban")
        b_plus = ui.Pill(arow, "A+", lambda: self.change_font(+1), kind="ghost", size=8, pady=3, padx=7)
        b_plus.pack(side="right", padx=(0, px(2)))
        b_minus = ui.Pill(arow, "A−", lambda: self.change_font(-1), kind="ghost", size=8, pady=3, padx=7)
        b_minus.pack(side="right", padx=(0, px(2)))
        ui.tooltip(b_plus, "Perbesar teks jawaban")
        ui.tooltip(b_minus, "Perkecil teks jawaban")
        self.stop_btn = ui.Pill(arow, "Stop", self.app.cancel_ai, kind="secondary", size=8, pady=3, padx=9)
        ui.tooltip(self.stop_btn, "Hentikan jawaban AI sekarang")

        # kolom pertanyaan lanjutan
        inp = tk.Frame(v, bg=BG)
        inp.pack(side="bottom", fill="x", padx=pad, pady=(px(6), px(8)))
        self._ph_text = "Tanya lanjutan…  (Enter untuk kirim)"
        self._ph_on = False
        self.entry = tk.Entry(inp, bg=FIELD, fg=FG, insertbackground=FG, relief="flat", font=(FONT, 10),
                              highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        self.entry.pack(side="left", fill="x", expand=True, ipady=px(6))
        ui.Pill(inp, "Kirim", self._send, kind="primary", size=9, pady=7).pack(side="left", padx=(px(6), 0))
        self.entry.bind("<Return>", lambda e: self._send())
        self.entry.bind("<Button-1>", self._entry_click)
        self.entry.bind("<FocusIn>", self._clear_ph)
        self.entry.bind("<FocusOut>", self._entry_focus_out)
        self._show_ph()

        self.text = ScrolledText(v, wrap="word", bg=FIELD, fg=FG, insertbackground=FG, relief="flat",
                                 borderwidth=0, highlightthickness=1, highlightbackground=BORDER,
                                 padx=px(12), pady=px(10), font=(FONT, int(self.app.cfg["font_size"])))
        self.text.pack(fill="both", expand=True, padx=pad)
        self._apply_text_font()

    def _place(self):
        c = self.app.cfg
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        w = max(px(self.MIN_W), int(c["win_w"] or px(self.DEF_W)))
        h = max(px(self.MIN_H), int(c["win_h"] or px(self.DEF_H)))
        x, y = c["win_x"], c["win_y"]
        if x is None or y is None:
            x, y = sw - w - px(24), px(60)
        x = min(max(0, int(x)), sw - px(80))
        y = min(max(0, int(y)), sh - px(80))
        self.win.geometry(f"{w}x{h}+{x}+{y}")

    # ---------- drag & resize ----------
    def _start_drag(self, e):
        self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _on_drag(self, e):
        self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _resize(self, e):
        w = max(px(self.MIN_W), e.x_root - self.win.winfo_x())
        h = max(px(self.MIN_H), e.y_root - self.win.winfo_y())
        self.win.geometry(f"{w}x{h}")

    def persist(self):
        if not self.is_visible():
            return
        c = self.app.cfg
        c["win_x"], c["win_y"] = self.win.winfo_x(), self.win.winfo_y()
        c["win_w"], c["win_h"] = self.win.winfo_width(), self.win.winfo_height()
        c.save()

    # ---------- teks & status ----------
    def ready_text(self) -> str:
        c = self.app.cfg
        return (f"Siap menjawab.\n\nKlik Scan layar (atau tekan {pretty_hotkey(c['hotkey_ask'])}) untuk "
                f"membaca seluruh layar, atau Scan area ({pretty_hotkey(c['hotkey_area'])}) untuk memilih "
                "bagian tertentu. Hasilnya muncul di sini; kamu bisa bertanya lanjutan lewat kolom di bawah.\n\n"
                f"Auto scan ({pretty_hotkey(c['hotkey_autoscan'])}): pindai layar otomatis setiap kali kamu "
                "berhenti menggulir, sampai kamu menekan Stop.\n\n"
                "Screenshot hanya diproses di memori dan tidak pernah disimpan ke disk, jadi tidak memakan "
                "penyimpanan.")

    def set_text(self, content: str, color: str = None):
        self.text.configure(state="normal", fg=color or FG)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.configure(state="disabled")

    def set_status(self, msg: str, color: str = None):
        color = color or MUTED
        self.status.config(text=msg)
        self.dot.itemconfig(self.dot_item, fill={MUTED: GREEN}.get(color, color))

    def set_tokens(self, session: int, total: int, engine: str = ""):
        """Tampilkan mesin AI aktif + pemakaian token ringkas di footer."""
        self._tok_session, self._tok_total, self._tok_engine = int(session or 0), int(total or 0), engine
        short_eng = engine.replace("Gemini · ", "") if engine else ""
        tok = f"{ai.fmt_tokens(session)} tok" if session > 0 else "0 tok"
        self.token_lbl.config(text=(f"{short_eng} · {tok}" if short_eng else tok))

    def _token_tooltip(self) -> str:
        s = getattr(self, "_tok_session", 0)
        t = getattr(self, "_tok_total", 0)
        eng = getattr(self, "_tok_engine", "") or self.engine_label()
        return (f"{eng}\nSesi ini: {ai.fmt_tokens(s)} token"
                f"\nTotal tersimpan: {ai.fmt_tokens(t)} token\n" + self.quota_text())

    def engine_label(self) -> str:
        """Nama pendek model aktif, mis. 'Gemini · 3.6-flash'."""
        spec = self.app.ai_spec()
        model = spec["model"] or ai.model_for(spec["tier"])
        short = model.split("/")[-1]
        if short.startswith("gemini-"):
            short = short[len("gemini-"):]
        return f"Gemini · {short[:16]}" if short else "Gemini"

    def refresh_engine(self):
        self.set_tokens(self.app.tokens_session, int(self.app.cfg["tokens_used"] or 0),
                        self.engine_label())

    def refresh_privacy(self):
        """Indikator ringkas di footer bila proteksi privasi aktif."""
        try:
            if not self.app.privacy_active():
                self.privacy_lbl.config(text="", fg=MUTED)
                return
            self.privacy_lbl.config(text="Privasi ✓", fg=GREEN)
        except Exception:  # noqa: BLE001
            self.privacy_lbl.config(text="", fg=MUTED)

    def _privacy_tooltip(self) -> str:
        if not self.app.privacy_active():
            return ""
        zones = len(privacy.normalize_zones(self.app.cfg["privacy_mask_zones"])) \
            if self.app.cfg["privacy_mask_enabled"] else 0
        lines = ["Proteksi privasi aktif:"]
        if zones:
            lines.append(f"• {zones} zona terlarang ditutup di memori")
        if self.app.cfg["privacy_redact_text"]:
            lines.append("• Sensor email, token & API key otomatis")
        return "\n".join(lines)

    def refresh_context_badge(self):
        """Tampilkan lencana konteks aktif di header bila Smart Context mendeteksi aplikasi."""
        try:
            ctx = self.app._active_ctx or {}
            if self.app.cfg["smart_context"] and ctx.get("kind", "general") != "general":
                self.ctx_badge.config(text=f"· {ctx.get('label', '')}")
                if not self.ctx_badge.winfo_manager():
                    self.ctx_badge.pack(side="left", padx=(px(6), 0))
            elif self.ctx_badge.winfo_manager():
                self.ctx_badge.pack_forget()
        except Exception:  # noqa: BLE001
            pass

    def ctx_prefix(self) -> str:
        """Awalan status berisi konteks aplikasi aktif (Smart Context)."""
        try:
            if not self.app.cfg["smart_context"]:
                return ""
            ctx = self.app._active_ctx or {}
            if ctx.get("kind", "general") == "general":
                return ""
            return f"Konteks: {ctx.get('label', '')} · "
        except Exception:  # noqa: BLE001
            return ""

    def update_mode(self):
        mode = self.app.cfg["mode"]
        self.mode_seg.set(mode)
        self.mode_hint.config(text=MODE_HINTS.get(mode, ""))

    def _toggle_kb_scan(self):
        """Simpan pilihan cepat 'Pakai referensi lokal' dari tab Tanya."""
        self.app.cfg["kb_use_on_scan"] = bool(self.v_kb_scan.get())
        self.app.cfg.save()
        self.set_status("Referensi lokal " + ("dipakai." if self.v_kb_scan.get() else "dimatikan."),
                        MUTED)

    def refresh_kb_toggle(self):
        """Tampilkan/sembunyikan toggle referensi sesuai ketersediaan indeks."""
        try:
            if self.app.kb_ready():
                if not self.kb_chk.winfo_manager():
                    self.kb_chk.pack(fill="x", pady=(px(4), 0))
            elif self.kb_chk.winfo_manager():
                self.kb_chk.pack_forget()
        except Exception:  # noqa: BLE001
            pass

    def update_hints(self):
        c = self.app.cfg
        self.hint_scan.config(text=pretty_hotkey(c["hotkey_ask"]))
        self.hint_area.config(text=pretty_hotkey(c["hotkey_area"]))
        self._set_autoscan_hint(bool(self.app.autoscan))

    def _set_autoscan_hint(self, active: bool):
        if active:
            how = "gulir atau ubah layar" if self.app.cfg["auto_scan_mode"] != "scroll" else "gulir layar"
            self.autoscan_lbl.config(
                text=f"Auto scan aktif: {how}. Tekan Stop atau Esc untuk berhenti.",
                fg=ACCENT)
            if not self.autoscan_lbl.winfo_manager():
                self.autoscan_lbl.grid(row=3, column=0, columnspan=2, sticky="w", pady=(px(3), 0))
        else:
            if self.autoscan_lbl.winfo_manager():
                self.autoscan_lbl.grid_forget()
            self.btn_autoscan.config(
                text=f"Auto scan · {pretty_hotkey(self.app.cfg['hotkey_autoscan'])}", kind="secondary")

    def apply_config(self):
        self._apply_text_font()
        if self.is_visible():
            self.win.attributes("-alpha", float(self.app.cfg["alpha"]))
        apply_window_glass(self.win, blur=bool(self.app.cfg["blur_enabled"]), border_hex=BORDER)
        self.update_mode()
        self.update_hints()
        self.refresh_engine()
        self.refresh_privacy()
        self.refresh_kb_toggle()
        self.chatp._style()
        if not self.answer_ready and not self._processing and not self.app.autoscan:
            self.set_text(self.ready_text())

    def change_font(self, delta: int):
        c = self.app.cfg
        c["font_size"] = max(8, min(24, int(c["font_size"]) + delta))
        self._apply_text_font()
        c.save()

    # ---------- tampilan: AI / converter / tulis ulang ----------
    def show_view(self, name: str):
        if name != "ai" and getattr(self.app, "autoscan", False):
            self.app.stop_autoscan("Auto scan dihentikan (pindah tab).")
        self.view = name
        self.nav.set(name)
        for v in (self.ai_view, self.chatp, self.conv, self.meeting, self.rw):
            v.pack_forget()
        target = {"ai": (self.ai_view, 520), "chat": (self.chatp, 640),
                  "convert": (self.conv, 560), "meeting": (self.meeting, 600),
                  "rewrite": (self.rw, 620)}[name]
        target[0].pack(fill="both", expand=True)
        if name != "ai":
            self._cancel_autohide()
        if self.is_visible():
            self._ensure_height(px(target[1]))

    def _ensure_height(self, need: int):
        w = self.win
        if w.winfo_height() >= need:
            return
        sh = w.winfo_screenheight()
        y = min(w.winfo_y(), max(0, sh - need - px(48)))
        w.geometry(f"{w.winfo_width()}x{need}+{w.winfo_x()}+{y}")

    def toggle_rewrite(self):
        self.show_view("ai" if self.view == "rewrite" else "rewrite")

    def toggle_convert(self):
        self.show_view("ai" if self.view == "convert" else "convert")

    # ---------- font, kolom lanjutan ----------
    def _apply_text_font(self):
        size = int(self.app.cfg["font_size"])
        self.text.configure(font=(FONT, size))
        self.text.tag_configure("a", foreground=FG)
        self.text.tag_configure("q", foreground=ACCENT, font=(FONT, size, "bold"))
        self.text.tag_configure("err", foreground=RED)
        setup_rich_tags(self.text, size)

    def _show_ph(self):
        self.entry.delete(0, "end")
        self.entry.insert(0, self._ph_text)
        self.entry.config(fg=MUTED)
        self._ph_on = True

    def _clear_ph(self, _e=None):
        if self._ph_on:
            self.entry.delete(0, "end")
            self.entry.config(fg=FG)
            self._ph_on = False

    def _entry_focus_out(self, _e=None):
        if not self._ph_on and not self.entry.get().strip():
            self._show_ph()

    def _entry_click(self, _e):
        self.win.focus_force()
        self.entry.focus_force()
        self._clear_ph()

    def has_typed(self) -> bool:
        return (not self._ph_on) and bool(self.entry.get().strip())

    def _send(self):
        if self._ph_on:
            return
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, "end")
        self.app.send_followup(text)

    def append_text(self, content: str, tag: str = "a"):
        self.text.configure(state="normal")
        self.text.insert("end", content, tag)
        self.text.configure(state="disabled")
        self.text.see("end")

    def begin_followup(self, question: str):
        self._cancel_autohide()
        self._processing = True
        self.append_text(f"\n\n› {question}\n", "q")
        self.set_status("Memproses…", AMBER)

    def append_answer(self, text: str, ok: bool, elapsed: float, usage=None):
        self._processing = False
        if ok:
            self.answer, self.answer_ready = text, True
            self.append_text(text, "a")
            self.set_status(f"Selesai · {elapsed:.1f} dtk" + self._tok(usage), GREEN)
            if self.app.cfg["auto_copy"]:
                self.copy_answer(silent=True)
        else:
            self.append_text(text, "err")
            self.set_status("Gagal", RED)

    @staticmethod
    def _tok(usage) -> str:
        """Potongan status berisi token, mis. ' · 1.2k token'."""
        n = int((usage or {}).get("total") or 0)
        return f" · {ai.fmt_tokens(n)} token" if n else ""

    # ---------- proses & jawaban ----------
    def begin_processing(self):
        self.show_view("ai")
        self._processing = True
        self.answer, self.answer_ready = "", False
        self.set_status("Memproses…", AMBER)
        self._tick(0)

    # ---------- jawaban bertahap (streaming) ----------
    def begin_streaming(self):
        """Siapkan area jawaban untuk diisi bertahap (tanpa animasi titik-titik)."""
        self.show_view("ai")
        self._cancel_autohide()
        if self._dots_job:
            self.win.after_cancel(self._dots_job)
            self._dots_job = None
        self._processing = True
        self.answer, self.raw_answer, self.answer_ready = "", "", False
        self.refresh_context_badge()
        if not self.stop_btn.winfo_manager():
            self.stop_btn.pack(side="right", padx=(0, px(4)))
        self.set_text("")
        self.set_status("Menjawab…", AMBER)

    def append_stream(self, piece: str):
        """Tambahkan potongan jawaban ke area teks (dipanggil dari event loop)."""
        if not piece:
            return
        self.text.configure(state="normal")
        self.text.insert("end", piece, "a")
        self.text.configure(state="disabled")
        self.text.see("end")

    def finish_stream(self, text: str, ok: bool, elapsed: float, usage=None, raw: str = None,
                      cancelled: bool = False):
        """Ganti isi area jawaban dengan teks final berformat rapi."""
        self._processing = False
        if self.stop_btn.winfo_manager():
            self.stop_btn.pack_forget()
        if cancelled:
            cur_text = self.text.get("1.0", "end-1c").strip()
            self.answer = cur_text
            self.raw_answer = cur_text
            self.answer_ready = bool(cur_text)
            self.set_status("Dihentikan.", AMBER)
            return
        if ok:
            self.answer = text
            self.raw_answer = raw or text
            self.answer_ready = True
            self.text.configure(state="normal", fg=FG)
            render_rich(self.text, self.raw_answer, base_tag="a", clear=True)
            self.text.configure(state="disabled")
            self.set_status(self.ctx_prefix() + f"Selesai · {elapsed:.1f} dtk" + self._tok(usage),
                            GREEN)
            if self.app.cfg["auto_copy"]:
                self.copy_answer(silent=True)
            self._arm_autohide()
        else:
            self.answer, self.raw_answer, self.answer_ready = "", "", False
            self.set_text(text, RED)
            self.set_status("Gagal", RED)

    def _tick(self, n: int):
        if not self._processing:
            return
        self.set_text("Memproses layar" + "." * (n % 4), MUTED)
        self._dots_job = self.win.after(350, self._tick, n + 1)

    def show_answer(self, text: str, ok: bool, elapsed: float, usage=None, raw: str = None):
        self.show_view("ai")
        self._processing = False
        if self.stop_btn.winfo_manager():
            self.stop_btn.pack_forget()
        if self._dots_job:
            self.win.after_cancel(self._dots_job)
        if ok:
            self.answer = text
            self.raw_answer = raw or text
            self.answer_ready = True
            self.text.configure(state="normal", fg=FG)
            render_rich(self.text, self.raw_answer, base_tag="a", clear=True)
            self.text.configure(state="disabled")
            self.set_status(self.ctx_prefix() + f"Selesai · {elapsed:.1f} dtk" + self._tok(usage),
                            GREEN)
            if self.app.cfg["auto_copy"]:
                self.copy_answer(silent=True)
            self._arm_autohide()
        else:
            self.answer, self.raw_answer, self.answer_ready = "", "", False
            self.set_text(text, RED)
            self.set_status("Gagal", RED)

    def copy_answer(self, silent: bool = False):
        if not self.answer:
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(self.answer)
        self.app.root.update()
        if not silent:
            self.copy_btn.config(text="✓ Tersalin")
            if self._copy_job:
                self.win.after_cancel(self._copy_job)
            self._copy_job = self.win.after(1200, lambda: self.copy_btn.config(text="Salin"))

    # ---------- ekstrak kode / rumus ----------
    @staticmethod
    def extract_payload(text: str) -> str:
        """Ambil hanya blok kode / baris rumus dari jawaban (tanpa kalimat penjelasan)."""
        if not text:
            return ""
        blocks = re.findall(r"```[a-zA-Z0-9_+-]*\n(.*?)```", text, flags=re.S)
        if blocks:
            return "\n\n".join(b.strip() for b in blocks if b.strip())
        lines = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            if (s.startswith(("=", "$", "def ", "class ", "function ", "import ", "from ",
                              "SELECT", "select", "#", "//"))
                    or ("=" in s and " " not in s.split("=")[0].strip()[-1:])
                    or re.match(r"^[A-Za-z0-9_ ]+\s*=\s*[A-Z][A-Z0-9]+\(.+\)$", s)):
                lines.append(s)
        return "\n".join(lines)

    def extract_answer(self):
        """Salin hanya bagian kode/rumus dari jawaban (satu klik)."""
        src = getattr(self, "raw_answer", "") or self.answer
        if not src:
            self.set_status("Belum ada jawaban.", AMBER)
            return
        payload = self.extract_payload(src)
        if not payload:
            self.set_status("Tidak ada blok kode/rumus pada jawaban ini.", AMBER)
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(payload)
        self.app.root.update()
        self.extract_btn.config(text="✓ Tersalin")
        if self._copy_job:
            self.win.after_cancel(self._copy_job)
        self._copy_job = self.win.after(1200, lambda: self.extract_btn.config(text="Ekstrak"))
        self.set_status("Kode/rumus tersalin ✓", GREEN)

    # ---------- auto scan: pindai saat pengguna menggulir ----------
    def begin_autoscan_session(self):
        """Sesi dimulai: tombol menjadi Stop dan area jawaban direset."""
        self._cancel_autohide()
        if self._dots_job:
            self.win.after_cancel(self._dots_job)
            self._dots_job = None
        self._processing = False
        self.answer, self.answer_ready = "", False
        self.btn_autoscan.config(text="Stop auto scan", kind="primary")
        self._set_autoscan_hint(True)
        self.show_view("ai")
        realtime = self.app.cfg["auto_scan_mode"] != "scroll"
        how = ("Layar dipantau terus-menerus: begitu isinya berubah (soal baru muncul), jawaban langsung "
               "dibuat tanpa perlu menggulir atau menekan apa pun."
               if realtime else
               "Setiap kali kamu berhenti menggulir, layar dipotret dan dijawab otomatis.")
        self.set_text("Auto scan aktif.\n\n" + how + "\n\n"
                      "Tekan Stop (atau Esc) kapan saja untuk mengakhiri.")
        self.set_status("Auto scan aktif", GREEN)

    def begin_autoscan(self, n: int):
        self._cancel_autohide()
        self._processing = True
        if n == 1:
            self.set_text("")
        self.set_status(f"Memindai layar #{n}…", AMBER)

    def append_autoscan(self, n: int, text: str, ok: bool, elapsed: float, usage=None,
                        cached: bool = False):
        self._processing = False
        head = f"— Pindai #{n} · {time.strftime('%H:%M:%S')} —"
        if not ok:
            self.append_text(f"\n\n{head}\n{text}", "err")
            self.set_status(f"Pindai #{n} gagal · menunggu perubahan berikutnya…", RED)
            return
        block = f"{head}\n{text}"
        self.answer = (f"{self.answer}\n\n{block}" if self.answer else block).strip()
        self.answer_ready = True
        self.append_text(("\n\n" if n > 1 else "") + block, "a")
        if cached:
            self.set_status(f"Pindai #{n} · layar sama, jawaban dari cache (0 token)", GREEN)
        else:
            self.set_status(f"Pindai #{n} selesai · {elapsed:.1f} dtk" + self._tok(usage), GREEN)
        if self.app.cfg["auto_copy"]:
            self.copy_answer(silent=True)

    def end_autoscan_session(self, reason: str):
        if self._dots_job:
            self.win.after_cancel(self._dots_job)
            self._dots_job = None
        self._processing = False
        self._set_autoscan_hint(False)
        self.set_status(reason, MUTED)
        if self.answer_ready:
            self._arm_autohide()

    def _on_escape(self, _e=None):
        if self.app.autoscan:
            self.app.stop_autoscan("Auto scan dihentikan.")
            return "break"
        return None

    # ---------- ganti tema: bangun ulang jendela dengan isi yang sama ----------
    def snapshot(self) -> dict:
        self.persist()
        return {"visible": self.is_visible(), "view": self.view, "text": self.text.get("1.0", "end-1c"),
                "answer": self.answer, "ready": self.answer_ready, "status": self.status.cget("text"),
                "rw_in": self.rw.inp.get("1.0", "end-1c"), "rw_out": self.rw.result,
                "chat": self.chatp.transcript(), "chat_in": self.chatp.inp.get("1.0", "end-1c")}

    def restore(self, st: dict):
        if st["ready"] or st["answer"]:
            self.set_text(st["text"])
            self.answer, self.answer_ready = st["answer"], st["ready"]
            self.status.config(text=st["status"])
        if st["rw_in"]:
            self.rw.inp.insert("1.0", st["rw_in"])
        if st["rw_out"]:
            self.rw.result = st["rw_out"]
            self.rw._set_out(st["rw_out"])
        if st.get("chat"):
            self.chatp.text.configure(state="normal")
            self.chatp.text.delete("1.0", "end")
            self.chatp.text.insert("1.0", st["chat"])
            self.chatp.text.configure(state="disabled")
            self.chatp.text.see("end")
        if st.get("chat_in"):
            self.chatp.inp.insert("1.0", st["chat_in"])
        self.show_view(st["view"])
        if st["visible"]:
            self.show()

    def destroy(self):
        for j in (self._fade_job, self._dots_job, self._hide_job, self._copy_job):
            if j:
                try:
                    self.win.after_cancel(j)
                except Exception:  # noqa: BLE001
                    pass
        self.win.destroy()

    # ---------- tampil / sembunyi ----------
    def is_visible(self) -> bool:
        return self.win.state() != "withdrawn"

    def show(self):
        if self.is_visible():
            self.win.lift()
            return
        self._cancel_autohide()
        if self._fade_job:
            self.win.after_cancel(self._fade_job)
        target = float(self.app.cfg["alpha"])
        self.win.attributes("-alpha", 0.2)
        self.win.deiconify()
        self.win.attributes("-topmost", True)
        self.win.lift()
        if not self._glass_applied:
            self._glass_applied = True
            apply_window_glass(self.win, blur=bool(self.app.cfg["blur_enabled"]), border_hex=BORDER)
        self._fade(0.2, target)

    def _fade(self, a: float, target: float):
        a = min(target, a + 0.14)
        self.win.attributes("-alpha", a)
        if a < target:
            self._fade_job = self.win.after(16, self._fade, a, target)

    def hide(self, persist: bool = True):
        if persist:
            self.persist()
        self._cancel_autohide()
        if self._fade_job:
            self.win.after_cancel(self._fade_job)
            self._fade_job = None
        self.win.withdraw()
        self.win.after(2500, self.app.trim_memory)

    def toggle(self):
        self.hide() if self.is_visible() else self.show()

    def toast(self, msg: str, ms: int = 1600):
        self.answer, self.answer_ready = "", False
        self.show_view("ai")
        self.set_text(msg, ACCENT)
        self.show()
        self._hide_job = self.win.after(ms, lambda: self.hide(persist=False))

    # ---------- auto-hide ----------
    def _arm_autohide(self):
        self._cancel_autohide()
        secs = int(self.app.cfg["auto_hide_seconds"] or 0)
        if secs > 0 and self.answer_ready and not self.has_typed() and self.view == "ai":
            self._hide_job = self.win.after(secs * 1000, lambda: self.hide(persist=False))

    def _cancel_autohide(self):
        if self._hide_job:
            self.win.after_cancel(self._hide_job)
            self._hide_job = None

    def _on_leave(self, _e):
        x, y = self.win.winfo_pointerxy()
        wx, wy = self.win.winfo_rootx(), self.win.winfo_rooty()
        inside = wx <= x < wx + self.win.winfo_width() and wy <= y < wy + self.win.winfo_height()
        if not inside:
            self._arm_autohide()


# ============================== RIWAYAT ==============================
class CommandPalette(tk.Toplevel):
    """Kotak perintah (Ctrl+Alt+K): ketik aksi apa pun, Enter untuk menjalankan."""

    W = 560

    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.cmds = commands.build_commands(cv.TOOLS)
        self.hasil = []
        self.sel = 0
        self._rows = []
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BORDER)
        lebar = px(self.W)
        x = max(px(20), (self.winfo_screenwidth() - lebar) // 2)
        y = int(self.winfo_screenheight() * 0.16)
        self.geometry("%dx210+%d+%d" % (lebar, x, y))

        inner = tk.Frame(self, bg=BG)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        self.v = tk.StringVar()
        self.entry = tk.Entry(inner, textvariable=self.v, bg=FIELD, fg=FG, insertbackground=FG,
                              relief="flat", font=(FONT, 12), highlightthickness=0)
        self.entry.pack(fill="x", padx=px(12), pady=(px(12), px(8)))
        self.entry.bind("<KeyRelease>", lambda e: self._refresh())
        self.entry.bind("<Down>", self._on_down)
        self.entry.bind("<Up>", self._on_up)
        self.entry.bind("<Return>", self._on_enter)
        self.bind("<Escape>", lambda e: self.close())

        self.list = tk.Frame(inner, bg=BG)
        self.list.pack(fill="both", expand=True, padx=px(8), pady=(0, px(6)))
        tk.Label(inner, text="Atas/Bawah pilih  -  Enter jalankan  -  Esc tutup",
                 bg=BG, fg=MUTED, font=(FONT, 8), anchor="w").pack(
            fill="x", padx=px(12), pady=(0, px(8)))
        self._refresh()
        self.entry.focus_force()
        self.bind("<FocusOut>", lambda e: self.after(150, self._maybe_close))

    def _on_down(self, _e=None):
        self._move(1)
        return "break"

    def _on_up(self, _e=None):
        self._move(-1)
        return "break"

    def _on_enter(self, _e=None):
        self._run()
        return "break"

    def _maybe_close(self):
        try:
            if self.focus_get() is None:
                self.close()
        except tk.TclError:
            self.close()

    def _move(self, arah):
        if not self.hasil:
            return
        self.sel = (self.sel + arah) % len(self.hasil)
        self._paint()

    def _refresh(self):
        self.hasil = commands.search(self.cmds, self.v.get(), limit=8)
        if len(self.hasil) <= self.sel:
            self.sel = 0
        for w in self.list.winfo_children():
            w.destroy()
        self._rows = []
        if not self.hasil:
            tk.Label(self.list, text="Tidak ada perintah yang cocok.", bg=BG, fg=MUTED,
                     font=(FONT, 9), anchor="w").pack(fill="x", pady=px(6))
            return
        for i, cmd in enumerate(self.hasil):
            row = tk.Frame(self.list, bg=BG, cursor="hand2")
            row.pack(fill="x", pady=1)
            lbl = tk.Label(row, text=cmd.label, bg=BG, fg=FG, font=(FONT, 10), anchor="w")
            lbl.pack(side="left", padx=px(10), pady=px(5))
            if cmd.hint:
                tk.Label(row, text=cmd.hint, bg=BG, fg=MUTED, font=(FONT, 8)).pack(
                    side="right", padx=px(8))
            for w in (row, lbl):
                w.bind("<Button-1>", lambda e, i=i: self._pick(i))
            self._rows.append((row, lbl))
        self._paint()

    def _paint(self):
        for i, (row, lbl) in enumerate(self._rows):
            aktif = (i == self.sel)
            warna = ACCENT if aktif else BG
            row.config(bg=warna)
            lbl.config(bg=warna, fg=ON_ACCENT if aktif else FG)

    def _pick(self, i):
        self.sel = i
        self._run()

    def _run(self):
        if not self.hasil:
            return
        cmd = self.hasil[self.sel]
        self.close()
        self.app.run_command(cmd.key)

    def close(self):
        try:
            self.destroy()
        except tk.TclError:
            pass
        if getattr(self.app, "palette", None) is self:
            self.app.palette = None

class HistoryDialog:
    """Daftar jawaban lama: cari, salin, simpan .md, atau jadikan catatan belajar."""

    def __init__(self, app: "App"):
        self.app = app
        self.entries = []
        self.sel = None
        self.win = tk.Toplevel(app.root)
        w = self.win
        w.title("Riwayat — Floating AI")
        w.configure(bg=BG)
        w.attributes("-topmost", True)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        W, H = min(px(780), sw - px(40)), min(px(580), int(sh * 0.85))
        w.geometry(f"{W}x{H}+{(sw - W) // 2}+{max(0, (sh - H) // 3)}")
        w.minsize(px(540), px(400))
        w.protocol("WM_DELETE_WINDOW", self.close)
        apply_window_glass(w, blur=False, border_hex=BORDER)

        top = tk.Frame(w, bg=BG)
        top.pack(fill="x", padx=px(14), pady=(px(12), px(6)))
        self.v_q = tk.StringVar()
        e = tk.Entry(top, textvariable=self.v_q, bg=FIELD, fg=FG, insertbackground=FG,
                     relief="flat", highlightthickness=1, highlightbackground=BORDER,
                     highlightcolor=ACCENT, font=(FONT, 10))
        e.pack(side="left", fill="x", expand=True, ipady=px(6))
        self.v_q.trace_add("write", lambda *_: self.refresh())
        kinds = [("", "Semua", "Tampilkan seluruh riwayat"),
                 ("scan", "Scan layar", ""),
                 ("area", "Scan area", ""),
                 ("autoscan", "Auto scan", ""),
                 ("chat", "Chat", ""),
                 ("rewrite", "Tulis ulang", ""),
                 ("catat", "Catatan", "")]
        self.sel_kind = ui.Select(top, kinds, value="", command=lambda _v: self.refresh(),
                                  size=9, pady=6)
        self.sel_kind.pack(side="left", padx=(px(8), 0))

        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True, padx=px(14), pady=px(4))
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self.count_lbl = tk.Label(left, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w")
        self.count_lbl.pack(fill="x")
        lf = tk.Frame(left, bg=BORDER)
        lf.pack(fill="both", expand=True, pady=(px(3), 0))
        self.list = tk.Listbox(lf, bg=FIELD, fg=FG, selectbackground=ACCENT,
                               selectforeground=ON_ACCENT, activestyle="none",
                               highlightthickness=0, bd=0, font=(FONT, 9),
                               exportselection=False)
        sb = tk.Scrollbar(lf, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        self.list.bind("<<ListboxSelect>>", lambda _e: self._on_pick())

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(px(10), 0))
        self.meta = tk.Label(right, bg=BG, fg=ACCENT, font=(FONT, 9, "bold"), anchor="w",
                             justify="left", wraplength=px(300))
        self.meta.pack(fill="x")
        self.preview = ScrolledText(right, wrap="word", bg=FIELD, fg=FG, relief="flat",
                                    borderwidth=0, highlightthickness=1,
                                    highlightbackground=BORDER, padx=px(8), pady=px(6),
                                    font=(FONT, 9), width=30)
        self.preview.pack(fill="both", expand=True, pady=(px(4), 0))
        self.preview.tag_configure("hq", foreground=ACCENT, font=(FONT, 9, "bold"))
        setup_rich_tags(self.preview, 9)
        self.preview.configure(state="disabled")

        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=px(14), pady=(px(6), px(12)))
        self.btn_catat = ui.Pill(bar, "Catat (ringkasan)", self.make_notes, kind="primary",
                                 size=9, pady=6)
        self.btn_catat.pack(side="left")
        ui.Pill(bar, "Salin", self.copy, kind="secondary", size=9, pady=6).pack(
            side="left", padx=(px(6), 0))
        ui.Pill(bar, "Simpan .md…", self.save, kind="secondary", size=9, pady=6).pack(
            side="left", padx=(px(6), 0))
        ui.Pill(bar, "Hapus", self.delete_one, kind="ghost", size=9, pady=6).pack(
            side="left", padx=(px(6), 0))
        ui.Pill(bar, "Hapus semua", self.clear_all, kind="ghost", size=9, pady=6).pack(
            side="left", padx=(px(2), 0))
        ui.Pill(bar, "Tutup", self.close, kind="ghost", size=9, pady=6).pack(side="right")
        self.status = tk.Label(bar, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w")
        self.status.pack(side="left", padx=px(10), fill="x", expand=True)

        self.refresh()

    # ---------- daftar ----------
    def refresh(self):
        kind = self.sel_kind.get()
        self.entries = store.search(self.v_q.get(), kind=kind)
        self.list.delete(0, "end")
        for e in self.entries:
            head = f"{e.get('ts', '')[:16]}  ·  {store.label(e.get('kind', ''))}"
            self.list.insert("end", f"{head}  ·  {store.preview(e.get('question', ''), 40)}")
        total, shown = store.count(), len(self.entries)
        filtered = bool(self.v_q.get().strip() or kind)
        self.count_lbl.config(text=(f"{shown} dari {total} entri" if filtered
                                    else f"{total} entri tersimpan"))
        if self.entries:
            self.list.selection_set(0)
            self._on_pick()
        else:
            self.sel = None
            self._set_preview("Belum ada riwayat.\n\nSetiap jawaban (scan, chat, tulis ulang) "
                              "otomatis tersimpan di sini — hanya teksnya, gambar tidak disimpan.")

    def _on_pick(self):
        cur = self.list.curselection()
        if not cur:
            return
        self.sel = self.entries[cur[0]]
        e = self.sel
        self.meta.config(text=f"{store.label(e.get('kind', ''))} · {e.get('ts', '')}"
                              f" · {ai.fmt_tokens(e.get('tokens', 0))} token")
        self._set_preview(e.get("answer", ""), question=e.get("question", ""))

    def _set_preview(self, text: str, question: str = ""):
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        if question:
            self.preview.insert("end", question + "\n\n", "hq")
        render_rich(self.preview, text, base_tag="", clear=False)
        self.preview.configure(state="disabled")

    # ---------- aksi ----------
    def copy(self):
        if not self.sel:
            self.set_status("Pilih salah satu entri dulu.", AMBER)
            return
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(self.sel.get("answer", ""))
        self.app.root.update()
        self.set_status("Jawaban tersalin ✓", GREEN)

    def save(self):
        if not self.sel:
            self.set_status("Pilih salah satu entri dulu.", AMBER)
            return
        self.win.attributes("-topmost", False)
        try:
            target = filedialog.asksaveasfilename(
                parent=self.win, title="Simpan jawaban", defaultextension=".md",
                initialfile=time.strftime("jawaban-%Y%m%d-%H%M") + ".md",
                filetypes=[("Markdown", "*.md"), ("Semua file", "*.*")])
            if target:
                Path(target).write_text(
                    f"# {self.sel.get('question', '')}\n\n{self.sel.get('answer', '')}\n",
                    encoding="utf-8")
                self.set_status(f"Tersimpan: {target}", GREEN)
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal menyimpan riwayat")
            self.set_status(f"Gagal menyimpan: {e}", RED)
        finally:
            self.win.attributes("-topmost", True)

    def make_notes(self):
        if not self.sel:
            self.set_status("Pilih salah satu entri dulu.", AMBER)
            return
        self.btn_catat.config(state="disabled")
        self.set_status("Menyusun catatan…", AMBER)
        self.app.make_notes(self.sel)

    def notes_done(self, ok: bool, msg: str):
        self.btn_catat.config(state="normal")
        self.set_status(msg, GREEN if ok else RED)

    def delete_one(self):
        if not self.sel:
            self.set_status("Pilih salah satu entri dulu.", AMBER)
            return
        if store.delete_entry(self.sel):
            self.refresh()
            self.set_status("Entri dihapus.", MUTED)
        else:
            self.set_status("Entri tidak ditemukan.", AMBER)

    def clear_all(self):
        n = store.count()
        if not n:
            self.set_status("Riwayat sudah kosong.", MUTED)
            return
        self.win.attributes("-topmost", False)
        try:
            yes = messagebox.askyesno(
                "Hapus riwayat", f"Hapus semua {n} entri riwayat?\nTindakan ini tidak bisa "
                                 "dibatalkan.", parent=self.win)
        finally:
            self.win.attributes("-topmost", True)
        if yes:
            store.clear()
            self.refresh()
            self.set_status("Riwayat dihapus.", MUTED)

    def set_status(self, msg: str, color=None):
        self.status.config(text=msg, fg=color or MUTED)

    def close(self):
        self.app.history_win = None
        self.win.destroy()


# ============================== PENGATURAN ==============================
class SettingsWindow:
    TABS = (("ai", "AI & Model"), ("hotkey", "Hotkey"), ("scan", "Scan"),
            ("privasi", "Privasi & Ref"), ("tampilan", "Tampilan"))

    def __init__(self, app: "App"):
        self.app = app
        cfg = app.cfg
        self.win = tk.Toplevel(app.root)
        w = self.win
        w.title("Pengaturan — Floating AI")
        w.configure(bg=BG)
        w.resizable(False, True)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self.close)

        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        W, H = px(600), min(px(580), int(sh * 0.85))
        w.geometry(f"{W}x{H}+{(sw - W) // 2}+{max(0, (sh - H) // 3)}")
        w.minsize(W, min(px(360), H))
        w.maxsize(W, sh)
        apply_window_glass(w, blur=False, border_hex=BORDER)

        # Navigasi kategori di bagian atas
        nav_box = tk.Frame(w, bg=BAR)
        nav_box.pack(fill="x")
        self.tab_nav = ui.Segmented(nav_box, self.TABS, "ai", command=self._show_tab,
                                    size=9, pady=6, bg=BAR)
        self.tab_nav.pack(fill="x", padx=px(14), pady=px(10))
        tk.Frame(w, bg=BORDER, height=1).pack(fill="x")

        # Footer tetap: pesan error + tombol Simpan/Batal selalu terlihat
        footer = tk.Frame(w, bg=BG)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, bg=BORDER, height=1).pack(fill="x")
        self.err = tk.Label(footer, text="", bg=BG, fg=RED, font=(FONT, 9), anchor="w",
                            justify="left", wraplength=px(560))
        self.err.pack(fill="x", padx=px(20), pady=(px(6), 0))
        bf = tk.Frame(footer, bg=BG)
        bf.pack(fill="x", padx=px(20), pady=px(10))
        ui.Pill(bf, "Simpan", self._save, kind="primary", size=10, pady=8, padx=24).pack(side="right")
        ui.Pill(bf, "Batal", self.close, kind="secondary", size=10, pady=8, padx=18).pack(side="right", padx=px(8))

        # Area isi yang bisa di-scroll per tab
        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0, bd=0,
                                yscrollincrement=px(30))
        vbar = tk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.host = tk.Frame(self.canvas, bg=BG, padx=px(20), pady=px(10))
        win_id = self.canvas.create_window((0, 0), window=self.host, anchor="nw")
        self.host.bind("<Configure>",
                       lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(win_id, width=e.width))
        w.bind("<MouseWheel>", self._on_wheel)
        w.bind("<Button-4>", lambda e: self._scroll(-1))
        w.bind("<Button-5>", lambda e: self._scroll(1))

        self.pages = {}
        for k, _lab in self.TABS:
            p = tk.Frame(self.host, bg=BG)
            p.columnconfigure(1, weight=1)
            self.pages[k] = p

        # --- Tab 1: AI & Model ---
        self._use_tab("ai")
        self._section("KONEKSI GEMINI")
        self.v_key = tk.StringVar(value=cfg["api_key"] or "")
        self.e_key = self._entry(self.frm, self.v_key, show="•")
        self._add("API key", self.e_key)
        self.v_show = tk.BooleanVar(value=False)
        self._check("Tampilkan API key", self.v_show,
                    lambda: self.e_key.config(show="" if self.v_show.get() else "•"))

        # Satu model untuk semua fitur: Gemini Flash 3.6. Kolom Model boleh ditimpa manual;
        # kosongkan untuk kembali ke bawaan.
        self.v_model = tk.StringVar(value=cfg["model"] or "")
        self._add("Model", self._entry(self.frm, self.v_model))
        self.tier_lbl = tk.Label(
            self.frm,
            text=(f"Bawaan: {ai.model_for(ai.DEFAULT_TIER)} — dipakai semua fitur (Tanya, Chat, "
                  f"auto scan, Tulis ulang, Konversi) dengan berpikir ringan ({ai.DEFAULT_THINKING}) "
                  "agar jawaban cepat & hemat token. Kosongkan kolom Model untuk kembali ke bawaan."),
            bg=BG, fg=MUTED, font=(FONT, 8), wraplength=px(380), justify="left", anchor="w")
        self._add("", self.tier_lbl)
        self.v_hedge = tk.BooleanVar(value=bool(cfg["ai_hedge"]))
        self._check("Kirim permintaan cadangan bila server lambat (memakai kuota ekstra)",
                    self.v_hedge)
        self.v_quota = tk.IntVar(value=int(cfg["quota_daily"] or 0))
        self._add("Batas permintaan AI / hari (0 = tanpa batas)", self._spin(self.v_quota, 0, 2000))

        tf = tk.Frame(self.frm, bg=BG)
        ui.Pill(tf, "Tes koneksi", self._test, kind="secondary", size=9, pady=5).pack(side="left")
        self.test_lbl = tk.Label(tf, text="", bg=BG, fg=MUTED, font=(FONT, 9),
                                 wraplength=px(280), justify="left")
        self.test_lbl.pack(side="left", padx=px(10))
        self._add("", tf)

        tkf = tk.Frame(self.frm, bg=BG)
        self.token_lbl = tk.Label(tkf, text="", bg=BG, fg=FG, font=(FONT, 9, "bold"))
        self.token_lbl.pack(side="left")
        ui.Pill(tkf, "Reset", self._reset_tokens, kind="ghost", size=8, pady=3, padx=8).pack(
            side="left", padx=(px(8), 0))
        self._add("Token terpakai", tkf)
        self._refresh_token_lbl()

        self.v_mode = tk.StringVar(value=MODES[cfg["mode"]][0])
        seg = ui.Segmented(self.frm, [(k, MODES[k][0]) for k in MODES], cfg["mode"],
                           command=lambda k: self.v_mode.set(MODES[k][0]), size=10, pady=5)
        self._add("Mode bawaan", seg)

        # --- Tab 2: Hotkey ---
        self._use_tab("hotkey")
        self._section("HOTKEY GLOBAL  (klik kolom, lalu tekan kombinasi tombol)")
        self.hk = {}
        for key, label in (("hotkey_ask", "Tanya AI (layar penuh)"),
                           ("hotkey_area", "Tanya area layar"),
                           ("hotkey_chat", "Buka chat (kirim file)"),
                           ("hotkey_convert", "Buka converter file"),
                           ("hotkey_rewrite", "Buka tulis ulang"),
                           ("hotkey_autoscan", "Auto scan"),
                           ("hotkey_toggle", "Tampil / sembunyi"),
                           ("hotkey_mode", "Ganti mode"),
                           ("hotkey_palette", "Command palette (Ctrl+Alt+K)"),
                           ("hotkey_quit", "Keluar")):
            self.hk[key] = HotkeyEntry(self.frm, cfg[key])
            self._add(label, self.hk[key])

        # --- Tab 3: Scan & Konteks ---
        self._use_tab("scan")
        self._section("PINDAI OTOMATIS (AUTO SCAN)")
        self.seg_scan = ui.Segmented(
            self.frm, [("realtime", "Realtime"), ("scroll", "Saat menggulir")],
            cfg["auto_scan_mode"] if cfg["auto_scan_mode"] in ("realtime", "scroll") else "realtime",
            size=9, pady=5)
        self._add("Mode pindai", self.seg_scan)
        self.v_scan_delay = tk.DoubleVar(value=float(cfg["auto_scan_delay"] or 0.5))
        self._add("Jeda sebelum memindai (detik)", self._spin_float(self.v_scan_delay, 0.2, 10.0))
        self.v_scan_max = tk.IntVar(value=int(cfg["auto_scan_max"]))
        self._add("Batas pindai per sesi (0 = tanpa batas)", self._spin(self.v_scan_max, 0, 50))
        tk.Label(self.frm, text="Realtime: memindai otomatis begitu isi layar berubah. Saat menggulir: "
                                "hanya memindai setelah berhenti menggulir. Screenshot tetap di memori.",
                 bg=BG, fg=MUTED, font=(FONT, 8), wraplength=px(520), justify="left").grid(
            row=self.row, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        self.row += 1

        self._section("RAPAT (GOOGLE MEET / ZOOM)")
        self.v_meet_auto = tk.BooleanVar(value=bool(cfg["meeting_auto"]))
        self._check("Mulai merekam otomatis saat jendela rapat terdeteksi", self.v_meet_auto)
        self.v_meet_int = tk.DoubleVar(value=float(cfg["meeting_interval"] or 10.0))
        self._add("Jeda potret layar (detik)", self._spin_float(self.v_meet_int, 3.0, 60.0))
        self.v_meet_kw = tk.StringVar(value=cfg["meeting_keywords"])
        self._add("Kata kunci jendela", self._entry(self.frm, self.v_meet_kw))
        mf = tk.Frame(self.frm, bg=BG)
        self.v_meet_dir = tk.StringVar(value=cfg["meeting_folder"])
        tk.Entry(mf, textvariable=self.v_meet_dir, width=26, bg=FIELD, fg=FG, insertbackground=FG,
                 relief="flat", highlightthickness=1, highlightbackground=BAR,
                 font=(FONT, 9)).pack(side="left")
        ui.Pill(mf, "Pilih…", self._pick_meeting_dir, kind="ghost", size=8, pady=3,
                padx=8).pack(side="left", padx=(px(6), 0))
        self._add("Folder catatan", mf)
        tk.Label(self.frm, text="Catatan rapat disimpan sebagai .md + transkrip .txt. Kosongkan "
                                "folder untuk memakai Documents\\FloatingAI\\Rapat.",
                 bg=BG, fg=MUTED, font=(FONT, 8), wraplength=px(520), justify="left").grid(
            row=self.row, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        self.row += 1

        self._section("KONVERSI OTOMATIS (FOLDER PENGAWAS)")
        self.v_watch = tk.BooleanVar(value=bool(cfg["watch_enabled"]))
        self._check("Pantau folder ini dan konversi berkas baru (tanpa kuota)", self.v_watch)
        wf = tk.Frame(self.frm, bg=BG)
        self.v_watch_dir = tk.StringVar(value=cfg["watch_folder"])
        tk.Entry(wf, textvariable=self.v_watch_dir, width=26, bg=FIELD, fg=FG,
                 insertbackground=FG, relief="flat", highlightthickness=1,
                 highlightbackground=BAR, font=(FONT, 9)).pack(side="left")
        ui.Pill(wf, "Pilih...", self._pick_watch_dir, kind="ghost", size=8, pady=3,
                padx=8).pack(side="left", padx=(px(6), 0))
        self._add("Folder", wf)
        self.watch_sel = ui.Select(self.frm, [(x.key, x.label, "") for x in cv.TOOLS],
                                   cfg["watch_tool"], size=9, pady=5)
        self._add("Ubah ke", self.watch_sel)
        self.v_watch_int = tk.DoubleVar(value=float(cfg["watch_interval"] or 5.0))
        self._add("Periksa tiap (detik)", self._spin_float(self.v_watch_int, 2.0, 120.0))
        tk.Label(self.frm, text="Berkas baru langsung diubah, hasilnya disimpan di samping berkas "
                                "asal. Gambar dilewati agar tidak memakai kuota.",
                 bg=BG, fg=MUTED, font=(FONT, 8), wraplength=px(520), justify="left").grid(
            row=self.row, column=0, columnspan=2, sticky="w", pady=(px(2), px(8)))
        self.row += 1

        self._section("DETEKSI KONTEKS OTOMATIS")
        self.v_capture = tk.BooleanVar(value=bool(cfg["capture_window"]))
        self._check("Tangkap hanya jendela aktif saat Scan layar (lebih akurat)", self.v_capture)
        self.v_ctx = tk.BooleanVar(value=bool(cfg["smart_context"]))
        self._check("Sesuaikan jawaban dengan aplikasi aktif (Smart Context)", self.v_ctx)

        # --- Tab 4: Privasi & Referensi ---
        self._use_tab("privasi")
        self._section("PROTEKSI PRIVASI")
        self.v_redact = tk.BooleanVar(value=bool(cfg["privacy_redact_text"]))
        self._check("Sensor otomatis teks sensitif (email, token, API key) sebelum kirim", self.v_redact)
        self.v_hist_enc = tk.BooleanVar(value=bool(cfg["history_encrypt"]))
        self._check("Enkripsi riwayat jawaban (Windows DPAPI)", self.v_hist_enc)
        self.v_mask = tk.BooleanVar(value=bool(cfg["privacy_mask_enabled"]))
        self._check("Tutup zona terlarang pada screenshot", self.v_mask)
        zrow = tk.Frame(self.frm, bg=BG)
        ui.Pill(zrow, "Pilih zona…", self._pick_zones, kind="secondary",
                size=9, pady=5).pack(side="left")
        ui.Pill(zrow, "Hapus semua", self._clear_zones, kind="ghost",
                size=8, pady=4, padx=8).pack(side="left", padx=(px(6), 0))
        self.zone_lbl = tk.Label(zrow, text="", bg=BG, fg=MUTED, font=(FONT, 8))
        self.zone_lbl.pack(side="left", padx=px(8))
        self._add("Zona masking", zrow)
        self.priv_lbl = tk.Label(self.frm, text="", bg=BG, fg=MUTED, font=(FONT, 8),
                                 wraplength=px(380), justify="left", anchor="w")
        self._add("", self.priv_lbl)
        self._refresh_zone_lbl()

        self._section("REFERENSI LOKAL (BASIS PENGETAHUAN PRIBADI)")
        self.v_kb = tk.BooleanVar(value=bool(cfg["kb_enabled"]))
        self._check("Aktifkan referensi dari folder lokal", self.v_kb)
        self.v_kb_scan = tk.BooleanVar(value=bool(cfg["kb_use_on_scan"]))
        self._check("Pakai referensi juga saat Scan layar", self.v_kb_scan)
        kbrow = tk.Frame(self.frm, bg=BG)
        ui.Pill(kbrow, "Pilih folder…", self._pick_kb_folder, kind="secondary",
                size=9, pady=5).pack(side="left")
        ui.Pill(kbrow, "Perbarui indeks", self._sync_kb, kind="ghost",
                size=9, pady=5).pack(side="left", padx=(px(6), 0))
        self._add("Folder referensi", kbrow)
        self.kb_folder_lbl = tk.Label(self.frm, text="", bg=BG, fg=MUTED, font=(FONT, 8),
                                      wraplength=px(380), justify="left", anchor="w")
        self._add("", self.kb_folder_lbl)
        self.kb_lbl = tk.Label(self.frm, text="", bg=BG, fg=MUTED, font=(FONT, 9),
                               wraplength=px(380), justify="left", anchor="w")
        self._add("Status indeks", self.kb_lbl)
        self._refresh_kb_lbl()

        # --- Tab 5: Tampilan & Aplikasi ---
        self._use_tab("tampilan")
        self._section("TAMPILAN & KACA")
        self.v_theme = tk.StringVar(value=cfg["theme"] if cfg["theme"] in theme.THEMES else theme.DEFAULT)
        sw_row = tk.Frame(self.frm, bg=BG)
        self.swatches = {}
        for i, (key, _name) in enumerate(theme.names()):
            sw_ = ui.ThemeSwatch(sw_row, theme.THEMES[key], selected=(key == self.v_theme.get()),
                                 command=self._pick_theme, bg=BG)
            sw_.grid(row=i // 3, column=i % 3, padx=(0, px(8)), pady=(0, px(8)))
            self.swatches[key] = sw_
        self._add("Tema warna", sw_row)
        self.v_blur = tk.BooleanVar(value=bool(cfg["blur_enabled"]))
        self._check("Efek blur kaca transparan (Windows 10/11)", self.v_blur)
        self.v_alpha = tk.DoubleVar(value=float(cfg["alpha"]))
        sc = tk.Scale(self.frm, from_=0.5, to=1.0, resolution=0.02, orient="horizontal",
                      variable=self.v_alpha, bg=BG, fg=FG, troughcolor=FIELD,
                      highlightthickness=0, length=px(220), bd=0)
        self._add("Transparansi", sc)
        self.v_font = tk.IntVar(value=int(cfg["font_size"]))
        self._add("Ukuran font", self._spin(self.v_font, 8, 24))
        self.v_hide = tk.IntVar(value=int(cfg["auto_hide_seconds"] or 0))
        self._add("Auto-sembunyi (detik, 0 = mati)", self._spin(self.v_hide, 0, 300))

        self._section("PERILAKU & PEMBARUAN")
        self.v_copy = tk.BooleanVar(value=bool(cfg["auto_copy"]))
        self._check("Salin jawaban otomatis ke clipboard", self.v_copy)
        self.v_auto = tk.BooleanVar(value=bool(cfg["autostart"]))
        if sys.platform == "win32":
            self._check("Jalankan otomatis saat Windows start", self.v_auto)
        self.v_upd = tk.BooleanVar(value=bool(cfg["check_updates"]))
        self._check("Cek update otomatis saat program dibuka", self.v_upd)
        self.v_autoupd = tk.BooleanVar(value=bool(cfg["auto_update"]))
        self._check("Pasang update otomatis (program restart sendiri)", self.v_autoupd)
        self.v_hist = tk.BooleanVar(value=bool(cfg["save_history"]))
        self._check("Simpan riwayat jawaban (hanya teks, tanpa gambar)", self.v_hist)
        vf = tk.Frame(self.frm, bg=BG)
        vf.grid(row=self.row, column=0, columnspan=2, sticky="w", pady=(px(10), 0))
        tk.Label(vf, text=f"Floating AI v{__version__}", bg=BG, fg=MUTED, font=(FONT, 8)).pack(side="left")
        for text, cmd in (("Buka panduan", app.show_onboarding),
                          ("Lihat changelog", lambda: app.show_changelog(changelog.load(), "Riwayat perubahan")),
                          ("Cek update sekarang", lambda: app.check_updates(manual=True))):
            ui.Pill(vf, text, cmd, kind="secondary", size=8, pady=3, padx=9).pack(side="left", padx=(px(8), 0))
        self.row += 1

        self._show_tab("ai")
        self._guard_wheel(self.host)

    def _use_tab(self, key: str):
        self.frm = self.pages[key]
        self.row = 0

    def _show_tab(self, key: str):
        self.tab_nav.set(key)
        for p in self.pages.values():
            p.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.canvas.yview_moveto(0.0)

    # ---------- scroll ----------
    def _scroll(self, units: int):
        if self.host.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(units, "units")

    def _on_wheel(self, e):
        step = max(1, abs(e.delta) // 120) if e.delta else 1
        self._scroll(-step if e.delta > 0 else step)

    def _guard_wheel(self, parent):
        """Roda mouse di atas dropdown/spinbox/slider menggulung halaman, bukan mengubah nilainya."""
        for ch in parent.winfo_children():
            if isinstance(ch, (ttk.Combobox, tk.Spinbox, tk.Scale)):
                ch.bind("<MouseWheel>", lambda e: (self._on_wheel(e), "break")[1])
                ch.bind("<Button-4>", lambda e: (self._scroll(-1), "break")[1])
                ch.bind("<Button-5>", lambda e: (self._scroll(1), "break")[1])
            self._guard_wheel(ch)

    # ---------- helper widget ----------
    def _section(self, text):
        tk.Label(self.frm, text=text, bg=BG, fg=ACCENT, font=(FONT, 8, "bold")).grid(
            row=self.row, column=0, columnspan=2, sticky="w", pady=(px(10), px(2)))
        self.row += 1

    def _add(self, label, widget):
        tk.Label(self.frm, text=label, bg=BG, fg=FG, font=(FONT, 10), anchor="w").grid(
            row=self.row, column=0, sticky="w", padx=(0, px(14)), pady=px(4))
        widget.grid(row=self.row, column=1, sticky="w", pady=px(4))
        self.row += 1

    def _entry(self, parent, var, show=""):
        return tk.Entry(parent, textvariable=var, show=show, width=34, bg=FIELD, fg=FG,
                        insertbackground=FG, relief="flat", highlightthickness=1,
                        highlightbackground=BAR, highlightcolor=ACCENT, font=(FONT, 10))

    def _spin(self, var, lo, hi):
        return tk.Spinbox(self.frm, from_=lo, to=hi, textvariable=var, width=6, bg=FIELD,
                          fg=FG, buttonbackground=BAR, relief="flat", insertbackground=FG,
                          highlightthickness=1, highlightbackground=BAR, font=(FONT, 10))

    def _spin_float(self, var, lo, hi):
        """Spinbox desimal (mis. jeda 0.2–10.0 detik)."""
        return tk.Spinbox(self.frm, from_=lo, to=hi, increment=0.1, format="%.1f",
                          textvariable=var, width=6, bg=FIELD, fg=FG, buttonbackground=BAR,
                          relief="flat", insertbackground=FG, highlightthickness=1,
                          highlightbackground=BAR, font=(FONT, 10))

    def _check(self, text, var, cmd=None):
        cb = ui.Check(self.frm, text, var, command=cmd, size=9, bg=BG, fg=FG)
        cb.grid(row=self.row, column=0, columnspan=2, sticky="w", pady=px(3))
        self.row += 1

    # ---------- aksi ----------
    def _pick_meeting_dir(self):
        """Pilih folder penyimpanan catatan rapat."""
        folder = filedialog.askdirectory(
            title="Folder catatan rapat",
            initialdir=self.v_meet_dir.get() or str(meeting.default_folder()))
        if folder:
            self.v_meet_dir.set(folder)

    def _pick_watch_dir(self):
        folder = filedialog.askdirectory(title="Folder yang dipantau",
                                         initialdir=self.v_watch_dir.get() or str(Path.home()))
        if folder:
            self.v_watch_dir.set(folder)

    def _spec_from_ui(self) -> dict:
        """Setelan AI dari isi jendela (dipakai tes koneksi & simpan)."""
        return {"api_key": self.v_key.get().strip(),
                "tier": ai.DEFAULT_TIER,
                "model": self.v_model.get().strip()}

    def _refresh_token_lbl(self):
        self.token_lbl.config(text=f"{ai.fmt_tokens(self.app.cfg['tokens_used'])} token")

    def _reset_tokens(self):
        self.app.cfg["tokens_used"] = 0
        self.app.cfg.save()
        self.app.tokens_session = 0
        self._refresh_token_lbl()
        self.app.overlay.set_tokens(0, 0)

    def _test(self):
        spec = self._spec_from_ui()
        if not spec["api_key"]:
            self.set_test(False, "Isi API key dulu.")
            return
        self.test_lbl.config(text="Menguji…", fg=AMBER)
        start_connection_test(spec)
    # ---------- privasi ----------
    def _refresh_zone_lbl(self):
        if not self.zone_lbl.winfo_exists():
            return
        zones = privacy.normalize_zones(self.app.cfg["privacy_mask_zones"])
        self.zone_lbl.config(text=privacy.zones_summary(zones),
                             fg=GREEN if zones else MUTED)
        aktif = []
        if zones and self.app.cfg["privacy_mask_enabled"]:
            aktif.append("zona ditutup saat screenshot")
        if self.app.cfg["privacy_redact_text"]:
            aktif.append("teks sensitif disensor")
        self.priv_lbl.config(
            text=("Aktif: " + " · ".join(aktif)) if aktif else "Belum ada proteksi aktif.",
            fg=GREEN if aktif else MUTED)

    def _pick_zones(self):
        """Pilih satu zona terlarang baru memakai pemilih area (layar beku)."""
        self.win.attributes("-topmost", False)
        self.win.withdraw()
        self.app.root.update()
        time.sleep(0.15)
        try:
            raw = grab_screen()
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal mengambil layar untuk memilih zona")
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self.set_priv_status(f"Gagal memilih zona: {e}", RED)
            return
        size = raw.size

        def done(box):
            try:
                if box:
                    norm = privacy.pixels_to_norm(box, size[0], size[1])
                    if norm:
                        zones = privacy.normalize_zones(self.app.cfg["privacy_mask_zones"])
                        zones.append(norm)
                        self.app.cfg["privacy_mask_zones"] = zones
                        self.app.cfg.save()
                        self._refresh_zone_lbl()
                        self.app.overlay.refresh_privacy()
                        self.set_priv_status(f"Zona ditambahkan · {len(zones)} aktif.", GREEN)
            finally:
                raw.close()
                self.win.deiconify()
                self.win.attributes("-topmost", True)
                self.win.lift()

        AreaSelector(self.app, raw, done)

    def _clear_zones(self):
        self.app.cfg["privacy_mask_zones"] = []
        self.app.cfg.save()
        self._refresh_zone_lbl()
        self.app.overlay.refresh_privacy()
        self.set_priv_status("Semua zona dihapus.", MUTED)

    def set_priv_status(self, msg: str, color=None):
        if not self.priv_lbl.winfo_exists():
            return
        self.priv_lbl.config(text=msg, fg=color or MUTED)

    # ---------- referensi lokal ----------
    def _refresh_kb_lbl(self):
        if not self.kb_lbl.winfo_exists():
            return
        folder = self.app.cfg["kb_folder"]
        self.kb_folder_lbl.config(text=folder or "Belum dipilih.",
                                  fg=FG if folder else MUTED)
        try:
            st = knowledge.stats(self.app.kb_data())
        except Exception:  # noqa: BLE001
            st = {"files": 0, "chunks": 0}
        self.kb_lbl.config(
            text=f"{st['files']} file · {st['chunks']} bagian terindeks",
            fg=GREEN if st["chunks"] else MUTED)

    def _pick_kb_folder(self):
        self.win.attributes("-topmost", False)
        try:
            folder = filedialog.askdirectory(parent=self.win, title="Pilih folder referensi")
        finally:
            self.win.attributes("-topmost", True)
        if folder:
            self.app.cfg["kb_folder"] = folder
            self.app.cfg["kb_enabled"] = True
            self.v_kb.set(True)
            self.app.cfg.save()
            self._refresh_kb_lbl()
            self.set_kb_progress(0, 0, "mulai mengindeks…")
            self._sync_kb()

    def _sync_kb(self):
        folder = self.app.cfg["kb_folder"]
        if not folder:
            self.kb_lbl.config(text="Pilih folder dulu.", fg=AMBER)
            return
        self.app.sync_knowledge(folder)

    def set_kb_progress(self, done: int, total: int, name: str = ""):
        if not self.kb_lbl.winfo_exists():
            return
        if total:
            self.kb_lbl.config(text=f"Mengindeks {done}/{total} · {name}", fg=AMBER)
        else:
            self.kb_lbl.config(text=name or "Mengindeks…", fg=AMBER)

    def set_kb_ready(self, res, error=None):
        if not self.kb_lbl.winfo_exists():
            return
        if error:
            self.kb_lbl.config(text=f"Gagal: {error}", fg=RED)
            return
        res = res or {}
        self.kb_lbl.config(
            text=f"Selesai · {res.get('files', 0)} file · {res.get('chunks', 0)} bagian"
                 f" (+{res.get('added', 0)} baru, {res.get('updated', 0)} diperbarui,"
                 f" {res.get('removed', 0)} dihapus, {res.get('skipped', 0)} dilewati)",
            fg=GREEN)
        self._refresh_kb_lbl()

    def _pick_theme(self, key: str):
        self.v_theme.set(key)
        for k, sw_ in self.swatches.items():
            sw_.set_selected(k == key)

    def set_test(self, ok: bool, msg: str):
        self.test_lbl.config(text=msg, fg=GREEN if ok else RED)

    def _save(self):
        hk = {k: e.value for k, e in self.hk.items()}
        if len(set(hk.values())) < len(hk):
            self.err.config(text="Hotkey tidak boleh sama satu dengan yang lain.")
            return
        for v in hk.values():
            try:
                keyboard.HotKey.parse(v)
            except Exception:  # noqa: BLE001
                self.err.config(text=f"Hotkey tidak valid: {pretty_hotkey(v)}")
                return
        model = self.v_model.get().strip()
        spec = self._spec_from_ui()
        spec["model"] = model

        cfg = self.app.cfg
        mode_key = next((k for k, v in MODES.items() if v[0] == self.v_mode.get()), "direct")
        cfg["api_key"] = spec["api_key"]
        cfg["tier"] = spec["tier"]
        cfg["model"] = model
        cfg["ai_hedge"] = bool(self.v_hedge.get())
        cfg["mode"] = mode_key
        cfg["alpha"] = round(float(self.v_alpha.get()), 2)
        try:
            cfg["font_size"] = max(8, min(24, int(self.v_font.get())))
            cfg["auto_hide_seconds"] = max(0, int(self.v_hide.get()))
            cfg["auto_scan_delay"] = max(0.2, min(10.0, round(float(self.v_scan_delay.get()), 1)))
            cfg["auto_scan_max"] = max(0, min(50, int(self.v_scan_max.get())))
            cfg["auto_scan_mode"] = self.seg_scan.value
            cfg["meeting_auto"] = bool(self.v_meet_auto.get())
            cfg["meeting_interval"] = max(3.0, min(60.0, round(float(self.v_meet_int.get()), 1)))
            cfg["quota_daily"] = max(0, min(2000, int(self.v_quota.get())))
            cfg["watch_interval"] = max(2.0, min(120.0, round(float(self.v_watch_int.get()), 1)))
        except (tk.TclError, ValueError):
            self.err.config(text="Ukuran font, auto-sembunyi, jeda, dan batas auto scan harus berupa angka.")
            return
        cfg["auto_copy"] = bool(self.v_copy.get())
        cfg["capture_window"] = bool(self.v_capture.get())
        cfg["history_encrypt"] = bool(self.v_hist_enc.get())
        store.set_encrypt(cfg["history_encrypt"])
        cfg["watch_enabled"] = bool(self.v_watch.get())
        cfg["watch_folder"] = self.v_watch_dir.get().strip()
        cfg["watch_tool"] = self.watch_sel.get()
        self.stop_watch()
        if cfg["watch_enabled"]:
            self.start_watch()
        cfg["meeting_keywords"] = (self.v_meet_kw.get().strip()
                                   or meeting.keywords_text(meeting.DEFAULT_KEYWORDS))
        cfg["meeting_folder"] = self.v_meet_dir.get().strip()
        cfg["check_updates"] = bool(self.v_upd.get())
        cfg["auto_update"] = bool(self.v_autoupd.get())
        cfg["save_history"] = bool(self.v_hist.get())
        cfg["privacy_redact_text"] = bool(self.v_redact.get())
        cfg["privacy_mask_enabled"] = bool(self.v_mask.get())
        cfg["smart_context"] = bool(self.v_ctx.get())
        cfg["kb_enabled"] = bool(self.v_kb.get())
        cfg["kb_use_on_scan"] = bool(self.v_kb_scan.get())
        cfg["blur_enabled"] = bool(self.v_blur.get())
        cfg["theme"] = self.v_theme.get()
        cfg.data.update(hk)

        if sys.platform == "win32" and bool(self.v_auto.get()) != bool(cfg["autostart"]):
            try:
                set_autostart(bool(self.v_auto.get()))
                cfg["autostart"] = bool(self.v_auto.get())
            except Exception:  # noqa: BLE001
                log.exception("Gagal mengatur autostart")
        cfg.save()
        self.app.after_settings_change()
        self.close()

    def close(self):
        self.app.settings = None
        self.win.destroy()


# ============================== APLIKASI ==============================
class App:
    def __init__(self):
        global SCALE
        self.cfg = Config()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda *a: log.error("Tk error", exc_info=a)
        SCALE = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        ui.configure(font=FONT, px=px, icon_fn=icon_photo)
        sync_theme(self.cfg["theme"])
        self.dnd = False
        try:
            from tkinterdnd2 import TkinterDnD
            TkinterDnD._require(self.root)
            self.dnd = True
        except Exception:  # noqa: BLE001
            log.exception("Drag & drop tidak tersedia; tombol 'Pilih file' tetap berfungsi")
        self.busy = False
        self.chat = None
        self.autoscan = False           # sesi auto scan sedang berjalan?
        self.autoscan_count = 0         # jumlah pindai pada sesi ini
        self.watcher = None      # pemantau aktif: ScrollWatcher (mode gulir) atau ScreenWatcher (realtime)
        self.tokens_session = 0         # token terpakai sejak program dibuka
        self._overlay_rect = None       # kotak jendela (dinetralkan saat membandingkan frame)
        self._clients = {}              # klien AI dipakai ulang (keep-alive)
        self.answer_cache = {}          # cache jawaban layar identik (hemat kuota)
        self.chat_ai = None             # percakapan tab Chat (riwayat multi-giliran)
        self.chat_ai_key = None         # (tier, model, key) pemilik chat_ai
        self.chat_busy = False
        self._ask_cancel = None
        self._chat_cancel = None
        # Rapat (Meet/Zoom): potret layar berkala -> teks -> rangkuman.
        self.meeting = None
        self.palette = None
        self.meeting_running = False
        self.meeting_busy = False
        self._meeting_after = None
        self._meeting_idle = 0.0

        self.update_dialog = None
        self.onboarding = None
        self.changelog_win = None
        self.history_win = None
        self.update_busy = False
        self._update_sha = None
        self._quota_save_job = None
        # Riwayat: isi (pertanyaan/jawaban) disandikan memakai DPAPI bila tersedia.
        store.set_encrypt(bool(self.cfg["history_encrypt"]))
        if self.cfg["history_encrypt"]:
            try:
                berubah = store.migrate()
                if berubah:
                    log.info("Riwayat: %d entri lama disandikan", berubah)
            except Exception:  # noqa: BLE001
                log.exception("Migrasi enkripsi riwayat gagal")
        self._watch_stop = threading.Event()
        self._watch_thread = None
        self._watch_seen_file = APP_DIR / "watch_seen.json"
        self.conv_busy = False
        self.rw_busy = False
        self.quitting = False
        self.settings = None
        self._style()

        self.overlay = Overlay(self)
        self.hotkeys = Hotkeys()
        self.apply_hotkeys()
        self.tray = self._make_tray()

        self.root.after(80, self.poll)
        self.root.after(6000, self.trim_memory)
        self.root.after(1800, self.maybe_show_whatsnew)
        self.root.after(5000, self._meeting_watch)
        if self.cfg["watch_enabled"]:
            self.start_watch()
        if not self.cfg["onboarded"] and not self.cfg.api_key():
            self.root.after(700, self.show_onboarding)          # pengguna baru: panduan lengkap
        elif not self.cfg.api_key():
            self.root.after(500, self.open_settings)
        else:
            if not self.cfg["onboarded"]:                       # pengguna lama yang sudah punya key
                self.cfg["onboarded"] = True
                self.cfg.save()
            self.root.after(1200, self._startup_notice)
        if self.cfg["check_updates"]:
            self.root.after(4000, lambda: self.check_updates(manual=False))

    def _style(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("TCombobox", fieldbackground=FIELD, background=BAR, foreground=FG,
                     arrowcolor=FG, bordercolor=BAR, lightcolor=BAR, darkcolor=BAR)
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)],
               foreground=[("readonly", FG)], selectbackground=[("readonly", FIELD)],
               selectforeground=[("readonly", FG)])
        st.configure("Horizontal.TProgressbar", troughcolor=FIELD, background=ACCENT,
                     bordercolor=BAR, lightcolor=ACCENT, darkcolor=ACCENT)
        self.root.option_add("*TCombobox*Listbox.background", FIELD)
        self.root.option_add("*TCombobox*Listbox.font", "{%s} 9" % FONT)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", ON_ACCENT)

    # ---------- konteks AI & token ----------
    def ai_spec(self, key=None) -> dict:
        """Ringkasan setelan AI yang diteruskan ke worker (thread lain tidak menyentuh cfg langsung)."""
        c = self.cfg
        return {"api_key": c.api_key() if key is None else key,
                "tier": c["tier"], "model": c["model"],
                "hedge": bool(c["ai_hedge"])}

    def get_client(self, spec: dict, feature: str = "ai"):
        """Klien Gemini per fitur (koneksi keep-alive).

        Dipisah per fitur supaya chat tidak mengantre di belakang auto scan / tanya / tulis
        ulang — dulu satu klien dipakai bersama, sehingga satu permintaan lambat menahan semua.
        """
        key = (feature, spec["tier"], spec["model"],
               spec["api_key"][:12], bool(spec.get("hedge", True)))
        client = self._clients.get(key)
        if client is None:
            client = ai.Client(**spec)
            if len(self._clients) > 8:                 # batasi memori bila setelan sering berganti
                for old in list(self._clients)[:-4]:
                    self._clients.pop(old, None)
            self._clients[key] = client
        return client

    def _cache_answer(self, key, text: str):
        self.answer_cache[key] = text
        while len(self.answer_cache) > 40:              # cache kecil, hanya untuk sesi ini
            self.answer_cache.pop(next(iter(self.answer_cache)), None)

    def add_tokens(self, usage):
        """Tambahkan pemakaian token ke penghitung sesi & total, lalu perbarui tampilan."""
        if not usage:
            return
        n = int(usage.get("total") or 0)
        if n <= 0:
            return
        self.tokens_session += n
        self.cfg["tokens_used"] = int(self.cfg["tokens_used"] or 0) + n
        self._note_quota(int(usage.get("requests") or 1))
        self.overlay.refresh_engine()

    def record(self, kind: str, question: str, answer: str, mode: str = "", tokens: int = 0):
        """Simpan jawaban ke riwayat lokal (bisa dimatikan di Pengaturan)."""
        if not self.cfg["save_history"]:
            return
        try:
            store.add(kind, question, answer, mode, tokens)
        except Exception:  # noqa: BLE001
            log.exception("Gagal menyimpan riwayat")

    # ---------- proteksi privasi ----------
    def _apply_privacy_mask(self, img):
        """Tutup zona terlarang pada screenshot, hanya di memori."""
        if not self.cfg["privacy_mask_enabled"]:
            return img
        zones = privacy.normalize_zones(self.cfg["privacy_mask_zones"])
        if not zones:
            return img
        try:
            return privacy.apply_mask_zones(img, zones, style=self.cfg["privacy_mask_style"])
        except Exception:  # noqa: BLE001
            log.exception("Gagal menutup zona privasi")
            return img

    def redact(self, text: str):
        """Sensor teks sensitif sebelum dikirim. Mengembalikan (teks, mapping)."""
        if not self.cfg["privacy_redact_text"]:
            return text, {}
        try:
            return privacy.redact_text(text)
        except Exception:  # noqa: BLE001
            log.exception("Gagal menyensor teks")
            return text, {}

    def privacy_active(self) -> bool:
        """True bila ada proteksi privasi yang benar-benar aktif."""
        zones = self.cfg["privacy_mask_enabled"] and bool(
            privacy.normalize_zones(self.cfg["privacy_mask_zones"]))
        return bool(zones or self.cfg["privacy_redact_text"])

    # ---------- referensi lokal ----------
    def kb_data(self):
        """Indeks referensi lokal (dimuat malas, tidak memperlambat startup)."""
        if self._kb_cache is None:
            self._kb_cache = knowledge.load()
        return self._kb_cache

    def kb_ready(self) -> bool:
        """True bila referensi lokal aktif dan indeks berisi sesuatu."""
        if not (self.cfg["kb_enabled"] and self.cfg["kb_folder"]):
            return False
        try:
            return not knowledge.is_empty(self.kb_data())
        except Exception:  # noqa: BLE001
            return False

    def kb_context(self, query: str) -> tuple:
        """Cari referensi relevan. Mengembalikan (blok_konteks, daftar_sumber)."""
        if not self.kb_ready() or not (query or "").strip():
            return "", []
        try:
            chunks = knowledge.search(query, data=self.kb_data())
        except Exception:  # noqa: BLE001
            log.exception("Pencarian referensi lokal gagal")
            return "", []
        if not chunks:
            return "", []
        return knowledge.format_context(chunks), knowledge.sources(chunks)

    def sync_knowledge(self, folder: str):
        """Indeks ulang folder referensi di thread daemon (melapor lewat event)."""
        if self.kb_busy:
            return
        self.kb_busy = True
        threading.Thread(target=self._kb_worker, daemon=True, args=(folder,)).start()

    def _kb_worker(self, folder: str):
        try:
            res = knowledge.sync_folder(
                folder, progress=lambda d, t, n: post(("kb_progress", d, t, n)))
            self._kb_cache = None
            post(("kb_ready", res, None))
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal mengindeks folder referensi")
            post(("kb_ready", None, str(e)))

    def _refresh_overlay_rect(self):
        """Simpan kotak jendela (koordinat layar) agar pemantau realtime mengabaikan area itu."""
        try:
            w = self.overlay.win
            if not self.overlay.is_visible():
                self._overlay_rect = None
                return
            x, y = w.winfo_rootx(), w.winfo_rooty()
            self._overlay_rect = (x, y, x + w.winfo_width(), y + w.winfo_height())
        except Exception:  # noqa: BLE001
            self._overlay_rect = None

    # ---------- hotkey ----------
    def _hotkey_mapping(self, source) -> dict:
        def put(*ev):
            return lambda: post(ev)
        return {
            source["hotkey_ask"]: put("ask"),
            source["hotkey_area"]: put("ask_area"),
            source["hotkey_chat"]: put("open_chat"),
            source["hotkey_convert"]: put("open_convert"),
            source["hotkey_rewrite"]: put("open_rewrite"),
            source["hotkey_autoscan"]: put("autoscan_toggle"),
            source["hotkey_toggle"]: put("toggle"),
            source["hotkey_mode"]: put("cycle_mode"),
            source["hotkey_palette"]: put("open_palette"),
            source["hotkey_quit"]: put("quit"),
        }

    def apply_hotkeys(self):
        try:
            mapping = self._hotkey_mapping(self.cfg)
            if len(mapping) < len(HOTKEY_KEYS):
                raise ValueError("hotkey ganda")
            self.hotkeys.apply(mapping)
        except Exception:  # noqa: BLE001
            log.exception("Hotkey tidak valid, kembali ke default")
            for k in HOTKEY_KEYS:
                self.cfg[k] = DEFAULTS[k]
            self.cfg.save()
            self.hotkeys.apply(self._hotkey_mapping(self.cfg))

    # ---------- tray ----------
    def _make_tray(self):
        def put(*ev):
            return lambda: post(ev)

        def mode_item(k, name):
            return pystray.MenuItem(name, put("set_mode", k),
                                    checked=lambda item: self.cfg["mode"] == k, radio=True)

        menu = pystray.Menu(
            pystray.MenuItem("Tanya sekarang (layar penuh)", put("ask")),
            pystray.MenuItem("Tanya area layar", put("ask_area")),
            pystray.MenuItem("Auto scan (pindai saat menggulir)", put("autoscan_toggle"),
                             checked=lambda item: bool(self.autoscan)),
            pystray.MenuItem("Chat (kirim file)…", put("open_chat")),
            pystray.MenuItem("Rekam rapat (Meet/Zoom)", put("meeting_toggle"),
                             checked=lambda item: bool(self.meeting_running)),
            pystray.MenuItem("Perintah cepat (Ctrl+Alt+K)", put("open_palette")),
            pystray.MenuItem("Riwayat jawaban…", put("history")),
            pystray.MenuItem("Converter file…", put("open_convert")),
            pystray.MenuItem("Tulis ulang (parafrase / humanize)…", put("open_rewrite")),
            pystray.MenuItem("Tampilkan / sembunyikan", put("toggle"), default=True),
            pystray.MenuItem("Mode", pystray.Menu(*[mode_item(k, v[0]) for k, v in MODES.items()])),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Pengaturan…", put("settings")),
            pystray.MenuItem("Cek update…", put("check_update")),
            pystray.MenuItem("Apa yang baru…", put("show_changelog")),
            pystray.MenuItem("Panduan penggunaan…", put("show_onboarding")),
            pystray.MenuItem("Mulai bersama Windows", put("autostart"),
                             checked=lambda item: bool(self.cfg["autostart"]),
                             visible=sys.platform == "win32"),
            pystray.MenuItem("Keluar", put("quit")),
        )
        icon = pystray.Icon(APP_NAME, make_icon_image(64), f"Floating AI v{__version__}", menu)
        try:
            icon.run_detached()
        except Exception:  # noqa: BLE001
            log.exception("Tray gagal dijalankan")
        return icon

    def _notify(self, msg: str):
        try:
            self.tray.notify(msg, "Floating AI")
        except Exception:  # noqa: BLE001
            pass

    def _startup_notice(self):
        self._notify(f"Berjalan di system tray. Tekan "
                     f"{pretty_hotkey(self.cfg['hotkey_ask'])} untuk bertanya.")

    def check_updates(self, manual: bool = False):
        if "USERNAME" in GITHUB_REPO:
            if manual:
                self._notify("Alamat repo GitHub belum diatur (GITHUB_REPO di floating_ai.py).")
            return

        def run():
            try:
                post(("update_result", updater.fetch_latest(GITHUB_REPO, __version__), manual))
            except Exception:  # noqa: BLE001
                log.exception("Cek update gagal")
                post(("update_result", "error", manual))
        threading.Thread(target=run, daemon=True).start()

    def on_update_result(self, res, manual: bool):
        if res == "error":
            if manual:
                self._notify("Gagal memeriksa update. Periksa koneksi internet; "
                             "atau repo masih private / belum ada rilis.")
        elif res:
            if not manual and res.tag == self.cfg["skip_version"]:
                return
            busy = self.busy or self.conv_busy or self.rw_busy
            self.show_update_dialog(res)
            if (not manual and self.cfg["auto_update"] and updater.can_self_update()
                    and res.exe_url and not busy and self.update_dialog is not None):
                self.update_dialog.begin()
                self.start_update(res, self.update_dialog)
        elif manual:
            self._notify(f"Kamu sudah memakai versi terbaru (v{__version__}).")

    def show_update_dialog(self, info):
        if self.update_dialog is not None:
            try:
                self.update_dialog.win.lift()
                return
            except tk.TclError:
                self.update_dialog = None
        self.update_dialog = UpdateDialog(self, info)

    def start_update(self, info, dialog):
        if self.update_busy:
            return
        exe = updater.current_exe()
        problem = None
        if not (updater.can_self_update() and info.exe_url):
            problem = "Pembaruan otomatis tidak tersedia di sini. Unduh dari halaman rilis."
        elif not updater.dir_writable(exe.parent):
            problem = ("Folder program tidak bisa ditulis. Pindahkan FloatingAI.exe ke folder biasa "
                       "(misalnya Documents) atau unduh manual dari halaman rilis.")
        if problem:
            dialog.fail(problem) if dialog else self._notify(problem)
            return
        self.update_busy = True
        threading.Thread(target=self._update_worker, args=(info, exe), daemon=True).start()

    def _update_worker(self, info, exe):
        dest = exe.with_name(exe.stem + ".new")
        try:
            sha = updater.resolve_sha256(info)
            self._update_sha = sha
            updater.download(info.exe_url, dest, sha,
                             progress=lambda d, t: post(("update_progress", d, t)),
                             expected_size=info.exe_size)
            post(("update_ready", str(dest)))
        except updater.UpdateError as e:
            post(("update_failed", str(e)))
        except Exception as e:  # noqa: BLE001
            log.exception("Pembaruan gagal diunduh")
            post(("update_failed", f"Gagal mengunduh pembaruan: {e}"))

    def install_update(self, new_path):
        exe = updater.current_exe()
        if self.update_dialog is not None:
            self.update_dialog.installing()
            self.root.update_idletasks()
        try:
            updater.apply_update(Path(new_path), exe,
                                 expected_sha256=getattr(self, "_update_sha", None))
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal memasang pembaruan")
            self.update_busy = False
            msg = f"Gagal memasang pembaruan: {e}"
            self.update_dialog.fail(msg) if self.update_dialog is not None else self._notify(msg)
            return
        try:
            updater.relaunch(exe)
        except Exception:  # noqa: BLE001
            log.exception("Gagal menjalankan versi baru")
            self._notify("Versi baru sudah terpasang. Buka Floating AI lagi dari file-nya.")
        self.quit()

    def show_changelog(self, entries, title: str):
        if self.changelog_win is not None:
            try:
                self.changelog_win.close()
            except tk.TclError:
                self.changelog_win = None
        self.changelog_win = ChangelogDialog(self, entries, title)

    # ---------- riwayat & catatan ----------
    def show_history(self):
        if self.history_win is not None:
            try:
                self.history_win.win.lift()
                return
            except tk.TclError:
                self.history_win = None
        self.history_win = HistoryDialog(self)

    def make_notes(self, entry: dict):
        """Susun catatan belajar rapi dari satu entri riwayat, lalu simpan ke file .md."""
        key = self.cfg.api_key()
        if not key:
            post(("notes_result", False, "API key belum diisi.", None))
            return
        threading.Thread(target=self._notes_worker, daemon=True,
                         args=(entry, self.ai_spec())).start()

    def _notes_worker(self, entry: dict, spec):
        t0 = time.time()
        try:
            client = self.get_client(spec, "notes")
            prompt = (CATAT_PROMPT + "\n\nMATERI:\n\"\"\"\n"
                      f"{entry.get('answer', '')[:12000]}\n\"\"\"")
            resp = client.models.generate_content(model=client.model, contents=prompt)
            notes = (resp.text or "").strip()
            if not notes:
                raise ValueError("Gemini tidak mengembalikan catatan. Coba lagi.")
            folder = Path.home() / "Documents" / "FloatingAI"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / time.strftime("catatan-%Y%m%d-%H%M%S.md")
            head = f"# Catatan {time.strftime('%d %B %Y %H:%M')}\n\n"
            src = entry.get("question", "")
            path.write_text(head + (f"> Sumber: {src}\n\n" if src else "") + notes + "\n",
                            encoding="utf-8")
            post(("notes_result", True, f"Catatan tersimpan: {path.name} ({time.time() - t0:.1f} dtk)",
                  resp.usage))
            if self.cfg["save_history"]:
                store.add("catat", src or "Catatan", notes, mode=self.cfg["tier"],
                          tokens=(resp.usage or {}).get("total", 0))
        except ValueError as e:
            post(("notes_result", False, str(e), None))
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal membuat catatan")
            post(("notes_result", False, friendly_error(e), None))

    def apply_theme(self, key: str):
        """Ganti tema langsung: bangun ulang jendela utama dengan warna baru dan isi yang sama."""
        if key == theme.cur.key:
            return
        if self.autoscan:
            self.stop_autoscan("Auto scan dihentikan (tema diganti).")
        sync_theme(key)
        self._style()
        old = self.overlay
        state = old.snapshot()
        self.overlay = Overlay(self)
        old.destroy()
        self.overlay.restore(state)
        try:
            self.tray.icon = make_icon_image(64)
        except Exception:  # noqa: BLE001
            log.exception("Ikon tray gagal diperbarui")

    def show_onboarding(self):
        if self.onboarding is not None:
            try:
                self.onboarding.win.lift()
                return
            except tk.TclError:
                self.onboarding = None
        self.onboarding = OnboardingDialog(self)

    def maybe_show_whatsnew(self):
        """Tampilkan perubahan otomatis hanya sekali, saat pertama kali program berjalan setelah update."""
        last, cur = self.cfg["last_seen_version"], __version__
        if last == cur:
            return
        self.cfg["last_seen_version"] = cur
        self.cfg.save()
        entries = changelog.load()
        if last and updater.parse_version(last) < updater.parse_version(cur):
            shown = changelog.entries_since(entries, last, cur)
        elif not last and self.cfg.existed:        # pengguna lama dari versi yang belum mencatat versi
            e = changelog.entry_for(entries, cur)
            shown = [e] if e else []
        else:                                      # instalasi baru: tidak perlu "apa yang baru"
            shown = []
        if shown:
            self.show_changelog(shown, f"Baru di versi {cur}")

    # ---------- loop event ----------
    def poll(self):
        """Ambil kejadian dari thread lain. Rapat saat ada aktivitas, jarang saat benar-benar diam."""
        if self.autoscan:
            self._refresh_overlay_rect()
        try:
            while True:
                self.handle(events.get_nowait())
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001
            log.exception("Error saat memproses event")
        if not self.quitting:
            active = self.busy or self.conv_busy or self.rw_busy or self.overlay.is_visible()
            self.root.after(60 if active else 250, self.poll)

    def handle(self, ev: tuple):
        kind = ev[0]
        if kind == "ask":
            self.start_ask()
        elif kind == "ask_area":
            self.start_ask(area=True)
        elif kind == "autoscan_toggle":
            self.toggle_autoscan()
        elif kind == "autoscan_trigger":
            self._autoscan_capture(ev[1] if len(ev) > 1 else None)
        elif kind == "autoscan_answer":
            self.busy = False
            if self.watcher is not None:
                self.watcher.pause(False)
            self.add_tokens(ev[5] if len(ev) > 5 else None)
            self.overlay.append_autoscan(ev[1], ev[2], ev[3], ev[4], ev[5] if len(ev) > 5 else None)
            if self.autoscan:
                self.overlay.show()
            else:
                trim_memory()
        elif kind == "open_chat":
            self.open_chat()
        elif kind == "chat_delta":
            if self.overlay.view != "chat":
                self.overlay.show_view("chat")
            self.overlay.chatp.append_stream(ev[1])
        elif kind == "chat_phase":
            self.overlay.chatp.set_phase(ev[1])
        elif kind == "open_palette":
            self.open_palette()
        elif kind == "meeting_toggle":
            self.toggle_meeting()
        elif kind == "meeting_line":
            baru = self.meeting.add(ev[1]) if self.meeting else 0
            self.add_tokens(ev[2] if len(ev) > 2 else None)
            self.overlay.meeting.append(ev[1], baru)   # perbarui panel tanpa merebut layar
        elif kind == "meeting_error":
            self.overlay.meeting.set_status(ev[1], RED)
        elif kind == "watch_note":
            if self.overlay.is_visible():
                self.overlay.conv.set_status(ev[1], MUTED)
            else:
                self._notify(ev[1])
        elif kind == "meeting_done":
            self.overlay.meeting.finish(bool(ev[1]), ev[2],
                                        ev[3] if len(ev) > 3 else None)
            if not self.overlay.is_visible():
                self._notify("Catatan rapat tersimpan." if ev[1] else str(ev[2])[:200])
        elif kind == "followup_delta":
            self.overlay.append_stream(ev[1])
        elif kind == "chat_answer":
            self.chat_busy = False
            self._chat_cancel = None
            usage = ev[4] if len(ev) > 4 else None
            cancelled = ev[6] if len(ev) > 6 else False
            raw = ev[7] if len(ev) > 7 else None
            self.add_tokens(usage)
            self.overlay.chatp.show_answer(ev[1], ev[2], ev[3], usage, raw=raw, cancelled=cancelled)
            self.overlay.show()
            self.overlay.show_view("chat")
            if ev[2] and not cancelled:
                self.record("chat", ev[5] if len(ev) > 5 else "", ev[1],
                            mode=self.cfg["tier"], tokens=(usage or {}).get("total", 0))
        elif kind == "privacy_note":
            if self.overlay.is_visible():
                self.overlay.set_status(ev[1], AMBER)
            else:
                self._notify(ev[1])
        elif kind == "kb_progress":
            if self.settings is not None:
                self.settings.set_kb_progress(ev[1], ev[2], ev[3])
        elif kind == "kb_ready":
            self.kb_busy = False
            if self.settings is not None:
                self.settings.set_kb_ready(ev[1], ev[2])
            if ev[2]:
                self._notify(f"Indeks referensi gagal: {ev[2]}")
            elif ev[1]:
                self._notify(f"Referensi siap: {ev[1]['files']} file · {ev[1]['chunks']} bagian")
        elif kind == "history":
            self.show_history()
        elif kind == "notes_result":
            if self.history_win is not None:
                self.history_win.notes_done(ev[1], ev[2])
            else:
                self._notify(ev[2])
            self.add_tokens(ev[3] if len(ev) > 3 else None)
        elif kind == "open_convert":
            self.open_converter()
        elif kind == "open_rewrite":
            self.open_rewrite()
        elif kind == "toggle":
            self.overlay.toggle()
        elif kind == "cycle_mode":
            self.cycle_mode()
        elif kind == "set_mode":
            self.set_mode(ev[1])
        elif kind == "settings":
            self.open_settings()
        elif kind == "autostart":
            self.toggle_autostart()
        elif kind == "answer_delta":
            self.overlay.append_stream(ev[1])
        elif kind == "answer":
            self.busy = False
            self._ask_cancel = None
            if len(ev) > 4:
                self.chat = ev[4]
            usage = ev[5] if len(ev) > 5 else None
            cancelled = ev[6] if len(ev) > 6 else False
            raw = ev[7] if len(ev) > 7 else None
            self.add_tokens(usage)
            self.overlay.finish_stream(ev[1], ev[2], ev[3], usage, raw=raw, cancelled=cancelled)
            self.overlay.show()
            if ev[2] and not cancelled:
                kind_ = getattr(self, "_ask_kind", "scan")
                label = ("Scan area" if kind_ == "area" else "Scan layar")
                self.record(kind_, f"{label} · {MODES[self.cfg['mode']][0]}", ev[1],
                            mode=self.cfg["tier"], tokens=(usage or {}).get("total", 0))
        elif kind == "followup_answer":
            self.busy = False
            usage = ev[4] if len(ev) > 4 else None
            self.add_tokens(usage)
            self.overlay.append_answer(ev[1], ev[2], ev[3], usage)
            self.overlay.show()
        elif kind == "rewrite_progress":
            self.overlay.rw.set_progress(ev[1], ev[2])
        elif kind == "rewrite_result":
            self.rw_busy = False
            usage = ev[6] if len(ev) > 6 else None
            self.add_tokens(usage)
            self.overlay.rw.show_result(*ev[1:6])
            self.overlay.show()
            self.overlay.show_view("rewrite")
            if ev[2]:                       # simpan hasil tulis ulang ke riwayat
                self.record("rewrite", ev[7] if len(ev) > 7 else "", ev[1],
                            mode=self.overlay.rw.sel_style.get(),
                            tokens=(usage or {}).get("total", 0))
        elif kind == "convert_result":
            self.conv_busy = False
            self.add_tokens(ev[3] if len(ev) > 3 else None)
            self.overlay.conv.show_results(ev[1], ev[2])
            self.overlay.show()
            self.overlay.show_view("convert")
        elif kind == "check_update":
            self.check_updates(manual=True)
        elif kind == "show_changelog":
            self.show_changelog(changelog.load(), "Riwayat perubahan")
        elif kind == "update_progress":
            if self.update_dialog is not None:
                self.update_dialog.set_progress(ev[1], ev[2])
        elif kind == "update_ready":
            self.install_update(ev[1])
        elif kind == "update_failed":
            self.update_busy = False
            if self.update_dialog is not None:
                self.update_dialog.fail(ev[1])
            else:
                self._notify(ev[1])
        elif kind == "update_result":
            self.on_update_result(*ev[1:])
        elif kind == "show_onboarding":
            self.show_onboarding()
        elif kind == "test_result":
            if self.settings:
                self.settings.set_test(ev[1], ev[2])
            if self.onboarding is not None:
                self.onboarding.set_test(ev[1], ev[2])
        elif kind == "quit":
            self.quit()

    # ---------- aksi ----------
    def toggle_autoscan(self):
        """Nyalakan / hentikan sesi auto scan (pindai layar tiap kali pengguna berhenti menggulir)."""
        if self.autoscan:
            self.stop_autoscan("Auto scan dihentikan.")
        else:
            self.start_autoscan()

    def start_autoscan(self):
        if self.autoscan:
            return
        spec = self.ai_spec()
        if not spec["api_key"]:
            self.overlay.show()
            self.overlay.show_view("ai")
            self.overlay.show_answer("API key belum diisi.\nBuka Pengaturan (tombol roda gigi) untuk mengisinya.",
                                     False, 0)
            self.open_settings()
            return
        if self.busy:
            self.overlay.show()
            self.overlay.set_status("Masih memproses, coba lagi sebentar…", AMBER)
            return
        self.autoscan, self.autoscan_count = True, 0
        self._detect_context()          # sesi auto scan: catat aplikasi yang sedang dipantau
        self.chat = None                       # tiap pindai berdiri sendiri (tidak menumpuk riwayat)
        mode = self.cfg["auto_scan_mode"]
        if mode == "scroll":
            self.watcher = ScrollWatcher(on_idle=lambda: post(("autoscan_trigger", None)),
                                         delay=float(self.cfg["auto_scan_delay"]))
        else:
            self.watcher = ScreenWatcher(on_change=lambda frame: post(("autoscan_trigger", frame)),
                                         interval=0.45,
                                         settle=float(self.cfg["auto_scan_delay"]),
                                         get_ignore_rect=lambda: self._overlay_rect)
        if not self.watcher.start():
            self.autoscan, self.watcher = False, None
            self.overlay.show()
            self.overlay.set_status("Pemantau layar gagal dijalankan di sistem ini.", RED)
            return
        self.overlay.show()
        self.overlay.begin_autoscan_session()
        try:
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def stop_autoscan(self, reason: str = "Auto scan dihentikan."):
        was = self.autoscan
        self.autoscan = False
        if self.watcher is not None:
            self.watcher.stop()
            self.watcher = None
        if was:
            self.overlay.end_autoscan_session(reason)
        trim_memory()                          # gambar sesi langsung dilepas dari memori
        try:
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def _autoscan_capture(self, frame=None):
        """Dipicu pemantau (layar berubah / selesai menggulir): potret layar lalu tanya AI."""
        if not self.autoscan or self.busy:
            return
        limit = int(self.cfg["auto_scan_max"] or 0)
        if limit and self.autoscan_count >= limit:
            self.stop_autoscan(f"Auto scan selesai: batas {limit} pindai per sesi tercapai.")
            return
        self.busy = True
        if self.watcher is not None:
            self.watcher.pause(True)            # perubahan selama proses tidak dihitung
        try:
            if frame is not None:               # realtime: pakai potret yang sudah diambil pemantau
                if hasattr(frame, "bgra"):      # mss.ScreenShot -> gambar (hanya saat dipakai)
                    frame = Image.frombytes("RGB", frame.size, frame.bgra, "raw", "BGRX")
                img = prepare_image(self._apply_privacy_mask(frame))
                frame.close()
            else:                               # mode gulir: potret sekarang
                if not getattr(self.overlay, "no_capture", False):
                    self.overlay.hide(persist=False)
                    self.root.update()
                    time.sleep(0.08)
                raw = grab_screen()
                img = prepare_image(self._apply_privacy_mask(raw))   # hanya di memori
                raw.close()                     # buffer layar penuh dilepas segera
        except Exception as e:  # noqa: BLE001
            log.exception("Auto scan: screenshot gagal")
            self.busy = False
            if self.watcher is not None:
                self.watcher.pause(False)
            self.overlay.show()
            self.overlay.set_status(f"Gagal mengambil screenshot: {e}", RED)
            return

        # Layar yang sama persis tidak perlu dikirim ulang ke AI: hemat kuota dan terasa instan.
        ckey = (self.cfg["mode"], self._active_ctx.get("kind", "general"), screen_key(img))
        cached = self.answer_cache.get(ckey)
        if cached:
            self.autoscan_count += 1
            self.overlay.begin_autoscan(self.autoscan_count)
            self.overlay.append_autoscan(self.autoscan_count, cached, True, 0.0, None, cached=True)
            self.busy = False
            if self.watcher is not None:
                self.watcher.pause(False)
            if self.autoscan:
                self.overlay.show()
            return

        self.autoscan_count += 1
        n = self.autoscan_count
        self.overlay.begin_autoscan(n)
        self.overlay.show()
        prompt = MODES[self.cfg["mode"]][1] + NO_MD + self._context_addon()
        threading.Thread(target=self._autoscan_worker, daemon=True,
                         args=(img, self.ai_spec(), prompt, n, ckey)).start()

    def _autoscan_worker(self, img, spec, prompt, n, ckey=None):
        t0 = time.time()
        try:
            client = self.get_client(spec, "autoscan")
            resp = client.models.generate_content(model=client.model, contents=[img, prompt])
            text = clean_markdown(resp.text or "") or "(Tidak ada teks yang dikembalikan.)"
            if ckey:
                self._cache_answer(ckey, text)
            post(("autoscan_answer", n, text, True, time.time() - t0, resp.usage))
        except Exception as e:  # noqa: BLE001
            log.exception("Auto scan: panggilan AI gagal")
            post(("autoscan_answer", n, friendly_error(e), False, time.time() - t0, None))
        finally:
            img = None                          # lepas referensi gambar secepat mungkin

    def start_ask(self, area: bool = False):
        # Deteksi konteks PALING AWAL, sebelum jendela program muncul/berubah fokus,
        # agar yang terdeteksi benar-benar aplikasi milik pengguna.
        self._detect_context()
        if self.autoscan:
            self.stop_autoscan("Auto scan dihentikan (scan manual dijalankan).")
        if self.busy:
            return
        key = self.cfg.api_key()
        if not key:
            self.overlay.show()
            self.overlay.show_answer("API key belum diisi.\nBuka Pengaturan (tombol roda gigi) untuk mengisinya.",
                                     False, 0)
            self.open_settings()
            return
        self.busy = True
        self._ask_area = bool(area)
        if getattr(self.overlay, "no_capture", False):
            self.root.update()             # jendela dikecualikan dari screenshot: tak perlu disembunyikan
        else:
            self.overlay.hide(persist=False)   # cara lama: sembunyikan agar tidak ikut ter-screenshot
            self.root.update()
            time.sleep(0.12)
        try:
            raw = grab_screen()
            win = context_detect.get_active_window()      # satu panggilan: fokus tidak berubah
            if not area and capture.should_crop(self.cfg["capture_window"], win,
                                                context_detect.is_self_window(win)):
                kotak = capture.window_rect(win.get("hwnd"))
                if kotak and capture.mostly_inside(kotak, raw.width, raw.height):
                    kotak = capture.clip_box(kotak, raw.width, raw.height)
                    if kotak:
                        potong = raw.crop(kotak)
                        raw.close()
                        raw = potong
            if area:
                AreaSelector(self, raw, lambda box: self._on_area(raw, box))
            else:
                img = prepare_image(self._apply_privacy_mask(raw))   # hanya di memori
                raw.close()                   # buffer layar penuh langsung dilepas
                self._submit(img)
        except Exception as e:  # noqa: BLE001
            log.exception("Screenshot / pemilih area gagal")
            self.busy = False
            self.overlay.show()
            self.overlay.show_answer(f"Gagal mengambil screenshot:\n{e}", False, 0)

    def _on_area(self, raw, box):
        if box is None:               # dibatalkan
            raw.close()
            self.busy = False
            return
        try:
            # masking dilakukan pada `raw` penuh sebelum crop agar koordinat layar tetap presisi
            img = prepare_image(self._apply_privacy_mask(raw).crop(box))
            raw.close()
            self._submit(img)
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal memproses area")
            self.busy = False
            self.overlay.show()
            self.overlay.show_answer(f"Gagal memproses area:\n{e}", False, 0)

    def _submit(self, img):
        self.chat = None
        self._ask_kind = "area" if getattr(self, "_ask_area", False) else "scan"
        cancel_ev = threading.Event()
        self._ask_cancel = cancel_ev
        self.overlay.begin_streaming()
        self.overlay.show()
        prompt = MODES[self.cfg["mode"]][1] + NO_MD
        prompt += self._context_addon()
        prompt += self._kb_addon_for_scan(img)
        threading.Thread(target=self._worker, daemon=True,
                         args=(img, self.ai_spec(), prompt, cancel_ev)).start()

    def cancel_ai(self):
        """Hentikan streaming jawaban pada tab Tanya AI."""
        if self._ask_cancel is not None:
            self._ask_cancel.set()
            self.overlay.set_status("Menghentikan…", AMBER)

    def _detect_context(self):
        """Catat aplikasi aktif (dipakai untuk menyesuaikan prompt & cache)."""
        if not self.cfg["smart_context"]:
            self._active_ctx = {"kind": "general", "label": "Umum", "hint": "",
                                "prompt_addon": ""}
            return
        try:
            info = context_detect.get_active_window()
            if context_detect.is_self_window(info):
                info = {"hwnd": 0, "title": "", "process": "", "pid": 0}
            self._active_ctx = context_detect.classify_context(info)
        except Exception:  # noqa: BLE001
            log.exception("Deteksi konteks gagal")
            self._active_ctx = {"kind": "general", "label": "Umum", "hint": "",
                                "prompt_addon": ""}

    def _context_addon(self) -> str:
        """Tambahan prompt sesuai aplikasi aktif (Smart Context)."""
        if not self.cfg["smart_context"]:
            return ""
        if self.cfg["mode"] == "terjemah":      # mode terjemah tetap fokus menerjemahkan
            return ""
        ctx = self._active_ctx or {}
        if ctx.get("kind", "general") == "general":
            return ""
        addon = ctx.get("prompt_addon") or ""
        return ("\n\n" + addon) if addon else ""

    def _scan_query_hint(self) -> str:
        """Teks pertanyaan yang bisa dipakai mencari referensi saat scan gambar.

        Scan gambar tidak punya teks kueri. Daripada mengirim referensi acak (yang justru
        menyesatkan), kita pakai pertanyaan yang benar-benar ada: isi kolom tanya lanjutan bila
        pengguna sudah mengetik, atau pertanyaan terakhir (chat/tanya lanjutan). Tanpa itu,
        referensi dilewati agar jawaban scan tetap cepat & akurat.
        """
        try:
            if self.overlay.has_typed():
                return self.overlay.entry.get().strip()
        except Exception:  # noqa: BLE001
            pass
        return (getattr(self, "_last_query", "") or "").strip()

    def _kb_addon_for_scan(self, img) -> str:
        """Sisipkan referensi lokal untuk scan layar, hanya bila ada kueri nyata."""
        if not (self.cfg["kb_use_on_scan"] and self.kb_ready()):
            return ""
        query = self._scan_query_hint()
        if not query:
            return ""
        blok, srcs = self.kb_context(query)
        if not blok:
            return ""
        self._kb_sources_used = srcs
        return "\n\n" + blok

    def _worker(self, img, spec, prompt, cancel_ev=None):
        t0 = time.time()
        try:
            client = self.get_client(spec, "scan")
            chat = client.chats.create(model=client.model)
            resp = chat.send_message_stream([img, prompt], self._delta_poster(),
                                            cancel_event=cancel_ev)
            cancelled = resp.finish_reason == "CANCELLED"
            raw_text = (resp.text or "").strip()
            text = clean_markdown(raw_text) or ("(Dihentikan.)" if cancelled else "(Tidak ada teks yang dikembalikan.)")
            post(("answer", text, not cancelled, time.time() - t0, chat, resp.usage, cancelled, raw_text))
        except Exception as e:  # noqa: BLE001
            log.exception("Panggilan AI gagal")
            post(("answer", friendly_error(e), False, time.time() - t0))

    def _delta_poster(self, gap: float = 0.06, event: str = "answer_delta"):
        """Buat callback yang mengirim potongan jawaban ke UI, dibatasi ~16×/detik."""
        state = {"last": 0.0, "buf": []}

        def on_delta(piece):
            state["buf"].append(piece)
            now = time.monotonic()
            if now - state["last"] >= gap:
                state["last"] = now
                post((event, "".join(state["buf"])))
                state["buf"].clear()
        return on_delta

    def _chat_delta_poster(self, gap: float = 0.08):
        """Potongan jawaban chat + fase "menulis" pada potongan pertama."""
        state = {"first": True}
        post_delta = self._delta_poster(gap, "chat_delta")

        def on_delta(piece):
            if state["first"]:
                state["first"] = False
                post(("chat_phase", "Menulis jawaban…"))
            post_delta(piece)
        return on_delta

    def send_followup(self, text: str):
        if self.busy:
            self.overlay.set_status("Masih memproses…", AMBER)
            return
        if self.chat is None:
            self.overlay.set_status(
                f"Ambil screenshot dulu ({pretty_hotkey(self.cfg['hotkey_ask'])})", AMBER)
            return
        self.busy = True
        self.overlay.begin_followup(text)
        self._last_query = text
        # sensor teks sensitif + referensi lokal untuk pertanyaan lanjutan
        safe, mapping = self.redact(text)
        self._followup_map = mapping
        blok, _srcs = self.kb_context(text)
        prompt = FOLLOWUP_PREFIX + safe + NO_MD
        if blok:
            prompt += "\n\n" + blok
        threading.Thread(target=self._followup_worker, daemon=True,
                         args=(self.chat, prompt, mapping)).start()

    def _followup_worker(self, chat, prompt, mapping=None):
        t0 = time.time()
        try:
            resp = chat.send_message_stream(prompt, self._delta_poster(0.08, "followup_delta"))
            text = clean_markdown(resp.text or "") or "(Tidak ada teks yang dikembalikan.)"
            text = privacy.unredact_text(text, mapping)
            post(("followup_answer", text, True, time.time() - t0, resp.usage))
        except Exception as e:  # noqa: BLE001
            log.exception("Pertanyaan lanjutan gagal")
            post(("followup_answer", friendly_error(e), False, time.time() - t0))

    # ---------- rapat (Google Meet / Zoom) ----------
    def meeting_line_count(self) -> int:
        return len(self.meeting.lines) if self.meeting else 0

    def toggle_meeting(self):
        """Mulai / hentikan perekaman rapat."""
        if self.meeting_running:
            self.stop_meeting("Dihentikan pengguna.")
        else:
            self.start_meeting()

    def start_meeting(self, show_ui: bool = True):
        if self.meeting_running:
            return
        if not self.cfg.api_key():
            if show_ui:
                self.overlay.show()
                self.overlay.show_view("meeting")
            self.overlay.meeting.set_status("API key belum diisi. Buka Pengaturan.", RED)
            return
        self.meeting = meeting.Session(time.time())
        self.meeting_running = True
        self.meeting_busy = False
        self._meeting_idle = 0.0
        self.overlay.meeting.begin()
        if show_ui:                      # mulai otomatis tidak boleh merebut layar pengguna
            self.overlay.show()
            self.overlay.show_view("meeting")
        self._meeting_tick()
        try:
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def stop_meeting_now(self):
        """Tombol 'Rangkum sekarang': hentikan rekaman lalu buat catatan."""
        self.stop_meeting("Rangkum sekarang.")

    def stop_meeting(self, reason: str = "Dihentikan."):
        if not self.meeting_running:
            return
        self.meeting_running = False
        if self._meeting_after is not None:
            try:
                self.root.after_cancel(self._meeting_after)
            except Exception:  # noqa: BLE001
                pass
            self._meeting_after = None
        sesi = self.meeting
        self.overlay.meeting.set_running(False)
        self.overlay.meeting.set_status(reason + " Membuat rangkuman…", AMBER)
        threading.Thread(target=self._meeting_summary, args=(sesi,), daemon=True).start()
        try:
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def _meeting_status(self) -> str:
        s = self.meeting
        if s is None:
            return "Siap."
        detik = int(s.duration)
        return (f"Merekam · {detik // 60:02d}:{detik % 60:02d} · "
                f"{len(s.lines)} baris · {s.captures} potret")

    def _meeting_tick(self):
        """Dipanggil berkala dari event loop utama (aman untuk tkinter)."""
        if not self.meeting_running:
            return
        interval = max(3.0, float(self.cfg["meeting_interval"] or 10))
        kws = meeting.keywords_from(self.cfg["meeting_keywords"])
        win = context_detect.get_active_window()
        aktif = meeting.is_meeting(win, kws) and not context_detect.is_self_window(win)
        if aktif:
            self._meeting_idle = 0.0
            if not self.meeting_busy and self.meeting.captures < meeting.MAX_CAPTURES:
                self._meeting_capture()
        else:
            self._meeting_idle += interval
            if self.meeting and self.meeting.empty:
                self._meeting_idle = 0.0          # belum ada teks: jangan berhenti sendiri
            elif self._meeting_idle >= 120:       # 2 menit tanpa jendela rapat -> selesai
                self.stop_meeting("Rapat selesai (jendela rapat tidak terlihat lagi).")
                return
        self.overlay.meeting.set_status(self._meeting_status(), AMBER)
        self._meeting_after = self.root.after(int(interval * 1000), self._meeting_tick)

    def _meeting_capture(self):
        """Potret layar (di memori, dengan zona privasi) lalu kirim ke AI di thread lain."""
        if self.meeting_busy or not self.meeting_running:
            return
        self.meeting_busy = True
        tampil = self.overlay.is_visible()      # jangan mengubah tampilan kalau memang tersembunyi
        try:
            if tampil and not getattr(self.overlay, "no_capture", False):
                self.overlay.hide(persist=False)
                self.root.update()
                time.sleep(0.05)
            raw = grab_screen()
            img = prepare_image(self._apply_privacy_mask(raw))
            raw.close()
        except Exception as e:  # noqa: BLE001
            self.meeting_busy = False
            log.exception("Rapat: potret layar gagal")
            self.overlay.meeting.set_status(f"Gagal memotret layar: {e}", RED)
            if tampil:
                self.overlay.show()
            return
        if tampil:
            self.overlay.show()
        threading.Thread(target=self._meeting_worker, args=(img,), daemon=True).start()

    def _meeting_worker(self, img):
        try:
            spec = self.ai_spec()
            client = self.get_client(spec, "meeting")
            resp = client.models.generate_content(model=client.model,
                                                  contents=[img, meeting.CAPTION_PROMPT])
            post(("meeting_line", resp.text or "", resp.usage))
        except Exception as e:  # noqa: BLE001
            log.exception("Rapat: panggilan AI gagal")
            post(("meeting_error", friendly_error(e)))
        finally:
            img.close()
            self.meeting_busy = False

    def _meeting_summary(self, sesi):
        """Ringkas transkrip, lalu simpan catatan (.md) + transkrip (.txt)."""
        try:
            if sesi is None or sesi.empty:
                post(("meeting_done", False,
                      "Tidak ada teks rapat yang terekam. Pastikan caption/slide terlihat saat "
                      "merekam, lalu coba lagi."))
                return
            spec = self.ai_spec()
            client = self.get_client(spec, "meeting")
            ringkas = meeting.summarize(client, client.model, sesi.transcript())
            folder = self.cfg["meeting_folder"] or meeting.default_folder()
            files = meeting.save(folder, ringkas, sesi.transcript())
            post(("meeting_done", True, ringkas, [str(p) for p in files]))
        except Exception as e:  # noqa: BLE001
            log.exception("Rapat: gagal merangkum")
            post(("meeting_done", False, friendly_error(e)))

    def _meeting_watch(self):
        """Mulai otomatis bila opsi aktif dan jendela rapat terdeteksi."""
        try:
            if (self.cfg["meeting_auto"] and not self.meeting_running
                    and self.cfg.api_key() and not self.quitting):
                win = context_detect.get_active_window()
                kws = meeting.keywords_from(self.cfg["meeting_keywords"])
                if meeting.is_meeting(win, kws) and not context_detect.is_self_window(win):
                    self.start_meeting(show_ui=False)
        except Exception:  # noqa: BLE001
            log.exception("Pemantau rapat gagal")
        if not self.quitting:
            self.root.after(5000, self._meeting_watch)

    # ---------- command palette ----------
    def open_palette(self):
        """Satu pintu untuk semua aksi (Ctrl+Alt+K)."""
        if getattr(self, "palette", None) is not None:
            try:
                self.palette.close()
            except Exception:  # noqa: BLE001
                pass
            self.palette = None
        self.palette = CommandPalette(self)

    def run_command(self, key):
        """Jalankan perintah dari Command Palette."""
        if key.startswith("convert:"):
            kunci = key.split(":", 1)[1]
            self.cfg["convert_tool"] = kunci
            self.cfg.save()
            self.open_converter()
            try:
                self.overlay.conv.sel.set(kunci)
                self.overlay.conv._on_tool(kunci)
            except Exception:  # noqa: BLE001
                pass
            return
        aksi = {
            "ask": lambda: self.start_ask(),
            "ask_area": lambda: self.start_ask(area=True),
            "autoscan": self.toggle_autoscan,
            "chat": self.open_chat,
            "meeting": self.toggle_meeting,
            "rewrite": self.open_rewrite,
            "convert": self.open_converter,
            "history": self.show_history,
            "settings": self.open_settings,
            "check_update": lambda: self.check_updates(manual=True),
            "changelog": self.show_onboarding,
            "guide": self.show_onboarding,
            "hide": lambda: self.overlay.hide(),
            "quit": self.quit,
        }
        fn = aksi.get(key)
        if fn is not None:
            fn()

    # ---------- penjaga kuota harian ----------
    def _quota_save_later(self):
        """Tunda penyimpanan config (jangan tulis disk pada setiap jawaban)."""
        if getattr(self, "_quota_save_job", None) is not None:
            return
        try:
            self._quota_save_job = self.root.after(1500, self._quota_save_now)
        except Exception:  # noqa: BLE001
            self.cfg.save()

    def _quota_save_now(self):
        self._quota_save_job = None
        self.cfg.save()

    def quota_text(self):
        """Ringkasan kuota hari ini (dipakai pada tooltip penghitung token)."""
        c = self.cfg
        sisa_x = quota.sisa(c["quota_used_today"], c["quota_daily"])
        if sisa_x is None:
            return "Kuota harian: tanpa batas"
        return "Kuota hari ini: %d/%d terpakai, sisa %d" % (
            int(c["quota_used_today"]), int(c["quota_daily"]), sisa_x)

    def _note_quota(self, requests=1):
        """Catat permintaan AI (hedging bisa 2) dan simpan config secara tertunda."""
        c = self.cfg
        terpakai, hari = quota.reset_jika_ganti_hari(c.data)
        c["quota_used_today"] = terpakai + max(1, int(requests or 1))
        c["quota_date"] = hari
        self._quota_save_later()
        sisa_x = quota.sisa(c["quota_used_today"], c["quota_daily"])
        tingkat = quota.tingkat(sisa_x, c["quota_daily"])
        if tingkat == "habis" and not getattr(self, "_quota_warn_habis", False):
            self._quota_warn_habis = True
            self._notify(quota.pesan(sisa_x, c["quota_daily"]))
        elif tingkat == "rendah" and not getattr(self, "_quota_warn_rendah", False):
            self._quota_warn_rendah = True
            self._notify(quota.pesan(sisa_x, c["quota_daily"]))

    # ---------- konversi otomatis folder pengawas ----------
    def toggle_watch(self):
        if self._watch_thread is not None and self._watch_thread.is_alive():
            self.stop_watch()
        else:
            self.start_watch()

    def start_watch(self):
        folder = (self.cfg["watch_folder"] or "").strip()
        if not folder:
            self._notify("Pilih folder yang dipantau di Pengaturan - Scan.")
            return
        if self._watch_thread is not None and self._watch_thread.is_alive():
            return
        self._watch_stop.clear()
        self._watch_thread = threading.Thread(target=self._watch_loop, daemon=True)
        self._watch_thread.start()
        self._notify("Memantau folder: " + Path(folder).name)

    def stop_watch(self):
        self._watch_stop.set()
        self._watch_thread = None

    def _watch_tool(self):
        return cv.TOOLS_BY_KEY.get(self.cfg["watch_tool"], cv.TOOLS[0])

    def _watch_loop(self):
        """Konversi berkas baru tanpa AI (0 kuota); gambar dilewati agar hemat kuota."""
        while not self._watch_stop.wait(max(2.0, float(self.cfg["watch_interval"] or 5))):
            folder = (self.cfg["watch_folder"] or "").strip()
            if not folder:
                continue
            try:
                files = watchfolder.only_ready(watchfolder.scan(folder))
                if not files:
                    continue
                seen = watchfolder.load_seen(self._watch_seen_file)
                tool = self._watch_tool()
                baru = []
                for f in files:
                    k = watchfolder.key_for(f)
                    if k and k not in seen:
                        baru.append(f)
                if not baru:
                    continue
                ctx = cv.Ctx(get_client=lambda: self.get_client(self.ai_spec(), "watch"),
                             model=self.cfg["model"] or ai.model_for(self.cfg["tier"]),
                             use_ai=False, autosave=True, format_error=friendly_error)
                for path in baru[:10]:
                    k = watchfolder.key_for(path)
                    if path.suffix.lower() in cv.IMAGE_EXT or path.suffix.lower() not in tool.accepts:
                        seen.add(k)
                        continue
                    hasil = cv.run_tool(tool, [path], ctx)
                    ok = all(r.error is None for r in hasil)
                    pesan = "; ".join((r.error or r.note) for r in hasil if r.error or r.note)
                    post(("watch_note", (path.name + ": " + (pesan or "selesai"))[:180]))
                    if ok:
                        seen.add(k)
                watchfolder.save_seen(self._watch_seen_file, seen)
            except Exception:  # noqa: BLE001
                log.exception("Folder pengawas gagal")

    def trim_memory(self):
        if not self.overlay.is_visible():
            trim_memory()

    def open_converter(self):
        self.overlay.show()
        self.overlay.show_view("convert")

    # ---------- chat (kirim file) ----------
    def open_chat(self):
        self.overlay.show()
        self.overlay.show_view("chat")
        self.overlay.chatp.inp.focus_set()

    def reset_chat(self):
        """Mulai percakapan baru (dipanggil tombol Bersihkan)."""
        self.chat_ai = None
        self.chat_ai_key = None

    def cancel_chat(self):
        """Hentikan streaming jawaban pada tab Chat."""
        if self._chat_cancel is not None:
            self._chat_cancel.set()
            self.overlay.chatp.set_status("Menghentikan…", AMBER)

    def capture_area_for_chat(self):
        """Ambil area layar di memori dan lampirkan langsung ke tab Chat."""
        if getattr(self.overlay, "no_capture", False):
            self.root.update()
        else:
            self.overlay.hide(persist=False)
            self.root.update()
            time.sleep(0.12)
        try:
            raw = grab_screen()
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal mengambil area untuk chat")
            self.overlay.show()
            self.overlay.show_view("chat")
            self.overlay.chatp.set_status(f"Gagal mengambil layar: {e}", RED)
            return

        def on_done(box):
            try:
                if box:
                    cropped = self._apply_privacy_mask(raw).crop(box)
                    self.overlay.chatp.add_image(cropped, time.strftime("area-%H%M%S.png"))
                    cropped.close()
            finally:
                raw.close()
                self.overlay.show()
                self.overlay.show_view("chat")
                self.overlay.chatp.inp.focus_set()

        AreaSelector(self, raw, on_done)

    def send_chat(self, text: str, files):
        panel = self.overlay.chatp
        if self.chat_busy:
            panel.set_status("Masih memproses, tunggu sebentar…", AMBER)
            return
        key = self.cfg.api_key()
        if not key:
            panel.set_status("API key belum diisi. Buka Pengaturan (tombol roda gigi).", RED)
            self.open_settings()
            return
        self.chat_busy = True
        self._last_query = text
        cancel_ev = threading.Event()
        self._chat_cancel = cancel_ev
        panel.begin(text, files)
        items = [({"name": f["name"], "image": f["image"].copy()} if isinstance(f, dict) else Path(f))
                 for f in files]
        threading.Thread(target=self._chat_worker, daemon=True,
                         args=(text, items, self.ai_spec(), cancel_ev)).start()

    def _chat_worker(self, text, files, spec, cancel_ev=None):
        t0 = time.time()
        imgs = []
        post(("chat_phase", "Menyiapkan lampiran…"))
        try:
            client = self.get_client(spec, "chat")
            ckey = (client.model, spec["api_key"][:12], bool(spec.get("hedge", True)))
            if self.chat_ai is None or self.chat_ai_key != ckey:
                self.chat_ai, self.chat_ai_key = client.chats.create(model=client.model), ckey

            safe_text, mapping = self.redact(text)
            contents, labels = [safe_text], []
            redacted = privacy.count_redactions(mapping)
            for item in files:
                if isinstance(item, dict):
                    im = item["image"]
                    im.thumbnail((1600, 1600))
                    rgb = im.convert("RGB")
                    im.close()
                    imgs.append(rgb)
                    labels.append(f"gambar {item['name']}")
                    continue
                path = item
                ext = path.suffix.lower()
                if ext in cv.IMAGE_EXT:
                    img = Image.open(path)
                    img.load()
                    img.thumbnail((1600, 1600))
                    rgb = img.convert("RGB")
                    img.close()
                    imgs.append(rgb)
                    labels.append(f"gambar {path.name}")
                elif ext == ".pdf":
                    data = path.read_bytes()
                    if len(data) > cv.AI_MAX_BYTES:
                        raise ValueError(f"{path.name} terlalu besar (maks ~18 MB).")
                    contents.append(ai.Part.from_bytes(data, "application/pdf"))
                    labels.append(f"PDF {path.name}")
                else:
                    body = cv.convert_local(path).strip()
                    if not body:
                        labels.append(f"{path.name} (kosong)")
                        continue
                    if len(body) > ChatPanel.FILE_CHARS:
                        body = body[:ChatPanel.FILE_CHARS] + "\n… (isi dipotong)"
                    body, mp2 = self.redact(body)        # sensor juga isi dokumen lokal
                    redacted += privacy.count_redactions(mp2)
                    mapping.update(mp2)
                    contents.append(f"--- FILE: {path.name} ---\n{body}\n--- akhir {path.name} ---")
                    labels.append(path.name)
            if redacted:
                post(("privacy_note", privacy.summary(mapping)))
            if imgs:
                contents.extend(imgs)
            if labels:
                contents.append("Lampiran yang dikirim: " + "; ".join(labels) + ".")

            blok, srcs = self.kb_context(text)       # referensi lokal (bila aktif)
            if blok:
                contents.append(blok)

            post(("chat_phase", "Menunggu jawaban…"))
            resp = self.chat_ai.send_message_stream(contents, self._chat_delta_poster(),
                                                    cancel_event=cancel_ev)
            cancelled = resp.finish_reason == "CANCELLED"
            raw_out = privacy.unredact_text((resp.text or "").strip(), mapping)
            out = clean_markdown(raw_out).strip() or ("(Dihentikan.)" if cancelled else "(Tidak ada jawaban.)")
            if srcs and not cancelled:
                ref = "\n\nReferensi: " + ", ".join(srcs)
                out += ref
                raw_out += ref
            post(("chat_answer", out, not cancelled, time.time() - t0, resp.usage, text, cancelled, raw_out))
        except ValueError as e:                     # kesalahan yang bisa dijelaskan
            post(("chat_answer", str(e), False, time.time() - t0, None, text))
        except Exception as e:  # noqa: BLE001
            log.exception("Chat gagal")
            post(("chat_answer", friendly_error(e), False, time.time() - t0, None))
        finally:
            for img in imgs:
                img.close()                          # lepas gambar dari memori
            imgs = None

    def convert_files(self, tool, paths, options: dict, skipped: int = 0):
        panel = self.overlay.conv
        if self.conv_busy:
            panel.set_status("Masih memproses, tunggu sebentar…", AMBER)
            return
        if "autosave" in tool.opts:
            self.cfg["convert_autosave"] = bool(options["autosave"])
            self.cfg.save()
        self.conv_busy = True
        panel.begin(len(paths), skipped)
        threading.Thread(target=self._convert_worker, daemon=True,
                         args=(tool, [Path(p) for p in paths], options, self.ai_spec())).start()

    def _convert_worker(self, tool, paths, options, spec):
        t0 = time.time()
        holder = {}                      # jaga klien AI tetap hidup selama pekerjaan ini

        def get_client():
            if not spec["api_key"]:
                raise ValueError("Mode AI butuh API key. Isi di Pengaturan (tombol roda gigi).")
            if "c" not in holder:
                holder["c"] = self.get_client(spec, "convert")
            return holder["c"]

        ctx = cv.Ctx(get_client=get_client,
                     model=spec["model"] or ai.model_for(spec["tier"]),
                     use_ai=options["ai"],
                     autosave=options["autosave"], pages=options["pages"],
                     format_error=friendly_error)
        try:
            results = cv.run_tool(tool, paths, ctx)
        except Exception as e:  # noqa: BLE001
            log.exception("Konversi gagal total")
            results = [cv.Result(paths[0], error=str(e) or type(e).__name__)]
        usage = holder["c"].usage_total if "c" in holder else None
        post(("convert_result", results, time.time() - t0, usage))

    def open_rewrite(self):
        self.overlay.show()
        self.overlay.show_view("rewrite")
        self.overlay.rw.prefill_from_clipboard()

    def rewrite_text(self, text: str, mode: str, style: str, lang: str):
        panel = self.overlay.rw
        if self.rw_busy:
            panel.set_status("Masih memproses, tunggu sebentar…", AMBER)
            return
        key = self.cfg.api_key()
        if not key:
            panel.set_status("API key belum diisi. Buka Pengaturan (tombol roda gigi).", RED)
            self.open_settings()
            return
        self.rw_busy = True
        panel.begin()
        threading.Thread(target=self._rewrite_worker, daemon=True,
                         args=(text, mode, style, lang, self.ai_spec())).start()

    def _rewrite_worker(self, text, mode, style, lang, spec):
        t0 = time.time()
        try:
            client = self.get_client(spec, "rewrite")      # hidup selama fungsi ini berjalan
            safe, mapping = self.redact(text)              # email/token tidak pernah terkirim
            if mapping:
                post(("privacy_note", privacy.summary(mapping)))
            out = rw.rewrite_text(client, client.model, safe, mode, style, lang,
                                  progress=lambda i, n: post(("rewrite_progress", i, n)))
            out = privacy.unredact_text(out, mapping)      # hasil tetap utuh bagi pengguna
            post(("rewrite_result", out, True, time.time() - t0,
                        rw.word_count(text), rw.word_count(out), client.usage_total, text))
        except ValueError as e:                            # kesalahan yang bisa dijelaskan ke pengguna
            post(("rewrite_result", str(e), False, time.time() - t0, 0, 0))
        except Exception as e:  # noqa: BLE001
            log.exception("Tulis ulang gagal")
            post(("rewrite_result", friendly_error(e), False, time.time() - t0, 0, 0))

    def cycle_mode(self):
        keys = list(MODES)
        self.set_mode(keys[(keys.index(self.cfg["mode"]) + 1) % len(keys)])

    def set_mode(self, key: str):
        if key not in MODES:
            return
        self.cfg["mode"] = key
        self.cfg.save()
        self.overlay.update_mode()
        try:
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass
        name = MODES[key][0]
        if self.overlay.is_visible():
            self.overlay.set_status(f"Mode: {name}", ACCENT)
        else:
            self.overlay.toast(f"Mode: {name}")

    def open_settings(self):
        if self.settings:
            self.settings.win.lift()
            return
        self.settings = SettingsWindow(self)

    def after_settings_change(self):
        if self.cfg["theme"] != theme.cur.key:
            self.apply_theme(self.cfg["theme"])
        if self.watcher is not None:      # jeda auto scan baru langsung dipakai
            val = max(0.2, float(self.cfg["auto_scan_delay"]))
            if hasattr(self.watcher, "settle"):
                self.watcher.settle = val
            else:
                self.watcher.delay = val
        self.overlay.apply_config()
        self.apply_hotkeys()
        try:
            self.tray.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def toggle_autostart(self):
        new = not self.cfg["autostart"]
        try:
            set_autostart(new)
            self.cfg["autostart"] = new
            self.cfg.save()
        except Exception:  # noqa: BLE001
            log.exception("Gagal mengatur autostart")

    def quit(self):
        self.quitting = True
        try:
            if self.watcher is not None:      # lepaskan hook roda mouse sebelum keluar
                self.watcher.stop()
                self.watcher = None
            self.autoscan = False
            self.overlay.persist()
            self.cfg.save()
            self.hotkeys.stop()
            self.tray.stop()
        finally:
            self.root.destroy()

    def run(self):
        self.root.mainloop()


def bench(count: int = 8) -> int:
    """Ukur latency API langsung: python floating_ai.py --bench

    Menjalankan beberapa permintaan mini lalu mencetak TTFB, potongan pertama, total, dan
    jumlah token "berpikir" — supaya performa antar versi bisa dibandingkan tanpa menebak.
    """
    setup_logging()
    cfg = Config()
    key = cfg.api_key()
    if not key:
        print("API key belum diisi (Pengaturan → AI & Model).")
        return 1
    client = ai.Client(api_key=key, tier=cfg["tier"], model=cfg["model"],
                       hedge=bool(cfg["ai_hedge"]))
    print(f"model={client.model} berpikir={client.think_level}")
    times, thoughts = [], 0
    for i in range(max(1, count)):
        t0, seen = time.monotonic(), {}

        def on_delta(_piece, _t0=t0, _seen=seen):
            _seen.setdefault("first", time.monotonic() - _t0)

        try:
            resp = client.generate_stream(
                client.model, [{"role": "user", "parts": [{"text": "Balas satu kata: OK"}]}],
                on_delta)
        except Exception as e:  # noqa: BLE001
            print(f"#{i + 1} gagal: {friendly_error(e)}")
            continue
        total = time.monotonic() - t0
        times.append(total)
        thoughts += int(resp.usage.get("thoughts") or 0)
        print(f"#{i + 1} ttfb={resp.timings.get('ttfb', 0):.2f}s "
              f"potongan pertama={seen.get('first', 0):.2f}s total={total:.2f}s "
              f"token={resp.usage.get('total', 0)} (berpikir {resp.usage.get('thoughts', 0)})")
    if times:
        times.sort()
        print(f"\n{len(times)} permintaan · median {times[len(times) // 2]:.2f}s · "
              f"tercepat {times[0]:.2f}s · terlama {times[-1]:.2f}s · "
              f"token berpikir {thoughts}")
    client.close()
    return 0


def main():
    if "--make-icon" in sys.argv:
        make_icon_file()
        return
    if "--bench" in sys.argv:
        argc = len(sys.argv)
        num = next((int(sys.argv[i + 1]) for i in range(argc - 1)
                    if sys.argv[i] == "--bench" and sys.argv[i + 1].isdigit()), 8)
        sys.exit(bench(num))
    setup_logging()
    enable_dpi_awareness()
    lock = acquire_single_instance(wait=15 if "--after-update" in sys.argv else 0)
    if lock is None:
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("Floating AI", "Floating AI sudah berjalan.\nCek ikon di system tray.")
        return
    if getattr(sys, "frozen", False):
        updater.cleanup_old(updater.current_exe())          # sisa versi lama dari update sebelumnya
    try:
        App().run()
    except Exception:  # noqa: BLE001
        log.exception("Fatal")
        raise
    finally:
        lock.close()
    # Pastikan proses benar-benar berhenti setelah "Keluar": thread tray/hotkey yang macet
    # tidak boleh membuat proses tersembunyi tetap hidup dan memegang kunci satu-instance.
    logging.shutdown()
    os._exit(0)


if __name__ == "__main__":
    main()
