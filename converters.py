"""
Konversi file ke Markdown untuk Floating AI.

Lokal (tanpa internet, cepat):  PDF (berteks), DOCX, PPTX, XLSX, CSV/TSV, JSON, TXT, MD
Via Gemini (butuh API key):     gambar (OCR) dan PDF hasil scan / yang ingin lebih rapi

Modul ini sengaja tidak bergantung pada tkinter, jadi mudah dites sendiri.
"""

import csv
import io
import json
import re
from pathlib import Path

MAX_TABLE_ROWS = 500
AI_MAX_BYTES = 18 * 1024 * 1024      # batas aman request inline ke Gemini

LOCAL_EXT = {".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".tsv", ".json", ".txt", ".md"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AI_EXT = {".pdf"} | IMAGE_EXT
SUPPORTED = LOCAL_EXT | IMAGE_EXT
DIALOG_PATTERN = " ".join(f"*{e}" for e in sorted(SUPPORTED))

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
    """PDF dan gambar -> Markdown lewat Gemini."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        from google.genai import types
        data = path.read_bytes()
        if len(data) > AI_MAX_BYTES:
            raise ValueError("PDF terlalu besar untuk mode AI (maks sekitar 18 MB). "
                             "Matikan opsi AI untuk konversi lokal.")
        part = types.Part.from_bytes(data=data, mime_type="application/pdf")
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
