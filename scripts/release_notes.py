"""Ambil catatan rilis satu versi dari CHANGELOG.md untuk dijadikan isi rilis GitHub.

Pemakaian:  python scripts/release_notes.py v2.5.0 RELEASE_NOTES.md
Gagal (kode keluar 1) jika CHANGELOG.md belum punya entri untuk versi itu, supaya tidak ada rilis tanpa catatan.
"""
import re
import sys
from pathlib import Path


def notes_for(text: str, tag: str) -> str:
    ver = tag.lstrip("vV")
    out, on = [], False
    for line in text.splitlines():
        m = re.match(r"^## \[([^\]]+)\]", line)
        if m:
            if on:
                break
            on = m.group(1).strip().lstrip("vV") == ver
            continue
        if on:
            out.append(line)
    return "\n".join(out).strip()


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    tag, outfile = sys.argv[1], sys.argv[2]
    notes = notes_for(Path("CHANGELOG.md").read_text(encoding="utf-8"), tag)
    if not notes:
        print(f"CHANGELOG.md belum punya entri untuk {tag}. Tambahkan dulu, lalu buat ulang tag-nya.")
        return 1
    Path(outfile).write_text(notes + "\n", encoding="utf-8")
    print(f"Catatan rilis {tag} ditulis ke {outfile} ({len(notes.splitlines())} baris)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
