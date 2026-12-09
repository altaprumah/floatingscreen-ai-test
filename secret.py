"""
Penyimpanan rahasia (API key) memakai Windows DPAPI — tanpa dependensi tambahan.

DPAPI (`CryptProtectData`) mengikat data ke akun Windows yang sedang login: file config hanya
bisa dibuka di komputer + akun yang sama. Jadi menyalin `config.json` ke mesin lain tidak
membocorkan API key.

Di sistem non-Windows (atau bila DPAPI menolak), fungsi di sini mengembalikan None sehingga
pemanggil memakai cara lama (plaintext) dan program tetap berjalan.
"""

import base64
import ctypes
import sys
from ctypes import wintypes

ENTROPY = b"FloatingAI.config.v1"
DESCRIPTION = "Floating AI"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def available() -> bool:
    """True bila API key bisa disandikan di mesin ini (Windows + crypt32 tersedia)."""
    if sys.platform != "win32":
        return False
    try:
        ctypes.WinDLL("crypt32")
        return True
    except (OSError, AttributeError):
        return False


def _blob(data: bytes):
    """Bungkus bytes menjadi DATA_BLOB; buffer harus tetap hidup selama pemanggilan."""
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def protect(text: str, entropy: bytes = ENTROPY):
    """Sandikan teks menjadi token base64 (DPAPI). None bila tidak tersedia/gagal."""
    if not text or not available():
        return None
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        data_in, _keep_data = _blob(text.encode("utf-8"))
        ent, _keep_ent = _blob(entropy)
        out = _Blob()
        ok = crypt32.CryptProtectData(ctypes.byref(data_in), DESCRIPTION,
                                      ctypes.byref(ent), None, None, 0, ctypes.byref(out))
        if not ok:
            return None
        try:
            raw = ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        return base64.b64encode(raw).decode("ascii")
    except Exception:  # noqa: BLE001  (jangan pernah menggagalkan penyimpanan config)
        return None


def unprotect(token: str, entropy: bytes = ENTROPY):
    """Buka token hasil protect(). None bila token rusak / dibuka di akun lain."""
    if not token or not available():
        return None
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        raw = base64.b64decode(token)
        data_in, _keep_data = _blob(raw)
        ent, _keep_ent = _blob(entropy)
        out = _Blob()
        ok = crypt32.CryptUnprotectData(ctypes.byref(data_in), None, ctypes.byref(ent),
                                        None, None, 0, ctypes.byref(out))
        if not ok:
            return None
        try:
            text = ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
        return text.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None
