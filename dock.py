"""
Geometri mode Dock: menempelkan jendela ke tepi layar seperti widget.

Modul ini murni perhitungan (tanpa tkinter), jadi bisa dites tanpa membuka jendela:
  * memilih tepi tujuan saat jendela dilepas (kiri / kanan / atas / bawah),
  * menyusutkan jendela menjadi "sliver" di tepi (tetap terlihat, tidak hilang),
  * urutan frame animasi "menyedot" ke tepi,
  * menjepit posisi ke area kerja supaya tidak menutupi taskbar.
"""

EDGES = ("kiri", "kanan", "atas", "bawah")

SLIVER = 12              # tebal bagian yang tetap terlihat saat tergulung (px)
SNAP = 24                # jarak maksimum dari tepi agar dianggap "dilepas di tepi" (px)
MIN_SIZE_TO_DOCK = 120   # jendela lebih kecil dari ini tidak digulung (tak ada ruang pegangan)


def nearest_edge(x, y, w, h, area, snap=SNAP):
    """Tepi terdekat bila jendela (x,y,w,h) dilepas dekat tepi area kerja; None bila jauh.

    area = (kiri, atas, kanan, bawah) dalam piksel (area kerja tanpa taskbar).
    """
    left, top, right, bottom = area
    jarak = {
        "kiri": abs(x - left),
        "kanan": abs((x + w) - right),
        "atas": abs(y - top),
        "bawah": abs((y + h) - bottom),
    }
    tepi, jauh = min(jarak.items(), key=lambda kv: kv[1])
    return tepi if jauh <= snap else None


def clamp_rect(x, y, w, h, area):
    """Jepit posisi agar sebagian jendela tetap terlihat di area kerja."""
    left, top, right, bottom = area
    x = max(left - w + MIN_SIZE_TO_DOCK, min(int(x), right - MIN_SIZE_TO_DOCK))
    y = max(top - h + MIN_SIZE_TO_DOCK, min(int(y), bottom - MIN_SIZE_TO_DOCK))
    return int(x), int(y)


def sliver_px(w, h, edge, sliver=SLIVER):
    """Tebal bagian yang menempel: cukup besar untuk diklik, tidak lebih dari 1/3 sisi."""
    if edge in ("kiri", "kanan"):
        return max(8, min(int(sliver), max(8, w // 3)))
    return max(8, min(int(sliver) * 3, max(8, h // 3)))


def collapsed_rect(edge, x, y, w, h, area, sliver=SLIVER):
    """Posisi saat tergulung: jendela digeser keluar layar, hanya sliver yang terlihat.

    Jendela tidak diperkecil, jadi transisi buka/tutup hanya perlu menggeser posisi.
    """
    left, top, right, bottom = area
    tepi = sliver_px(w, h, edge, sliver)
    if edge == "kiri":
        return left - w + tepi, y
    if edge == "kanan":
        return right - tepi, y
    if edge == "atas":
        return x, top - h + tepi
    if edge == "bawah":
        return x, bottom - tepi
    raise ValueError("Tepi tidak dikenal: %s" % edge)


def open_rect(edge, x, y, w, h, area, margin=8):
    """Posisi saat terbuka penuh: menempel tepi, tetap di dalam area kerja."""
    left, top, right, bottom = area
    if edge == "kiri":
        return left + margin, max(top, min(y, bottom - h))
    if edge == "kanan":
        return right - w - margin, max(top, min(y, bottom - h))
    if edge == "atas":
        return max(left, min(x, right - w)), top + margin
    if edge == "bawah":
        return max(left, min(x, right - w)), bottom - h - margin
    raise ValueError("Tepi tidak dikenal: %s" % edge)


def glide_steps(start, end, steps=8):
    """Urutan posisi animasi menyedot (cubic ease-out): cepat di awal, melambat di akhir."""
    steps = max(1, int(steps))
    x0, y0 = start
    x1, y1 = end
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        ease = 1 - (1 - t) ** 3
        out.append((round(x0 + (x1 - x0) * ease), round(y0 + (y1 - y0) * ease)))
    out[-1] = (int(x1), int(y1))
    return out


def grip_rect(edge, x, y, w, h, sliver=SLIVER):
    """Kotak pegangan yang terlihat saat tergulung (untuk deteksi kursor)."""
    tepi = sliver_px(w, h, edge, sliver)
    if edge == "kiri":
        return (x + w - tepi, y, x + w, y + h)
    if edge == "kanan":
        return (x, y, x + tepi, y + h)
    if edge == "atas":
        return (x, y + h - tepi, x + w, y + h)
    if edge == "bawah":
        return (x, y, x + w, y + tepi)
    return (0, 0, 0, 0)