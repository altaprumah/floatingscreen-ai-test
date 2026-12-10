"""
Potret hanya jendela aktif (dipotong dari layar) agar jawaban scan lebih akurat.

Hanya ctypes yang dipakai untuk membaca kotak jendela; logika pemotongan dipisah ke
fungsi murni sehingga mudah dites tanpa membuka jendela.
"""

import sys


def window_rect(hwnd):
    """Kotak jendela (kiri, atas, kanan, bawah) dalam piksel; None bila gagal."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
            return None
        return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:  # noqa: BLE001
        return None


def clip_box(box, width, height, min_side=120):
    """Jepit kotak ke dalam layar; None bila terlalu kecil atau di luar layar."""
    if not box or width <= 0 or height <= 0:
        return None
    l, t, r, b = box
    l, t = max(0, int(l)), max(0, int(t))
    r, b = min(int(width), int(r)), min(int(height), int(b))
    if (r - l) < min_side or (b - t) < min_side:
        return None
    return (l, t, r, b)


def mostly_inside(box, width, height, ratio=0.6):
    """True bila sebagian besar kotak (mis. jendela) ada di dalam area layar.

    Dipakai mencegah salah potong pada pengaturan multi-monitor: potret hanya diambil dari
    monitor utama, sedangkan kotak jendela memakai koordinat layar virtual (bisa negatif).
    """
    if not box or width <= 0 or height <= 0:
        return False
    l, t, r, b = [int(v) for v in box]
    luas = (r - l) * (b - t)
    if luas <= 0:
        return False
    c = clip_box((l, t, r, b), width, height, min_side=1)
    if c is None:
        return False
    dalam = (c[2] - c[0]) * (c[3] - c[1])
    return (dalam / luas) >= ratio


def should_crop(enabled, win, own_window=False):
    """Apakah potret sebaiknya dipotong ke jendela aktif?"""
    return bool(enabled) and bool(win) and bool(win.get("hwnd")) and not own_window