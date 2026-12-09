"""
Tulis ulang teks untuk Floating AI: Parafrase dan Humanize (membuat tulisan terdengar natural).

Dua mode ini memoles gaya tulisan; makna, fakta, angka, istilah teknis, kutipan, dan sitasi
dipertahankan. Tidak ada mode "mengelabui detektor": program tidak menyisipkan kesalahan ketik
atau trik lain, dan tidak menjanjikan hasilnya lolos detektor AI atau pemeriksa plagiarisme.

Modul ini tidak bergantung pada tkinter, jadi mudah dites sendiri.
"""

import re

MAX_TOTAL_CHARS = 40_000        # batas teks yang diproses sekali jalan
CHUNK_CHARS = 3_500             # ukuran satu permintaan ke Gemini

# kunci -> (label di UI, petunjuk singkat, instruksi untuk model)
MODES = {
    "parafrase": (
        "Parafrase",
        "Mengganti struktur kalimat dan pilihan kata, maknanya tetap sama.",
        "Parafrasekan teks berikut: ubah struktur kalimat dan pilihan kata dengan jelas, namun "
        "maknanya tetap sama. Hindari menyalin rangkaian lebih dari empat kata berurutan dari "
        "teks asli, kecuali istilah teknis, nama, atau kutipan."),
    "humanize": (
        "Humanize (natural)",
        "Membuat tulisan terdengar lebih natural: variasi kalimat, kurangi frasa klise. "
        "Makna dan sitasi tetap. Tidak menjamin lolos detektor AI.",
        "Tulis ulang teks berikut agar terdengar natural, seperti ditulis orang yang menguasai "
        "topiknya: variasikan panjang dan struktur kalimat, kurangi frasa klise dan kata "
        "penghubung yang berulang (misalnya 'selain itu', 'oleh karena itu', 'penting untuk "
        "dicatat', 'in conclusion'), pilih kata yang konkret, dan buang kalimat pengisi."),
}
STYLES = {
    "standar": ("Standar", ""),
    "formal": ("Formal / akademik", "Gaya: formal dan akademik."),
    "santai": ("Santai", "Gaya: santai dan mudah dipahami, seperti percakapan yang sopan."),
    "ringkas": ("Ringkas", "Gaya: ringkas; padatkan kalimat tanpa menghilangkan poin penting."),
}
LANGS = {
    "auto": ("Sama seperti teks", "Gunakan bahasa yang sama dengan teks asli."),
    "id": ("Bahasa Indonesia", "Tulis hasil dalam Bahasa Indonesia."),
    "en": ("English", "Write the result in English."),
}

COMMON = (
    "Pertahankan makna, fakta, angka, nama, istilah teknis, kutipan langsung, dan sitasi "
    "(misalnya (Nama, 2020)) persis seperti aslinya. Jangan menambah informasi baru, jangan "
    "menghapus poin penting, dan jangan menambahkan kesalahan ejaan secara sengaja. "
    "Pertahankan pembagian paragraf dan daftar. Tulis HANYA hasilnya sebagai teks biasa "
    "(tanpa markdown, tanpa komentar, tanpa tanda kutip pembuka atau penutup).")


def label_to_key(table: dict, label: str, default: str) -> str:
    """Cari kunci dari label yang tampil di UI."""
    return next((k for k, v in table.items() if v[0] == label), default)


def word_count(text: str) -> int:
    return len(text.split())


def strip_markup(text: str) -> str:
    """Bersihkan sisa markdown agar hasil berupa teks biasa."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"\1", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^(\s*)[*•]\s+", r"\1- ", text, flags=re.M)
    m = re.match(r"^```[a-z]*\n(.*)\n```$", text.strip(), flags=re.S)       # pembungkus kode
    text = m.group(1) if m else text
    return text.strip()


def _pieces(paragraph: str, max_chars: int) -> list:
    """Pecah paragraf yang terlalu panjang di batas kalimat."""
    if len(paragraph) <= max_chars:
        return [paragraph]
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", paragraph):
        while len(sent) > max_chars:                       # tanpa tanda baca: potong paksa
            out.append(sent[:max_chars])
            sent = sent[max_chars:]
        if cur and len(cur) + 1 + len(sent) > max_chars:
            out.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        out.append(cur)
    return out


def split_chunks(text: str, max_chars: int = CHUNK_CHARS) -> list:
    """Bagi teks per paragraf menjadi potongan <= max_chars (paragraf tidak dipotong tanpa perlu)."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    chunks, cur = [], ""
    for piece in (x for p in paras for x in _pieces(p, max_chars)):
        if cur and len(cur) + 2 + len(piece) > max_chars:
            chunks.append(cur)
            cur = piece
        else:
            cur = f"{cur}\n\n{piece}" if cur else piece
    if cur:
        chunks.append(cur)
    return chunks


def build_prompt(mode: str, style: str, lang: str, chunk: str, index: int = 1, total: int = 1) -> str:
    parts = [MODES[mode][2], STYLES[style][1], LANGS[lang][1], COMMON]
    if total > 1:
        parts.append(f"Ini bagian {index} dari {total} dari teks yang lebih panjang; "
                     "pertahankan nada yang konsisten.")
    return "\n".join(p for p in parts if p) + f'\n\nTEKS:\n"""\n{chunk}\n"""'


def rewrite_text(client, model: str, text: str, mode: str = "parafrase", style: str = "standar",
                 lang: str = "auto", progress=None, max_chars: int = CHUNK_CHARS) -> str:
    """Tulis ulang teks lewat model AI. progress(i, n) dipanggil sebelum tiap potongan diproses."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Isi teks yang ingin ditulis ulang.")
    if len(text) > MAX_TOTAL_CHARS:
        raise ValueError(f"Teks terlalu panjang ({len(text):,} karakter). "
                         f"Maksimal {MAX_TOTAL_CHARS:,} karakter sekali proses; bagi menjadi beberapa bagian.")
    if mode not in MODES or style not in STYLES or lang not in LANGS:
        raise ValueError("Pilihan mode, gaya, atau bahasa tidak dikenal.")
    chunks = split_chunks(text, max_chars)
    results = []
    for i, chunk in enumerate(chunks, 1):
        if progress:
            progress(i, len(chunks))
        resp = client.models.generate_content(
            model=model, contents=build_prompt(mode, style, lang, chunk, i, len(chunks)))
        out = strip_markup(resp.text or "")
        if not out:
            raise ValueError("Gemini tidak mengembalikan teks. Coba lagi.")
        results.append(out)
    return "\n\n".join(results)
