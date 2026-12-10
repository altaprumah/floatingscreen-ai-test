"""Uji penjaga kuota harian (tanpa GUI)."""

import unittest

import quota


class TestReset(unittest.TestCase):
    def test_hari_sama_tidak_reset(self):
        d = {"quota_date": "2026-12-10", "quota_used_today": 7}
        self.assertEqual(quota.reset_jika_ganti_hari(d, "2026-12-10"), (7, "2026-12-10"))

    def test_hari_berganti_direset(self):
        d = {"quota_date": "2026-12-09", "quota_used_today": 20}
        self.assertEqual(quota.reset_jika_ganti_hari(d, "2026-12-10"), (0, "2026-12-10"))

    def test_belum_ada_tanggal(self):
        self.assertEqual(quota.reset_jika_ganti_hari({}, "2026-12-10"), (0, "2026-12-10"))


class TestSisa(unittest.TestCase):
    def test_tanpa_batas(self):
        self.assertIsNone(quota.sisa(5, 0))

    def test_menghitung_sisa(self):
        self.assertEqual(quota.sisa(5, 20), 15)

    def test_tidak_negatif(self):
        self.assertEqual(quota.sisa(30, 20), 0)


class TestTingkat(unittest.TestCase):
    def test_ok_rendah_habis(self):
        self.assertEqual(quota.tingkat(None, 0), "ok")
        self.assertEqual(quota.tingkat(10, 20), "ok")
        self.assertEqual(quota.tingkat(2, 20), "rendah")
        self.assertEqual(quota.tingkat(0, 20), "habis")


class TestPesan(unittest.TestCase):
    def test_pesan_kosong_saat_aman(self):
        self.assertEqual(quota.pesan(None, 0), "")
        self.assertEqual(quota.pesan(15, 20), "")

    def test_pesan_rendah_dan_habis(self):
        self.assertIn("tinggal", quota.pesan(2, 20))
        self.assertIn("habis", quota.pesan(0, 20))


if __name__ == "__main__":
    unittest.main()