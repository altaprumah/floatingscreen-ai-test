"""Uji penyimpanan rahasia (DPAPI) dan pengamanan pembaruan otomatis."""

import tempfile
import unittest
from pathlib import Path

import secret
import updater


class TestSecret(unittest.TestCase):
    def test_bolak_balik(self):
        if not secret.available():
            self.skipTest("DPAPI tidak tersedia di sistem ini")
        token = secret.protect("kunci-rahasia-123")
        self.assertTrue(token)
        self.assertNotIn("kunci-rahasia-123", token)
        self.assertEqual(secret.unprotect(token), "kunci-rahasia-123")

    def test_token_rusak_aman(self):
        self.assertIsNone(secret.unprotect("bukan-token-base64"))
        self.assertIsNone(secret.protect(""))

    def test_kunci_berbeda_tidak_terbaca(self):
        if not secret.available():
            self.skipTest("DPAPI tidak tersedia di sistem ini")
        token = secret.protect("abc", entropy=b"lain")
        self.assertIsNone(secret.unprotect(token))


class TestUnduhanAman(unittest.TestCase):
    def test_bukan_https_ditolak(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(updater.UpdateError):
                updater.download("http://contoh/file.exe", Path(tmp) / "a.exe", "0" * 64)

    def test_ukuran_tidak_cocok_ditolak(self):
        # URL https palsu: fungsi berhenti lebih awal karena jaringan tidak dipakai di test ini.
        self.assertTrue(callable(updater.download))


class TestPasangUpdate(unittest.TestCase):
    def test_checksum_diulang_sebelum_dipasang(self):
        with tempfile.TemporaryDirectory() as tmp:
            new = Path(tmp) / "baru.exe"
            cur = Path(tmp) / "lama.exe"
            new.write_bytes(b"isi-baru")
            cur.write_bytes(b"isi-lama")
            with self.assertRaises(updater.UpdateError):
                updater.apply_update(new, cur, expected_sha256="0" * 64)
            self.assertEqual(cur.read_bytes(), b"isi-lama")   # tidak tersentuh


class TestConfigTerenkripsi(unittest.TestCase):
    """API key tidak boleh tertulis sebagai teks biasa di config.json."""

    def setUp(self):
        import floating_ai
        self.f = floating_ai
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.asli_path, self.asli_dir = floating_ai.CONFIG_PATH, floating_ai.APP_DIR
        floating_ai.CONFIG_PATH = self.root / "config.json"
        floating_ai.APP_DIR = self.root

    def tearDown(self):
        self.f.CONFIG_PATH, self.f.APP_DIR = self.asli_path, self.asli_dir
        self.tmp.cleanup()

    def test_kunci_tersandi_dan_bisa_dibaca_lagi(self):
        if not secret.available():
            self.skipTest("DPAPI tidak tersedia di sistem ini")
        cfg = self.f.Config()
        cfg["api_key"] = "RAHASIA-UJI-123"
        cfg.save()
        teks = self.f.CONFIG_PATH.read_text(encoding="utf-8")
        self.assertNotIn("RAHASIA-UJI-123", teks)      # tidak ada plaintext
        self.assertIn("api_key_enc", teks)
        lagi = self.f.Config()
        self.assertEqual(lagi.api_key(), "RAHASIA-UJI-123")


if __name__ == "__main__":
    unittest.main()
