"""Uji pencarian Command Palette (tanpa GUI)."""

import unittest

import commands


class _Tool:
    def __init__(self, key, label):
        self.key, self.label = key, label


CMDS = commands.build_commands([_Tool("pdf2docx", "PDF ke Word (.docx)"),
                                _Tool("video2md", "Video ke Markdown")])


class TestBuild(unittest.TestCase):
    def test_aksi_dasar_ada(self):
        keys = [c.key for c in commands.build_commands()]
        for k in ("ask", "ask_area", "autoscan", "chat", "meeting", "rewrite",
                  "convert", "history", "settings", "quit"):
            self.assertIn(k, keys)

    def test_alat_konversi_jadi_perintah(self):
        keys = [c.key for c in CMDS]
        self.assertIn("convert:pdf2docx", keys)
        self.assertIn("convert:video2md", keys)


class TestSearch(unittest.TestCase):
    def test_kueri_kosong_mengembalikan_awal(self):
        hasil = commands.search(CMDS, "", limit=5)
        self.assertEqual(len(hasil), 5)
        self.assertEqual(hasil[0].key, "ask")

    def test_cari_rapat(self):
        self.assertEqual(commands.search(CMDS, "rapat")[0].key, "meeting")

    def test_cari_pdf_menemukan_konversi(self):
        hasil = commands.search(CMDS, "pdf")
        self.assertTrue(any(c.key.startswith("convert:") for c in hasil))

    def test_awalan_diutamakan(self):
        self.assertEqual(commands.search(CMDS, "riw")[0].key, "history")

    def test_semua_kata_harus_cocok(self):
        self.assertEqual(commands.search(CMDS, "pdf tidakadakata"), [])

    def test_batas_hasil(self):
        self.assertEqual(len(commands.search(CMDS, "", limit=3)), 3)


if __name__ == "__main__":
    unittest.main()