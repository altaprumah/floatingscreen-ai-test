"""
Deteksi aplikasi aktif (Smart Context) untuk Floating AI — tanpa tkinter.

Dipakai agar jawaban Gemini bisa menyesuaikan diri dengan aplikasi yang sedang dipakai:
menulis kode di VS Code, mengolah angka di Excel, membaca dokumen, membalas chat, atau
menonton materi video.

Hanya memakai `ctypes` (pustaka standar Windows). Di sistem non-Windows semua fungsi
mengembalikan nilai kosong dengan aman (tidak pernah melempar exception).
"""

import os
import sys

# ============================== PEMBACAAN JENDELA ==============================

def _win32():
    return sys.platform == "win32"


def get_active_window() -> dict:
    """Ambil jendela yang sedang fokus.

    Mengembalikan {"hwnd": int, "title": str, "process": str, "pid": int}.
    Bila gagal / bukan Windows -> nilai kosong (aman, tanpa crash).
    """
    empty = {"hwnd": 0, "title": "", "process": "", "pid": 0}
    if not _win32():
        return empty
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return empty

        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = ""
        if pid.value:
            # PROCESS_QUERY_LIMITED_INFORMATION (0x1000) cukup untuk membaca nama exe
            handle = kernel32.OpenProcess(0x1000, False, pid.value)
            if handle:
                try:
                    size = wintypes.DWORD(1024)
                    path_buf = ctypes.create_unicode_buffer(1024)
                    if kernel32.QueryFullProcessImageNameW(handle, 0, path_buf, ctypes.byref(size)):
                        process = os.path.basename(path_buf.value)
                finally:
                    kernel32.CloseHandle(handle)
        return {"hwnd": int(hwnd), "title": title, "process": process, "pid": int(pid.value)}
    except Exception:  # noqa: BLE001
        return empty


def get_own_pid() -> int:
    """PID proses ini (untuk mengabaikan jendela Floating AI sendiri)."""
    try:
        return os.getpid()
    except Exception:  # noqa: BLE001
        return 0


def is_self_window(win_info: dict, own_pid: int = None) -> bool:
    """True bila jendela yang terdeteksi adalah jendela Floating AI sendiri."""
    if not win_info:
        return False
    own = get_own_pid() if own_pid is None else int(own_pid or 0)
    if own and int(win_info.get("pid") or 0) == own:
        return True
    title = (win_info.get("title") or "").lower()
    return "floating ai" in title


# ============================== KLASIFIKASI KONTEKS ==============================

CONTEXTS = {
    "code": {
        "label": "Kode",
        "hint": "Fokus ke kode, error, dan perbaikan siap salin.",
        "prompt_addon": (
            "Konteks: pengguna sedang bekerja dengan kode atau terminal. Bila layar memuat kode, "
            "error, atau log: tunjukkan penyebabnya secara singkat, lalu berikan perbaikan berupa "
            "potongan kode yang siap disalin. Sebutkan nama file/fungsi bila terlihat. Jangan "
            "menjelaskan hal yang sudah jelas benar."),
    },
    "sheet": {
        "label": "Spreadsheet",
        "hint": "Sertakan rumus Excel/Sheets siap tempel.",
        "prompt_addon": (
            "Konteks: pengguna sedang bekerja dengan spreadsheet (Excel/Google Sheets). Bila "
            "relevan, sertakan RUMUS siap tempel (mis. =SUMIF(A2:A10,\"x\",B2:B10)) beserta "
            "penjelasan singkat argumennya, dan sebutkan sel/kolom yang dituju."),
    },
    "doc": {
        "label": "Dokumen",
        "hint": "Bantu memahami, meringkas, atau memperbaiki tulisan.",
        "prompt_addon": (
            "Konteks: pengguna sedang membaca atau menulis dokumen. Bantu memahami isi, "
            "meringkas poin penting, atau memperbaiki kalimat. Pertahankan istilah asli dan "
            "jangan mengarang bagian yang tidak terlihat di layar."),
    },
    "comm": {
        "label": "Pesan",
        "hint": "Tawarkan draf balasan singkat yang sopan.",
        "prompt_addon": (
            "Konteks: pengguna sedang membalas pesan/email. Berikan jawaban inti lebih dulu, lalu "
            "sertakan satu DRAF BALASAN singkat dan sopan yang siap disalin (2-4 kalimat). "
            "Jangan menambahkan janji atau informasi yang tidak diminta."),
    },
    "video": {
        "label": "Video",
        "hint": "Rangkum inti materi yang tampil di layar.",
        "prompt_addon": (
            "Konteks: pengguna sedang menonton video/materi presentasi. Rangkum inti materi yang "
            "terlihat: poin utama, istilah penting, dan (bila ada) soal atau pertanyaan yang "
            "sedang dibahas. Ringkas dan mudah dicatat."),
    },
    "general": {"label": "Umum", "hint": "", "prompt_addon": ""},
}

