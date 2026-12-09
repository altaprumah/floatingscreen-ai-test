"""
Proteksi privasi lokal untuk Floating AI (tanpa tkinter).

Dua mekanisme, keduanya berjalan **sebelum** data meninggalkan komputer:

A. Zona masking gambar — kotak area yang selalu ditutup (mis. kolom nama/NIK di KTP digital,
   chat pribadi, atau daftar nilai) pada screenshot sebelum dikirim ke Gemini.
B. Sensor teks sensitif — email, token/API key, nomor telepon, NIK/nomor kartu, dan nilai
   setelah kata kunci seperti "password:" diganti placeholder sebelum dikirim.

Placeholder bersifat konsisten (nilai sama -> placeholder sama) dan bisa dipulihkan kembali
lewat `unredact_text()`, sehingga hasil parafrase tetap utuh bagi pengguna.

Modul ini hanya memakai pustaka standar + Pillow. Tidak mengimpor tkinter.
"""

import re

# ============================== A. ZONA MASKING ==============================

STYLES = {"solid": "Kotak hitam", "pixelate": "Piksel kasar", "blur": "Kabur"}
DEFAULT_STYLE = "solid"
MASK_COLOR = (12, 12, 14)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0 else (1.0 if v > 1 else v)


def normalize_box(box):
    """Rapikan satu zona [x1,y1,x2,y2] ternormalisasi: urutkan & jepit ke 0..1.

    Mengembalikan (x1, y1, x2, y2) dengan x1<x2 dan y1<y2, atau None bila tidak valid.
    """
    try:
        vals = [float(v) for v in box][:4]
    except (TypeError, ValueError):
        return None
    if len(vals) != 4:
        return None
    x1, y1, x2, y2 = (_clamp01(v) for v in vals)
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    return (x1, y1, x2, y2)


def normalize_zones(zones) -> list:
    """Bersihkan daftar zona dari config (buang yang rusak/kosong)."""
    out = []
    for z in zones or []:
        nb = normalize_box(z)
        if nb and (nb[2] - nb[0]) > 0.001 and (nb[3] - nb[1]) > 0.001:
            out.append(list(nb))
    return out


def norm_to_pixels(box, screen_w: int, screen_h: int):
    """Koordinat ternormalisasi (0..1) -> koordinat piksel (x1, y1, x2, y2)."""
    nb = normalize_box(box)
    if nb is None or screen_w <= 0 or screen_h <= 0:
        return None
    x1, y1, x2, y2 = nb
    px1, py1 = int(round(x1 * screen_w)), int(round(y1 * screen_h))
    px2, py2 = int(round(x2 * screen_w)), int(round(y2 * screen_h))
    px1, px2 = max(0, min(px1, screen_w)), max(0, min(px2, screen_w))
    py1, py2 = max(0, min(py1, screen_h)), max(0, min(py2, screen_h))
    if px2 <= px1 or py2 <= py1:
        return None
    return (px1, py1, px2, py2)


def pixels_to_norm(box, screen_w: int, screen_h: int):
    """Koordinat piksel -> ternormalisasi (dipakai saat pengguna memilih zona baru)."""
    if screen_w <= 0 or screen_h <= 0:
        return None
    try:
        x1, y1, x2, y2 = [float(v) for v in box][:4]
    except (TypeError, ValueError):
        return None
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1
    return [round(max(0.0, min(1.0, x1 / screen_w)), 4),
            round(max(0.0, min(1.0, y1 / screen_h)), 4),
            round(max(0.0, min(1.0, x2 / screen_w)), 4),
            round(max(0.0, min(1.0, y2 / screen_h)), 4)]


