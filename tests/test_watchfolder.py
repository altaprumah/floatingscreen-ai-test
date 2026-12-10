"""Uji folder pengawas: pemindaian, deteksi berkas siap, dan ingatan terproses."""

import os
import tempfile
import time
import unittest
from pathlib import Path

import watchfolder


class TestScan(unittest.TestCase):
    def test_hanya_berkas_biasa(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a.pdf").write_text("x", encoding="utf-8")
            (d / "~$sementara.docx").write_text("x", encoding="utf-8")
            (d / ".tersembunyi").write_text("x", encoding="utf-8")
            (d / "sub").mkdir()
            (d / "sub" / "b.txt").write_text("x", encoding="utf-8")
            nama = sorted(p.name for p in watchfolder.scan(d))
            self.assertEqual(nama, ["a.pdf", "b.txt"])

    def test_folder_tidak_ada(self):
        self.assertEqual(watchfolder.scan("tidak-ada-folder"), [])


class TestKey(unittest.TestCase):
    def test_kunci_berubah_saat_mtime_berubah(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.txt"
            f.write_text("satu", encoding="utf-8")
            k1 = watchfolder.key_for(f)
            os.utime(f, (time.time() + 5, time.time() + 5))
            self.assertNotEqual(k1, watchfolder.key_for(f))

    def test_berkas_hilang_aman(self):
        self.assertEqual(watchfolder.key_for("tidak-ada.txt"), "")


class TestReady(unittest.TestCase):
    def test_berkas_baru_ditunda(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "baru.txt"
            f.write_text("x", encoding="utf-8")
            self.assertEqual(watchfolder.only_ready([f]), [])
            nanti = time.time() + 10
            self.assertEqual(watchfolder.only_ready([f], now=nanti), [f])


class TestSeen(unittest.TestCase):
    def test_simpan_dan_muat(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "seen.json"
            watchfolder.save_seen(f, ["a|1", "b|2"])
            self.assertEqual(watchfolder.load_seen(f), {"a|1", "b|2"})

    def test_berkas_rusak_aman(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "seen.json"
            f.write_text("bukan json", encoding="utf-8")
            self.assertEqual(watchfolder.load_seen(f), set())

    def test_dipotong_ke_batas(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "seen.json"
            watchfolder.save_seen(f, [str(i) for i in range(watchfolder.MAX_SEEN + 50)])
            self.assertLessEqual(len(watchfolder.load_seen(f)), watchfolder.MAX_SEEN)


if __name__ == "__main__":
    unittest.main()