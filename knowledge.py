r"""
Basis pengetahuan pribadi untuk Floating AI (tanpa tkinter).

Pengguna memilih satu folder (mis. folder materi kuliah). Isi dokumen di dalamnya dibaca
memakai `converters.convert_local()` yang sudah ada, dipecah menjadi potongan kecil, lalu
disimpan sebagai indeks JSON ringan di `%APPDATA%\FloatingAI\knowledge_index.json`.

Pencarian memakai BM25 sederhana (murni Python, tanpa numpy/faiss) plus bonus kecocokan frasa,
sehingga hasilnya tetap relevan tanpa menambah dependensi.

Catatan penting:
- Pengindeksan **tidak** memanggil AI sama sekali (0 token); hanya membaca file lokal.
- PDF hasil scan tanpa teks akan dilewati (ditandai "tidak berteks"), bukan dikirim ke AI.
- Semua batas (jumlah file, ukuran, jumlah potongan) dijaga agar RAM tetap ringan.
"""

import json
import math
import os
import re
from pathlib import Path

import converters as cv

APP_NAME = "FloatingAI"
INDEX_NAME = "knowledge_index.json"

MAX_FILES = 800                 # jumlah file maksimum yang diindeks
MAX_FILE_BYTES = 4 * 1024 * 1024   # file lebih besar dari ini dilewati
MAX_CHUNKS = 6000               # batas total potongan (menjaga RAM)
CHUNK_SIZE = 1000               # ~800–1200 karakter
CHUNK_OVERLAP = 120
MIN_CHUNK = 120                 # potongan lebih pendek digabung/dibuang

# stopword dasar Indonesia + Inggris
STOPWORDS = set("""
dan atau yang untuk dengan pada dari ke di ini itu adalah akan tidak bukan juga saya kamu
anda dia mereka kita kami para sebagai oleh karena jika maka bisa dapat sudah telah masih
ada tanpa hanya lebih sangat agar supaya dalam antara terhadap seperti namun tetapi tetapi
the a an and or of to in for on at is are was were be been being this that these those it its
as by with from into about not no yes you your i we they he she his her their our if then than
""".split())


def index_path(path=None) -> Path:
    if path:
        return Path(path)
    base = Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / APP_NAME
    return base / INDEX_NAME


# ============================== PEMECAHAN TEKS ==============================

_SECTION_RX = re.compile(r"^#{1,3}\s*(Halaman|Slide|Bagian|Bab|Chapter|Section)\s+([0-9A-Za-z.\-]+)",
                         re.I)


def _clean(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text or "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sections(text: str) -> list:
    """Pecah teks per penanda bagian ('## Halaman N', '## Slide N', ...).

    Mengembalikan [(label_bagian, teks)]; label kosong bila tidak ada penanda.
    """
    lines = (text or "").splitlines()
    sections, label, buf = [], "", []
    for line in lines:
        m = _SECTION_RX.match(line.strip())
        if m:
            body = "\n".join(buf).strip()
            if body:
                sections.append((label, body))
            label, buf = f"{m.group(1)} {m.group(2)}", []
        else:
            buf.append(line)
    body = "\n".join(buf).strip()
    if body:
        sections.append((label, body))
    return sections or [("", _clean(text))]


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list:
    """Pecah teks menjadi potongan ~`size` karakter dengan sedikit tumpang tindih.

    Mengembalikan [{"section": str, "text": str}]. Pemotongan diusahakan pada batas kalimat.
    """
    out = []
    for label, body in split_sections(_clean(text)):
        body = _clean(body)
        if len(body) < MIN_CHUNK:
            if body:
                out.append({"section": label, "text": body})
            continue
        start = 0
        n = len(body)
        while start < n:
            end = min(n, start + size)
            if end < n:                                  # cari batas kalimat/paragraf terdekat
                window = body[start + int(size * 0.6):end]
                cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "),
                          window.rfind("\n"))
                if cut > 0:
                    end = start + int(size * 0.6) + cut + 1
            piece = body[start:end].strip()
            if len(piece) >= MIN_CHUNK or (piece and end >= n):
                out.append({"section": label, "text": piece})
            if end >= n:
                break
            start = max(end - overlap, start + 1)
    return out


