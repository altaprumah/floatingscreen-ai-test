"""Unit test modul context_detect.py (klasifikasi konteks aplikasi aktif)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import context_detect as cd  # noqa: E402


class TestClassifyContext(unittest.TestCase):
    def kind(self, process="", title=""):
        return cd.classify_context({"process": process, "title": title})["kind"]

    def test_ide_dan_editor(self):
        self.assertEqual(self.kind("Code.exe", "app.py - Visual Studio Code"), "code")
        self.assertEqual(self.kind("pycharm64.exe", "main.py - PyCharm"), "code")
        self.assertEqual(self.kind("sublime_text.exe", "notes.txt"), "code")
        self.assertEqual(self.kind("Cursor.exe", "project"), "code")

    def test_terminal(self):
        for p in ("WindowsTerminal.exe", "powershell.exe", "cmd.exe", "pwsh.exe"):
            self.assertEqual(self.kind(p, "C:\\Users"), "code", p)

    def test_browser_judul_kode(self):
        self.assertEqual(self.kind("chrome.exe", "app.py - Stack Overflow"), "code")
        self.assertEqual(self.kind("firefox.exe", "github.com/user/repo"), "code")

    def test_spreadsheet(self):
        self.assertEqual(self.kind("EXCEL.EXE", "Book1 - Excel"), "sheet")
        self.assertEqual(self.kind("soffice.bin", "Untitled - LibreOffice Calc"), "sheet")
        self.assertEqual(self.kind("chrome.exe", "Anggaran - Google Sheets"), "sheet")

    def test_dokumen(self):
        self.assertEqual(self.kind("WINWORD.EXE", "Skripsi.docx"), "doc")
        self.assertEqual(self.kind("chrome.exe", "Google Docs"), "doc")
        self.assertEqual(self.kind("Obsidian.exe", "catatan"), "doc")
        self.assertEqual(self.kind("Acrobat.exe", "jurnal.pdf"), "doc")

    def test_komunikasi(self):
        self.assertEqual(self.kind("OUTLOOK.EXE", "Inbox - Outlook"), "comm")
        self.assertEqual(self.kind("WhatsApp.exe", "WhatsApp"), "comm")
        self.assertEqual(self.kind("Discord.exe", "Discord"), "comm")
        self.assertEqual(self.kind("chrome.exe", "Gmail - Inbox"), "comm")

    def test_video(self):
        self.assertEqual(self.kind("vlc.exe", "video.mp4 - VLC"), "video")
        self.assertEqual(self.kind("chrome.exe", "YouTube - Google Chrome"), "video")
        self.assertEqual(self.kind("zoom.exe", "Zoom Meeting"), "video")

    def test_tidak_dikenal_jadi_general(self):
        self.assertEqual(self.kind("explorer.exe", "Downloads"), "general")
        self.assertEqual(self.kind("", ""), "general")
        self.assertEqual(self.kind("unknownapp.exe", "judul aneh"), "general")

    def test_hasil_selalu_lengkap(self):
        for info in ({"process": "Code.exe", "title": "x"}, {"process": "", "title": ""}):
            ctx = cd.classify_context(info)
            for k in ("kind", "label", "hint", "prompt_addon"):
                self.assertIn(k, ctx)
            self.assertIsInstance(ctx["label"], str)

    def test_addon_kosong_hanya_untuk_general(self):
        self.assertEqual(cd.classify_context({"process": "", "title": ""})["prompt_addon"], "")
        for p in ("Code.exe", "excel.exe", "winword.exe", "outlook.exe", "vlc.exe"):
            self.assertTrue(cd.classify_context({"process": p, "title": ""})["prompt_addon"], p)

    def test_describe(self):
        self.assertEqual(cd.describe({"process": "Code.exe", "title": ""}), "Kode (Code.exe)")
        self.assertEqual(cd.describe({"process": "", "title": ""}), "Umum")


class TestWindowHelpers(unittest.TestCase):
    def test_is_self_window_berdasarkan_pid(self):
        self.assertTrue(cd.is_self_window({"pid": 1234, "title": "x"}, 1234))
        self.assertFalse(cd.is_self_window({"pid": 99, "title": "x"}, 1234))

    def test_is_self_window_berdasarkan_judul(self):
        self.assertTrue(cd.is_self_window({"pid": 1, "title": "Floating AI"}, 999))
        self.assertFalse(cd.is_self_window({"pid": 1, "title": "Visual Studio Code"}, 999))

    def test_is_self_window_input_kosong(self):
        self.assertFalse(cd.is_self_window({}, 1))
        self.assertFalse(cd.is_self_window(None, 1))

    def test_get_active_window_tidak_crash(self):
        win = cd.get_active_window()
        for k in ("hwnd", "title", "process", "pid"):
            self.assertIn(k, win)
        self.assertIsInstance(win["hwnd"], int)
        self.assertIsInstance(win["title"], str)

    def test_detect_mengembalikan_dua_bagian(self):
        out = cd.detect()
        self.assertIn("win", out)
        self.assertIn("ctx", out)
        self.assertIn("kind", out["ctx"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
