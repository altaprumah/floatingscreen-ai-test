"""
Perekam & perangkum rapat (Google Meet / Zoom / Teams / Webex) — tanpa tkinter.

Cara kerja: selama jendela rapat aktif, layar dipotret berkala dan AI diminta mengekstrak
**hanya teks rapat yang terlihat** (caption/subtitle/catatan pembicara/slide). Baris yang sama
tidak disimpan dua kali. Saat rapat selesai (atau pengguna menekan Stop), transkrip diringkas
menjadi catatan Markdown dan disimpan ke folder pilihan pengguna.

Semua fungsi di sini murni (tanpa GUI), jadi mudah dites.
"""

import re
import time
from pathlib import Path

DEFAULT_KEYWORDS = ("meet.google.com", "google meet", "meet -", "zoom", "teams", "webex")
NO_TEXT = "(tidak ada teks)"
MAX_CAPTURES = 400          # batas potret per sesi (menjaga kuota & memori)
MAX_LINES = 800             # batas baris transkrip
MAX_CHARS = 60_000          # batas teks yang dikirim untuk dirangkum

CAPTION_PROMPT = (
    "Ini tangkapan layar sebuah rapat daring (Google Meet/Zoom/Teams). Tulis HANYA teks rapat "
    "yang terlihat: subtitle/caption, poin yang ditulis pembicara, atau isi slide. Jangan "
    "menambahkan komentar, jangan merangkum, jangan menjelaskan gambar. Satu baris per kalimat. "
    "Bila tidak ada teks rapat yang terlihat, balas tepat: (tidak ada teks)")

SUMMARY_PROMPT = (
    "Berikut transkrip potongan rapat yang urut waktu tetapi bisa terpotong-potong. Buat catatan "
    "rapat dalam Bahasa Indonesia dengan format Markdown:\n"
    "## Ringkasan\n3-5 kalimat.\n"
    "## Poin Penting\n- poin-poin utama\n"
    "## Keputusan\n- keputusan yang diambil (tulis '- tidak ada' bila tidak disebut)\n"
    "## Tugas / Tindak Lanjut\n- nama: tugas (bila disebut)\n"
    "## Pertanyaan Terbuka\n- hal yang belum jelas (bila ada)\n"
    "Jangan mengarang isi di luar transkrip. Jangan memakai blok kode.")


def keywords_from(text: str) -> tuple:
    """Ubah teks pengaturan 'meet, zoom, teams' menjadi tuple kata kunci huruf kecil."""
    parts = re.split(r"[,;\n]+", text or "")
    words = tuple(p.strip().lower() for p in parts if p.strip())
    return words or DEFAULT_KEYWORDS


def keywords_text(keywords) -> str:
    """Kebalikan dari keywords_from (untuk ditampilkan di Pengaturan)."""
    return ", ".join(keywords or DEFAULT_KEYWORDS)


def is_meeting(win: dict, keywords=None) -> bool:
    """True bila jendela aktif tampak seperti rapat daring."""
    if not win:
        return False
    blob = f"{win.get('title') or ''} {win.get('process') or ''}".lower()
    if not blob.strip():
        return False
    return any(k and k in blob for k in (keywords or DEFAULT_KEYWORDS))


def clean(text: str) -> str:
    """Rapikan jawaban AI: buang pagar kode, spasi berlebih, dan penanda kosong."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    t = t.replace("\r", "")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines()]
    t = "\n".join(ln for ln in lines if ln)
    if t.strip().lower().strip(" .") in ("(tidak ada teks)", "tidak ada teks", "-"):
        return ""
    return t.strip()


def split_sentences(text: str) -> list:
    """Pecah satu blok menjadi baris pendek agar bisa dideduplikasi."""
    out = []
    for ln in clean(text).splitlines():
        ln = ln.strip(" -•\t")
        if len(ln) < 3:
            continue
        out.append(ln)
    return out


class Session:
    """Keadaan satu sesi perekaman rapat: transkrip, dedupe, dan penghitung."""

    def __init__(self, started: float = None, title: str = ""):
        self.started = time.time() if started is None else started
        self.title = title or ""
        self.lines: list = []
        self.captures = 0
        self._seen: set = set()

    @property
    def duration(self) -> float:
        return max(0.0, time.time() - self.started)

    def add(self, text: str) -> int:
        """Tambahkan hasil satu potret; kembalikan jumlah baris baru (0 = duplikat/kosong)."""
        self.captures += 1
        baru = 0
        for line in split_sentences(text):
            key = re.sub(r"\s+", " ", line.lower())
            if key in self._seen:
                continue
            self._seen.add(key)
            self.lines.append(line)
            baru += 1
            if len(self.lines) >= MAX_LINES:
                break
        return baru

    def transcript(self, limit: int = MAX_CHARS) -> str:
        """Transkrip utuh (bagian terbaru diutamakan bila terlalu panjang)."""
        text = "\n".join(self.lines)
        if len(text) > limit:
            text = "…(awal dipotong)…\n" + text[-limit:]
        return text

    @property
    def empty(self) -> bool:
        return not self.lines


def summarize(client, model: str, transcript: str) -> str:
    """Ringkas transkrip menjadi catatan rapat Markdown."""
    body = (transcript or "").strip()
    if not body:
        raise ValueError("Belum ada teks rapat yang terekam.")
    resp = client.models.generate_content(
        model=model, contents=[SUMMARY_PROMPT + "\n\nTRANSKRIP:\n" + body])
    text = clean(resp.text or "")
    if not text:
        raise ValueError("Gemini tidak mengembalikan rangkuman.")
    return text


def default_folder() -> Path:
    """Folder bawaan untuk menyimpan rangkuman rapat."""
    home = Path.home()
    docs = home / "Documents"
    return (docs if docs.exists() else home) / "FloatingAI" / "Rapat"


def _unique(folder: Path, stem: str, suffix: str) -> Path:
    target = folder / f"{stem}{suffix}"
    n = 2
    while target.exists():
        target = folder / f"{stem} ({n}){suffix}"
        n += 1
    return target


def safe_stem(text: str, fallback: str = "rapat") -> str:
    """Nama file aman: buang karakter terlarang Windows dan batasi panjangnya."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text or "").strip(" .")
    stem = re.sub(r"\s+", " ", stem)[:80].strip(" .")
    return stem or fallback


def save(folder, summary: str, transcript: str, when: float = None) -> list:
    """Simpan catatan rapat (.md) dan transkrip mentah (.txt). Mengembalikan daftar Path."""
    folder = Path(folder or default_folder())
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H-%M", time.localtime(when or time.time()))
    catatan = _unique(folder, f"Rapat {stamp}", ".md")
    catatan.write_text(summary.strip() + "\n", encoding="utf-8")
    hasil = [catatan]
    if (transcript or "").strip():
        mentah = _unique(folder, f"Rapat {stamp} - transkrip", ".txt")
        mentah.write_text(transcript.strip() + "\n", encoding="utf-8")
        hasil.append(mentah)
    return hasil
