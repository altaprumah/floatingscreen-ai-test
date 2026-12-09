"""Uji pemangkasan riwayat chat: gambar lama tidak dikirim ulang dan panjang dibatasi."""

import unittest

import ai


class _Stub:
    """Klien palsu: selalu menjawab satu kalimat pendek."""

    def __init__(self, jawaban="jawaban"):
        self.jawaban, self.terakhir = jawaban, None

    def _balas(self, model, contents):
        self.terakhir = contents
        return ai.Response(self.jawaban, {"prompt": 1, "completion": 1,
                                          "thoughts": 0, "total": 2}, model, "STOP")

    def _generate(self, model, contents):
        return self._balas(model, contents)

    def generate_stream(self, model, contents, on_delta=None, cancel_event=None):
        resp = self._balas(model, contents)
        if on_delta:
            on_delta(resp.text)
        return resp


def _gambar() -> ai.Part:
    return ai.Part.from_bytes(b"x" * 32, "image/jpeg")


class TestRiwayatChat(unittest.TestCase):
    def test_hanya_gambar_terakhir_yang_dikirim(self):
        chat = ai.Chat(_Stub(), "m")
        for i in range(ai.KEEP_IMAGES + 3):
            chat.send_message([f"pertanyaan {i}", _gambar()])
        bergambar = [m for m in chat.history
                     if m.get("role") == "user"
                     and any("inline_data" in p for p in m.get("parts") or [])]
        self.assertEqual(len(bergambar), ai.KEEP_IMAGES)

    def test_gambar_lama_diganti_keterangan(self):
        chat = ai.Chat(_Stub(), "m")
        for i in range(ai.KEEP_IMAGES + 2):
            chat.send_message([f"pertanyaan {i}", _gambar()])
        teks = [p.get("text") for m in chat.history if m.get("role") == "user"
                for p in m.get("parts") or [] if isinstance(p, dict)]
        self.assertIn("[gambar sebelumnya]", teks)

    def test_jumlah_giliran_dibatasi(self):
        chat = ai.Chat(_Stub(), "m")
        for i in range(ai.MAX_HISTORY + 6):
            chat.send_message(f"tanya {i}")
        self.assertLessEqual(len(chat.history), ai.MAX_HISTORY)
        self.assertEqual(chat.history[0]["role"], "user")

    def test_teks_berlebih_dipangkas(self):
        asli = ai.MAX_HISTORY_CHARS
        ai.MAX_HISTORY_CHARS = 4000
        try:
            chat = ai.Chat(_Stub("x" * 500), "m")
            for _ in range(6):
                chat.send_message("y" * 1000)
            self.assertLessEqual(chat._chars(), ai.MAX_HISTORY_CHARS)
        finally:
            ai.MAX_HISTORY_CHARS = asli

    def test_token_berpikir_ikut_dihitung(self):
        stub = _Stub()
        stub._balas = lambda model, contents: ai.Response(
            "ok", {"prompt": 5, "completion": 2, "thoughts": 0, "total": 7}, model, "STOP")
        chat = ai.Chat(stub, "m")
        chat.send_message("hai")
        self.assertEqual(chat.usage["total"], 7)

    def test_reset_mengosongkan_riwayat(self):
        chat = ai.Chat(_Stub(), "m")
        chat.send_message("hai")
        chat.reset()
        self.assertEqual(chat.history, [])
        self.assertEqual(chat.usage["total"], 0)


if __name__ == "__main__":
    unittest.main()
