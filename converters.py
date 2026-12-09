"""
Mesin konversi file untuk Floating AI (ala iLovePDF, tetapi berjalan di komputermu).

Teks / Markdown (lokal):   PDF berteks, DOCX, PPTX, XLSX, CSV/TSV, JSON, TXT -> Markdown
Ke PDF:                    gambar, TXT, MD, CSV, JSON, DOCX, PPTX, XLSX -> PDF  (+ gabung jadi satu PDF)
Dari PDF:                  PDF -> gambar PNG/JPG, teks, Word (teks saja)
Alat PDF:                  pisah, ambil halaman, putar, kompres
Via Gemini (butuh key):    gambar (OCR) dan PDF scan -> Markdown

Modul ini sengaja tidak bergantung pada tkinter, jadi mudah dites sendiri.
"""

import av
import csv
import html
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

log = logging.getLogger("floatingai")

MAX_TABLE_ROWS = 500
AI_MAX_BYTES = 18 * 1024 * 1024      # batas aman request inline ke Gemini

LOCAL_EXT = {".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".tsv", ".json", ".txt", ".md"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AI_EXT = {".pdf"} | IMAGE_EXT
MEDIA_EXT = set(av.VIDEO_EXT) | set(av.AUDIO_EXT)
SUPPORTED = LOCAL_EXT | IMAGE_EXT
DIALOG_PATTERN = " ".join(f"*{e}" for e in sorted(SUPPORTED | MEDIA_EXT))

CONVERT_PROMPT = (
    "Konversi isi file ini menjadi Markdown yang rapi dan setia pada aslinya: "
    "pertahankan judul (#), daftar, tabel (format tabel Markdown), dan urutan teks. "
    "Jangan meringkas dan jangan menambah komentar sendiri. Jika ada gambar atau "
    "diagram, tulis deskripsi singkat dalam kurung siku, misalnya [Gambar: ...]. "
    "Tulis HANYA hasil Markdown.")


# ============================== UTILITAS ==============================
def read_text(path) -> str:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def table_md(rows) -> str:
    """Ubah baris-baris data menjadi tabel Markdown (baris pertama = header)."""
    rows = [list(r) for r in rows if r is not None]
    if not rows:
        return ""
    width = max(len(r) for r in rows)

    def cell(v):
        s = "" if v is None else str(v)
        return s.replace("\r", " ").replace("\n", "<br>").replace("|", "\\|").strip()

    norm = [[cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(norm[0]) + " |",
             "| " + " | ".join(["---"] * width) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join(lines)


def strip_fence(text: str) -> str:
    """Buang pembungkus ```markdown ... ``` yang kadang ditambahkan model."""
    m = re.match(r"^```(?:markdown|md)?[ \t]*\n(.*)\n```$", text.strip(), flags=re.S)
    return m.group(1).strip() if m else text.strip()


def unique_path(folder, stem: str, suffix: str = ".md") -> Path:
    p = Path(folder) / f"{stem}{suffix}"
    n = 1
    while p.exists():
        p = Path(folder) / f"{stem} ({n}){suffix}"
        n += 1
    return p


def write_md(src, md: str, folder=None) -> Path:
    """Simpan hasil di samping file asli (atau di folder lain) tanpa menimpa file lain."""
    src = Path(src)
    target = unique_path(folder or src.parent, src.stem)
    target.write_text(md, encoding="utf-8")
    return target


# ============================== PDF ==============================
def _tidy_pdf_text(t: str) -> str:
    t = t.replace("\r", "")
    t = re.sub(r"-\n(?=[a-z])", "", t)                       # sambung kata yang terpotong
    t = re.sub(r"^[ \t]*[•●▪◦‣·][ \t]*", "- ", t, flags=re.M)  # simbol bullet -> daftar
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def pdf_to_md(path) -> str:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("PDF dikunci dengan kata sandi.")
    parts, any_text = [], False
    for i, page in enumerate(reader.pages, 1):
        text = _tidy_pdf_text(page.extract_text() or "")
        any_text = any_text or bool(text)
        parts.append(f"## Halaman {i}\n\n{text}" if text
                     else f"## Halaman {i}\n\n*(tidak ada teks pada halaman ini)*")
    if not any_text:
        raise ValueError("Tidak ada teks yang bisa dibaca (kemungkinan PDF hasil scan). "
                         "Coba centang \"Pakai AI\".")
    return "\n\n".join(parts)


# ============================== DOCX ==============================
def _docx_runs(para) -> str:
    out = []
    for run in para.runs:
        t = run.text
        if not t:
            continue
        core = t.strip()
        if not core:
            out.append(t)
            continue
        lead, trail = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
        if run.bold and run.italic:
            core = f"***{core}***"
        elif run.bold:
            core = f"**{core}**"
        elif run.italic:
            core = f"*{core}*"
        out.append(lead + core + trail)
    formatted = "".join(out).strip()
    plain = para.text.strip()
    # jika ada teks di luar runs (mis. hyperlink), pakai teks polos agar tidak ada yang hilang
    return formatted if formatted.replace("*", "") == plain.replace("*", "") else plain


def _docx_para(para):
    text = _docx_runs(para)
    if not text:
        return None
    style = (para.style.name if para.style is not None else "") or ""
    m = re.match(r"Heading\s*(\d)", style, flags=re.I)
    if m:
        return "#" * min(6, int(m.group(1))) + " " + text.replace("*", "")
    if style.lower() == "title":
        return "# " + text.replace("*", "")
    ppr = para._p.pPr
    num = ppr.numPr if ppr is not None else None
    if num is not None or "list" in style.lower():
        level = 0
        if num is not None and num.ilvl is not None and num.ilvl.val is not None:
            level = int(num.ilvl.val)
        marker = "1." if "number" in style.lower() else "-"
        return "  " * level + f"{marker} {text}"
    return text


def docx_to_md(path) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(str(path))
    blocks = []
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            line = _docx_para(Paragraph(child, d))
            if line:
                blocks.append(line)
        elif tag == "tbl":
            tbl = Table(child, d)
            blocks.append(table_md([[c.text for c in row.cells] for row in tbl.rows]))
    # daftar berurutan dirapatkan, blok lain dipisah baris kosong
    md, prev_list = "", False
    for b in blocks:
        is_list = bool(re.match(r"\s*(-|\d+\.) ", b))
        md += (("\n" if prev_list and is_list else "\n\n") if md else "") + b
        prev_list = is_list
    return md.strip()


# ============================== PPTX ==============================
def _pptx_walk(shapes):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    for shp in shapes:
        if shp.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _pptx_walk(shp.shapes)
        else:
            yield shp


def pptx_to_md(path) -> str:
    from pptx import Presentation
    prs = Presentation(str(path))
    out = []
    for i, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title
        title = title_shape.text_frame.text.strip() if title_shape is not None else ""
        out.append(f"## Slide {i}" + (f": {title}" if title else ""))
        for shp in _pptx_walk(slide.shapes):
            if title_shape is not None and shp.shape_id == title_shape.shape_id:
                continue
            if getattr(shp, "has_table", False) and shp.has_table:
                out.append(table_md([[c.text for c in r.cells] for r in shp.table.rows]))
            elif shp.has_text_frame:
                lines = []
                for p in shp.text_frame.paragraphs:
                    t = "".join(r.text for r in p.runs).strip()
                    if t:
                        lines.append("  " * p.level + f"- {t}")
                if lines:
                    out.append("\n".join(lines))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                out.append("> **Catatan:** " + notes.replace("\n", "\n> "))
    return "\n\n".join(out).strip()


# ============================== XLSX / CSV / lainnya ==============================
def xlsx_to_md(path) -> str:
    import openpyxl
    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    try:
        out = []
        for ws in wb.worksheets:
            rows = [["" if c is None else str(c) for c in r]
                    for r in ws.iter_rows(values_only=True)]
            rows = [r for r in rows if any(x.strip() for x in r)]
            if not rows:
                continue
            note = ""
            if len(rows) > MAX_TABLE_ROWS:
                note = f"\n\n*(hanya {MAX_TABLE_ROWS} baris pertama dari {len(rows)} yang ditampilkan)*"
                rows = rows[:MAX_TABLE_ROWS]
            out.append(f"## {ws.title}\n\n{table_md(rows)}{note}")
        if not out:
            raise ValueError("Tidak ada data pada file Excel ini.")
        return "\n\n".join(out)
    finally:
        wb.close()


def csv_to_md(path) -> str:
    text = read_text(path)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(x.strip() for x in r)]
    if not rows:
        raise ValueError("File CSV kosong.")
    note = ""
    if len(rows) > MAX_TABLE_ROWS:
        note = f"\n\n*(hanya {MAX_TABLE_ROWS} baris pertama dari {len(rows)} yang ditampilkan)*"
        rows = rows[:MAX_TABLE_ROWS]
    return table_md(rows) + note


def json_to_md(path) -> str:
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON tidak valid: {e}") from e
    return "```json\n" + json.dumps(data, indent=2, ensure_ascii=False) + "\n```"


# ============================== PINTU MASUK ==============================
def convert_local(path) -> str:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        return pdf_to_md(path)
    if ext == ".docx":
        return docx_to_md(path)
    if ext == ".pptx":
        return pptx_to_md(path)
    if ext == ".xlsx":
        return xlsx_to_md(path)
    if ext in (".csv", ".tsv"):
        return csv_to_md(path)
    if ext == ".json":
        return json_to_md(path)
    if ext in (".txt", ".md"):
        return read_text(path).strip()
    raise ValueError(f"Format {ext or 'tanpa ekstensi'} belum didukung.")


def convert_with_ai(client, model: str, path) -> str:
    """PDF dan gambar -> Markdown lewat model AI (penyedia apa pun)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        from ai import Part
        data = path.read_bytes()
        if len(data) > AI_MAX_BYTES:
            raise ValueError("PDF terlalu besar untuk mode AI (maks sekitar 18 MB). "
                             "Matikan opsi AI untuk konversi lokal.")
        part = Part.from_bytes(data, "application/pdf")
    elif ext in IMAGE_EXT:
        from PIL import Image
        img = Image.open(path)
        img.load()
        img = img.convert("RGB")
        img.thumbnail((3000, 3000))
        part = img
    else:
        raise ValueError("Mode AI hanya untuk PDF dan gambar.")
    resp = client.models.generate_content(model=model, contents=[part, CONVERT_PROMPT])
    text = (resp.text or "").strip()
    if not text:
        raise ValueError("Gemini tidak mengembalikan teks.")
    return strip_fence(text)


# =====================================================================
#                        ALAT KONVERSI (ala iLovePDF)
# =====================================================================
OFFICE_EXT = {".docx", ".pptx", ".xlsx"}
TEXTY_EXT = {".txt", ".md", ".csv", ".tsv", ".json"}
TOPDF_EXT = IMAGE_EXT | OFFICE_EXT | TEXTY_EXT


@dataclass
class Result:
    """Hasil satu pekerjaan: teks (Markdown) dan/atau file hasil, atau error."""
    src: Path
    text: str | None = None
    files: list = field(default_factory=list)
    note: str = ""
    error: str | None = None


@dataclass
class Ctx:
    """Pengaturan satu kali jalan (tanpa ketergantungan ke GUI)."""
    get_client: Callable | None = None      # -> klien Gemini (boleh melempar ValueError)
    model: str = ""
    use_ai: bool = False
    autosave: bool = False
    pages: str = ""
    format_error: Callable = str            # ubah exception AI -> pesan ramah


@dataclass(frozen=True)
class Tool:
    key: str
    label: str
    accepts: frozenset
    accepts_label: str
    kind: str                # "text" (ada pratinjau Markdown) | "files" (menghasilkan file)
    fn: Callable
    hint: str = ""
    opts: tuple = ()         # opsi yang ditampilkan: "ai", "autosave", "pages"
    group: bool = False      # True = semua file diproses sekaligus (mis. gabung)


def unique_dir(folder, name: str) -> Path:
    p = Path(folder) / name
    n = 1
    while p.exists():
        p = Path(folder) / f"{name} ({n})"
        n += 1
    p.mkdir(parents=True)
    return p


def fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def open_folder(path) -> None:
    """Buka folder (atau tampilkan file di Explorer/Finder)."""
    path = Path(path)
    if sys.platform == "win32":
        if path.is_file():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            os.startfile(str(path))  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)] if path.is_file() else ["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path if path.is_dir() else path.parent)])


# ---------- PDF: pembantu ----------
def _open_pdf(path):
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("PDF dikunci dengan kata sandi.")
    return reader


def parse_pages(spec: str, total: int) -> list:
    """'1-3,5,8-' -> daftar indeks halaman (0-based). Melempar ValueError jika salah."""
    spec = (spec or "").replace(" ", "")
    if not spec:
        raise ValueError("Isi nomor halaman, misalnya 1-3,5")
    out = []
    for part in spec.split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)", part)
        if m and (m.group(1) or m.group(2)):
            a, b = int(m.group(1) or 1), int(m.group(2) or total)
        elif part.isdigit():
            a = b = int(part)
        else:
            raise ValueError(f"Format halaman tidak dikenali: '{part}'")
        if a < 1 or b < a or b > total:
            raise ValueError(f"Halaman '{part}' di luar jangkauan (PDF ini {total} halaman).")
        out.extend(range(a - 1, b))
    return out


# ---------- gambar -> PDF ----------
def images_to_pdf(paths, out) -> None:
    from PIL import Image
    imgs = []
    for p in paths:
        im = Image.open(p)
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, "white")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        imgs.append(im)
    if not imgs:
        raise ValueError("Tidak ada gambar.")
    imgs[0].save(str(out), "PDF", save_all=True, append_images=imgs[1:], resolution=150.0)


# ---------- teks / Markdown -> PDF (reportlab) ----------
_FONTS = {}


def _register_fonts():
    """Daftarkan font Unicode dari sistem (Segoe UI / Arial / DejaVu); jika tidak ada, pakai Helvetica."""
    if _FONTS:
        return _FONTS["base"], _FONTS["mono"]
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
            Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental")]
    families = [("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
                ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
                ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf",
                 "DejaVuSans-BoldOblique.ttf")]
    base, mono = "Helvetica", "Courier"
    done = False
    for names in families:
        for d in dirs:
            if done or not all((d / n).exists() for n in names):
                continue
            try:
                keys = ("FAI", "FAI-Bold", "FAI-Italic", "FAI-BoldItalic")
                for key, n in zip(keys, names):
                    pdfmetrics.registerFont(TTFont(key, str(d / n)))
                pdfmetrics.registerFontFamily("FAI", normal="FAI", bold="FAI-Bold",
                                              italic="FAI-Italic", boldItalic="FAI-BoldItalic")
                base, done = "FAI", True
            except Exception:  # noqa: BLE001
                continue
    for d, n in ((dirs[0], "consola.ttf"), (dirs[1], "DejaVuSansMono.ttf")):
        if (d / n).exists():
            try:
                pdfmetrics.registerFont(TTFont("FAI-Mono", str(d / n)))
                mono = "FAI-Mono"
                break
            except Exception:  # noqa: BLE001
                continue
    _FONTS.update(base=base, mono=mono)
    return base, mono


def _inline(s: str, mono: str = "Courier") -> str:
    """Markdown inline -> markup mini reportlab."""
    s = html.escape(s, quote=False)
    s = s.replace("&lt;br&gt;", "<br/>").replace("&lt;br/&gt;", "<br/>")
    s = re.sub(r"`([^`]+)`", lambda m: f'<font name="{mono}">{m.group(1)}</font>', s)
    s = re.sub(r"\*\*\*(.+?)\*\*\*", r"<b><i>\1</i></b>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" color="#1a56db">\1</a>', s)
    return s


def markdown_to_pdf(text: str, out, title: str = "", plain: bool = False) -> None:
    """Render Markdown sederhana (judul, daftar, tabel, kode, kutipan) atau teks polos ke PDF A4."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (HRFlowable, Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)

    base, mono = _register_fonts()
    body = ParagraphStyle("body", fontName=base, fontSize=10.5, leading=15, spaceAfter=6)
    sizes = {1: 20, 2: 16, 3: 13.5, 4: 12, 5: 11, 6: 10.5}
    heads = {n: ParagraphStyle(f"h{n}", parent=body, fontSize=sz, leading=sz + 5,
                               spaceBefore=10 if n <= 2 else 6, spaceAfter=6)
             for n, sz in sizes.items()}
    code_style = ParagraphStyle("code", parent=body, fontName=mono, fontSize=9, leading=12,
                                backColor=colors.HexColor("#f3f3f3"), borderPadding=4,
                                spaceBefore=4, spaceAfter=8)
    quote = ParagraphStyle("quote", parent=body, leftIndent=14, textColor=colors.HexColor("#555555"))
    cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=12, spaceAfter=0)
    avail = A4[0] - 4 * cm

    def li_style(level):
        return ParagraphStyle(f"li{level}", parent=body, leftIndent=18 + 14 * level,
                              bulletIndent=6 + 14 * level, spaceAfter=2)

    def code_line(l):
        l = html.escape(l, quote=False)
        return re.sub(r"^( +)", lambda m: "&nbsp;" * len(m.group(1)), l)

    def make_table(rows):
        n = max(len(r) for r in rows)
        data = [[Paragraph(f"<b>{_inline(c, mono)}</b>" if ri == 0 else _inline(c, mono), cell)
                 for c in r + [""] * (n - len(r))] for ri, r in enumerate(rows)]
        t = Table(data, colWidths=[avail / n] * n, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    story = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if plain:
        para = []
        for line in lines + [""]:
            if line.strip():
                para.append(line.rstrip())
            elif para:
                story.append(Paragraph("<br/>".join(
                    html.escape(x, quote=False) for x in para), body))
                para = []
    else:
        para, i = [], 0

        def flush():
            nonlocal para
            if para:
                story.append(Paragraph(_inline(" ".join(para), mono), body))
                para = []

        while i < len(lines):
            line = lines[i]
            s = line.strip()
            m = None
            if s.startswith("```"):
                flush()
                i += 1
                code = []
                while i < len(lines) and not lines[i].strip().startswith("```"):
                    code.append(lines[i])
                    i += 1
                i += 1
                story.append(Paragraph("<br/>".join(code_line(l) for l in code) or "&nbsp;", code_style))
                continue
            if s.startswith("|"):
                flush()
                rows = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    if not re.fullmatch(r"[\s|:\-]+", lines[i].strip()):
                        rows.append([c.strip().replace("\\|", "|") for c in
                                     re.split(r"(?<!\\)\|", lines[i].strip().strip("|"))])
                    i += 1
                if rows:
                    story += [make_table(rows), Spacer(1, 8)]
                continue
            m = re.match(r"^(#{1,6})\s+(.*)$", s)
            if m:
                flush()
                story.append(Paragraph(f"<b>{_inline(m.group(2), mono)}</b>", heads[len(m.group(1))]))
            elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", s):
                flush()
                story.append(HRFlowable(width="100%", thickness=0.6, color=colors.grey,
                                        spaceBefore=4, spaceAfter=8))
            elif re.match(r"^(\s*)([-*+])\s+(.*)$", line):
                m = re.match(r"^(\s*)([-*+])\s+(.*)$", line)
                flush()
                story.append(Paragraph(_inline(m.group(3), mono), li_style(len(m.group(1)) // 2),
                                       bulletText="•"))
            elif re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", line):
                m = re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", line)
                flush()
                story.append(Paragraph(_inline(m.group(3), mono), li_style(len(m.group(1)) // 2),
                                       bulletText=f"{m.group(2)}."))
            elif s.startswith(">"):
                flush()
                story.append(Paragraph(_inline(s.lstrip("> "), mono), quote))
            elif not s:
                flush()
            else:
                para.append(s)
            i += 1
        flush()
    if not story:
        story.append(Paragraph("(dokumen kosong)", body))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(base, 8)
        canvas.setFillGray(0.5)
        canvas.drawCentredString(A4[0] / 2, 1.1 * cm, f"Halaman {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                      topMargin=2 * cm, bottomMargin=2 * cm, title=title,
                      author="Floating AI").build(story, onFirstPage=footer, onLaterPages=footer)


# ---------- Office -> PDF (Microsoft Office / LibreOffice / versi sederhana) ----------
_PS_WORD = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Word.Application
$app.Visible = $false; $app.DisplayAlerts = 0
try {
  $doc = $app.Documents.Open($env:FAI_SRC, $false, $true)
  $doc.ExportAsFixedFormat($env:FAI_OUT, 17)
  $doc.Close([ref]0)
} finally { $app.Quit() }
"""
_PS_POWERPOINT = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
  $pres = $app.Presentations.Open($env:FAI_SRC, -1, 0, 0)
  $pres.SaveAs($env:FAI_OUT, 32)
  $pres.Close()
} finally { $app.Quit() }
"""
_PS_EXCEL = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Excel.Application
$app.Visible = $false; $app.DisplayAlerts = $false
try {
  $wb = $app.Workbooks.Open($env:FAI_SRC, 0, $true)
  $wb.ExportAsFixedFormat(0, $env:FAI_OUT)
  $wb.Close($false)
} finally { $app.Quit() }
"""
_PS_SCRIPTS = {".docx": _PS_WORD, ".pptx": _PS_POWERPOINT, ".xlsx": _PS_EXCEL}


def _no_window_flags() -> int:
    return 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW


def _office_com(src: Path, out: Path) -> None:
    env = dict(os.environ, FAI_SRC=str(src.resolve()), FAI_OUT=str(out.resolve()))
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", _PS_SCRIPTS[src.suffix.lower()]],
                       env=env, capture_output=True, text=True, timeout=180,
                       creationflags=_no_window_flags())
    if p.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        msg = (p.stderr or p.stdout or "tidak ada pesan").strip().splitlines()
        raise RuntimeError(f"Microsoft Office gagal: {msg[0][:160] if msg else 'tidak ada pesan'}")


def find_libreoffice():
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            c = Path(base) / "LibreOffice" / "program" / "soffice.exe"
            if c.exists():
                return str(c)
    return None


def _libreoffice(exe: str, src: Path, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(src)],
                           capture_output=True, text=True, timeout=240,
                           creationflags=_no_window_flags())
        produced = Path(tmp) / (src.stem + ".pdf")
        if not produced.exists() or produced.stat().st_size == 0:
            msg = (p.stderr or p.stdout or "tidak ada pesan").strip().splitlines()
            raise RuntimeError(f"LibreOffice gagal: {msg[0][:160] if msg else 'tidak ada pesan'}")
        shutil.move(str(produced), str(out))


def office_to_pdf(src: Path, out: Path) -> str:
    """DOCX/PPTX/XLSX -> PDF. Mengembalikan keterangan mesin yang dipakai."""
    if sys.platform == "win32":
        try:
            _office_com(src, out)
            return "via Microsoft Office"
        except Exception:  # noqa: BLE001
            out.unlink(missing_ok=True)
    lo = find_libreoffice()
    if lo:
        try:
            _libreoffice(lo, src, out)
            return "via LibreOffice"
        except Exception:  # noqa: BLE001
            out.unlink(missing_ok=True)
    markdown_to_pdf(convert_local(src), out, title=src.stem)
    return "versi sederhana (Office/LibreOffice tidak ditemukan: tata letak & gambar asli tidak dipertahankan)"


def file_to_pdf(src: Path, out: Path) -> str:
    """Satu file apa pun yang didukung -> PDF. Mengembalikan catatan (boleh kosong)."""
    ext = src.suffix.lower()
    if ext in IMAGE_EXT:
        images_to_pdf([src], out)
        return ""
    if ext == ".pdf":
        shutil.copyfile(src, out)
        return ""
    if ext in OFFICE_EXT:
        return office_to_pdf(src, out)
    if ext == ".txt":
        markdown_to_pdf(read_text(src), out, title=src.stem, plain=True)
    else:
        markdown_to_pdf(convert_local(src), out, title=src.stem)
    return ""


# ---------- fungsi alat ----------
def tool_md(paths, ctx: Ctx):
    p = paths[0]
    ext = p.suffix.lower()
    if ext in IMAGE_EXT or (ctx.use_ai and ext in AI_EXT):
        if ctx.get_client is None:
            raise ValueError("Mode AI tidak tersedia.")
        client = ctx.get_client()
        try:
            md = convert_with_ai(client, ctx.model, p)
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001
            raise ValueError(ctx.format_error(e)) from e
    else:
        md = convert_local(p)
    saved = write_md(p, md) if (ctx.autosave and ext != ".md") else None
    return [Result(p, text=md, files=[saved] if saved else [])]


def tool_topdf(paths, ctx: Ctx):
    p = paths[0]
    out = unique_path(p.parent, p.stem, ".pdf")
    note = file_to_pdf(p, out)
    return [Result(p, files=[out], note=note)]


def tool_merge(paths, ctx: Ctx):
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    notes = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, p in enumerate(paths):
            if p.suffix.lower() == ".pdf":
                reader = _open_pdf(p)
            else:
                t = Path(tmp) / f"{i:03d}_{p.stem}.pdf"
                n = file_to_pdf(p, t)
                if n and "sederhana" in n:
                    notes.append(f"{p.name}: {n.split(' (')[0]}")
                reader = PdfReader(str(t))
            writer.append(reader)
        out = unique_path(paths[0].parent, "gabungan", ".pdf")
        writer.write(str(out))
        pages = len(writer.pages)
    writer.close()
    note = f"{len(paths)} file digabung, {pages} halaman"
    return [Result(paths[0], files=[out], note=note + (" · " + "; ".join(notes) if notes else ""))]


def tool_pdf_images(fmt: str):
    def run(paths, ctx: Ctx):
        import pypdfium2 as pdfium
        src = paths[0]
        try:
            pdf = pdfium.PdfDocument(str(src))
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"PDF tidak bisa dibuka ({e}).") from e
        folder = unique_dir(src.parent, f"{src.stem} - gambar")
        files = []
        try:
            n = len(pdf)
            for i in range(n):
                img = pdf[i].render(scale=2.0).to_pil()
                target = folder / f"{src.stem}_hal-{i + 1:03d}.{fmt}"
                if fmt == "jpg":
                    img.convert("RGB").save(target, quality=90)
                else:
                    img.save(target)
                files.append(target)
        finally:
            pdf.close()
        return [Result(src, files=files, note=f"{n} halaman → folder \"{folder.name}\"")]
    return run


def tool_pdf_txt(paths, ctx: Ctx):
    src = paths[0]
    reader = _open_pdf(src)
    parts, any_text = [], False
    for i, page in enumerate(reader.pages, 1):
        t = _tidy_pdf_text(page.extract_text() or "")
        any_text = any_text or bool(t)
        parts.append(f"--- Halaman {i} ---\n{t}")
    if not any_text:
        raise ValueError("Tidak ada teks yang bisa dibaca (kemungkinan PDF hasil scan). "
                         "Gunakan \"Ke Markdown\" dengan opsi AI.")
    out = unique_path(src.parent, src.stem, ".txt")
    out.write_text("\n\n".join(parts), encoding="utf-8")
    return [Result(src, files=[out], note=f"{len(reader.pages)} halaman")]


def _reflow(page_text: str) -> list:
    """Gabungkan baris-baris hasil ekstraksi PDF menjadi paragraf."""
    lines = page_text.replace("\r", "").split("\n")
    maxlen = max((len(l) for l in lines), default=0)
    paras, cur = [], []
    for line in lines:
        st = line.strip()
        if not st:
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        if cur and re.match(r"^(- |\d+[.)] )", st):
            paras.append(" ".join(cur))
            cur = []
        cur.append(st)
        full = len(line) >= 0.7 * maxlen and not st.endswith((".", ":", ";", "?", "!"))
        if not full:
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    return paras


def tool_pdf_docx(paths, ctx: Ctx):
    """PDF -> Word: teks dirapikan per halaman; halaman hasil scan ditempel sebagai gambar."""
    import docx
    from docx.shared import Cm
    src = paths[0]
    reader = _open_pdf(src)
    d = docx.Document()
    n = len(reader.pages)
    berteks = bergambar = dilewati = 0
    render = None
    without_pdfium = False
    try:
        for i, page in enumerate(reader.pages):
            paras = _reflow(_tidy_pdf_text(page.extract_text() or ""))
            if paras:
                berteks += 1
                for para in paras:
                    if para.startswith("- "):
                        d.add_paragraph(para[2:], style="List Bullet")
                    else:
                        d.add_paragraph(para)
            elif not without_pdfium:
                # Halaman tanpa teks (hasil scan): tempel gambar halamannya agar tetap terbaca.
                if render is None:
                    try:
                        import pypdfium2 as pdfium
                    except ImportError:
                        without_pdfium = True       # tetap lanjut: halaman scan dilewati
                        dilewati += 1
                        continue
                    render = pdfium.PdfDocument(str(src))
                try:
                    pil = render[i].render(scale=2).to_pil()
                except Exception:  # noqa: BLE001
                    pil = None
                if pil is not None:
                    with tempfile.TemporaryDirectory() as tmp:
                        jpg = Path(tmp) / "halaman.jpg"
                        pil.convert("RGB").save(jpg, "JPEG", quality=88)
                        d.add_picture(str(jpg), width=Cm(16))
                    pil.close()
                    bergambar += 1
            if i < n - 1:
                d.add_page_break()
    finally:
        if render is not None and hasattr(render, "close"):
            render.close()
    if not berteks and not bergambar:
        if dilewati:
            raise ValueError("PDF ini hasil scan dan komponen pengolah gambar (pypdfium2) belum "
                             "terpasang. Pasang dengan `pip install pypdfium2`, atau pakai "
                             "\"Ke Markdown\" dengan opsi AI.")
        raise ValueError("Tidak ada teks maupun gambar yang bisa diambil dari PDF ini.")
    out = unique_path(src.parent, src.stem, ".docx")
    d.save(str(out))
    note = f"{n} halaman · {berteks} berteks"
    if bergambar:
        note += f", {bergambar} halaman scan sebagai gambar"
    if dilewati:
        note += f", {dilewati} halaman scan dilewati (pypdfium2 tidak terpasang)"
    return [Result(src, files=[out], note=note)]


def tool_split(paths, ctx: Ctx):
    from pypdf import PdfWriter
    src = paths[0]
    reader = _open_pdf(src)
    folder = unique_dir(src.parent, f"{src.stem} - dipisah")
    files = []
    for i, page in enumerate(reader.pages, 1):
        w = PdfWriter()
        w.add_page(page)
        target = folder / f"{src.stem}_hal-{i:03d}.pdf"
        w.write(str(target))
        w.close()
        files.append(target)
    return [Result(src, files=files, note=f"{len(files)} file → folder \"{folder.name}\"")]


def tool_extract(paths, ctx: Ctx):
    from pypdf import PdfWriter
    src = paths[0]
    reader = _open_pdf(src)
    idx = parse_pages(ctx.pages, len(reader.pages))
    w = PdfWriter()
    for i in idx:
        w.add_page(reader.pages[i])
    out = unique_path(src.parent, f"{src.stem}_halaman-{ctx.pages.replace(' ', '').replace(',', '_')}", ".pdf")
    w.write(str(out))
    w.close()
    return [Result(src, files=[out], note=f"{len(idx)} halaman diambil")]


def tool_rotate(angle: int):
    def run(paths, ctx: Ctx):
        from pypdf import PdfWriter
        src = paths[0]
        reader = _open_pdf(src)
        w = PdfWriter()
        for page in reader.pages:
            page.rotate(angle)
            w.add_page(page)
        out = unique_path(src.parent, f"{src.stem}_putar{angle}", ".pdf")
        w.write(str(out))
        w.close()
        return [Result(src, files=[out], note=f"{len(reader.pages)} halaman diputar {angle}°")]
    return run


def tool_compress(quality: int):
    def run(paths, ctx: Ctx):
        from pypdf import PdfWriter
        src = paths[0]
        reader = _open_pdf(src)
        writer = PdfWriter(clone_from=reader)
        for page in writer.pages:
            try:
                page.compress_content_streams()
            except Exception:  # noqa: BLE001
                pass
            try:
                for img in page.images:
                    pil = img.image
                    if pil.mode not in ("RGB", "L"):
                        continue
                    if max(pil.size) > 1800:
                        pil = pil.copy()
                        pil.thumbnail((1800, 1800))
                    img.replace(pil, quality=quality)
            except Exception:  # noqa: BLE001
                pass
        try:
            writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
        except Exception:  # noqa: BLE001
            pass
        out = unique_path(src.parent, f"{src.stem}_kompres", ".pdf")
        writer.write(str(out))
        writer.close()
        before, after = src.stat().st_size, out.stat().st_size
        if after >= before:
            out.unlink(missing_ok=True)
            return [Result(src, note=f"Sudah optimal ({fmt_size(before)}), tidak bisa dikecilkan lagi")]
        return [Result(src, files=[out],
                       note=f"{fmt_size(before)} → {fmt_size(after)} (−{100 - after * 100 // before}%)")]
    return run


def _fs(*exts):
    return frozenset(exts)


# ---------- video / audio -> transkrip + rangkuman ----------
VIDEO_PROMPT = (
    "Ini rekaman suara dari sebuah video atau rapat. Tulis TRANSKRIP rapi dalam bahasa aslinya "
    "(per paragraf; nama penutur tidak perlu ditebak), lalu bagian terpisah:\n"
    "## Ringkasan\n5 poin utama.\n## Poin Penting\nistilah, angka, keputusan, atau tugas yang "
    "disebut.\nBila ada bagian yang tidak terdengar jelas, tulis [tidak jelas]. Jangan mengarang "
    "isi. Markdown polos tanpa blok kode.")

FRAME_PROMPT = (
    "Ini beberapa tangkapan layar berurutan dari sebuah video tanpa suara. Jelaskan isinya "
    "berurutan: materi/slide yang tampil, teks penting yang terbaca, dan alur pembahasannya. "
    "Akhiri dengan bagian '## Ringkasan' berisi 5 poin. Markdown polos, jangan mengarang.")


def _ai_md(client, model: str, parts, ctx: Ctx) -> str:
    """Minta Markdown ke AI; error apa pun diubah menjadi pesan ramah."""
    try:
        resp = client.models.generate_content(model=model, contents=parts)
    except Exception as e:  # noqa: BLE001
        raise ValueError(ctx.format_error(e)) from e
    text = strip_fence((resp.text or "").strip())
    if not text:
        raise ValueError("Gemini tidak mengembalikan teks.")
    return text


def media_to_markdown(paths, ctx: Ctx):
    """Video/audio -> (Path asal, Markdown transkrip + rangkuman, info durasi)."""
    src = paths[0]
    if ctx.get_client is None:
        raise ValueError("Konversi video butuh AI. Isi API key di Pengaturan lebih dulu.")
    if not av.available():
        raise ValueError("ffmpeg/ffprobe tidak ditemukan. Pasang dulu (mis. "
                         "`winget install Gyan.FFmpeg`), lalu jalankan ulang konversi.")
    client = ctx.get_client()
    ext = src.suffix.lower()
    info = av.probe(src) if ext in av.VIDEO_EXT else {"audio": True, "duration": 0.0}

    def work(tmp: Path):
        if info.get("audio"):
            audio = av.extract_audio(src, tmp / "audio.mp3", limit=av.MAX_SECONDS)
            if audio.stat().st_size > AI_MAX_BYTES:          # perkecil dulu bila terlalu besar
                av.extract_audio(src, audio, limit=av.MAX_SECONDS, bitrate="24k")
            if audio.stat().st_size > AI_MAX_BYTES:
                raise ValueError("Rekaman terlalu panjang untuk satu permintaan (maks ~90 menit "
                                 "pada 24 kbps). Potong videonya lalu ulangi.")
            from ai import Part
            return _ai_md(client, ctx.model,
                          [Part.from_bytes(audio.read_bytes(), "audio/mpeg"), VIDEO_PROMPT], ctx)
        frames = av.extract_frames(src, tmp, count=av.SAMPLE_FRAMES)
        if not frames:
            raise ValueError("Video ini tidak punya suara maupun gambar yang bisa dibaca.")
        from PIL import Image
        imgs = []
        try:
            for f in frames:
                im = Image.open(f)
                im.load()
                im.thumbnail((1280, 1280))
                imgs.append(im.convert("RGB"))
                im.close()
            return _ai_md(client, ctx.model, imgs + [FRAME_PROMPT], ctx)
        finally:
            for im in imgs:
                im.close()

    return src, av.with_tempdir(work), info


def _md_plain(md: str) -> str:
    """Markdown -> teks polos sederhana (untuk keluaran .txt)."""
    text = re.sub(r"^#{1,6}\s*", "", md, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^\s*[-*]\s+", "• ", text, flags=re.M)
    return text.strip()


def tool_video(fmt: str):
    """Video/audio -> Markdown, teks, atau Word (transkrip + rangkuman)."""
    def run(paths, ctx: Ctx):
        src, md, info = media_to_markdown(paths, ctx)
        stem = f"{src.stem} - transkrip"
        if fmt == "docx":
            import docx
            d = docx.Document()
            for line in md.splitlines():
                s = line.strip()
                if not s:
                    continue
                if s.startswith("#"):
                    level = min(3, max(1, len(s) - len(s.lstrip("#"))))
                    d.add_heading(s.lstrip("# ").strip(), level=level)
                elif s.startswith(("- ", "* ")):
                    d.add_paragraph(s[2:], style="List Bullet")
                else:
                    d.add_paragraph(s)
            out = unique_path(src.parent, stem, ".docx")
            d.save(str(out))
        elif fmt == "txt":
            out = unique_path(src.parent, stem, ".txt")
            out.write_text(_md_plain(md), encoding="utf-8")
        else:
            out = unique_path(src.parent, stem, ".md")
            out.write_text(md, encoding="utf-8")
        detik = int(info.get("duration") or 0)
        note = "transkrip + rangkuman" + (f" · {detik // 60} mnt {detik % 60} dtk" if detik else "")
        return [Result(src, files=[out], note=note)]
    return run


TOOLS = [
    Tool("md", "Ke Markdown (.md)", frozenset(SUPPORTED),
         "PDF, Word, PowerPoint, Excel, CSV, JSON, TXT, gambar", "text", tool_md,
         "Teks tampil sebagai pratinjau. Gambar & PDF scan memakai AI.", ("ai", "autosave")),
    Tool("topdf", "Ke PDF (satu per satu)", frozenset(TOPDF_EXT),
         "gambar, Word, PowerPoint, Excel, CSV, JSON, TXT, MD", "files", tool_topdf,
         "Tiap file jadi PDF di samping file asli. Word/PowerPoint/Excel memakai Microsoft Office "
         "atau LibreOffice jika ada."),
    Tool("merge", "Gabung jadi satu PDF", frozenset(TOPDF_EXT | {".pdf"}),
         "PDF, gambar, Word, teks (urutan = urutan file dipilih)", "files", tool_merge,
         "Semua file digabung menjadi satu PDF bernama gabungan.pdf.", group=True),
    Tool("pdf2png", "PDF → Gambar PNG", _fs(".pdf"), "PDF", "files", tool_pdf_images("png"),
         "Satu PNG per halaman, disimpan di folder baru."),
    Tool("pdf2jpg", "PDF → Gambar JPG", _fs(".pdf"), "PDF", "files", tool_pdf_images("jpg"),
         "Satu JPG per halaman, disimpan di folder baru."),
    Tool("pdf2txt", "PDF → Teks (.txt)", _fs(".pdf"), "PDF", "files", tool_pdf_txt,
         "Mengambil teks per halaman (PDF scan: gunakan Ke Markdown + AI)."),
    Tool("pdf2docx", "PDF → Word (.docx, teks + halaman scan)", _fs(".pdf"), "PDF", "files",
         tool_pdf_docx, "Teks dirapikan; halaman hasil scan ditempel sebagai gambar agar tetap terbaca."),
    Tool("video2md", "Video → Markdown (transkrip + rangkuman)", frozenset(MEDIA_EXT),
         "video/audio: mp4, mkv, mov, webm, mp3, m4a, …", "files", tool_video("md"),
         "Butuh ffmpeg + AI. Suara video diubah menjadi transkrip lalu dirangkum."),
    Tool("video2txt", "Video → Teks (.txt)", frozenset(MEDIA_EXT),
         "video/audio", "files", tool_video("txt"),
         "Sama seperti Markdown, disimpan sebagai teks polos (.txt)."),
    Tool("video2docx", "Video → Word (.docx)", frozenset(MEDIA_EXT),
         "video/audio", "files", tool_video("docx"),
         "Transkrip + rangkuman langsung menjadi dokumen Word."),
    Tool("split", "Pisah PDF per halaman", _fs(".pdf"), "PDF", "files", tool_split,
         "Satu PDF per halaman, disimpan di folder baru."),
    Tool("extract", "Ambil halaman PDF…", _fs(".pdf"), "PDF", "files", tool_extract,
         "Contoh: 1-3,5 atau 4- (dari halaman 4 sampai akhir).", ("pages",)),
    Tool("rot90", "Putar PDF 90° (searah jarum jam)", _fs(".pdf"), "PDF", "files", tool_rotate(90)),
    Tool("rot180", "Putar PDF 180°", _fs(".pdf"), "PDF", "files", tool_rotate(180)),
    Tool("rot270", "Putar PDF 90° (berlawanan jarum jam)", _fs(".pdf"), "PDF", "files", tool_rotate(270)),
    Tool("compress", "Kompres PDF (seimbang)", _fs(".pdf"), "PDF", "files", tool_compress(70),
         "Mengecilkan ukuran dengan kualitas gambar tetap baik."),
    Tool("compress_max", "Kompres PDF (maksimal)", _fs(".pdf"), "PDF", "files", tool_compress(40),
         "Ukuran terkecil; gambar bisa terlihat lebih kabur."),
]
TOOLS_BY_KEY = {t.key: t for t in TOOLS}
TOOLS_BY_LABEL = {t.label: t for t in TOOLS}


def run_tool(tool: Tool, paths, ctx: Ctx) -> list:
    """Jalankan satu alat pada daftar file; tiap kegagalan menjadi Result(error=...)."""
    paths = [Path(p) for p in paths]
    results = []
    good = [p for p in paths if p.suffix.lower() in tool.accepts]
    for p in paths:
        if p not in good:
            results.append(Result(p, error=f"\"{tool.label}\" hanya untuk: {tool.accepts_label}."))

    def safe(call, src):
        try:
            results.extend(call())
        except ValueError as e:                      # kesalahan yang bisa dijelaskan ke pengguna
            log.info("Alat %s: %s (%s)", tool.key, e, src.name)
            results.append(Result(src, error=str(e) or "Nilai tidak valid"))
        except Exception as e:  # noqa: BLE001
            log.exception("Alat %s gagal pada %s", tool.key, src.name)
            results.append(Result(src, error=str(e) or type(e).__name__))

    if tool.group:
        if good:
            safe(lambda: tool.fn(good, ctx), good[0])
    else:
        for p in good:
            safe(lambda p=p: tool.fn([p], ctx), p)
    return results
