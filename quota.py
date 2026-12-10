"""
Penjaga kuota harian permintaan AI (tanpa tkinter, mudah dites).

Free tier Gemini dibatasi beberapa permintaan per hari. Modul ini menghitung "sudah berapa
permintaan hari ini" dan memberi peringatan lembut sebelum kuota habis. Sengaja TIDAK memblokir
auto-scan/chat: pembatasan resmi tetap di Google, jadi salah menebak batas tidak mematikan fitur.
"""

import datetime


def hari_ini(tanggal=None):
    return (tanggal or datetime.date.today()).isoformat()


def reset_jika_ganti_hari(data, hari=None):
    """Kembalikan (terpakai, tanggal): direset ke 0 bila harinya sudah berganti."""
    hari = hari or hari_ini()
    if data.get("quota_date") != hari:
        return 0, hari
    return int(data.get("quota_used_today") or 0), hari


def sisa(terpakai, batas):
    """Sisa permintaan hari ini; None bila tanpa batas (batas 0)."""
    if int(batas or 0) <= 0:
        return None
    return max(0, int(batas) - int(terpakai or 0))


def tingkat(sisa_val, batas):
    """Tingkat: ok / rendah (20% terakhir) / habis."""
    if sisa_val is None:
        return "ok"
    if sisa_val <= 0:
        return "habis"
    if int(batas) * 0.2 >= sisa_val:
        return "rendah"
    return "ok"


def pesan(sisa_val, batas):
    """Kalimat siap tampil (kosong bila masih aman / tanpa batas)."""
    if sisa_val is None:
        return ""
    if sisa_val <= 0:
        return ("Kuota harian yang kamu tetapkan sudah habis (0 dari %d). Tunggu besok, atau "
                "naikkan batasnya di Pengaturan." % int(batas))
    if int(batas) * 0.2 >= sisa_val:
        return "Kuota harian tinggal %d dari %d permintaan." % (sisa_val, int(batas))
    return ""