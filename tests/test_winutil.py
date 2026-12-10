"""Uji utilitas Windows (tanpa membuka jendela)."""

import unittest

import floating_ai
import winutil


class TestHotkey(unittest.TestCase):
    def test_format_hotkey(self):
        self.assertEqual(winutil.pretty_hotkey("<ctrl>+<alt>+a"), "Ctrl+Alt+A")
        self.assertEqual(winutil.pretty_hotkey("<ctrl>+<shift>+k"), "Ctrl+Shift+K")

    def test_hotkey_tidak_dikembalikan_mentah(self):
        self.assertNotIn("<", winutil.pretty_hotkey("<ctrl>+<alt>+x"))


class TestWarna(unittest.TestCase):
    def test_hex_ke_bgr(self):
        self.assertEqual(winutil._hex_bgr("#283144"), 0x443128)
        self.assertEqual(winutil._hex_bgr("#000000"), 0)

    def test_warna_kosong_aman(self):
        self.assertIsInstance(winutil._hex_bgr(None), int)


class TestModulBaru(unittest.TestCase):
    def test_floating_ai_memakai_winutil(self):
        for nama in ("pretty_hotkey", "enable_dpi_awareness", "set_no_capture",
                     "apply_window_glass", "trim_memory"):
            self.assertIs(getattr(floating_ai, nama), getattr(winutil, nama), nama)

    def test_set_no_capture_aman_untuk_objek_aneh(self):
        self.assertFalse(winutil.set_no_capture(0))


if __name__ == "__main__":
    unittest.main()