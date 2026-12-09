"""
Tema warna Floating AI.

Lima tema: Matte Indigo (bawaan), Putih, Abu-abu, Ungu, dan Biru Tua. Tiap tema punya aksen yang cocok.
Modul ini tidak bergantung pada tkinter, jadi kontras warnanya bisa diuji otomatis (lihat contrast()).
"""

from dataclasses import dataclass


def _rgb(c: str) -> tuple:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def blend(c1: str, c2: str, t: float) -> str:
    """Campur dua warna hex: t=0 -> c1, t=1 -> c2."""
    a, b = _rgb(c1), _rgb(c2)
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def luminance(c: str) -> float:
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(x) for x in _rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(c1: str, c2: str) -> float:
    """Rasio kontras WCAG (1 sampai 21). >= 4.5 nyaman untuk teks biasa."""
    l1, l2 = sorted((luminance(c1), luminance(c2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


@dataclass(frozen=True)
class Palette:
    key: str
    name: str
    scheme: str          # "dark" | "light"
    bg: str              # latar utama
    surface: str         # header, tombol sekunder, kartu
    field: str           # kolom isian / area teks
    border: str
    fg: str
    muted: str
    accent: str
    on_accent: str       # warna teks di atas aksen
    green: str
    amber: str
    red: str
    hover: str           # permukaan saat disorot
    accent_hover: str
    disabled: str


def _make(key, name, scheme, bg, surface, field, border, fg, muted, accent, on_accent,
          green, amber, red) -> Palette:
    return Palette(
        key=key, name=name, scheme=scheme, bg=bg, surface=surface, field=field, border=border,
        fg=fg, muted=muted, accent=accent, on_accent=on_accent, green=green, amber=amber, red=red,
        hover=blend(surface, fg, 0.12),
        accent_hover=blend(accent, "#ffffff" if scheme == "dark" else "#000000", 0.14),
        disabled=blend(bg, muted, 0.45))


THEMES = {p.key: p for p in (
    _make("matte", "Obsidian Glass", "dark",
          bg="#0c0e14", surface="#161a24", field="#080a0f", border="#283144",
          fg="#f1f5f9", muted="#94a3b8", accent="#8b95ff", on_accent="#0a0c14",
          green="#4ade80", amber="#fbbf24", red="#f87171"),
    _make("putih", "Putih", "light",
          bg="#f7f7f9", surface="#e9e9ee", field="#ffffff", border="#cfcfd8",
          fg="#1a1a20", muted="#5a5a67", accent="#2563eb", on_accent="#ffffff",
          green="#15803d", amber="#b45309", red="#dc2626"),
    _make("abu", "Abu-abu", "dark",
          bg="#2b2d31", surface="#383a40", field="#232428", border="#4a4d55",
          fg="#e6e8ec", muted="#aeb2bb", accent="#2dd4bf", on_accent="#0d1f1c",
          green="#4ade80", amber="#fbbf24", red="#f87171"),
    _make("ungu", "Ungu", "dark",
          bg="#1b1428", surface="#2a1f3f", field="#140f1f", border="#3d2d5c",
          fg="#f0eafb", muted="#b0a4cc", accent="#c084fc", on_accent="#1b1428",
          green="#4ade80", amber="#fbbf24", red="#f87171"),
    _make("biru", "Biru Tua", "dark",
          bg="#0b1324", surface="#14213b", field="#08101e", border="#23365a",
          fg="#e3ecf9", muted="#93abcd", accent="#38bdf8", on_accent="#08101e",
          green="#4ade80", amber="#fbbf24", red="#f87171"),
)}

DEFAULT = "matte"
cur: Palette = THEMES[DEFAULT]


def set_theme(key: str) -> Palette:
    """Pilih tema aktif (kunci tak dikenal -> tema bawaan)."""
    global cur
    cur = THEMES.get(key, THEMES[DEFAULT])
    return cur


def names() -> list:
    return [(p.key, p.name) for p in THEMES.values()]