# process (lowercase) -> kategori
_BY_PROCESS = {
    "code": ("code.exe", "code - insiders.exe", "cursor.exe", "pycharm64.exe", "pycharm.exe",
             "idea64.exe", "webstorm64.exe", "sublime_text.exe", "notepad++.exe", "devenv.exe",
             "windowsterminal.exe", "wt.exe", "powershell.exe", "pwsh.exe", "cmd.exe",
             "conhost.exe", "mintty.exe", "git-bash.exe", "bash.exe", "vim.exe", "nvim.exe",
             "rstudio.exe", "eclipse.exe", "studio64.exe"),
    "sheet": ("excel.exe", "libreoffice.exe", "soffice.exe", "soffice.bin", "wps.exe",
              "numbers.exe"),
    "doc": ("winword.exe", "acrobat.exe", "acrord32.exe", "sumatrapdf.exe", "foxitreader.exe",
            "notion.exe", "obsidian.exe", "typora.exe", "wordpad.exe", "mspub.exe",
            "onenote.exe"),
    "comm": ("outlook.exe", "thunderbird.exe", "whatsapp.exe", "discord.exe", "slack.exe",
             "telegram.exe", "teams.exe", "ms-teams.exe", "skype.exe", "line.exe",
             "signal.exe", "mailbird.exe"),
    "video": ("vlc.exe", "potplayermini64.exe", "mpc-hc64.exe", "wmplayer.exe", "obs64.exe"),
}

# kata kunci pada judul jendela -> kategori (bila process tidak dikenali)
_BY_TITLE = (
    ("code", ("visual studio code", "pycharm", "sublime text", "notepad++", "android studio",
              "stack overflow", "stackoverflow", "github", "gitlab", "terminal", "powershell",
              "command prompt", "jupyter", "colab", "replit", "leetcode")),
    ("sheet", ("excel", "google sheets", "spreadsheet", "libreoffice calc", "onlyoffice")),
    ("doc", ("word", "google docs", "notion", "obsidian", "pdf", "document", "onenote",
             "e-book", "epub", "slide", "powerpoint", "google slides", "keynote")),
    ("comm", ("outlook", "gmail", "whatsapp", "discord", "slack", "telegram", "teams",
              "messenger", "instagram", "linkedin", "inbox", "mail")),
    ("video", ("youtube", "netflix", "vlc", "zoom", "google meet", "meet -", "webex",
               "twitch", "coursera", "udemy", "video", "player")),
)


def classify_context(win_info: dict) -> dict:
    """Petakan jendela aktif ke kategori konteks.

    Mengembalikan {"kind", "label", "hint", "prompt_addon"}; selalu ada nilai (default "general").
    """
    proc = (win_info.get("process") or "").strip().lower()
    title = (win_info.get("title") or "").strip().lower()

    kind = None
    if proc:
        for k, names in _BY_PROCESS.items():
            if proc in names:
                kind = k
                break
    if kind is None and title:
        for k, words in _BY_TITLE:
            if any(w in title for w in words):
                kind = k
                break
    if kind is None:
        kind = "general"

    base = CONTEXTS[kind]
    return {"kind": kind, "label": base["label"], "hint": base["hint"],
            "prompt_addon": base["prompt_addon"]}


def describe(win_info: dict) -> str:
    """Ringkasan pendek untuk status, mis. 'Kode (Code.exe)'."""
    ctx = classify_context(win_info)
    proc = (win_info.get("process") or "").strip()
    if ctx["kind"] == "general" or not proc:
        return ctx["label"]
    return f"{ctx['label']} ({proc})"


def detect() -> dict:
    """Ambil jendela aktif sekaligus klasifikasinya (mengabaikan jendela Floating AI sendiri)."""
    win = get_active_window()
    if is_self_window(win):
        return {"win": win, "ctx": dict(CONTEXTS["general"], kind="general")}
    return {"win": win, "ctx": classify_context(win)}


