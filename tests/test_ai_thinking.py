"""Uji model tunggal (Gemini Flash 3.6) dan penanganan penolakan thinkingConfig."""

import time
import unittest

import ai


class TestModelTunggal(unittest.TestCase):
    def test_bawaan_memakai_gemini_flash_lite(self):
        self.assertEqual(ai.MODELS[ai.DEFAULT_TIER], "gemini-3.5-flash-lite")
        self.assertEqual(ai.model_for(ai.DEFAULT_TIER), "gemini-3.5-flash-lite")
        c = ai.Client(api_key="dummy")
        self.assertEqual(c.model, "gemini-3.5-flash-lite")
        self.assertEqual(c.think_level, "MINIMAL")

    def test_pilihan_mode_sudah_dihapus(self):
        for nama in ("AI_MODES", "DEFAULT_MODE", "mode_model", "mode_thinking", "mode_label"):
            self.assertFalse(hasattr(ai, nama), f"{nama} seharusnya sudah dihapus")

    def test_model_pilihan_sendiri_tetap_dihormati(self):
        c = ai.Client(api_key="dummy", model="gemini-4-hydrogen")
        self.assertEqual(c.model, "gemini-4-hydrogen")

    def test_setelan_generasi_memakai_minimal(self):
        cfg = ai.Client(api_key="dummy")._generation_config()
        self.assertEqual(cfg["thinkingConfig"], {"thinkingLevel": "MINIMAL"})
        self.assertEqual(cfg["maxOutputTokens"], ai.MAX_OUTPUT["standar"])


class TestPenolakanTidakPermanen(unittest.TestCase):
    """Dulu satu error 400 mematikan thinkingConfig selamanya (klien di-cache)."""

    def test_dicoba_lagi_setelah_jeda(self):
        c = ai.Client(api_key="dummy")
        c.thinking_ok = False
        c._thinking_rejected_at = time.monotonic()
        self.assertNotIn("thinkingConfig", c._generation_config())

        c._thinking_rejected_at = time.monotonic() - ai.THINKING_REPROBE - 1
        self.assertIn("thinkingConfig", c._generation_config())
        self.assertTrue(c.thinking_ok)

    def test_error_selain_400_tidak_mematikan_thinking(self):
        c = ai.Client(api_key="dummy")
        self.assertFalse(c._thinking_fallback(ai.AIError(403, "PERMISSION_DENIED", "tidak boleh")))
        self.assertTrue(c.thinking_ok)


if __name__ == "__main__":
    unittest.main()

