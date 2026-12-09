"""Uji klien Gemini: satu tingkat (Standar), thinkingLevel, dan cadangan saat 400.

Termasuk uji migrasi config lama (tiga tingkat Hemat/Standar/Tinggi) ke satu tingkat.
"""

import json
import tempfile
import unittest
from pathlib import Path

import ai
import floating_ai


class TestSatuTingkat(unittest.TestCase):
    def test_hanya_standar(self):
        self.assertEqual(list(ai.TIERS), ["standar"])
        self.assertEqual(ai.TIERS["standar"], "Standar")

    def test_tier_lama_memakai_model_standar(self):
        for tier in ("hemat", "tinggi", "", "entah"):
            with self.subTest(tier=tier):
                self.assertEqual(ai.model_for(tier), ai.MODELS[ai.DEFAULT_TIER])
                self.assertEqual(ai.tier_label(tier), "Standar")

    def test_klien_tier_lama_tetap_standar(self):
        c = ai.Client(api_key="dummy", tier="hemat")
        self.assertEqual(c.tier, "standar")
        self.assertEqual(c.max_output, ai.MAX_OUTPUT["standar"])


class TestSetelanGenerasi(unittest.TestCase):
    def test_memakai_thinking_level_bukan_budget(self):
        cfg = ai.Client(api_key="dummy")._generation_config()
        self.assertEqual(cfg["thinkingConfig"], {"thinkingLevel": ai.DEFAULT_THINKING})
        self.assertNotIn("thinkingBudget", cfg["thinkingConfig"])
        self.assertEqual(cfg["maxOutputTokens"], ai.MAX_OUTPUT["standar"])

    def test_model_lite_paling_ringan(self):
        c = ai.Client(api_key="dummy", model="gemini-3.5-flash-lite")
        self.assertEqual(c._generation_config()["thinkingConfig"]["thinkingLevel"], "MINIMAL")

    def test_thinking_bisa_dimatikan(self):
        cfg = ai.Client(api_key="dummy")._generation_config(thinking=False)
        self.assertNotIn("thinkingConfig", cfg)


class TestCadanganTanpaThinking(unittest.TestCase):
    """Server menolak thinkingConfig (400) -> permintaan diulang sekali tanpa setelan itu."""

    def test_ulang_sekali_tanpa_thinking(self):
        c = ai.Client(api_key="dummy")
        bodies = []

        def fake_request(method, path, body=None):
            bodies.append(body)
            if "thinkingConfig" in (body or {}).get("generationConfig", {}):
                raise ai.AIError(400, "INVALID_ARGUMENT",
                                 "Request contains an invalid argument.")
            return {"candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                    "usageMetadata": {"totalTokenCount": 3}}

        c._request = fake_request
        resp = c.models.generate_content(model=c.model, contents="Halo")

        self.assertEqual(resp.text, "OK")
        self.assertEqual(len(bodies), 2)
        self.assertIn("thinkingConfig", bodies[0]["generationConfig"])
        self.assertNotIn("thinkingConfig", bodies[1]["generationConfig"])
        self.assertFalse(c.thinking_ok)

    def test_error_selain_400_tidak_diulang(self):
        c = ai.Client(api_key="dummy")

        def fake_request(method, path, body=None):
            raise ai.AIError(403, "PERMISSION_DENIED", "tidak boleh")

        c._request = fake_request
        with self.assertRaises(ai.AIError):
            c.models.generate_content(model=c.model, contents="Halo")
        self.assertTrue(c.thinking_ok)

    def test_streaming_diulang_tanpa_thinking(self):
        c = ai.Client(api_key="dummy", hedge=False)      # kembar tidak perlu: fokus pada 400
        seen = []

        def fake_stream_once(model, contents, on_delta=None, cancel_event=None, **kwargs):
            seen.append(c.thinking_ok)
            if c.thinking_ok:
                raise ai.AIError(400, "INVALID_ARGUMENT", "setelan ditolak")
            return ai.Response("Halo", {"prompt": 1, "completion": 1, "total": 2}, model, "STOP")

        c._stream_once = fake_stream_once
        resp = c.generate_stream(c.model, [{"role": "user", "parts": [{"text": "hai"}]}])

        self.assertEqual(resp.text, "Halo")
        self.assertEqual(seen, [True, False])


class TestMigrasiConfig(unittest.TestCase):
    """Config lama (tier hemat/tinggi) dirapikan tanpa menyentuh model pilihan pengguna."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.asli = floating_ai.CONFIG_PATH
        floating_ai.CONFIG_PATH = Path(self.tmp.name) / "config.json"

    def tearDown(self):
        floating_ai.CONFIG_PATH = self.asli
        self.tmp.cleanup()

    def _config(self, data):
        floating_ai.CONFIG_PATH.write_text(json.dumps(data), "utf-8")
        return floating_ai.Config()

    def test_tier_dan_model_lama_jadi_bawaan(self):
        cfg = self._config({"tier": "hemat", "model": "gemini-3.5-flash-lite"})
        self.assertEqual(cfg["tier"], "standar")
        self.assertEqual(cfg["model"], "")                      # kosong = pakai model bawaan
        self.assertEqual(ai.model_for(cfg["tier"]), ai.MODELS[ai.DEFAULT_TIER])

    def test_model_kosong_pakai_bawaan(self):
        cfg = self._config({"tier": "standar", "model": ""})
        self.assertEqual(cfg["model"], "")
        self.assertEqual(ai.model_for(cfg["tier"]), ai.MODELS[ai.DEFAULT_TIER])

    def test_kunci_mode_lama_diabaikan(self):
        cfg = self._config({"ai_mode": "teliti", "model": ""})
        self.assertNotIn("ai_mode", cfg.data)                   # pilihan mode sudah dihapus

    def test_model_pilihan_sendiri_dibiarkan(self):
        cfg = self._config({"tier": "tinggi", "model": "gemini-4-hydrogen"})
        self.assertEqual(cfg["tier"], "standar")
        self.assertEqual(cfg["model"], "gemini-4-hydrogen")


class TestPesanKuotaHarian(unittest.TestCase):
    """Kuota free tier dibatasi per hari: pesan harus menjelaskan itu, bukan "tunggu sebentar"."""

    def test_pesan_menyebut_batas_harian_dan_waktu_tunggu(self):
        err = ai.AIError(
            429, "RESOURCE_EXHAUSTED",
            "Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, "
            "description: Generate content requests per day limit exceeded on Free Tier. "
            "Please retry in 13h41m25.07s.")
        pesan = floating_ai.friendly_error(err)
        self.assertIn("harian", pesan)
        self.assertIn("13h41m", pesan)


if __name__ == "__main__":
    unittest.main()
