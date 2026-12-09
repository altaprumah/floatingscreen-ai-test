"""
Komponen UI modern untuk Floating AI: tombol pil, kontrol segmen, dan pratinjau tema.

Semua komponen menggambar diri di Canvas memakai warna tema aktif (theme.cur) pada saat digambar, jadi
tampilannya mengikuti tema. Ukuran memakai px() agar ikut skala layar (DPI).
"""

import ctypes
import sys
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


def _round_popup(win):
    """Aktifkan sudut membulat + mode gelap Windows 11 pada popup tanpa dekorasi."""
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1 if theme.cur.scheme == "dark" else 0)), 4)
    except Exception:  # noqa: BLE001
        pass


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
        if not self._enabled:
            return (p.surface if self._kind != "ghost" else None), p.disabled, (p.border if self._kind == "secondary" else "")
        if self._kind == "primary":
            fill = p.accent_hover if self._hover else p.accent
            return (theme.blend(fill, "#000000", 0.12) if self._pressed else fill), p.on_accent, ""
        if self._kind == "ghost":
            return (p.hover if self._hover else None), (p.fg if self._hover else p.muted), ""
        fill = p.hover if self._hover else p.surface
        border = p.accent if self._hover else p.border
        return (theme.blend(fill, p.bg, 0.25) if self._pressed else fill), p.fg, border

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            w, h = int(self["width"]), int(self["height"])
        fill, fg, outline = self._colors()
        if fill:
            round_rect(self, 1, 1, w - 1, h - 1, px(self._radius), fill=fill, outline=outline,
                       width=1 if outline else 0)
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
        round_rect(self, 1, 1, W - 1, H - 1, (H - 2) / 2, fill=p.surface, outline=p.border, width=1)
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