# ============================== TOKENISASI ==============================

_WORD_RX = re.compile(r"[a-zA-Z0-9]+")


def tokenize(text: str) -> list:
    """Token kata untuk pencarian: huruf kecil, tanpa stopword, panjang >= 2."""
    return [w for w in _WORD_RX.findall((text or "").lower())
            if len(w) >= 2 and w not in STOPWORDS]


# ============================== BACA & SIMPAN INDEKS ==============================

def load(path=None) -> dict:
    """Baca indeks dari disk. Selalu mengembalikan struktur valid."""
    empty = {"folder": "", "files": {}}
    try:
        with open(index_path(path), "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return empty
        data.setdefault("folder", "")
        files = data.get("files")
        if not isinstance(files, dict):
            data["files"] = {}
        return data
    except (FileNotFoundError, ValueError, OSError):
        return empty


def save(data: dict, path=None) -> bool:
    p = index_path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def stats(data: dict = None, path=None) -> dict:
    """Ringkasan indeks: jumlah file & potongan."""
    d = data if data is not None else load(path)
    files = d.get("files") or {}
    return {"folder": d.get("folder", ""), "files": len(files),
            "chunks": sum(len(v.get("chunks") or []) for v in files.values())}


def is_empty(data: dict = None, path=None) -> bool:
    return stats(data, path)["chunks"] == 0


def _text_files(folder: Path) -> list:
    """Semua file teks/dokumen di folder (rekursif), dibatasi MAX_FILES."""
    out = []
    for p in folder.rglob("*"):
        try:
            if not p.is_file() or p.is_symlink() or p.suffix.lower() not in cv.LOCAL_EXT:
                continue          # symlink dilewati: jangan membaca berkas di luar folder materi
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        out.append(p)
        if len(out) >= MAX_FILES:
            break
    return out


def _read_file(path: Path) -> str:
    """Baca isi file lewat parser yang sudah ada di converters.py (tanpa AI)."""
    return cv.convert_local(path)


# ============================== SINKRONISASI INKREMENTAL ==============================

def sync_folder(folder, progress=None, path=None) -> dict:
    """Indeks ulang folder secara inkremental.

    Hanya file baru / berubah (mtime atau size) yang dibaca ulang; entri file yang sudah
    dihapus dari disk ikut dibuang. progress(done, total, nama_file) dipanggil tiap file.
    Mengembalikan statistik: {"files", "chunks", "added", "updated", "removed", "skipped"}.
    """
    folder_path = Path(folder).expanduser()
    if not folder_path.is_dir():
        raise ValueError(f"Folder tidak ditemukan: {folder_path}")

    data = load(path)
    old = data.get("files") or {}
    files = _text_files(folder_path)
    total = len(files)
    new_files, added, updated, skipped = {}, 0, 0, 0
    chunk_budget = MAX_CHUNKS

    for i, fp in enumerate(files, 1):
        key = str(fp)
        name = fp.name
        if progress:
            try:
                progress(i, total, name)
            except Exception:  # noqa: BLE001
                pass
        try:
            st = fp.stat()
        except OSError:
            skipped += 1
            continue
        prev = old.get(key)
        if prev and prev.get("mtime") == st.st_mtime and prev.get("size") == st.st_size:
            chunks = prev.get("chunks") or []
            if len(chunks) <= chunk_budget:
                new_files[key] = prev          # tidak berubah: pakai yang lama
                chunk_budget -= len(chunks)
            else:
                skipped += 1
            continue

        try:
            text = _read_file(fp)
        except Exception:  # noqa: BLE001
            skipped += 1                       # file rusak / format tak terbaca
            continue
        if not (text or "").strip():
            skipped += 1                       # PDF scan tanpa teks: jangan kirim ke AI
            continue
        chunks = chunk_text(text)
        if not chunks:
            skipped += 1
            continue
        if len(chunks) > chunk_budget:
            chunks = chunks[:max(0, chunk_budget)]
        chunk_budget -= len(chunks)
        new_files[key] = {"mtime": st.st_mtime, "size": st.st_size, "name": name,
                          "chunks": chunks}
        if prev:
            updated += 1
        else:
            added += 1

    removed = len([k for k in old if k not in new_files])
    out = {"folder": str(folder_path), "files": new_files}
    save(out, path)
    result = {"files": len(new_files), "chunks": sum(len(v.get("chunks") or [])
                                                     for v in new_files.values()),
              "added": added, "updated": updated, "removed": removed, "skipped": skipped}
    return result


# ============================== PENCARIAN BM25 ==============================

K1, B = 1.5, 0.75
PHRASE_BONUS = 3.0


def _documents(data: dict) -> list:
    """Ratakan indeks menjadi daftar dokumen: [{"source", "section", "text", "tokens"}]."""
    docs = []
    for meta in (data.get("files") or {}).values():
        name = meta.get("name") or Path(str(meta.get("path", ""))).name
        for ch in meta.get("chunks") or []:
            text = ch.get("text") or ""
            if not text:
                continue
            docs.append({"source": name, "section": ch.get("section") or "",
                         "text": text, "tokens": tokenize(text)})
    return docs


def search(query: str, top_k: int = 4, max_chars: int = 5000, data: dict = None,
           path=None) -> list:
    """Cari potongan paling relevan dengan BM25 + bonus kecocokan frasa.

    Mengembalikan [{"source", "section", "text", "score"}] terurut dari paling relevan,
    dengan total panjang teks dibatasi `max_chars` agar prompt tetap ringan.
    """
    q_tokens = tokenize(query)
    if not q_tokens:
        return []
    docs = _documents(data if data is not None else load(path))
    if not docs:
        return []

    n = len(docs)
    avg_len = sum(len(d["tokens"]) for d in docs) / n or 1.0
    df = {}
    for d in docs:
        for t in set(d["tokens"]):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    q_lower = " ".join((query or "").lower().split())

    scored = []
    for d in docs:
        counts = {}
        for t in d["tokens"]:
            counts[t] = counts.get(t, 0) + 1
        dl = len(d["tokens"]) or 1
        score = 0.0
        for t in set(q_tokens):
            f = counts.get(t, 0)
            if not f:
                continue
            denom = f + K1 * (1 - B + B * dl / avg_len)
            score += idf.get(t, 0.0) * (f * (K1 + 1)) / denom
        if score <= 0:
            continue
        if q_lower and q_lower in " ".join(d["text"].lower().split()):
            score += PHRASE_BONUS          # frasa persis lebih relevan
        scored.append((score, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    out, used = [], 0
    for score, d in scored:
        if len(out) >= top_k or used >= max_chars:
            break
        text = d["text"]
        if used + len(text) > max_chars:
            text = text[:max(0, max_chars - used)]
        if not text.strip():
            break
        out.append({"source": d["source"], "section": d["section"], "text": text,
                    "score": round(score, 3)})
        used += len(text)
    return out


def format_context(chunks, header: str = "REFERENSI DARI FILE LOKAL PENGGUNA") -> str:
    """Rangkai potongan referensi menjadi blok konteks siap disisipkan ke prompt."""
    if not chunks:
        return ""
    parts = [f"{header}:",
             "Gunakan referensi di bawah bila relevan. Jika kamu memakai isi salah satu referensi, "
             "sebutkan nama file sumbernya. Jika referensi tidak relevan dengan pertanyaan, "
             "abaikan dan jangan mengarang jawaban dari referensi tersebut."]
    for i, c in enumerate(chunks, 1):
        src = c.get("source") or "?"
        sec = f" · {c['section']}" if c.get("section") else ""
        parts.append(f"\n[{i}] {src}{sec}\n\"\"\"\n{c.get('text', '')}\n\"\"\"")
    return "\n".join(parts)


def sources(chunks) -> list:
    """Nama file unik dari hasil pencarian (untuk ditampilkan di status)."""
    seen, out = set(), []
    for c in chunks or []:
        s = c.get("source")
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out



