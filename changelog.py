"""
Membaca CHANGELOG.md (ikut dibundel di dalam .exe) untuk ditampilkan di program.

Format yang dikenali (Keep a Changelog):
    ## [2.5.0] - 2026-12-05
    ### Ditambahkan
    - butir perubahan
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Entry:
    version: str
    date: str
    body: str            # Markdown tanpa baris judul versi


def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def changelog_path() -> Path:
    """Di .exe berada di folder ekstraksi PyInstaller; saat dijalankan dari source, di samping modul."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "CHANGELOG.md"


def parse(text: str) -> list:
    entries, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^## \[([^\]]+)\](?:\s*-\s*(.+?))?\s*$", line)
        if m:
            if cur:
                entries.append(cur)
            cur = Entry(m.group(1).strip(), (m.group(2) or "").strip(), "")
        elif cur is not None:
            cur.body += line + "\n"
    if cur:
        entries.append(cur)
    out = []
    for e in entries:
        if re.fullmatch(r"v?\d+(\.\d+)*", e.version):          # lewati "Belum dirilis"
            e.body = e.body.strip()
            out.append(e)
    return sorted(out, key=lambda e: version_tuple(e.version), reverse=True)


def load() -> list:
    try:
        return parse(changelog_path().read_text(encoding="utf-8"))
    except OSError:
        return []


def entries_since(entries: list, old: str, new: str) -> list:
    """Entri dengan old < versi <= new, terbaru lebih dulu."""
    lo, hi = version_tuple(old), version_tuple(new)
    return [e for e in entries if lo < version_tuple(e.version) <= hi]


def entry_for(entries: list, version: str):
    return next((e for e in entries if version_tuple(e.version) == version_tuple(version)), None)
