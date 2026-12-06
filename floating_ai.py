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
from pynput import keyboard

import converters as cv
import gemini
import rewrite as rw
import changelog
import updater

# ============================== KONSTANTA ==============================
__version__ = "2.5.0"
# Repo GitHub tempat rilis dipublikasikan (dipakai fitur "Cek update").
GITHUB_REPO = "altaprumah/floatingscreen-ai-test"

APP_NAME = "FloatingAI"
APP_DIR = Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / APP_NAME
CONFIG_PATH = APP_DIR / "config.json"
LOCK_PORT = 47653

FONT = "Segoe UI"
BG, BAR, FIELD = "#1e1e2e", "#313244", "#181825"
FG, MUTED = "#cdd6f4", "#a6adc8"
ACCENT, GREEN, AMBER, RED = "#89b4fa", "#a6e3a1", "#f9e2af", "#f38ba8"

DEFAULTS = {
    "api_key": "",
    "model": "gemini-3.5-flash-lite",
    "mode": "direct",
    "hotkey_ask": "<ctrl>+<alt>+a",
    "hotkey_toggle": "<ctrl>+<alt>+h",
    "hotkey_mode": "<ctrl>+<alt>+m",
    "hotkey_area": "<ctrl>+<alt>+s",
    "hotkey_convert": "<ctrl>+<alt>+c",
    "hotkey_rewrite": "<ctrl>+<alt>+r",
    "convert_autosave": False,
    "convert_tool": "md",
    "rewrite_mode": "parafrase",
    "rewrite_style": "standar",
    "rewrite_lang": "auto",
    "hotkey_quit": "<ctrl>+<alt>+q",
    "alpha": 0.94,
    "font_size": 11,
    "auto_copy": False,
    "auto_hide_seconds": 0,
    "autostart": False,
    "check_updates": True,
    "auto_update": False,
    "last_seen_version": "",
    "skip_version": "",
    "win_w": None, "win_h": None, "win_x": None, "win_y": None,
}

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

    def save(self):
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), "utf-8")
            os.replace(tmp, CONFIG_PATH)
        except Exception:  # noqa: BLE001
            log.exception("Gagal menyimpan config")

    def api_key(self) -> str:
        return (self.data["api_key"] or "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()


# ============================== UTILITAS ==============================
def pretty_hotkey(s: str) -> str:
    parts = []
    for p in s.split("+"):
        p = p.strip("<>")
        parts.append(p.capitalize() if len(p) > 1 else p.upper())
    return "+".join(parts)


def enable_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def trim_memory():
    """Kumpulkan sampah Python dan (di Windows) lepaskan working set yang tidak terpakai."""
    import gc
    gc.collect()
    if sys.platform == "win32":
        try:
            k = ctypes.windll.kernel32
            k.SetProcessWorkingSetSize(ctypes.c_void_p(-1), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        except Exception:  # noqa: BLE001
            pass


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


def make_icon_image(size: int = 64) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((1, 1, size - 2, size - 2), radius=size // 4,
                        fill=(137, 180, 250, 255))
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
        d.text((size / 2, size / 2), "AI", fill=(30, 30, 46, 255), font=font, anchor="mm")
    except ValueError:
        d.text((size * 0.3, size * 0.3), "AI", fill=(30, 30, 46, 255), font=font)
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
    elif kind == "drop":        # panah turun ke nampan
        line((48, 10), (48, 52), w=10)
        poly((26, 42), (48, 68), (70, 42))
        line((16, 60), (16, 84), (80, 84), (80, 60), w=8)
    return img.resize((size, size), Image.LANCZOS)


def make_tool_icons(size: int) -> dict:
    """Ikon toolbar: tiap tool punya versi normal dan hover."""
    from PIL import ImageTk
    icons = {k: (ImageTk.PhotoImage(_draw_icon(k, ACCENT, size)),
                 ImageTk.PhotoImage(_draw_icon(k, FG, size)))
             for k in ("scan", "area", "convert", "rewrite")}
    icons["drop"] = ImageTk.PhotoImage(_draw_icon("drop", MUTED, int(size * 1.4)))
    return icons


def grab_screen() -> Image.Image:
    """Screenshot monitor utama dalam resolusi asli."""
    import mss                      # ditunda: hanya dimuat saat pertama kali dipakai
    with mss.mss() as sct:
        shot = sct.grab(sct.monitors[1])
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def prepare_image(img: Image.Image) -> Image.Image:
    img = img.copy()
    img.thumbnail((1920, 1080))     # kecilkan agar request lebih ringan
    return img


def friendly_error(e: Exception) -> str:
    s = str(e)
    low = s.lower()
    if "API_KEY_INVALID" in s or ("api key" in low and "valid" in low):
        return "API key tidak valid. Periksa lagi di Pengaturan (⚙)."
    if "BLOCKED" in s:
        return ("Gemini memblokir permintaan ini (kebijakan keamanan).\n"
                "Ubah isi layar/teks lalu coba lagi.")
    if "PERMISSION_DENIED" in s:
        if "free tier" in low:
            return ("Google menolak: free tier Gemini tidak tersedia untuk project API key ini.\n"
                    "Ini pembatasan pada akun/project Google, bukan kerusakan program. Coba berurutan:\n"
                    "1. Verifikasi usia akun Google (Info pribadi → tanggal lahir), lalu buat API key "
                    "baru di aistudio.google.com/apikey\n"
                    "2. Buka halaman Rate Limit di AI Studio. Jika project bertanda \"Free tier "
                    "unavailable\", akunnya perlu ditinjau Google\n"
                    "3. Pakai akun Google lain, atau aktifkan billing/kredit di "
                    "aistudio.google.com/billing")
        m = re.search(r"'message': '([^']+)'", s)
        return ("Akses ditolak oleh Google (403 PERMISSION_DENIED).\n"
                "Periksa API key dan izin project di AI Studio.\n"
                f"Detail: {(m.group(1) if m else s)[:200]}")
    if "404" in s and "NOT_FOUND" in s:
        return "Model tidak ditemukan atau sudah tidak tersedia.\nGanti nama model di Pengaturan (⚙)."
    if "limit: 0" in low:
        return ("Kuota gratis untuk model ini 0 pada API key-mu (kemungkinan model ini tidak "
                "termasuk free tier).\nCoba ganti model di Pengaturan (⚙).")
    if "429" in s or "RESOURCE_EXHAUSTED" in s:
        return "Kuota API habis atau terlalu banyak permintaan.\nTunggu sebentar lalu coba lagi."
    if "503" in s or "UNAVAILABLE" in s or "overloaded" in low:
        return "Server Gemini sedang sibuk. Coba lagi sebentar lagi."
    if any(k in low for k in ("connect", "timeout", "resolve", "network", "getaddrinfo")):
        return "Tidak bisa terhubung ke server Gemini. Periksa koneksi internet."
    return f"Terjadi kesalahan:\n{s[:400]}"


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
        tk.Label(row, text="Ubah ke:", bg=BG, fg=FG, font=(FONT, 9, "bold")).pack(side="left")
        cur = cv.TOOLS_BY_KEY.get(app.cfg["convert_tool"], cv.TOOLS[0])
        self.v_tool = tk.StringVar(value=cur.label)
        self.cb = ttk.Combobox(row, textvariable=self.v_tool, state="readonly", font=(FONT, 9),
                               values=[t.label for t in cv.TOOLS], height=14)
        self.cb.pack(side="left", fill="x", expand=True, padx=(px(8), 0))
        self.cb.bind("<<ComboboxSelected>>", lambda e: self._on_tool())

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
            b = tk.Label(act, text=text, bg=BAR, fg=FG, cursor="hand2", font=(FONT, 9, "bold"),
                         padx=px(10), pady=px(4))
            b.bind("<Button-1>", lambda e, c=cmd: c())
            b.bind("<Enter>", lambda e, w=b: w.config(bg="#45475a"))
            b.bind("<Leave>", lambda e, w=b: w.config(bg=BAR))
            self.btns[name] = b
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
        return cv.TOOLS_BY_LABEL.get(self.v_tool.get(), cv.TOOLS[0])

    def _on_tool(self):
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
                tk.Checkbutton(self.opts, text=text, variable=var, bg=BG, fg=FG, selectcolor=FIELD,
                               activebackground=BG, activeforeground=FG, font=(FONT, 9),
                               anchor="w").pack(anchor="w")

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
        c.create_rectangle(3, 3, w - 3, h - 3, outline=self.zone_color, dash=(5, 4), width=2)
        c.create_image(w // 2, h // 2 - px(20), image=self.drop_icon)
        hint = ("Seret file ke sini, atau klik untuk memilih" if self.dnd_ok
                else "Klik untuk memilih file")
        c.create_text(w // 2, h // 2 + px(14), text=hint, fill=FG, font=(FONT, 10, "bold"))
        c.create_text(w // 2, h // 2 + px(32), fill=MUTED, font=(FONT, 8),
                      text=f"Untuk: {self.current_tool().accepts_label}")

    def set_status(self, msg: str, color: str = MUTED):
        self.status.config(text=msg, fg=color)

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


# ============================== TULIS ULANG ==============================
class RewritePanel(tk.Frame):
    """Parafrase / Humanize: tempel teks, pilih gaya, dapatkan versi tulis ulang."""

    def __init__(self, master, app: "App"):
        super().__init__(master, bg=BG)
        self.app = app
        self.result = ""
        c = app.cfg

        opts = tk.Frame(self, bg=BG)
        opts.pack(fill="x", padx=px(10), pady=(px(8), 0))
        self.v_mode = tk.StringVar(value=rw.MODES.get(c["rewrite_mode"], rw.MODES["parafrase"])[0])
        self.v_style = tk.StringVar(value=rw.STYLES.get(c["rewrite_style"], rw.STYLES["standar"])[0])
        self.v_lang = tk.StringVar(value=rw.LANGS.get(c["rewrite_lang"], rw.LANGS["auto"])[0])
        for col, (label, var, table) in enumerate((("Mode", self.v_mode, rw.MODES),
                                                   ("Gaya", self.v_style, rw.STYLES),
                                                   ("Bahasa hasil", self.v_lang, rw.LANGS))):
            fr = tk.Frame(opts, bg=BG)
            fr.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else px(6), 0))
            opts.columnconfigure(col, weight=1, uniform="c")
            tk.Label(fr, text=label, bg=BG, fg=MUTED, font=(FONT, 8)).pack(anchor="w")
            cb = ttk.Combobox(fr, textvariable=var, state="readonly", font=(FONT, 9), width=10,
                              values=[v[0] for v in table.values()])
            cb.pack(fill="x")
            cb.bind("<<ComboboxSelected>>", lambda e: self._on_opts())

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
        self.btn_run = tk.Label(row, text="Tulis ulang  ▶", bg=ACCENT, fg=BG, cursor="hand2",
                                font=(FONT, 10, "bold"), padx=px(14), pady=px(5))
        self.btn_run.pack(side="left")
        self.btn_run.bind("<Button-1>", lambda e: self.run())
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
        b = tk.Label(parent, text=text, bg=BAR, fg=FG, cursor="hand2", font=(FONT, 8, "bold"),
                     padx=px(8), pady=px(2))
        b.pack(side="right", padx=(px(6), 0))
        b.bind("<Button-1>", lambda e: cmd())
        b.bind("<Enter>", lambda e: b.config(bg="#45475a"))
        b.bind("<Leave>", lambda e: b.config(bg=BAR))

    def _focus_input(self, _e=None):
        self.winfo_toplevel().focus_force()
        self.inp.focus_force()

    def _on_opts(self, save: bool = True):
        mode = rw.label_to_key(rw.MODES, self.v_mode.get(), "parafrase")
        self.hint.config(text=rw.MODES[mode][1])
        if save:
            c = self.app.cfg
            c["rewrite_mode"] = mode
            c["rewrite_style"] = rw.label_to_key(rw.STYLES, self.v_style.get(), "standar")
            c["rewrite_lang"] = rw.label_to_key(rw.LANGS, self.v_lang.get(), "auto")
            c.save()

    def set_status(self, msg: str, color: str = MUTED):
        self.status.config(text=msg, fg=color)

    def _set_out(self, content: str, color: str = FG):
        self.out.configure(state="normal", fg=color)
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
                              rw.label_to_key(rw.STYLES, self.v_style.get(), "standar"),
                              rw.label_to_key(rw.LANGS, self.v_lang.get(), "auto"))

    def begin(self):
        self.result = ""
        self._set_out("")
        self.btn_run.config(bg="#6c7086")
        self.set_status("Memproses…", AMBER)

    def set_progress(self, i: int, n: int):
        if n > 1:
            self.set_status(f"Memproses bagian {i} dari {n}…", AMBER)

    def show_result(self, text: str, ok: bool, took: float, win: int = 0, wout: int = 0):
        self.btn_run.config(bg=ACCENT)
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
    return win


def _btn(parent, text, cmd, primary=False):
    b = tk.Button(parent, text=text, command=cmd, relief="flat", cursor="hand2",
                  bg=ACCENT if primary else BAR, fg=BG if primary else FG,
                  activebackground="#b4befe" if primary else "#45475a",
                  activeforeground=BG if primary else FG, padx=px(16),
                  font=(FONT, 10, "bold" if primary else "normal"))
    return b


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


# ============================== OVERLAY ==============================
class Overlay:
    MIN_W, MIN_H = 340, 190

    def __init__(self, app: "App"):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", float(app.cfg["alpha"]))
        self.win.configure(bg=ACCENT)  # warna garis tepi 1px
        self._drag = (0, 0)
        self._fade_job = self._dots_job = self._hide_job = self._copy_job = None
        self._processing = False
        self.answer = ""
        self.answer_ready = False
        self.view = "ai"
        self._build()
        self._place()
        self.set_text(self.ready_text())
        self.set_status("Siap", MUTED)
        self.update_mode()

    # ---------- bangun UI ----------
    def _btn(self, parent, text, cmd):
        lb = tk.Label(parent, text=text, bg=BAR, fg=MUTED, cursor="hand2",
                      font=(FONT, 9, "bold"), padx=px(7))
        lb.pack(side="right", pady=px(3))
        lb.bind("<Button-1>", lambda e: cmd())
        lb.bind("<Enter>", lambda e: lb.config(fg=FG, bg="#45475a"))
        lb.bind("<Leave>", lambda e: lb.config(fg=MUTED, bg=BAR))
        return lb

    def _build(self):
        inner = tk.Frame(self.win, bg=BG)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        bar = tk.Frame(inner, bg=BAR)
        bar.pack(fill="x")
        d = px(10)
        self.dot = tk.Canvas(bar, width=d, height=d, bg=BAR, highlightthickness=0)
        self.dot.pack(side="left", padx=(px(10), px(6)))
        self.dot_item = self.dot.create_oval(1, 1, d - 1, d - 1, fill=GREEN, outline="")
        title = tk.Label(bar, text="AI Assistant", bg=BAR, fg=FG, font=(FONT, 10, "bold"))
        title.pack(side="left", pady=px(5))
        self.mode_lbl = tk.Label(bar, bg="#45475a", fg=ACCENT, cursor="hand2",
                                 font=(FONT, 8, "bold"), padx=px(7), pady=px(1))
        self.mode_lbl.pack(side="left", padx=px(8))
        self.mode_lbl.bind("<Button-1>", lambda e: self.app.cycle_mode())

        self._btn(bar, "✕", self.hide)
        self._btn(bar, "⚙", self.app.open_settings)
        self.copy_btn = self._btn(bar, "Salin", self.copy_answer)
        self._btn(bar, "A+", lambda: self.change_font(+1))
        self._btn(bar, "A−", lambda: self.change_font(-1))

        for w in (bar, title, self.dot):
            w.bind("<Button-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", lambda e: self.persist())

        self._icons = make_tool_icons(px(26))
        self.tools = tk.Frame(inner, bg=BG)
        self.tools.pack(fill="x", padx=px(6), pady=(px(4), px(2)))
        self.tool_btns = {}
        for key, caption, cmd in (
                ("scan", "Scan layar", lambda: self.app.start_ask()),
                ("area", "Scan area", lambda: self.app.start_ask(area=True)),
                ("convert", "Konversi", lambda: self.toggle_convert()),
                ("rewrite", "Tulis ulang", lambda: self.toggle_rewrite())):
            lb = tk.Label(self.tools, image=self._icons[key][0], text=caption, compound="top",
                          bg=BG, fg=MUTED, font=(FONT, 8), cursor="hand2",
                          padx=px(12), pady=px(3))
            lb.pack(side="left", padx=px(2))
            lb.bind("<Button-1>", lambda e, c=cmd: c())
            lb.bind("<Enter>", lambda e, k=key: self._style_tool(k, hover=True))
            lb.bind("<Leave>", lambda e, k=key: self._style_tool(k))
            self.tool_btns[key] = lb
        tk.Frame(inner, bg=BAR, height=1).pack(fill="x")

        foot = tk.Frame(inner, bg=BG)
        foot.pack(side="bottom", fill="x")
        self.status = tk.Label(foot, bg=BG, fg=MUTED, font=(FONT, 8), anchor="w")
        self.status.pack(side="left", padx=px(10), pady=px(3))
        grip = tk.Label(foot, text="◢", bg=BG, fg=MUTED,
                        cursor="size_nw_se" if sys.platform == "win32" else "bottom_right_corner")
        grip.pack(side="right", padx=px(2))
        grip.bind("<B1-Motion>", self._resize)
        grip.bind("<ButtonRelease-1>", lambda e: self.persist())

        self.body = tk.Frame(inner, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.ai_view = tk.Frame(self.body, bg=BG)
        self.conv = ConverterPanel(self.body, self.app, self._icons["drop"])
        self.rw = RewritePanel(self.body, self.app)

        inp = tk.Frame(self.ai_view, bg=BG)
        inp.pack(side="bottom", fill="x", padx=px(8), pady=(0, px(4)))
        self._ph_text = "Tanya lanjutan…  (Enter untuk kirim)"
        self._ph_on = False
        self.entry = tk.Entry(inp, bg=FIELD, fg=FG, insertbackground=FG, relief="flat",
                              font=(FONT, 10), highlightthickness=1,
                              highlightbackground=BAR, highlightcolor=ACCENT)
        self.entry.pack(side="left", fill="x", expand=True, ipady=px(4))
        send = tk.Label(inp, text="Kirim", bg=BAR, fg=ACCENT, cursor="hand2",
                        font=(FONT, 9, "bold"), padx=px(10), pady=px(5))
        send.pack(side="left", padx=(px(6), 0))
        send.bind("<Button-1>", lambda e: self._send())
        self.entry.bind("<Return>", lambda e: self._send())
        self.entry.bind("<Button-1>", self._entry_click)
        self.entry.bind("<FocusIn>", self._clear_ph)
        self.entry.bind("<FocusOut>", self._entry_focus_out)
        self._show_ph()

        self.text = ScrolledText(self.ai_view, wrap="word", bg=BG, fg=FG, insertbackground=FG,
                                 relief="flat", borderwidth=0, highlightthickness=0,
                                 padx=px(12), pady=px(10),
                                 font=(FONT, int(self.app.cfg["font_size"])))
        self.text.pack(fill="both", expand=True)
        self._apply_text_font()
        self.show_view("ai")

        self.win.bind("<Enter>", lambda e: self._cancel_autohide())
        self.win.bind("<Leave>", self._on_leave)

    def _place(self):
        c = self.app.cfg
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        w = max(px(self.MIN_W), int(c["win_w"] or px(440)))
        h = max(px(self.MIN_H), int(c["win_h"] or px(340)))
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
        return (f"Siap.\nTekan {pretty_hotkey(c['hotkey_ask'])} untuk menganalisis layar penuh, "
                f"atau {pretty_hotkey(c['hotkey_area'])} untuk memilih area.")

    def set_text(self, content: str, color: str = FG):
        self.text.configure(state="normal", fg=color)
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.configure(state="disabled")

    def set_status(self, msg: str, color: str = MUTED):
        self.status.config(text=msg)
        self.dot.itemconfig(self.dot_item, fill={MUTED: GREEN}.get(color, color))

    def update_mode(self):
        self.mode_lbl.config(text=MODES[self.app.cfg["mode"]][0] + " ▾")

    def apply_config(self):
        self._apply_text_font()
        if self.is_visible():
            self.win.attributes("-alpha", float(self.app.cfg["alpha"]))
        self.update_mode()
        if not self.answer_ready and not self._processing:
            self.set_text(self.ready_text())

    def change_font(self, delta: int):
        c = self.app.cfg
        c["font_size"] = max(8, min(24, int(c["font_size"]) + delta))
        self._apply_text_font()
        c.save()

    # ---------- tampilan: AI / converter ----------
    def _style_tool(self, key: str, hover: bool = False):
        active = key == self.view
        norm, hov = self._icons[key]
        self.tool_btns[key].config(
            image=hov if hover else norm,
            fg=FG if hover else (ACCENT if active else MUTED),
            bg="#2a2b3d" if hover else (BAR if active else BG))

    def show_view(self, name: str):
        self.view = name
        for v in (self.ai_view, self.conv, self.rw):
            v.pack_forget()
        if name == "convert":
            self.conv.pack(fill="both", expand=True)
            self._cancel_autohide()
            if self.is_visible():
                self._ensure_height(px(540))
        elif name == "rewrite":
            self.rw.pack(fill="both", expand=True)
            self._cancel_autohide()
            if self.is_visible():
                self._ensure_height(px(600))
        else:
            self.ai_view.pack(fill="both", expand=True)
        for k in self.tool_btns:
            self._style_tool(k)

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

    def append_answer(self, text: str, ok: bool, elapsed: float):
        self._processing = False
        if ok:
            self.answer, self.answer_ready = text, True
            self.append_text(text, "a")
            self.set_status(f"Selesai · {elapsed:.1f} dtk", GREEN)
            if self.app.cfg["auto_copy"]:
                self.copy_answer(silent=True)
        else:
            self.append_text(text, "err")
            self.set_status("Gagal", RED)

    # ---------- proses & jawaban ----------
    def begin_processing(self):
        self.show_view("ai")
        self._processing = True
        self.answer, self.answer_ready = "", False
        self.set_status("Memproses…", AMBER)
        self._tick(0)

    def _tick(self, n: int):
        if not self._processing:
            return
        self.set_text("Memproses layar" + "." * (n % 4), MUTED)
        self._dots_job = self.win.after(350, self._tick, n + 1)

    def show_answer(self, text: str, ok: bool, elapsed: float):
        self.show_view("ai")
        self._processing = False
        if self._dots_job:
            self.win.after_cancel(self._dots_job)
        if ok:
            self.answer, self.answer_ready = text, True
            self.set_text(text)
            self.set_status(f"Selesai · {elapsed:.1f} dtk", GREEN)
            if self.app.cfg["auto_copy"]:
                self.copy_answer(silent=True)
            self._arm_autohide()
        else:
            self.answer, self.answer_ready = "", False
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


# ============================== PENGATURAN ==============================
class SettingsWindow:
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

        # Ukuran kotak yang tidak melebihi layar; isinya bisa di-scroll
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        W, H = px(580), min(px(580), int(sh * 0.85))
        w.geometry(f"{W}x{H}+{(sw - W) // 2}+{max(0, (sh - H) // 3)}")
        w.minsize(W, min(px(320), H))
        w.maxsize(W, sh)

        # Footer tetap: pesan error + tombol Simpan/Batal selalu terlihat
        footer = tk.Frame(w, bg=BG)
        footer.pack(side="bottom", fill="x")
        tk.Frame(footer, bg=BAR, height=1).pack(fill="x")
        self.err = tk.Label(footer, text="", bg=BG, fg=RED, font=(FONT, 9), anchor="w",
                            justify="left", wraplength=px(540))
        self.err.pack(fill="x", padx=px(20), pady=(px(6), 0))
        bf = tk.Frame(footer, bg=BG)
        bf.pack(fill="x", padx=px(20), pady=px(10))
        tk.Button(bf, text="Simpan", command=self._save, bg=ACCENT, fg=BG, relief="flat",
                  activebackground="#b4befe", activeforeground=BG, padx=px(22),
                  font=(FONT, 10, "bold"), cursor="hand2").pack(side="right")
        tk.Button(bf, text="Batal", command=self.close, bg=BAR, fg=FG, relief="flat",
                  activebackground="#45475a", activeforeground=FG, padx=px(16),
                  font=(FONT, 10), cursor="hand2").pack(side="right", padx=px(8))

        # Area isi yang bisa di-scroll
        body = tk.Frame(w, bg=BG)
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0, bd=0,
                                yscrollincrement=px(30))
        vbar = tk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vbar.set)
        vbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        frm = tk.Frame(self.canvas, bg=BG, padx=px(20), pady=px(12))
        win_id = self.canvas.create_window((0, 0), window=frm, anchor="nw")
        frm.bind("<Configure>",
                 lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfigure(win_id, width=e.width))
        w.bind("<MouseWheel>", self._on_wheel)
        w.bind("<Button-4>", lambda e: self._scroll(-1))
        w.bind("<Button-5>", lambda e: self._scroll(1))
        self.frm = frm
        self.row = 0

        # --- Koneksi ---
        self._section("KONEKSI GEMINI")
        self.v_key = tk.StringVar(value=cfg["api_key"] or "")
        self.e_key = self._entry(frm, self.v_key, show="•")
        self._add("API key", self.e_key)
        self.v_show = tk.BooleanVar(value=False)
        self._check("Tampilkan API key", self.v_show,
                    lambda: self.e_key.config(show="" if self.v_show.get() else "•"))
        hint = "Belum diisi? Pakai variabel GEMINI_API_KEY jika ada. Buat key: aistudio.google.com/apikey"
        tk.Label(frm, text=hint, bg=BG, fg=MUTED, font=(FONT, 8), wraplength=px(430),
                 justify="left").grid(row=self.row, column=0, columnspan=2, sticky="w")
        self.row += 1
        self.v_model = tk.StringVar(value=cfg["model"])
        self._add("Model", self._entry(frm, self.v_model))
        tf = tk.Frame(frm, bg=BG)
        tk.Button(tf, text="Tes koneksi", command=self._test, bg=BAR, fg=FG, relief="flat",
                  activebackground="#45475a", activeforeground=FG, padx=px(10),
                  cursor="hand2").pack(side="left")
        self.test_lbl = tk.Label(tf, text="", bg=BG, fg=MUTED, font=(FONT, 9),
                                 wraplength=px(300), justify="left")
        self.test_lbl.pack(side="left", padx=px(10))
        self._add("", tf)
        self.v_mode = tk.StringVar(value=MODES[cfg["mode"]][0])
        cb = ttk.Combobox(frm, textvariable=self.v_mode, state="readonly", width=22,
                          values=[v[0] for v in MODES.values()])
        self._add("Mode jawaban", cb)

        # --- Hotkey ---
        self._section("HOTKEY  (klik kolom, lalu tekan kombinasi tombol)")
        self.hk = {}
        for key, label in (("hotkey_ask", "Tanya AI (layar penuh)"),
                           ("hotkey_area", "Tanya area layar"),
                           ("hotkey_convert", "Buka converter file"),
                           ("hotkey_rewrite", "Buka tulis ulang"),
                           ("hotkey_toggle", "Tampil / sembunyi"),
                           ("hotkey_mode", "Ganti mode"), ("hotkey_quit", "Keluar")):
            self.hk[key] = HotkeyEntry(frm, cfg[key])
            self._add(label, self.hk[key])

        # --- Tampilan ---
        self._section("TAMPILAN")
        self.v_alpha = tk.DoubleVar(value=float(cfg["alpha"]))
        sc = tk.Scale(frm, from_=0.5, to=1.0, resolution=0.02, orient="horizontal",
                      variable=self.v_alpha, bg=BG, fg=FG, troughcolor=FIELD,
                      highlightthickness=0, length=px(220), bd=0)
        self._add("Transparansi", sc)
        self.v_font = tk.IntVar(value=int(cfg["font_size"]))
        self._add("Ukuran font", self._spin(self.v_font, 8, 24))
        self.v_hide = tk.IntVar(value=int(cfg["auto_hide_seconds"] or 0))
        self._add("Auto-sembunyi (detik, 0 = mati)", self._spin(self.v_hide, 0, 300))
        self.v_copy = tk.BooleanVar(value=bool(cfg["auto_copy"]))
        self._check("Salin jawaban otomatis ke clipboard", self.v_copy)
        self.v_auto = tk.BooleanVar(value=bool(cfg["autostart"]))
        if sys.platform == "win32":
            self._check("Jalankan otomatis saat Windows start", self.v_auto)
        self.v_upd = tk.BooleanVar(value=bool(cfg["check_updates"]))
        self._check("Cek update otomatis saat program dibuka", self.v_upd)
        self.v_autoupd = tk.BooleanVar(value=bool(cfg["auto_update"]))
        self._check("Pasang update otomatis (program restart sendiri)", self.v_autoupd)
        vf = tk.Frame(frm, bg=BG)
        vf.grid(row=self.row, column=0, columnspan=2, sticky="w", pady=(px(4), 0))
        tk.Label(vf, text=f"Floating AI v{__version__}", bg=BG, fg=MUTED, font=(FONT, 8)).pack(side="left")
        for text, cmd in (("Lihat changelog", lambda: app.show_changelog(changelog.load(), "Riwayat perubahan")),
                          ("Cek update sekarang", lambda: app.check_updates(manual=True))):
            b = tk.Label(vf, text=text, bg=BAR, fg=FG, cursor="hand2", font=(FONT, 8, "bold"),
                         padx=px(8), pady=px(2))
            b.pack(side="left", padx=(px(8), 0))
            b.bind("<Button-1>", lambda e, c=cmd: c())
        self.row += 1

        self._guard_wheel(frm)

    # ---------- scroll ----------
    def _scroll(self, units: int):
        if self.frm.winfo_reqheight() > self.canvas.winfo_height():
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

    def _check(self, text, var, cmd=None):
        cb = tk.Checkbutton(self.frm, text=text, variable=var, command=cmd, bg=BG, fg=FG,
                            selectcolor=FIELD, activebackground=BG, activeforeground=FG,
                            font=(FONT, 10), anchor="w")
        cb.grid(row=self.row, column=0, columnspan=2, sticky="w", pady=px(2))
        self.row += 1

    # ---------- aksi ----------
    def _test(self):
        key = self.v_key.get().strip() or os.environ.get("GEMINI_API_KEY", "").strip()
        model = self.v_model.get().strip()
        if not key:
            self.set_test(False, "Isi API key dulu.")
            return
        self.test_lbl.config(text="Menguji…", fg=AMBER)

        def run():
            known = False
            try:
                c = gemini.Client(api_key=key)
                next(iter(c.models.list()), None)          # apakah key dikenali Google?
                known = True
                c.models.generate_content(model=model, contents="Balas hanya dengan satu kata: OK")
                post(("test_result", True, "Terhubung ✓"))
            except Exception as e:  # noqa: BLE001
                log.exception("Tes koneksi gagal")
                msg = friendly_error(e)
                if known:
                    msg = "API key dikenali Google ✓, tetapi pemanggilan model ditolak.\n" + msg
                post(("test_result", False, msg))
        threading.Thread(target=run, daemon=True).start()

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
        if not model:
            self.err.config(text="Nama model tidak boleh kosong.")
            return

        cfg = self.app.cfg
        mode_key = next((k for k, v in MODES.items() if v[0] == self.v_mode.get()), "direct")
        cfg["api_key"] = self.v_key.get().strip()
        cfg["model"] = model
        cfg["mode"] = mode_key
        cfg["alpha"] = round(float(self.v_alpha.get()), 2)
        try:
            cfg["font_size"] = max(8, min(24, int(self.v_font.get())))
            cfg["auto_hide_seconds"] = max(0, int(self.v_hide.get()))
        except (tk.TclError, ValueError):
            self.err.config(text="Ukuran font / auto-sembunyi harus berupa angka.")
            return
        cfg["auto_copy"] = bool(self.v_copy.get())
        cfg["check_updates"] = bool(self.v_upd.get())
        cfg["auto_update"] = bool(self.v_autoupd.get())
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
        self.dnd = False
        try:
            from tkinterdnd2 import TkinterDnD
            TkinterDnD._require(self.root)
            self.dnd = True
        except Exception:  # noqa: BLE001
            log.exception("Drag & drop tidak tersedia; tombol 'Pilih file' tetap berfungsi")
        self.busy = False
        self.chat = None
        self.update_dialog = None
        self.changelog_win = None
        self.update_busy = False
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
        if not self.cfg.api_key():
            self.root.after(500, self.open_settings)
        else:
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
        self.root.option_add("*TCombobox*Listbox.selectForeground", BG)

    # ---------- hotkey ----------
    def _hotkey_mapping(self, source) -> dict:
        def put(*ev):
            return lambda: post(ev)
        return {
            source["hotkey_ask"]: put("ask"),
            source["hotkey_area"]: put("ask_area"),
            source["hotkey_convert"]: put("open_convert"),
            source["hotkey_rewrite"]: put("open_rewrite"),
            source["hotkey_toggle"]: put("toggle"),
            source["hotkey_mode"]: put("cycle_mode"),
            source["hotkey_quit"]: put("quit"),
        }

    def apply_hotkeys(self):
        try:
            mapping = self._hotkey_mapping(self.cfg)
            if len(mapping) < 7:
                raise ValueError("hotkey ganda")
            self.hotkeys.apply(mapping)
        except Exception:  # noqa: BLE001
            log.exception("Hotkey tidak valid, kembali ke default")
            for k in ("hotkey_ask", "hotkey_area", "hotkey_convert", "hotkey_rewrite",
                      "hotkey_toggle", "hotkey_mode", "hotkey_quit"):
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
            pystray.MenuItem("Converter file…", put("open_convert")),
            pystray.MenuItem("Tulis ulang (parafrase / humanize)…", put("open_rewrite")),
            pystray.MenuItem("Tampilkan / sembunyikan", put("toggle"), default=True),
            pystray.MenuItem("Mode", pystray.Menu(*[mode_item(k, v[0]) for k, v in MODES.items()])),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Pengaturan…", put("settings")),
            pystray.MenuItem("Cek update…", put("check_update")),
            pystray.MenuItem("Apa yang baru…", put("show_changelog")),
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
            updater.download(info.exe_url, dest, sha,
                             progress=lambda d, t: post(("update_progress", d, t)))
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
            updater.apply_update(Path(new_path), exe)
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
        elif kind == "answer":
            self.busy = False
            if len(ev) > 4:
                self.chat = ev[4]
            self.overlay.show_answer(ev[1], ev[2], ev[3])
            self.overlay.show()
        elif kind == "followup_answer":
            self.busy = False
            self.overlay.append_answer(*ev[1:])
            self.overlay.show()
        elif kind == "rewrite_progress":
            self.overlay.rw.set_progress(ev[1], ev[2])
        elif kind == "rewrite_result":
            self.rw_busy = False
            self.overlay.rw.show_result(*ev[1:])
            self.overlay.show()
            self.overlay.show_view("rewrite")
        elif kind == "convert_result":
            self.conv_busy = False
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
        elif kind == "test_result":
            if self.settings:
                self.settings.set_test(ev[1], ev[2])
        elif kind == "quit":
            self.quit()

    # ---------- aksi ----------
    def start_ask(self, area: bool = False):
        if self.busy:
            return
        key = self.cfg.api_key()
        if not key:
            self.overlay.show()
            self.overlay.show_answer("API key belum diisi.\nBuka Pengaturan (⚙) untuk mengisinya.",
                                     False, 0)
            self.open_settings()
            return
        self.busy = True
        self.overlay.hide(persist=False)   # sembunyikan agar tidak ikut ter-screenshot
        self.root.update()
        time.sleep(0.2)
        try:
            raw = grab_screen()
            if area:
                AreaSelector(self, raw, lambda box: self._on_area(raw, box))
            else:
                self._submit(prepare_image(raw))
        except Exception as e:  # noqa: BLE001
            log.exception("Screenshot / pemilih area gagal")
            self.busy = False
            self.overlay.show()
            self.overlay.show_answer(f"Gagal mengambil screenshot:\n{e}", False, 0)

    def _on_area(self, raw, box):
        if box is None:               # dibatalkan
            self.busy = False
            return
        try:
            self._submit(prepare_image(raw.crop(box)))
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal memproses area")
            self.busy = False
            self.overlay.show()
            self.overlay.show_answer(f"Gagal memproses area:\n{e}", False, 0)

    def _submit(self, img):
        self.chat = None
        self.overlay.begin_processing()
        self.overlay.show()
        prompt = MODES[self.cfg["mode"]][1] + NO_MD
        threading.Thread(target=self._worker, daemon=True,
                         args=(img, self.cfg.api_key(), self.cfg["model"], prompt)).start()

    def _worker(self, img, key, model, prompt):
        t0 = time.time()
        try:
            client = gemini.Client(api_key=key)
            chat = client.chats.create(model=model)
            resp = chat.send_message([img, prompt])
            text = clean_markdown(resp.text or "") or "(Gemini tidak mengembalikan teks.)"
            post(("answer", text, True, time.time() - t0, chat))
        except Exception as e:  # noqa: BLE001
            log.exception("Panggilan Gemini gagal")
            post(("answer", friendly_error(e), False, time.time() - t0))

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
        threading.Thread(target=self._followup_worker, daemon=True,
                         args=(self.chat, FOLLOWUP_PREFIX + text + NO_MD)).start()

    def _followup_worker(self, chat, prompt):
        t0 = time.time()
        try:
            resp = chat.send_message(prompt)
            text = clean_markdown(resp.text or "") or "(Gemini tidak mengembalikan teks.)"
            post(("followup_answer", text, True, time.time() - t0))
        except Exception as e:  # noqa: BLE001
            log.exception("Pertanyaan lanjutan gagal")
            post(("followup_answer", friendly_error(e), False, time.time() - t0))

    def trim_memory(self):
        if not self.overlay.is_visible():
            trim_memory()

    def open_converter(self):
        self.overlay.show()
        self.overlay.show_view("convert")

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
                         args=(tool, [Path(p) for p in paths], options,
                               self.cfg.api_key(), self.cfg["model"])).start()

    def _convert_worker(self, tool, paths, options, key, model):
        t0 = time.time()
        holder = {}                      # jaga klien Gemini tetap hidup selama pekerjaan ini

        def get_client():
            if not key:
                raise ValueError("Mode AI butuh API key. Isi di Pengaturan (⚙).")
            if "c" not in holder:
                holder["c"] = gemini.Client(api_key=key)
            return holder["c"]

        ctx = cv.Ctx(get_client=get_client, model=model, use_ai=options["ai"],
                     autosave=options["autosave"], pages=options["pages"],
                     format_error=friendly_error)
        try:
            results = cv.run_tool(tool, paths, ctx)
        except Exception as e:  # noqa: BLE001
            log.exception("Konversi gagal total")
            results = [cv.Result(paths[0], error=str(e) or type(e).__name__)]
        post(("convert_result", results, time.time() - t0))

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
            panel.set_status("API key belum diisi. Buka Pengaturan (⚙).", RED)
            self.open_settings()
            return
        self.rw_busy = True
        panel.begin()
        threading.Thread(target=self._rewrite_worker, daemon=True,
                         args=(text, mode, style, lang, key, self.cfg["model"])).start()

    def _rewrite_worker(self, text, mode, style, lang, key, model):
        t0 = time.time()
        try:
            client = gemini.Client(api_key=key)            # hidup selama fungsi ini berjalan
            out = rw.rewrite_text(client, model, text, mode, style, lang,
                                  progress=lambda i, n: post(("rewrite_progress", i, n)))
            post(("rewrite_result", out, True, time.time() - t0,
                        rw.word_count(text), rw.word_count(out)))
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
            self.overlay.persist()
            self.cfg.save()
            self.hotkeys.stop()
            self.tray.stop()
        finally:
            self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    if "--make-icon" in sys.argv:
        make_icon_file()
        return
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
