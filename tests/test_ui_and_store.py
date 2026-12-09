import tempfile
import unittest
from pathlib import Path

import store
import theme


class TestThemeContrast(unittest.TestCase):
    def test_semua_tema_lulus_kontras_wcag(self):
        for key, pal in theme.THEMES.items():
            with self.subTest(theme=key):
                self.assertGreaterEqual(theme.contrast(pal.fg, pal.bg), 7.0)
                self.assertGreaterEqual(theme.contrast(pal.fg, pal.field), 7.0)
                self.assertGreaterEqual(theme.contrast(pal.fg, pal.surface), 5.5)
                self.assertGreaterEqual(theme.contrast(pal.on_accent, pal.accent), 4.5)

    def test_tema_default_obsidian_glass_gelap(self):
        pal = theme.set_theme("matte")
        self.assertEqual(pal.scheme, "dark")
        self.assertEqual(pal.name, "Obsidian Glass")


class TestStoreDelete(unittest.TestCase):
    def test_hapus_satu_entri_tanpa_menghapus_lainnya(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "history.jsonl"
            e1 = store.add("scan", "Soal 1", "Jawab 1", path=p)
            e2 = store.add("chat", "Soal 2", "Jawab 2", path=p)
            self.assertEqual(store.count(p), 2)

            self.assertTrue(store.delete_entry(e1, path=p))
            self.assertEqual(store.count(p), 1)
            sisa = store.all_entries(p)
            self.assertEqual(sisa[0]["question"], "Soal 2")

            # Entri yang sama tidak bisa dihapus dua kali
            self.assertFalse(store.delete_entry(e1, path=p))
            self.assertTrue(store.delete_entry(e2, path=p))
            self.assertEqual(store.count(p), 0)


if __name__ == "__main__":
    unittest.main()