def _pixelate(region, strength: int = 12):
    """Buat area jadi blok-blok kasar (isi asli tidak lagi terbaca)."""
    w, h = region.size
    small_w = max(1, w // max(2, strength))
    small_h = max(1, h // max(2, strength))
    return region.resize((small_w, small_h)).resize((w, h), 0)   # 0 = NEAREST


def apply_mask_zones(img, zones, style: str = DEFAULT_STYLE, color=MASK_COLOR):
    """Tutup zona terlarang pada **salinan** gambar; gambar asli tidak diubah.

    zones: daftar [x1,y1,x2,y2] ternormalisasi 0..1 terhadap lebar/tinggi gambar.
    style: "solid" (kotak gelap), "pixelate" (blok kasar), atau "blur".
    Mengembalikan gambar baru (Pillow). Tanpa zona valid -> salinan apa adanya.
    """
    out = img.copy()
    zs = normalize_zones(zones)
    if not zs:
        return out
    from PIL import ImageDraw
    w, h = out.size
    draw = ImageDraw.Draw(out)
    for z in zs:
        box = norm_to_pixels(z, w, h)
        if box is None:
            continue
        if style == "pixelate":
            out.paste(_pixelate(out.crop(box)), box[:2])
        elif style == "blur":
            from PIL import ImageFilter
            radius = max(6, min(w, h) // 60)
            out.paste(out.crop(box).filter(ImageFilter.GaussianBlur(radius)), box[:2])
        else:
            draw.rectangle(box, fill=color)
    return out


# ============================== B. SENSOR TEKS ==============================

# Urutan penting: pola paling spesifik lebih dulu agar tidak saling menimpa.
_TOKEN = [
    ("TOKEN", re.compile(r"\bAIza[0-9A-Za-z_\-]{16,}")),
    ("TOKEN", re.compile(r"\bsk-ant-[0-9A-Za-z_\-]{16,}")),
    ("TOKEN", re.compile(r"\bsk-(?:proj-)?[0-9A-Za-z_\-]{16,}")),
    ("TOKEN", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{16,}")),
    ("TOKEN", re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}")),
    ("TOKEN", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}")),
    ("TOKEN", re.compile(r"\bgsk_[0-9A-Za-z]{16,}")),
    ("TOKEN", re.compile(r"\bxai-[0-9A-Za-z]{16,}")),
    ("TOKEN", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),  # JWT
    ("TOKEN", re.compile(r"\bBearer\s+[0-9A-Za-z._\-]{12,}", re.I)),
]

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")

# password: xxx / token = xxx / secret: "xxx"
_SECRET = re.compile(
    r"(?i)\b(password|passwd|pwd|passphrase|token|secret|api[\s_-]?key|kunci[\s_-]?api|"
    r"client[\s_-]?secret)\b\s*[:=]\s*(\"[^\"]{2,}\"|'[^']{2,}'|[^\s,;]{2,})")

_DIGITS = re.compile(r"(?<![\w.,])(\+?\d[\d\s\-]{7,}\d)(?![\w])")
_INTL_PHONE = re.compile(r"\+\d{9,15}(?!\d)")
_ID_PHONE = re.compile(r"(?<![\w+])(\+\d{1,3}[\s\-]?)?(\(?0\d{2,3}\)?[\s\-]?)?\d{3,4}[\s\-]?\d{3,4}(?![\w])")


def _digits_only(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _valid_phone(raw: str) -> bool:
    """Nomor telepon: bukan tahun/harga pendek. Nomor berawalan + boleh lebih panjang."""
    d = _digits_only(raw)
    s = (raw or "").strip()
    if s.startswith("+"):
        return 9 <= len(d) <= 15
    if d.startswith("0"):
        return 9 <= len(d) <= 13
    return 10 <= len(d) <= 12


def _valid_long_number(raw: str) -> bool:
    """NIK / nomor kartu: 13–16 digit. Angka pendek (tahun, harga) tidak ikut."""
    d = _digits_only(raw)
    if not (13 <= len(d) <= 16):
        return False
    if len(set(d)) == 1:            # 0000000000000 -> bukan data pribadi
        return False
    return True


def _collect(text: str) -> list:
    """Kumpulkan semua temuan: [(start, end, kategori, nilai_asli)] tanpa tumpang tindih."""
    found = []
    taken = []                      # rentang yang sudah dipakai

    def put(s, e, cat, val):
        if all(e <= s0 or s >= e0 for s0, e0 in taken):
            taken.append((s, e))
            found.append((s, e, cat, val))

    # 1. token / API key (paling khas)
    for cat, rx in _TOKEN:
        for m in rx.finditer(text):
            put(m.start(), m.end(), cat, m.group(0))

    # 2. nilai setelah kata kunci password/secret
    for m in _SECRET.finditer(text):
        raw = m.group(2)
        quote = 1 if raw[:1] in "\"'" else 0
        core = raw.strip("\"'")
        if core:
            put(m.start(2) + quote, m.start(2) + quote + len(core), "SECRET", core)

    # 3. email
    for m in _EMAIL.finditer(text):
        put(m.start(), m.end(), "EMAIL", m.group(0))

    # 4. nomor telepon (didahulukan agar +62... tidak terbaca sebagai NIK)
    for m in _INTL_PHONE.finditer(text):
        put(m.start(), m.end(), "PHONE", m.group(0))
    for m in _ID_PHONE.finditer(text):
        if _valid_phone(m.group(0)):
            put(m.start(), m.end(), "PHONE", m.group(0))

    # 5. angka panjang (NIK / nomor kartu)
    for m in _DIGITS.finditer(text):
        if _valid_long_number(m.group(0)):
            put(m.start(), m.end(), "NIK", m.group(0))

    found.sort(key=lambda x: x[0])
    return found


def redact_text(text: str):
    """Ganti data sensitif dengan placeholder konsisten.

    Mengembalikan (masked_text, mapping) dengan mapping = {placeholder: nilai_asli}.
    Nilai yang sama selalu mendapat placeholder yang sama.
    """
    if not text:
        return text or "", {}
    found = _collect(text)
    if not found:
        return text, {}

    mapping, by_value, counters = {}, {}, {}
    pieces, last = [], 0
    for start, end, cat, val in found:
        placeholder = by_value.get(val)
        if placeholder is None:
            counters[cat] = counters.get(cat, 0) + 1
            placeholder = f"[{cat}_{counters[cat]}]"
            by_value[val] = placeholder
            mapping[placeholder] = val
        pieces.append(text[last:start])
        pieces.append(placeholder)
        last = end
    pieces.append(text[last:])
    return "".join(pieces), mapping


def unredact_text(text: str, mapping) -> str:
    """Kembalikan placeholder pada jawaban AI menjadi nilai aslinya (lokal, tanpa jaringan)."""
    if not text or not mapping:
        return text or ""
    out = text
    # placeholder terpanjang dulu supaya [EMAIL_10] tidak merusak [EMAIL_1]
    for ph in sorted(mapping, key=len, reverse=True):
        if ph in out:
            out = out.replace(ph, str(mapping[ph]))
    return out


def count_redactions(mapping) -> int:
    """Jumlah data berbeda yang disamarkan (untuk pesan status)."""
    return len(mapping or {})


def summary(mapping) -> str:
    """Ringkasan singkat untuk status, mis. '2 data sensitif disamarkan'."""
    n = count_redactions(mapping)
    return f"{n} data sensitif disamarkan" if n else ""


def contains_placeholder(text: str) -> bool:
    """True bila teks masih mengandung placeholder."""
    return bool(re.search(r"\[(?:TOKEN|EMAIL|PHONE|NIK|SECRET)_\d+\]", text or ""))


def zones_summary(zones) -> str:
    """Ringkasan jumlah zona aktif untuk UI, mis. '2 zona aktif'."""
    n = len(normalize_zones(zones))
    return f"{n} zona aktif" if n else "belum ada zona"