class Select(tk.Canvas):
    """Dropdown bertema: kotak membulat + chevron, daftar pilihan dengan sorotan.

    Pengganti ttk.Combobox yang tampilannya polos. Item berbentuk (nilai, label, hint) —
    hint ditampilkan kecil di bawah label (boleh kosong). get() mengembalikan nilai terpilih.
    """

    MAX_H = 264          # tinggi maksimum daftar (px logis)

    def __init__(self, parent, items, value=None, command=None, size=10, pady=8, bg=None,
                 placeholder="Pilih…"):
        self.items = [(it[0], it[1], it[2] if len(it) > 2 else "") for it in items]
        self._value = value if value is not None else (self.items[0][0] if self.items else "")
        self._command = command
        self._placeholder = placeholder
        self._hover = self._pressed = False
        self._enabled = True
        self._popup = None
        self._font = tkfont.Font(family=FONT, size=size, weight="bold")
        self._hint_font = tkfont.Font(family=FONT, size=max(7, size - 2))
        self._pady = px(pady)
        h = self._font.metrics("linespace") + 2 * self._pady
        super().__init__(parent, width=px(150), height=h, bg=bg or parent["bg"],
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, pressed=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(pressed=True))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    # ---------- nilai ----------
    def get(self):
        return self._value

    def label(self) -> str:
        for v, lab, _h in self.items:
            if v == self._value:
                return lab
        return self._placeholder

    def hint(self) -> str:
        for v, _l, h in self.items:
            if v == self._value:
                return h
        return ""

    def set(self, value):
        self._value = value
        self._draw()

    def configure(self, cnf=None, **kw):
        cnf = dict(cnf or {}, **kw)
        if "state" in cnf:
            self._enabled = str(cnf.pop("state")) != "disabled"
            super().configure(cursor="hand2" if self._enabled else "arrow")
            self._draw()
        if "items" in cnf:
            self.items = list(cnf.pop("items"))
            self._draw()
        if cnf:
            super().configure(**cnf)

    config = configure

    # ---------- gambar ----------
    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, "_" + k, v)
        self._draw()

    def _release(self, e):
        was = self._pressed
        self._set(pressed=False)
        if was and self._enabled and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._open()

    def _draw(self):
        self.delete("all")
        p = theme.cur
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            w, h = int(self["width"]), int(self["height"])
        if not self._enabled:
            fill, border, fg = p.bg, p.border, p.disabled
        elif self._hover or self._popup is not None:
            fill, border, fg = p.surface, p.accent, p.fg
        else:
            fill, border, fg = p.field, p.border, p.fg
        round_rect(self, 1, 1, w - 1, h - 1, px(9), fill=fill, outline=border, width=1)
        self.create_text(px(11), h / 2, text=self.label(), fill=fg, font=self._font,
                         anchor="w", width=max(20, w - px(28)))
        cx, cy = w - px(14), h / 2
        self.create_polygon(cx - px(4), cy - px(2), cx + px(4), cy - px(2), cx, cy + px(3),
                            fill=p.muted if self._enabled else p.disabled, outline="")

    # ---------- daftar pilihan ----------
    @staticmethod
    def _wheel_handler(canvas):
        """Gulir roda mouse untuk isi popup.

        Pengendali ini dilepas saat popup ditutup (`_close`). Dulu handler `bind_all` dibiarkan
        hidup sehingga menembak canvas yang sudah dihancurkan — memunculkan ratusan
        `Tk error: invalid command name ... canvas` di app.log.
        """
        def on_wheel(e):
            if not canvas.winfo_exists():
                return
            try:
                canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
            except tk.TclError:
                pass
        return on_wheel

    def _close(self, _e=None):
        if self._popup is not None:
            try:
                self.unbind_all("<MouseWheel>")     # lepas pengendali roda milik popup ini
            except tk.TclError:
                pass
            try:
                self._popup.destroy()
            except tk.TclError:
                pass
            self._popup = None
            self._draw()

    def _choose(self, value):
        changed = value != self._value
        self._value = value
        self._close()
        self._draw()
        if changed and self._command:
            self._command(value)

    def _open(self):
        if not self._enabled:
            return
        self._close()
        p = theme.cur
        has_hint = any(h for _v, _l, h in self.items)
        row_h = (self._font.metrics("linespace") + px(10)
                 + (self._hint_font.metrics("linespace") + px(3) if has_hint else 0))
        total = len(self.items) * row_h + px(8)
        view_h = min(total, px(self.MAX_H))
        w = max(self.winfo_width(), px(200))
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + px(4)
        if y + view_h > self.winfo_screenheight():
            y = max(0, self.winfo_rooty() - view_h - px(4))
        top = tk.Toplevel(self)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.geometry(f"{w}x{view_h}+{x}+{y}")
        top.configure(bg=p.border)
        _round_popup(top)
        self._popup = top
        inner = tk.Frame(top, bg=p.surface)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        canvas = tk.Canvas(inner, bg=p.surface, highlightthickness=0, bd=0)
        scroll = total > view_h
        bar = tk.Scrollbar(inner, orient="vertical", command=canvas.yview) if scroll else None
        if bar:
            canvas.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        box = tk.Frame(canvas, bg=p.surface)
        canvas.create_window((0, 0), window=box, anchor="nw",
                             width=w - (px(16) if scroll else px(2)))
        for value, lab, hint in self.items:
            self._row(box, p, value, lab, hint)
        box.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))
        if scroll:
            canvas.bind_all("<MouseWheel>", self._wheel_handler(canvas))
        top.bind("<Escape>", self._close)
        top.bind("<FocusOut>", self._close)
        top.focus_force()
        self._draw()

    def _row(self, parent, p, value, lab, hint):
        selected = value == self._value
        row = tk.Frame(parent, bg=p.hover if selected else p.surface, cursor="hand2")
        row.pack(fill="x")
        txt = tk.Frame(row, bg=row["bg"])
        txt.pack(fill="x", padx=px(10), pady=px(5))
        head = tk.Label(txt, text=lab, bg=row["bg"], fg=p.accent if selected else p.fg,
                        font=self._font, anchor="w", justify="left")
        head.pack(fill="x")
        sub = None
        if hint:
            sub = tk.Label(txt, text=hint, bg=row["bg"], fg=p.muted, font=self._hint_font,
                           anchor="w", justify="left", wraplength=px(320))
            sub.pack(fill="x")
        kids = [row, txt, head] + ([sub] if sub else [])

        def paint(bg):
            for w in kids:
                w.config(bg=bg)

        for w in kids:
            w.bind("<Enter>", lambda e: paint(p.hover))
            w.bind("<Leave>", lambda e: paint(p.hover if selected else p.surface))
            w.bind("<ButtonRelease-1>", lambda e, v=value: self._choose(v))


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


