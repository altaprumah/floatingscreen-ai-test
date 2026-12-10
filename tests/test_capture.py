"""Uji pemotongan jendela aktif (tanpa GUI)."""

import unittest

import capture


class TestClip(unittest.TestCase):
    def test_kotak_normal(self):
        self.assertEqual(capture.clip_box((10, 20, 500, 400), 1280, 720), (10, 20, 500, 400))

    def test_negatif_dijepit(self):
        self.assertEqual(capture.clip_box((-50, -30, 400, 300), 1280, 720), (0, 0, 400, 300))

    def test_melebihi_layar(self):
        self.assertEqual(capture.clip_box((1000, 600, 5000, 5000), 1280, 720), (1000, 600, 1280, 720))

    def test_terlalu_kecil_ditolak(self):
        self.assertIsNone(capture.clip_box((10, 10, 50, 50), 1280, 720))

    def test_di_luar_layar_ditolak(self):
        self.assertIsNone(capture.clip_box((2000, 900, 2400, 1200), 1280, 720))

    def test_input_kosong(self):
        self.assertIsNone(capture.clip_box(None, 1280, 720))
        self.assertIsNone(capture.clip_box((0, 0, 500, 500), 0, 0))


class TestShouldCrop(unittest.TestCase):
    def test_kombinasi(self):
        win = {"hwnd": 123}
        self.assertTrue(capture.should_crop(True, win, False))
        self.assertFalse(capture.should_crop(False, win, False))
        self.assertFalse(capture.should_crop(True, win, True))
        self.assertFalse(capture.should_crop(True, {"hwnd": 0}, False))
        self.assertFalse(capture.should_crop(True, None, False))


class TestWindowRect(unittest.TestCase):
    def test_hwnd_kosong_aman(self):
        self.assertIsNone(capture.window_rect(0))


class TestMultiMonitor(unittest.TestCase):
    def test_jendela_di_monitor_utama(self):
        self.assertTrue(capture.mostly_inside((100, 100, 900, 700), 1280, 720))

    def test_jendela_di_monitor_kedua_ditolak(self):
        self.assertFalse(capture.mostly_inside((1300, 100, 2000, 700), 1280, 720))
        self.assertFalse(capture.mostly_inside((-1900, 100, -1200, 700), 1280, 720))

    def test_sebagian_besar_masih_diterima(self):
        self.assertTrue(capture.mostly_inside((-50, 100, 800, 600), 1280, 720))

    def test_kotak_tidak_valid(self):
        self.assertFalse(capture.mostly_inside(None, 1280, 720))
        self.assertFalse(capture.mostly_inside((10, 10, 10, 10), 1280, 720))


if __name__ == "__main__":
    unittest.main()