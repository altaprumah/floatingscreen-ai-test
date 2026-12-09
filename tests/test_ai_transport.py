"""Uji lapisan transport Gemini: pool koneksi, retry, timeout, dan permintaan kembar.

Semua jaringan diganti objek palsu, jadi test ini tidak memakai kuota dan butuh internet.
"""

import threading
import time
import unittest

import ai


class _Sock:
    def __init__(self):
        self.timeout = None

    def settimeout(self, value):
        self.timeout = value


class _Resp:
    """Jawaban HTTP palsu (bisa berisi baris SSE)."""

    def __init__(self, status=200, body=b'{"ok": true}', retry_after=None, lines=None):
        self.status, self._body, self.will_close = status, body, False
        self._retry_after, self._lines = retry_after, list(lines or [])

    def read(self):
        return self._body

    def readline(self):
        return self._lines.pop(0) if self._lines else b""

    def getheader(self, _name):
        return self._retry_after


class _HTTP:
    def __init__(self, delay=0.0, resp=None, error=None):
        self.delay, self._resp, self._error = delay, resp, error
        self.calls = 0

    def request(self, method, path, body=None, headers=None):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)

    def getresponse(self):
        if self._error is not None:
            raise self._error
        return self._resp


class _Conn:
    def __init__(self, delay=0.0, resp=None, error=None):
        self.sock = _Sock()
        self.http = _HTTP(delay, resp, error)
        self.closed = False

    def alive(self):
        return True

    def close(self):
        self.closed = True


class _Pool:
    """Pool palsu: mengembalikan koneksi baru dengan jawaban/status sesuai urutan."""

    def __init__(self, delay=0.0, statuses=None, responses=None, error=None):
        self.delay, self.statuses = delay, list(statuses or [])
        self.responses, self.error = list(responses or []), error
        self.released, self.acquired = [], 0

    def acquire(self):
        self.acquired += 1
        if self.responses:
            return _Conn(self.delay, self.responses.pop(0), self.error)
        if self.statuses:
            return _Conn(self.delay, _Resp(status=self.statuses.pop(0)), self.error)
        return _Conn(self.delay, _Resp(), self.error)

    def release(self, conn, reusable=True):
        self.released.append(reusable)

    def close_all(self):
        pass


def _client(**kw):
    kw.setdefault("hedge", False)
    return ai.Client(api_key="dummy", **kw)


class TestTanpaKunciGlobal(unittest.TestCase):
    """Dulu satu koneksi + satu lock dipakai semua fitur: chat menunggu di belakang fitur lain."""

    def test_tiga_permintaan_paralel_tidak_saling_menunggu(self):
        c = _client()
        c._pool = _Pool(delay=0.2)
        hasil = []

        def kerja():
            hasil.append(c._request("POST", "/x", {"a": 1}))

        threads = [threading.Thread(target=kerja) for _ in range(3)]
        mulai = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.monotonic() - mulai
        self.assertEqual(len(hasil), 3)
        self.assertLess(elapsed, 0.5, f"permintaan tampak berurutan ({elapsed:.2f}s)")

    def test_klien_tidak_lagi_punya_lock_global(self):
        self.assertFalse(hasattr(ai.Client(api_key="dummy"), "_lock"))


class TestPercobaanUlang(unittest.TestCase):
    def setUp(self):
        self._backoff = ai.Client._backoff
        ai.Client._backoff = staticmethod(lambda attempt, retry_after=None: None)

    def tearDown(self):
        ai.Client._backoff = self._backoff

    def test_503_diulang_lalu_berhasil(self):
        c = _client()
        pool = _Pool(statuses=[503, 200])
        c._pool = pool
        self.assertEqual(c._request("GET", "/models"), {"ok": True})
        self.assertEqual(pool.acquired, 2)

    def test_menyerah_setelah_dua_percobaan_ulang(self):
        c = _client()
        pool = _Pool(statuses=[503, 503, 503])
        c._pool = pool
        with self.assertRaises(ai.AIError):
            c._request("GET", "/models")
        self.assertEqual(pool.acquired, ai.RETRY_MAX + 1)

    def test_400_tidak_diulang(self):
        c = _client()
        pool = _Pool(statuses=[400])
        c._pool = pool
        with self.assertRaises(ai.AIError):
            c._request("GET", "/models")
        self.assertEqual(pool.acquired, 1)

    def test_byte_pertama_diam_gagal_cepat(self):
        c = _client()
        pool = _Pool(error=TimeoutError("read operation timed out"))
        c._pool = pool
        mulai = time.monotonic()
        with self.assertRaises(ConnectionError):
            c._request("GET", "/models")
        self.assertLess(time.monotonic() - mulai, 1.0)
        self.assertEqual(pool.acquired, ai.RETRY_MAX + 1)


