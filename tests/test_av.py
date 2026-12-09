"""Uji pembantu audio/video: ekstensi, ketersediaan ffmpeg, dan probe yang aman."""

import unittest

import av


class TestEkstensi(unittest.TestCase):
    def test_video_dan_audio(self):
        self.assertTrue(av.is_video("rapat.mp4"))
        self.assertTrue(av.is_video("rekaman.MKV"))
        self.assertTrue(av.is_audio("suara.mp3"))
        self.assertFalse(av.is_video("catatan.pdf"))
        self.assertFalse(av.is_audio("catatan.docx"))


class TestKetersediaan(unittest.TestCase):
    def test_find_dan_available_tidak_crash(self):
        self.assertIn(av.available(), (True, False))
        path = av.find_ffmpeg()
        self.assertTrue(path is None or path.endswith("ffmpeg.exe") or "ffmpeg" in path)


class TestProbe(unittest.TestCase):
    def test_file_tidak_ada_mengembalikan_nilai_aman(self):
        info = av.probe("berkas-tidak-ada.mp4")
        self.assertEqual(info["duration"], 0.0)
        self.assertFalse(info["audio"])
        self.assertFalse(info["ok"])


if __name__ == "__main__":
    unittest.main()
