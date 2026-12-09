"""Uji tambahan konverter: alat video, PDF->Word, dan pembersih Markdown."""

import unittest
from pathlib import Path

import converters as cv


class TestAlatBaru(unittest.TestCase):
    def test_alat_video_terdaftar(self):
        for key in ("video2md", "video2txt", "video2docx"):
            self.assertIn(key, cv.TOOLS_BY_KEY)
            self.assertEqual(cv.TOOLS_BY_KEY[key].kind, "files")
            self.assertIn(".mp4", cv.TOOLS_BY_KEY[key].accepts)

    def test_pdf_ke_word_hanya_pdf(self):
        tool = cv.TOOLS_BY_KEY["pdf2docx"]
        self.assertEqual(tool.accepts, frozenset({".pdf"}))
        self.assertIn("scan", tool.label.lower())

    def test_dialog_mencakup_video(self):
        self.assertIn("*.mp4", cv.DIALOG_PATTERN)
        self.assertIn("*.pdf", cv.DIALOG_PATTERN)


class TestPembersih(unittest.TestCase):
    def test_md_plain(self):
        teks = cv._md_plain("## Judul\n**tebal** dan `kode`\n- poin")
        self.assertNotIn("##", teks)
        self.assertNotIn("**", teks)
        self.assertNotIn("`", teks)
        self.assertIn("Judul", teks)
        self.assertIn("tebal", teks)
        self.assertIn("• poin", teks)


class TestTanpaAlat(unittest.TestCase):
    def test_video_tanpa_ai_ditolak_jelas(self):
        with self.assertRaises(ValueError):
            cv.media_to_markdown([Path("rapat.mp4")], cv.Ctx())


if __name__ == "__main__":
    unittest.main()
