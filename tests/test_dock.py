"""Uji geometri mode Dock: pemilihan tepi, sliver, animasi, dan jepitan area kerja."""

import unittest

import dock

AREA = (0, 0, 1920, 1040)          # 1920x1080 tanpa taskbar 40 px


class TestPilihTepi(unittest.TestCase):
    def test_menempel_kanan(self):
        self.assertEqual(dock.nearest_edge(1515, 100, 400, 500, AREA), "kanan")

    def test_menempel_kiri_atas_bawah(self):
        self.assertEqual(dock.nearest_edge(6, 600, 320, 480, AREA), "kiri")
        self.assertEqual(dock.nearest_edge(700, 3, 320, 480, AREA), "atas")
        self.assertEqual(dock.nearest_edge(700, 556, 320, 480, AREA), "bawah")

    def test_di_tengah_tidak_menempel(self):
        self.assertIsNone(dock.nearest_edge(700, 300, 320, 480, AREA))

    def test_sudut_lebih_dekat_ke_kanan(self):
        self.assertEqual(dock.nearest_edge(1598, 14, 320, 480, AREA), "kanan")


class TestSliver(unittest.TestCase):
    def test_kanan_hanya_sisa_pegangan(self):
        x, y = dock.collapsed_rect("kanan", 100, 200, 400, 500, AREA)
        self.assertEqual(x, 1920 - dock.SLIVER)
        self.assertEqual(y, 200)

    def test_kiri_mendorong_keluar_layar(self):
        x, _ = dock.collapsed_rect("kiri", 10, 200, 400, 500, AREA)
        self.assertEqual(x, -400 + dock.SLIVER)

    def test_atas_dan_bawah(self):
        tebal = dock.sliver_px(400, 500, "atas")
        self.assertEqual(dock.collapsed_rect("atas", 100, 5, 400, 500, AREA)[1], -500 + tebal)
        self.assertEqual(dock.collapsed_rect("bawah", 100, 500, 400, 500, AREA)[1], 1040 - tebal)

    def test_pegangan_selalu_di_dalam_layar(self):
        for edge in dock.EDGES:
            x, y = dock.collapsed_rect(edge, 300, 300, 400, 500, AREA)
            gx1, gy1, gx2, gy2 = dock.grip_rect(edge, x, y, 400, 500)
            self.assertGreater(gx2, 0, edge)
            self.assertLess(gx1, AREA[2], edge)
            self.assertGreater(gy2, 0, edge)
            self.assertLess(gy1, AREA[3], edge)

    def test_tepi_asing_ditolak(self):
        with self.assertRaises(ValueError):
            dock.collapsed_rect("tengah", 0, 0, 100, 100, AREA)


class TestBuka(unittest.TestCase):
    def test_kanan_menyisakan_margin(self):
        x, y = dock.open_rect("kanan", 100, 100, 400, 500, AREA)
        self.assertEqual(x, 1920 - 400 - 8)
        self.assertEqual(y, 100)

    def test_bawah_dan_jepit_vertikal(self):
        self.assertEqual(dock.open_rect("bawah", 100, 0, 400, 500, AREA)[1], 1040 - 500 - 8)
        self.assertEqual(dock.open_rect("kiri", 0, 5000, 400, 500, AREA)[1], 1040 - 500)


class TestAnimasi(unittest.TestCase):
    def test_berakhir_tepat_di_tujuan(self):
        langkah = dock.glide_steps((100, 100), (900, 700), 8)
        self.assertEqual(len(langkah), 8)
        self.assertEqual(langkah[-1], (900, 700))

    def test_ease_out_melompat_lebih_dulu(self):
        langkah = dock.glide_steps((0, 0), (100, 0), 4)
        self.assertGreater(langkah[0][0], 25)

    def test_satu_langkah(self):
        self.assertEqual(dock.glide_steps((0, 0), (10, 10), 1), [(10, 10)])


class TestJepit(unittest.TestCase):
    def test_posisi_negatif_dijepit(self):
        x, y = dock.clamp_rect(-5000, -5000, 400, 500, AREA)
        self.assertEqual((x, y), (-400 + dock.MIN_SIZE_TO_DOCK, -500 + dock.MIN_SIZE_TO_DOCK))

    def test_posisi_terlalu_kanan_dijepit(self):
        self.assertEqual(dock.clamp_rect(5000, 0, 400, 500, AREA)[0], 1920 - dock.MIN_SIZE_TO_DOCK)


if __name__ == "__main__":
    unittest.main()