class TestStreamingSSE(unittest.TestCase):
    def test_potongan_dibaca_dan_waktu_dicatat(self):
        baris = [
            b'data: {"candidates":[{"content":{"parts":[{"text":"Ha"}]}}]}\n',
            b'data: {"candidates":[{"content":{"parts":[{"text":"lo"}]},"finishReason":"STOP"}],'
            b'"usageMetadata":{"promptTokenCount":3,"candidatesTokenCount":2,'
            b'"thoughtsTokenCount":0,"totalTokenCount":5}}\n',
            b'',
        ]
        c = _client()
        c._pool = _Pool(responses=[_Resp(lines=baris)])
        potongan = []
        resp = c.generate_stream(c.model, [{"role": "user", "parts": [{"text": "hai"}]}],
                                 potongan.append)
        self.assertEqual(resp.text, "Halo")
        self.assertEqual(potongan, ["Ha", "lo"])
        self.assertEqual(resp.usage["total"], 5)
        self.assertEqual(resp.finish_reason, "STOP")
        for kunci in ("connect", "ttfb", "first", "total"):
            self.assertIn(kunci, resp.timings)

    def test_batal_pengguna_menutup_stream_tanpa_minta_ulang(self):
        baris = [b'data: {"candidates":[{"content":{"parts":[{"text":"Ha"}]}}]}\n']
        c = _client()
        pool = _Pool(responses=[_Resp(lines=baris)])
        c._pool = pool
        ev = threading.Event()
        ev.set()
        resp = c.generate_stream(c.model, [{"role": "user", "parts": [{"text": "hai"}]}],
                                 None, cancel_event=ev)
        self.assertEqual(resp.finish_reason, "CANCELLED")
        self.assertEqual(pool.acquired, 1)


class TestPermintaanKembar(unittest.TestCase):
    """Kalau byte pertama lama datang, permintaan kedua dikirim; yang lebih dulu menang."""

    def setUp(self):
        self._hedge = ai.HEDGE_DELAY
        ai.HEDGE_DELAY = 0.05

    def tearDown(self):
        ai.HEDGE_DELAY = self._hedge

    def test_memakai_jawaban_yang_lebih_dulu(self):
        c = ai.Client(api_key="dummy")
        urutan = {"n": 0}

        def fake(model, contents, on_delta=None, cancel_event=None, extra_stop=None,
                 on_first=None):
            idx = urutan["n"]
            urutan["n"] += 1
            if idx == 0:                       # lambat: 0,5 detik
                time.sleep(0.5)
                if on_first:
                    on_first()
                return ai.Response("lambat", {"total": 1}, model, "STOP")
            time.sleep(0.05)                   # kembarannya lebih cepat
            if on_first:
                on_first()
            if on_delta:
                on_delta("cepat")
            return ai.Response("cepat", {"total": 1}, model, "STOP")

        c._stream_once = fake
        potongan = []
        resp = c.generate_stream(c.model, [{"role": "user", "parts": [{"text": "hai"}]}],
                                 potongan.append)
        self.assertEqual(resp.text, "cepat")
        self.assertEqual(potongan, ["cepat"])
        self.assertTrue(resp.timings.get("hedge"))

    def test_kembar_tidak_dipakai_bila_server_cepat(self):
        c = ai.Client(api_key="dummy")
        panggilan = {"n": 0}

        def fake(model, contents, on_delta=None, cancel_event=None, extra_stop=None,
                 on_first=None):
            panggilan["n"] += 1
            if on_delta:
                on_delta("ok")
            return ai.Response("ok", {"total": 1}, model, "STOP")

        c._stream_once = fake
        resp = c.generate_stream(c.model, [{"role": "user", "parts": [{"text": "hai"}]}])
        self.assertEqual(resp.text, "ok")
        self.assertEqual(panggilan["n"], 1)
        self.assertFalse(resp.timings.get("hedge"))


if __name__ == "__main__":
    unittest.main()

