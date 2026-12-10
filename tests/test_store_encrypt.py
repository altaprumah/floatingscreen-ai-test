"""Uji enkripsi riwayat (DPAPI): tersandi di berkas, bisa dibaca lagi, migrasi entri lama."""

import json
import tempfile
import unittest
from pathlib import Path

import secret
import store


class TestEnkripsiRiwayat(unittest.TestCase):
    def setUp(self):
        if not secret.available():
            self.skipTest("DPAPI tidak tersedia di sistem ini")
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name) / "history.jsonl"
        store.set_encrypt(True)

    def tearDown(self):
        store.set_encrypt(True)
        self.tmp.cleanup()

    def test_isi_tidak_terbaca_di_berkas(self):
        store.add("chat", "pertanyaan rahasia", "jawaban NIK 12345", path=self.p)
        teks = self.p.read_text(encoding="utf-8")
        self.assertNotIn("12345", teks)
        self.assertNotIn("rahasia", teks)

    def test_bisa_dibaca_lagi(self):
        store.add("chat", "tanya", "jawab", path=self.p)
        e = store.all_entries(path=self.p)[0]
        self.assertEqual(e["question"], "tanya")
        self.assertEqual(e["answer"], "jawab")

    def test_pencarian_dan_hapus_tetap_jalan(self):
        store.add("chat", "tanya", "jawab penting", path=self.p)
        self.assertEqual(len(store.search("penting", path=self.p)), 1)
        e = store.all_entries(path=self.p)[0]
        self.assertTrue(store.delete_entry(e, path=self.p))
        self.assertEqual(store.count(path=self.p), 0)

    def test_entri_lama_plaintext_tetap_terbaca(self):
        baris = {"ts": "2026-01-01 00:00:00", "kind": "chat",
                 "question": "lama", "answer": "jawaban lama"}
        self.p.write_text(json.dumps(baris) + chr(10), encoding="utf-8")
        e = store.all_entries(path=self.p)[0]
        self.assertEqual(e["answer"], "jawaban lama")

    def test_migrasi_menyandikan_entri_lama(self):
        baris = {"ts": "x", "kind": "chat", "question": "lama", "answer": "rahasia123"}
        self.p.write_text(json.dumps(baris) + chr(10), encoding="utf-8")
        self.assertEqual(store.migrate(path=self.p), 1)
        self.assertNotIn("rahasia123", self.p.read_text(encoding="utf-8"))
        self.assertEqual(store.all_entries(path=self.p)[0]["answer"], "rahasia123")

    def test_token_rusak_aman(self):
        baris = {"ts": "x", "kind": "chat", "q_enc": "rusak", "a_enc": "rusak"}
        self.p.write_text(json.dumps(baris) + chr(10), encoding="utf-8")
        e = store.all_entries(path=self.p)[0]
        self.assertTrue(e.get("locked"))


if __name__ == "__main__":
    unittest.main()