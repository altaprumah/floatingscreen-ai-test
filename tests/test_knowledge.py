"""Unit test modul knowledge.py (chunking, sinkronisasi inkremental, pencarian BM25)."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import knowledge as kb  # noqa: E402


class TestChunking(unittest.TestCase):
    def test_teks_pendek_satu_potongan(self):
        chunks = kb.chunk_text("VLAN memisahkan jaringan secara logis.")
        self.assertEqual(len(chunks), 1)
        self.assertIn("VLAN", chunks[0]["text"])

    def test_teks_panjang_dipecah(self):
        teks = ". ".join(f"Kalimat nomor {i} tentang jaringan komputer" for i in range(200))
        chunks = kb.chunk_text(teks, size=600, overlap=100)
        self.assertGreater(len(chunks), 1)
        for c in chunks:
            self.assertLessEqual(len(c["text"]), 700)     # toleransi batas kalimat

    def test_penanda_bagian_dipertahankan(self):
        teks = ("## Halaman 1\nIsi halaman pertama tentang STP dan loop.\n\n"
                "## Halaman 2\nIsi halaman kedua tentang VLAN trunking.")
        sections = [c["section"] for c in kb.chunk_text(teks)]
        self.assertIn("Halaman 1", sections)
        self.assertIn("Halaman 2", sections)

    def test_teks_kosong(self):
        self.assertEqual(kb.chunk_text(""), [])
        self.assertEqual(kb.chunk_text(None), [])

    def test_tokenize_membuang_stopword(self):
        toks = kb.tokenize("VLAN dan STP adalah protokol yang penting")
        self.assertIn("vlan", toks)
        self.assertIn("stp", toks)
        self.assertNotIn("dan", toks)
        self.assertNotIn("yang", toks)


class TestSyncFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / "materi"
        self.folder.mkdir()
        self.index = self.root / "index.json"

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, text):
        p = self.folder / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_indeks_awal(self):
        self._write("bab1.md", "VLAN memisahkan jaringan secara logis. STP mencegah loop.")
        self._write("bab2.txt", "Rumus subnetting: jumlah host = 2^n - 2.")
        res = kb.sync_folder(self.folder, path=self.index)
        self.assertEqual(res["files"], 2)
        self.assertGreaterEqual(res["chunks"], 2)
        self.assertEqual(res["added"], 2)
        self.assertTrue(self.index.exists())
        self.assertEqual(kb.stats(path=self.index)["files"], 2)

    def test_inkremental_tidak_membaca_ulang(self):
        self._write("a.md", "Isi pertama tentang routing statis.")
        kb.sync_folder(self.folder, path=self.index)
        res = kb.sync_folder(self.folder, path=self.index)
        self.assertEqual((res["added"], res["updated"], res["files"]), (0, 0, 1))

    def test_file_baru_terdeteksi(self):
        self._write("a.md", "Routing statis dan dinamis.")
        kb.sync_folder(self.folder, path=self.index)
        self._write("b.md", "Konfigurasi OSPF pada router Cisco.")
        res = kb.sync_folder(self.folder, path=self.index)
        self.assertEqual((res["added"], res["files"]), (1, 2))

    def test_file_diubah_terdeteksi(self):
        p = self._write("a.md", "Isi lama.")
        kb.sync_folder(self.folder, path=self.index)
        time.sleep(0.01)
        p.write_text("Isi baru yang jauh lebih panjang tentang firewall.", encoding="utf-8")
        res = kb.sync_folder(self.folder, path=self.index)
        self.assertEqual(res["updated"], 1)
        data = kb.load(self.index)
        teks = " ".join(c["text"] for v in data["files"].values() for c in v["chunks"])
        self.assertIn("firewall", teks)

    def test_file_dihapus_dibuang_dari_indeks(self):
        self._write("a.md", "Isi A tentang VLAN.")
        p = self._write("b.md", "Isi B tentang STP.")
        kb.sync_folder(self.folder, path=self.index)
        p.unlink()
        res = kb.sync_folder(self.folder, path=self.index)
        self.assertEqual((res["files"], res["removed"]), (1, 1))

    def test_file_kosong_dilewati(self):
        self._write("kosong.md", "   ")
        res = kb.sync_folder(self.folder, path=self.index)
        self.assertEqual((res["files"], res["skipped"]), (0, 1))

    def test_folder_tidak_ada(self):
        with self.assertRaises(ValueError):
            kb.sync_folder(self.root / "tidak-ada", path=self.index)

    def test_progress_dipanggil(self):
        self._write("a.md", "Materi A.")
        self._write("b.md", "Materi B.")
        calls = []
        kb.sync_folder(self.folder, progress=lambda d, t, n: calls.append((d, t, n)),
                       path=self.index)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[-1][0], calls[-1][1])       # done == total di akhir

    def test_hanya_ekstensi_didukung(self):
        self._write("gambar.png", "bukan teks")
        self._write("data.bin", "biner")
        self.assertEqual(kb.sync_folder(self.folder, path=self.index)["files"], 0)


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / "materi"
        self.folder.mkdir()
        (self.folder / "vlan.md").write_text(
            "VLAN memisahkan jaringan secara logis. VLAN trunking membawa banyak VLAN.", "utf-8")
        (self.folder / "ospf.md").write_text(
            "OSPF adalah protokol routing dinamis. OSPF memakai algoritma Dijkstra.", "utf-8")
        (self.folder / "subnet.txt").write_text(
            "Subnetting membagi jaringan. Rumus host = 2^n - 2.", "utf-8")
        self.index = self.root / "index.json"
        kb.sync_folder(self.folder, path=self.index)

    def tearDown(self):
        self.tmp.cleanup()

    def test_relevansi_vlan(self):
        hasil = kb.search("apa itu VLAN trunking", path=self.index)
        self.assertTrue(hasil)
        self.assertEqual(hasil[0]["source"], "vlan.md")
        self.assertGreater(hasil[0]["score"], 0)

    def test_relevansi_ospf(self):
        hasil = kb.search("protokol routing OSPF", path=self.index)
        self.assertEqual(hasil[0]["source"], "ospf.md")

    def test_top_k_dan_max_chars(self):
        hasil = kb.search("jaringan", top_k=2, max_chars=120, path=self.index)
        self.assertLessEqual(len(hasil), 2)
        self.assertLessEqual(sum(len(h["text"]) for h in hasil), 120)

    def test_kueri_tanpa_hasil(self):
        self.assertEqual(kb.search("zzzz tidak ada", path=self.index), [])
        self.assertEqual(kb.search("", path=self.index), [])

    def test_struktur_hasil(self):
        for h in kb.search("VLAN", path=self.index):
            for k in ("source", "section", "text", "score"):
                self.assertIn(k, h)

    def test_format_context(self):
        blok = kb.format_context(kb.search("VLAN", path=self.index))
        self.assertIn("REFERENSI", blok)
        self.assertIn("vlan.md", blok)
        self.assertEqual(kb.format_context([]), "")

    def test_sources_unik(self):
        chunks = [{"source": "a.md"}, {"source": "a.md"}, {"source": "b.md"}]
        self.assertEqual(kb.sources(chunks), ["a.md", "b.md"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

