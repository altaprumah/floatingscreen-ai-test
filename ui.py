"""
Komponen UI modern untuk Floating AI: tombol pil, kontrol segmen, dan pratinjau tema.

Semua komponen menggambar diri di Canvas memakai warna tema aktif (theme.cur) pada saat digambar, jadi
tampilannya mengikuti tema. Ukuran memakai px() agar ikut skala layar (DPI).
"""

import tkinter as tk
import tkinter.font as tkfont

import theme

FONT = "Segoe UI"
_px = lambda n: int(round(n))        # diganti lewat configure()
_icon_fn = None


def configure(font=None, px=None, icon_fn=None):
    """Dipanggil sekali oleh program: font, fungsi skala layar, dan pembuat ikon (kind, warna, ukuran)."""
    global FONT, _px, _icon_fn
    if font:
        FONT = font
    if px:
        _px = px
    if icon_fn:
        _icon_fn = icon_fn


def px(n: float) -> int:
    return _px(n)


def icon(kind, color: str, size: int):
    return _icon_fn(kind, color, size) if (_icon_fn and kind) else None


def round_rect(c: tk.Canvas, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Pill(tk.Canvas):
    """Tombol membulat. kind: primary (aksen), secondary (permukaan), ghost (transparan)."""

    def __init__(self, parent, text="", command=None, kind="secondary", icon_kind=None, size=10,
                 bold=True, padx=14, pady=7, min_w=0, radius=9, bg=None):
        self._text, self._command, self._kind = text, command, kind
        self._icon_kind, self._radius = icon_kind, radius
        self._enabled, self._hover, self._pressed = True, False, False
        self._img = None
        self._font = tkfont.Font(family=FONT, size=size, weight="bold" if bold else "normal")
        self._icon_px = px(size + 6) if icon_kind else 0
        self._padx, self._pady, self._min_w = px(padx), px(pady), px(min_w)
        super().__init__(parent, width=self._natural_w(), height=self._font.metrics("linespace") + 2 * self._pady,
                         bg=bg or parent["bg"], highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, pressed=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(pressed=True))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    # ---------- ukuran & gambar ----------
    def _natural_w(self) -> int:
        gap = px(6) if self._icon_kind and self._text else 0
        return max(self._min_w, self._font.measure(self._text) + self._icon_px + gap + 2 * self._padx)

    def _colors(self):
        p = theme.cur
        bg = self["bg"]
        if not self._enabled:
            return (p.surface if self._kind != "ghost" else None), p.disabled
        if self._kind == "primary":
            fill = p.accent_hover if self._hover else p.accent
            return (theme.blend(fill, "#000000", 0.12) if self._pressed else fill), p.on_accent
        if self._kind == "ghost":
            return (p.hover if self._hover else None), (p.fg if self._hover else p.muted)
        fill = p.hover if self._hover else p.surface
        return (theme.blend(fill, p.bg, 0.25) if self._pressed else fill), p.fg

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            w, h = int(self["width"]), int(self["height"])
        fill, fg = self._colors()
        if fill:
            round_rect(self, 1, 1, w - 1, h - 1, px(self._radius), fill=fill, outline="")
        tw = self._font.measure(self._text)
        gap = px(6) if self._icon_kind and self._text else 0
        x = (w - (self._icon_px + gap + tw)) / 2
        if self._icon_kind:
            self._img = icon(self._icon_kind, fg, self._icon_px)
            if self._img:
                self.create_image(x, h / 2, image=self._img, anchor="w")
            x += self._icon_px + gap
        if self._text:
            self.create_text(x, h / 2, text=self._text, fill=fg, font=self._font, anchor="w")

    def _set(self, **kw):
        if "hover" in kw:
            self._hover = kw["hover"]
        if "pressed" in kw:
            self._pressed = kw["pressed"]
        self._draw()

    def _release(self, e):
        was = self._pressed
        self._set(pressed=False)
        if was and self._enabled and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self.invoke()

    # ---------- API ala tk.Button ----------
    def invoke(self):
        if self._enabled and self._command:
            self._command()

    def configure(self, cnf=None, **kw):
        cnf = dict(cnf or {}, **kw)
        redraw = False
        if "text" in cnf:
            self._text = cnf.pop("text")
            super().configure(width=self._natural_w())
            redraw = True
        if "state" in cnf:
            self._enabled = str(cnf.pop("state")) != "disabled"
            super().configure(cursor="hand2" if self._enabled else "arrow")
            redraw = True
        if "command" in cnf:
            self._command = cnf.pop("command")
        if "kind" in cnf:
            self._kind = cnf.pop("kind")
            redraw = True
        if cnf:
            super().configure(**cnf)
        if redraw:
            self._draw()

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return "normal" if self._enabled else "disabled"
        return super().cget(key)


class Segmented(tk.Canvas):
    """Kelompok tombol pilihan (satu terpilih): pengganti dropdown/teks untuk pilihan mode yang jelas terlihat."""

    def __init__(self, parent, options, value, command=None, icons=None, size=10, pady=7, bg=None):
        self.options = list(options)                  # [(kunci, label), ...]
        self.value = value
        self._command, self._icons = command, icons or {}
        self._hover = None
        self._img = []
        self._font = tkfont.Font(family=FONT, size=size, weight="bold")
        self._icon_px = px(size + 6)
        self._inset = px(3)
        h = self._font.metrics("linespace") + 2 * px(pady) + 2 * self._inset
        natural = sum(self._font.measure(l) + (self._icon_px + px(6) if k in self._icons else 0) + px(28)
                      for k, l in self.options) + 2 * self._inset
        super().__init__(parent, width=natural, height=h, bg=bg or parent["bg"], highlightthickness=0,
                         bd=0, cursor="hand2")
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._hover_set(None))
        self.bind("<ButtonRelease-1>", self._click)
        self._draw()

    def _index_at(self, x):
        n = len(self.options)
        w = max(1, self.winfo_width() - 2 * self._inset)
        i = int((x - self._inset) / (w / n))
        return i if 0 <= i < n else None

    def _motion(self, e):
        self._hover_set(self._index_at(e.x))

    def _hover_set(self, i):
        if i != self._hover:
            self._hover = i
            self._draw()

    def _click(self, e):
        i = self._index_at(e.x)
        if i is not None:
            self.select(self.options[i][0])

    def select(self, key):
        """Pilihan oleh pengguna: memanggil command."""
        changed = key != self.value
        self.set(key)
        if changed and self._command:
            self._command(key)

    def set(self, key):
        """Ganti pilihan tanpa memanggil command."""
        self.value = key
        self._draw()

    def _draw(self):
        self.delete("all")
        self._img = []
        p = theme.cur
        W, H = self.winfo_width(), self.winfo_height()
        if W < 4 or H < 4:
            W, H = int(self["width"]), int(self["height"])
        round_rect(self, 0, 0, W, H, H / 2, fill=p.surface, outline="")
        n, ins = len(self.options), self._inset
        seg = (W - 2 * ins) / n
        for i, (key, label) in enumerate(self.options):
            x0, x1 = ins + i * seg, ins + (i + 1) * seg
            sel, hov = key == self.value, i == self._hover
            if sel:
                round_rect(self, x0, ins, x1, H - ins, (H - 2 * ins) / 2, fill=p.accent, outline="")
            elif hov:
                round_rect(self, x0, ins, x1, H - ins, (H - 2 * ins) / 2, fill=p.hover, outline="")
            fg = p.on_accent if sel else (p.fg if hov else p.muted)
            tw = self._font.measure(label)
            has_icon = key in self._icons
            gap = px(6) if has_icon else 0
            x = (x0 + x1) / 2 - (tw + (self._icon_px + gap if has_icon else 0)) / 2
            if has_icon:
                img = icon(self._icons[key], fg, self._icon_px)
                if img:
                    self._img.append(img)
                    self.create_image(x, H / 2, image=img, anchor="w")
                x += self._icon_px + gap
            self.create_text(x, H / 2, text=label, fill=fg, font=self._font, anchor="w")


