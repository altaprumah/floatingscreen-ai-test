"""Uji pilihan mode AI (Cepat/Seimbang/Teliti) dan penanganan penolakan thinkingConfig."""

import time
import unittest

import ai


class TestModeAI(unittest.TestCase):
    def test_mode_cepat_memakai_model_lite_dan_minimal(self):
        c = ai.Client(api_key="dummy", mode="cepat")
        self.assertEqual(c.model, "gemini-3.6-flash-lite")
        self.assertEqual(c.think_level, "MINIMAL")
        self.assertEqual(c._generation_config()["thinkingConfig"], {"thinkingLevel": "MINIMAL"})

    def test_mode_seimbang_adalah_bawaan(self):
        c = ai.Client(api_key="dummy", mode=ai.DEFAULT_MODE)
        self.assertEqual(c.model, ai.AI_MODES[ai.DEFAULT_MODE][0])
        self.assertEqual(c.think_level, ai.AI_MODES[ai.DEFAULT_MODE][1])

    def test_mode_teliti_memakai_low(self):
        c = ai.Client(api_key="dummy", mode="teliti")
        self.assertEqual(c.think_level, "LOW")
        self.assertEqual(c._generation_config()["thinkingConfig"], {"thinkingLevel": "LOW"})

    def test_mode_asing_jatuh_ke_bawaan(self):
        c = ai.Client(api_key="dummy", mode="entah")
        self.assertIsNone(c.mode)
        self.assertEqual(c.model, ai.model_for(ai.DEFAULT_TIER))

    def test_model_pilihan_sendiri_tidak_ditimpa_mode(self):
        c = ai.Client(api_key="dummy", model="gemini-4-hydrogen", mode="teliti")
        self.assertEqual(c.model, "gemini-4-hydrogen")
        self.assertEqual(c.think_level, "LOW")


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
