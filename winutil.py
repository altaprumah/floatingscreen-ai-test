"""
Utilitas Windows murni: DPI, kecualikan jendela dari screenshot, efek kaca, trim memori.

Dipisah dari floating_ai.py supaya lebih mudah dibaca dan dites. Semua fungsi menerima
objek jendela sebagai argumen, jadi tidak ada ketergantungan pada kelas UI.
"""

import ctypes
import gc
import sys

import theme


def pretty_hotkey(s: str) -> str:
    """Tampilkan kombinasi hotkey agar mudah dibaca, mis. '<ctrl>+<alt>+a' jadi 'Ctrl+Alt+A'."""
    parts = []
    for p in s.split("+"):
        p = p.strip("<>")
        parts.append(p.capitalize() if len(p) > 1 else p.upper())
    return "+".join(parts)


def enable_dpi_awareness():
    """Beri tahu Windows bahwa program menangani DPI sendiri (teks tidak blur di layar 125%)."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def set_no_capture(win) -> bool:
    """Kecualikan jendela dari screenshot/tangkapan layar (Windows 10 2004+).

    Dengan ini jendela program tidak perlu disembunyikan sebelum memotret layar, sehingga
    scan tidak berkedip. True bila berhasil.
    """
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = win.winfo_id()
        for h in (user32.GetParent(hwnd), hwnd):        # Toplevel bisa punya parent pembungkus
            if h and user32.SetWindowDisplayAffinity(h, 0x11):   # WDA_EXCLUDEFROMCAPTURE
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _hex_bgr(color: str) -> int:
    """Ubah '#rrggbb' menjadi integer 0x00BBGGRR untuk Win32 DWM."""
    c = (color or "#283144").lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_window_glass(win, blur: bool = True, border_hex: str = None) -> None:
    """Efek kaca gelap Windows 10/11: sudut membulat, title bar gelap, blur/acrylic."""
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi
        dark = 1 if theme.cur.scheme == "dark" else 0
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(dark)), 4)     # dark mode
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)       # DWMWCP_ROUND
        tepi = border_hex or theme.cur.border
        if tepi:
            dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_int(_hex_bgr(tepi))), 4)
        backdrop = 3 if blur else 1
        hr = dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(ctypes.c_int(backdrop)), 4)
        if blur and hr != 0:
            # Fallback Windows 10: SetWindowCompositionAttribute (ACCENT_ENABLE_BLURBEHIND)
            class _ACCENT(ctypes.Structure):
                _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                            ("GradientColor", ctypes.c_uint32), ("AnimationId", ctypes.c_int)]

            class _WCA(ctypes.Structure):
                _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.POINTER(_ACCENT)),
                            ("SizeOfData", ctypes.c_size_t)]

            pol = _ACCENT(3, 2, 0xCC140E0C if dark else 0xCCF7F7F9, 0)
            data = _WCA(19, ctypes.pointer(pol), ctypes.sizeof(pol))
            ctypes.windll.user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:  # noqa: BLE001
        pass


def trim_memory():
    """Kumpulkan sampah Python dan (di Windows) lepaskan working set yang tidak terpakai."""
    gc.collect()
    if sys.platform == "win32":
        try:
            k = ctypes.windll.kernel32
            k.SetProcessWorkingSetSize(ctypes.c_void_p(-1), ctypes.c_size_t(-1),
                                       ctypes.c_size_t(-1))
        except Exception:  # noqa: BLE001
            pass