class ThemeSwatch(tk.Canvas):
    """Kartu pratinjau satu tema; tampil dengan warna tema itu sendiri."""

    def __init__(self, parent, pal: "theme.Palette", selected=False, command=None, bg=None):
        self.pal, self.selected, self._command = pal, selected, command
        self._font = tkfont.Font(family=FONT, size=9, weight="bold")
        super().__init__(parent, width=px(98), height=px(66), bg=bg or parent["bg"], highlightthickness=0,
                         bd=0, cursor="hand2")
        self.bind("<ButtonRelease-1>", lambda e: self._command and self._command(self.pal.key))
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def set_selected(self, sel: bool):
        self.selected = sel
        self._draw()

    def _draw(self):
        self.delete("all")
        p = self.pal
        w, h = int(self["width"]), int(self["height"])
        round_rect(self, 2, 2, w - 2, h - 2, px(10), fill=p.bg, outline=p.accent if self.selected else p.border,
                   width=2 if self.selected else 1)
        round_rect(self, px(8), px(8), w - px(8), px(20), px(6), fill=p.surface, outline="")
        self.create_oval(px(12), px(12), px(17), px(17), fill=p.green, outline="")
        round_rect(self, px(8), px(26), px(46), px(38), px(6), fill=p.accent, outline="")
        self.create_text(px(10), h - px(14), text=p.name, fill=p.fg, font=self._font, anchor="w")
        if self.selected:
            self.create_text(w - px(12), px(32), text="✓", fill=p.accent, font=self._font)
