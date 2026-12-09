"""Unit test modul privacy.py (masking zona gambar + sensor teks sensitif)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

import privacy  # noqa: E402


class TestMaskZones(unittest.TestCase):
    def setUp(self):
        self.img = Image.new("RGB", (200, 100), (255, 255, 255))

    def test_tanpa_zona_hanya_salinan(self):
        out = privacy.apply_mask_zones(self.img, [])
        self.assertIsNot(out, self.img)
        self.assertEqual(out.size, self.img.size)
        self.assertEqual(out.getpixel((5, 5)), (255, 255, 255))

    def test_kotak_solid_menutup_area(self):
        out = privacy.apply_mask_zones(self.img, [[0.0, 0.0, 0.5, 0.5]])
        self.assertEqual(out.getpixel((10, 10)), privacy.MASK_COLOR)   # dalam zona
        self.assertEqual(out.getpixel((190, 90)), (255, 255, 255))     # di luar zona

    def test_gambar_asli_tidak_berubah(self):
        privacy.apply_mask_zones(self.img, [[0.0, 0.0, 1.0, 1.0]])
        self.assertEqual(self.img.getpixel((10, 10)), (255, 255, 255))

    def test_pixelate_dan_blur_tidak_error(self):
        from PIL import ImageDraw
        img = self.img.copy()
        ImageDraw.Draw(img).rectangle([20, 10, 180, 90], fill=(20, 20, 20))
        for style in ("pixelate", "blur"):
            out = privacy.apply_mask_zones(img, [[0.1, 0.1, 0.9, 0.9]], style=style)
            self.assertEqual(out.size, img.size)
            # area yang aslinya gelap tetap gelap (tidak jadi putih)
            self.assertNotEqual(out.getpixel((100, 50)), (255, 255, 255), style)

    def test_zona_terbalik_dinormalkan(self):
        out = privacy.apply_mask_zones(self.img, [[0.5, 0.5, 0.0, 0.0]])
        self.assertEqual(out.getpixel((10, 10)), privacy.MASK_COLOR)

    def test_zona_rusak_diabaikan(self):
        out = privacy.apply_mask_zones(self.img, [[1, 2], None, "x", [0.5, 0.5, 0.5, 0.5]])
        self.assertEqual(out.getpixel((10, 10)), (255, 255, 255))

    def test_konversi_koordinat_bolak_balik(self):
        px = privacy.norm_to_pixels([0.25, 0.5, 0.75, 1.0], 400, 200)
        self.assertEqual(px, (100, 100, 300, 200))
        self.assertEqual(privacy.pixels_to_norm(px, 400, 200), [0.25, 0.5, 0.75, 1.0])

    def test_norm_to_pixels_clamp(self):
        self.assertIsNone(privacy.norm_to_pixels([0.5, 0.5, 0.5, 0.5], 100, 100))
        self.assertEqual(privacy.norm_to_pixels([-1, -1, 2, 2], 100, 100), (0, 0, 100, 100))

    def test_normalize_zones_membuang_kosong(self):
        zs = privacy.normalize_zones([[0, 0, 0.5, 0.5], [0, 0, 0, 0], ["a", "b", "c", "d"]])
        self.assertEqual(zs, [[0.0, 0.0, 0.5, 0.5]])

    def test_zones_summary(self):
        self.assertEqual(privacy.zones_summary([]), "belum ada zona")
        self.assertEqual(privacy.zones_summary([[0, 0, .1, .1], [0, 0, .2, .2]]), "2 zona aktif")


class TestRedactText(unittest.TestCase):
    def test_email_disamarkan_dan_pulih(self):
        masked, mp = privacy.redact_text("Hubungi saya di budi.santoso@kampus.ac.id ya")
        self.assertIn("[EMAIL_1]", masked)
        self.assertNotIn("budi.santoso@kampus.ac.id", masked)
        self.assertEqual(privacy.unredact_text(masked, mp),
                         "Hubungi saya di budi.santoso@kampus.ac.id ya")

    def test_token_dan_api_key(self):
        cases = ["AIzaSyA1B2C3D4E5F6G7H8I9J0KLMNOPQRST",
                 "sk-abcdefghijklmnopqrstuvwxyz123456",
                 "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"]
        for c in cases:
            masked, mp = privacy.redact_text(f"key: {c}")
            self.assertNotIn(c, masked, c)
            self.assertIn("[TOKEN_", masked)
            self.assertEqual(len(mp), 1)

    def test_bearer_disamarkan(self):
        masked, _ = privacy.redact_text("Authorization: Bearer abcdef1234567890xyz")
        self.assertIn("[TOKEN_1]", masked)
        self.assertNotIn("abcdef1234567890xyz", masked)

    def test_password_setelah_kata_kunci(self):
        masked, mp = privacy.redact_text("password: SuperRahasia123")
        self.assertIn("[SECRET_1]", masked)
        self.assertNotIn("SuperRahasia123", masked)
        self.assertEqual(list(mp.values()), ["SuperRahasia123"])

    def test_nik_dan_nomor_kartu(self):
        for raw in ["3201234567890123", "4111 1111 1111 1111"]:
            masked, _ = privacy.redact_text(f"NIK saya {raw}.")
            self.assertIn("[NIK_1]", masked, masked)
            self.assertNotIn(raw, masked)

    def test_nomor_telepon_indonesia_dan_internasional(self):
        masked, _ = privacy.redact_text("Telp +6281234567890 atau 081234567890")
        self.assertIn("[PHONE_1]", masked)
        self.assertIn("[PHONE_2]", masked)
        self.assertNotIn("6281234567890", masked)

    def test_angka_biasa_tidak_tersensor(self):
        teks = ("Tahun 2024, harga 150000, hasil 12*345=4140, IP 192.168.1.1, "
                "suhu 30 derajat, nomor soal 12.")
        masked, mp = privacy.redact_text(teks)
        self.assertEqual(masked, teks)
        self.assertEqual(mp, {})

    def test_tahun_dan_angka_pendek_di_dalam_kalimat(self):
        for teks in ["Ujian tahun 2025 sangat sulit.", "Totalnya 250000 rupiah.",
                     "Rumus: 3.14 * 2 = 6.28"]:
            self.assertEqual(privacy.redact_text(teks), (teks, {}))

    def test_placeholder_konsisten_untuk_nilai_sama(self):
        masked, mp = privacy.redact_text("a@b.com lalu a@b.com lagi, dan c@d.com")
        self.assertEqual(masked.count("[EMAIL_1]"), 2)
        self.assertIn("[EMAIL_2]", masked)
        self.assertEqual(len(mp), 2)

    def test_teks_kosong_aman(self):
        self.assertEqual(privacy.redact_text(""), ("", {}))
        self.assertEqual(privacy.redact_text(None), ("", {}))

    def test_unredact_tanpa_mapping(self):
        self.assertEqual(privacy.unredact_text("halo [EMAIL_1]", {}), "halo [EMAIL_1]")

    def test_unredact_tidak_merusak_placeholder_sepuluh(self):
        mapping = {"[EMAIL_1]": "satu@x.com", "[EMAIL_10]": "sepuluh@x.com"}
        out = privacy.unredact_text("[EMAIL_10] dan [EMAIL_1]", mapping)
        self.assertEqual(out, "sepuluh@x.com dan satu@x.com")

    def test_summary_dan_contains_placeholder(self):
        _, mp = privacy.redact_text("a@b.com dan c@d.com")
        self.assertEqual(privacy.summary(mp), "2 data sensitif disamarkan")
        self.assertEqual(privacy.summary({}), "")
        self.assertTrue(privacy.contains_placeholder("lihat [TOKEN_2]"))
        self.assertFalse(privacy.contains_placeholder("tidak ada"))

    def test_jwt_tidak_bocor(self):
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop"
        masked, _ = privacy.redact_text(f"token {jwt}")
        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", masked)


if __name__ == "__main__":
    unittest.main(verbosity=2)

