"""Uji perangkum rapat: deteksi jendela Meet/Zoom, dedupe transkrip, dan penyimpanan."""

import tempfile
import unittest

import ai
import meeting


class TestDeteksi(unittest.TestCase):
    def test_meet_dan_zoom_dikenali(self):
        self.assertTrue(meeting.is_meeting({"title": "Meet - abc-defg-hij",
                                            "process": "chrome.exe"}))
        self.assertTrue(meeting.is_meeting({"title": "Zoom Meeting", "process": "Zoom.exe"}))
        self.assertTrue(meeting.is_meeting({"title": "Rapat tim", "process": "Teams.exe"}))

    def test_bukan_rapat(self):
        self.assertFalse(meeting.is_meeting({"title": "Excel - Book1", "process": "excel.exe"}))
        self.assertFalse(meeting.is_meeting({}))

    def test_kata_kunci_pengguna(self):
        self.assertTrue(meeting.is_meeting({"title": "Diskusi mingguan"}, ("diskusi",)))
        self.assertFalse(meeting.is_meeting({"title": "Diskusi mingguan"}, ("zoom",)))

    def test_keywords_from_dan_text(self):
        self.assertEqual(meeting.keywords_from("Meet, zoom ; teams"), ("meet", "zoom", "teams"))
        self.assertEqual(meeting.keywords_from(""), meeting.DEFAULT_KEYWORDS)
        self.assertIn("zoom", meeting.keywords_text(None))


class TestSesi(unittest.TestCase):
    def test_dedupe_baris_sama(self):
        s = meeting.Session()
        self.assertEqual(s.add("Halo semua"), 1)
        self.assertEqual(s.add("Halo semua"), 0)
        self.assertEqual(s.add("halo semua"), 0)          # beda huruf besar/kecil = sama
        self.assertEqual(len(s.lines), 1)
        self.assertEqual(s.captures, 3)

    def test_penanda_kosong_diabaikan(self):
        s = meeting.Session()
        self.assertEqual(s.add("(tidak ada teks)"), 0)
        self.assertTrue(s.empty)

    def test_transkrip_dipotong_dari_atas(self):
        s = meeting.Session()
        s.lines = [f"baris {i} " + "x" * 20 for i in range(100)]
        t = s.transcript(limit=200)
        self.assertIn("dipotong", t)
        self.assertIn("baris 99", t)
        self.assertNotIn("baris 1 ", t)

    def test_fence_dibersihkan(self):
        s = meeting.Session()
        self.assertEqual(s.add("```\nHalo rapat\n```"), 1)
        self.assertEqual(s.lines[0], "Halo rapat")


class TestSimpan(unittest.TestCase):
    def test_simpan_md_dan_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = meeting.save(tmp, "## Ringkasan\n- ok", "Halo\nDunia")
            self.assertEqual(len(files), 2)
            self.assertEqual(files[0].suffix, ".md")
            self.assertIn("Ringkasan", files[0].read_text(encoding="utf-8"))
            self.assertEqual(files[1].suffix, ".txt")
            self.assertIn("Dunia", files[1].read_text(encoding="utf-8"))

    def test_nama_file_aman(self):
        self.assertEqual(meeting.safe_stem("a/b:c*d?"), "a b c d")
        self.assertEqual(meeting.safe_stem("   "), "rapat")

    def test_nama_tidak_menimpa(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = meeting.save(tmp, "satu", "", when=1000000000)
            b = meeting.save(tmp, "dua", "", when=1000000000)
            self.assertNotEqual(a[0], b[0])
            self.assertTrue(a[0].exists() and b[0].exists())


class _StubClient:
    """Klien palsu: mengembalikan teks tetap pada generate_content."""

    def __init__(self, text):
        self.models = self
        self._text = text

    def generate_content(self, model, contents):
        return ai.Response(self._text, {"total": 1}, model, "STOP")


class TestRingkas(unittest.TestCase):
    def test_ringkas_berhasil(self):
        out = meeting.summarize(_StubClient("## Ringkasan\n- rapat berjalan"),
                                "m", "halo semua")
        self.assertIn("Ringkasan", out)

    def test_transkrip_kosong_ditolak(self):
        with self.assertRaises(ValueError):
            meeting.summarize(_StubClient("x"), "m", "   ")

    def test_rangkuman_kosong_ditolak(self):
        with self.assertRaises(ValueError):
            meeting.summarize(_StubClient("   "), "m", "ada isi")


if __name__ == "__main__":
    unittest.main()