class Check(tk.Frame):
    """Sakelar toggle modern bertema sebagai pengganti tk.Checkbutton standar."""

    def __init__(self, parent, text: str, variable: tk.BooleanVar = None, command=None,
                 size: int = 9, fg=None, bg=None, wraplength: int = 0):
        p = theme.cur
        bg_ = bg or parent["bg"]
        super().__init__(parent, bg=bg_, cursor="hand2")
        self.var = variable if variable is not None else tk.BooleanVar(value=False)
        self._command = command
        self._fg = fg or p.fg
        self._hover = False
        sw_w, sw_h = px(32), px(18)
        self.sw = tk.Canvas(self, width=sw_w, height=sw_h, bg=bg_, highlightthickness=0, bd=0,
                            cursor="hand2")
        self.sw.pack(side="left", pady=px(2))
        kw = {"wraplength": px(wraplength)} if wraplength else {}
        self.lbl = tk.Label(self, text=text, bg=bg_, fg=self._fg, font=(FONT, size),
                            anchor="w", justify="left", cursor="hand2", **kw)
        self.lbl.pack(side="left", fill="x", expand=True, padx=(px(8), 0))
        self._trace = self.var.trace_add("write", lambda *_: self._draw())
        for w in (self, self.sw, self.lbl):
            w.bind("<Enter>", lambda _e: self._set_hover(True))
            w.bind("<Leave>", lambda _e: self._set_hover(False))
            w.bind("<ButtonRelease-1>", self._toggle)
        self.bind("<Destroy>", self._cleanup, add="+")
        self._draw()

    def _cleanup(self, _e=None):
        try:
            self.var.trace_remove("write", self._trace)
        except Exception:  # noqa: BLE001
            pass

    def _set_hover(self, flag: bool):
        self._hover = flag
        self._draw()

    def _toggle(self, _e=None):
        self.var.set(not bool(self.var.get()))
        if self._command:
            self._command()

    def _draw(self):
        if not self.sw.winfo_exists():
            return
        self.sw.delete("all")
        p = theme.cur
        on = bool(self.var.get())
        w, h = int(self.sw["width"]), int(self.sw["height"])
        track = (p.accent_hover if self._hover else p.accent) if on else (p.hover if self._hover else p.field)
        outline = "" if on else (p.accent if self._hover else p.border)
        round_rect(self.sw, 1, 1, w - 1, h - 1, (h - 2) / 2, fill=track, outline=outline,
                   width=1 if outline else 0)
        pad = px(3)
        d = h - 2 * pad
        x = (w - pad - d) if on else pad
        knob = p.on_accent if on else (p.fg if self._hover else p.muted)
        self.sw.create_oval(x, pad, x + d, pad + d, fill=knob, outline="")


class Tooltip:
    """Balon keterangan kaca gelap saat kursor diarahkan ke tombol/ikon."""

    def __init__(self, widget, text, delay: int = 420):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._job = None
        self._win = None
        widget.bind("<Enter>", self._arm, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    def _arm(self, _e=None):
        self._cancel()
        self._job = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self._job:
            try:
                self.widget.after_cancel(self._job)
            except Exception:  # noqa: BLE001
                pass
            self._job = None

    def _show(self):
        self._job = None
        msg = self.text() if callable(self.text) else self.text
        if not msg or not self.widget.winfo_exists():
            return
        self._destroy_win()
        p = theme.cur
        top = tk.Toplevel(self.widget)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=p.border)
        inner = tk.Frame(top, bg=p.surface, padx=px(9), pady=px(5))
        inner.pack(padx=1, pady=1)
        tk.Label(inner, text=msg, bg=p.surface, fg=p.fg, font=(FONT, 8),
                 justify="left", wraplength=px(260)).pack()
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        x = self.widget.winfo_rootx() + (self.widget.winfo_width() - w) // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + px(6)
        if y + h > sh - px(8):
            y = self.widget.winfo_rooty() - h - px(6)
        x = max(px(8), min(x, sw - w - px(8)))
        top.geometry(f"+{x}+{max(px(8), y)}")
        _round_popup(top)
        self._win = top

    def _destroy_win(self):
        if self._win is not None:
            try:
                self._win.destroy()
            except Exception:  # noqa: BLE001
                pass
            self._win = None

    def _hide(self, _e=None):
        self._cancel()
        self._destroy_win()


def tooltip(widget, text, delay: int = 420) -> Tooltip:
    return Tooltip(widget, text, delay=delay)
