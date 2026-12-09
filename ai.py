"""
Klien Google Gemini untuk Floating AI.

Langsung ke REST API lewat `http.client` (pustaka standar) — tanpa SDK berat, sehingga RAM,
ukuran .exe, dan waktu startup kecil.

Bentuk API meniru yang dipakai program:
    client.models.generate_content(model=..., contents=[gambar, "teks"])
    client.models.list()
    client.chats.create(model=...).send_message(...)

Catatan performa (v3.17):
  * `thinkingConfig.thinkingLevel` = MINIMAL secara bawaan (terukur 0,9 dtk vs 3,2 dtk untuk
    LOW, dan 0 vs ~100 token "berpikir"). Mode "teliti" memakai LOW bila pengguna memilihnya.
  * Satu koneksi keep-alive **tidak lagi dipakai bersama semua fitur**: ada pool kecil dan
    lock hanya dipegang saat mengambil/mengembalikan koneksi, bukan selama membaca jawaban.
    Fitur yang sedang menunggu jawaban tidak lagi memblokir fitur lain.
  * Timeout berlapis (connect / byte pertama / jeda antar potongan / total) supaya server yang
    diam gagal cepat dengan pesan jelas, bukan menggantung sampai 90 detik.
  * Bila byte pertama belum tiba dalam `HEDGE_DELAY`, permintaan kembar dikirim lewat koneksi
    kedua; yang menjawab lebih dulu dipakai, yang kalah ditutup. Ini menetralkan macet
    intermiten yang pernah terukur 40–60 detik.
  * Setiap permintaan mencatat latency (ttfb, potongan pertama, total, token) ke log.

Modul ini tidak bergantung pada tkinter. Pillow hanya diimpor saat ada gambar dikirim.
"""

import base64
import http.client
import io
import json
import logging
import random
import select
import socket
import threading
import time

log = logging.getLogger("floatingai.ai")

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

# ---------- batas waktu berlapis ----------
DEFAULT_TIMEOUT = 90        # batas keseluruhan satu permintaan
CONNECT_TIMEOUT = 5.0       # buka soket + jabat tangan TLS
SEND_TIMEOUT = 30.0         # kirim body (gambar/PDF bisa besar)
FIRST_BYTE_TIMEOUT = 15.0   # server harus mulai menjawab
CHUNK_IDLE_TIMEOUT = 30.0   # jeda maksimum antar potongan jawaban

HEDGE_DELAY = 4.0           # kirim permintaan kembar bila belum ada byte pertama (4 dtk)
MAX_IDLE_REUSE = 45.0       # koneksi diam lebih lama dari ini jangan dipakai ulang
POOL_SIZE = 3               # koneksi keep-alive per klien
RETRY_MAX = 2               # percobaan ulang untuk gangguan sementara
RETRY_CODES = (500, 502, 503, 504)      # 429 (kuota) tidak diulang, kecuali ada Retry-After
THINKING_REPROBE = 600.0    # setelah ditolak (400), thinkingConfig dicoba lagi setelah 10 menit

# ---------- model & tingkat "berpikir" ----------
# Hanya satu tingkat (Standar) yang tersisa; pilihan Cepat/Seimbang/Teliti mengatur
# pasangan model + thinkingLevel, jadi tidak ada kombinasi yang ditolak server.
DEFAULT_TIER = "standar"
TIERS = {"standar": "Standar"}
MODELS = {"standar": "gemini-3.6-flash"}

# Batas panjang jawaban. Lebih kecil = lebih cepat & lebih hemat token.
MAX_OUTPUT = {"standar": 1400}

# Pilihan mode yang dilihat pengguna: (model, thinkingLevel, label).
AI_MODES = {
    "cepat": ("gemini-3.6-flash-lite", "MINIMAL", "Cepat"),
    "seimbang": ("gemini-3.6-flash", "MINIMAL", "Seimbang"),
    "teliti": ("gemini-3.6-flash", "LOW", "Teliti"),
}
DEFAULT_MODE = "seimbang"

# Tingkat "berpikir": MINIMAL = paling cepat (0 token berpikir), LOW = lebih dalam.
FAST_THINKING = {"lite": "MINIMAL"}       # model *-lite: paling ringan
DEFAULT_THINKING = "MINIMAL"              # model lain: tetap cepat
DEEP_THINKING = "LOW"                     # hanya untuk mode "teliti"

# Riwayat chat dibatasi agar gambar lama tidak menumpuk di memori / ikut terkirim ulang.
MAX_HISTORY = 12
KEEP_IMAGES = 2                           # hanya N giliran terakhir yang gambarnya dikirim
MAX_HISTORY_CHARS = 48_000                # perkiraan batas isi riwayat (~12k token)


class AIError(Exception):
    """Error dari server Gemini. str(e) memuat kode + status agar mudah dipetakan ke pesan pengguna."""

    def __init__(self, code: int, status: str, message: str):
        self.code, self.status, self.message = code, status, message
        super().__init__(f"{code} {status}. {{'error': {{'code': {code}, "
                         f"'message': '{message}', 'status': '{status}'}}}}")


GeminiError = AIError


def model_for(tier: str) -> str:
    """Model bawaan untuk satu tingkat. Nilai lama/asing otomatis jatuh ke Standar."""
    return MODELS.get(tier) or MODELS[DEFAULT_TIER]


def tier_label(tier: str) -> str:
    return TIERS.get(tier, TIERS[DEFAULT_TIER])


def mode_model(mode: str) -> str:
    """Model untuk satu mode (cepat/seimbang/teliti). Mode asing -> seimbang."""
    return (AI_MODES.get(mode) or AI_MODES[DEFAULT_MODE])[0]


def mode_thinking(mode: str) -> str:
    """thinkingLevel untuk satu mode."""
    return (AI_MODES.get(mode) or AI_MODES[DEFAULT_MODE])[1]


def mode_label(mode: str) -> str:
    """Label mode untuk UI."""
    return (AI_MODES.get(mode) or AI_MODES[DEFAULT_MODE])[2]


def thinking_level(model: str) -> str:
    """Tingkat berpikir paling ringan untuk model ini (supaya jawaban cepat keluar)."""
    m = (model or "").lower()
    for key, level in FAST_THINKING.items():
        if key in m:
            return level
    return DEFAULT_THINKING


def fmt_tokens(n) -> str:
    """Format jumlah token agar ringkas: 950, 12.3k, 1.24M."""
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return "0"
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return f"{n / 1_000_000:.2f}M"


class Part:
    """Data biner inline (mis. PDF) untuk dikirim bersama teks."""

    def __init__(self, data: bytes, mime_type: str):
        self.data, self.mime_type = data, mime_type

    @classmethod
    def from_bytes(cls, data: bytes, mime_type: str) -> "Part":
        return cls(data, mime_type)


class Response:
    """Jawaban Gemini lengkap dengan pemakaian token dan catatan waktu."""

    def __init__(self, text: str, usage: dict = None, model: str = "", finish_reason=None,
                 raw=None, timings: dict = None):
        self.text = text or ""
        self.usage = usage or {"prompt": 0, "completion": 0, "thoughts": 0, "total": 0}
        self.model, self.finish_reason, self.raw = model, finish_reason, raw
        self.timings = timings or {}


def _jpeg_b64(img, quality: int = 82) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=False)   # kecil = lebih cepat
    return base64.b64encode(buf.getvalue()).decode("ascii")


def to_parts(item) -> list:
    """str / Part / gambar Pillow / daftar campuran -> daftar 'parts' format REST."""
    if isinstance(item, (list, tuple)):
        return [p for x in item for p in to_parts(x)]
    if isinstance(item, str):
        return [{"text": item}]
    if isinstance(item, Part):
        return [{"inline_data": {"mime_type": item.mime_type,
                                 "data": base64.b64encode(item.data).decode("ascii")}}]
    if hasattr(item, "convert") and hasattr(item, "save"):        # gambar Pillow
        return [{"inline_data": {"mime_type": "image/jpeg", "data": _jpeg_b64(item)}}]
    raise TypeError(f"Jenis isi tidak didukung: {type(item).__name__}")


def _usage_of(meta: dict) -> dict:
    """Ambil pemakaian token; token 'berpikir' dipisah agar biaya terlihat jujur."""
    u = meta or {}
    used = {"prompt": u.get("promptTokenCount") or 0,
            "completion": u.get("candidatesTokenCount") or 0,
            "thoughts": u.get("thoughtsTokenCount") or 0,
            "total": u.get("totalTokenCount") or 0}
    if not used["total"]:
        used["total"] = used["prompt"] + used["completion"] + used["thoughts"]
    return used


def _model_path(model: str) -> str:
    return model if model.startswith("models/") else f"models/{model}"


def _log_timing(kind: str, model: str, resp: "Response", note: str = ""):
    """Catat latency satu permintaan ke log — supaya keluhan 'lambat' bisa dilacak."""
    t = resp.timings or {}
    u = resp.usage or {}
    log.info("ai %s model=%s connect=%.2fs ttfb=%.2fs first=%.2fs total=%.2fs "
             "prompt=%s out=%s think=%s finish=%s%s",
             kind, model, t.get("connect", 0.0), t.get("ttfb", 0.0), t.get("first", 0.0),
             t.get("total", 0.0), u.get("prompt", 0), u.get("completion", 0),
             u.get("thoughts", 0), resp.finish_reason, note)


class _Conn:
    """Satu koneksi HTTPS keep-alive. Dibuka sendiri, diperiksa sebelum dipakai ulang."""

    def __init__(self, host: str, timeout: float = CONNECT_TIMEOUT):
        self.host = host
        self.timeout = timeout
        self.http = None
        self.last_used = time.monotonic()

    def open(self):
        """Buka koneksi + jabat tangan TLS (satu bagian yang memakai batas connect)."""
        self.http = http.client.HTTPSConnection(self.host, timeout=self.timeout)
        self.http.connect()
        self.http.sock.settimeout(SEND_TIMEOUT)
        self.last_used = time.monotonic()
        return self

    @property
    def sock(self):
        return self.http.sock if self.http is not None else None

    def alive(self) -> bool:
        """Murah: koneksi layak dipakai ulang? (diam terlalu lama / sudah ditutup server)."""
        sock = self.sock
        if sock is None:
            return False
        if time.monotonic() - self.last_used > MAX_IDLE_REUSE:
            return False
        try:                                    # ada data tak terduga (EOF/galat) -> buang
            ready, _, _ = select.select([sock], [], [], 0)
        except (OSError, ValueError):
            return False
        return not ready

    def close(self):
        try:
            if self.http is not None:
                self.http.close()
        except Exception:  # noqa: BLE001
            pass
        self.http = None


class _Pool:
    """Pool kecil koneksi keep-alive.

    Lock di sini hanya melindungi daftar koneksi (operasi mikrodetik). Membaca jawaban
    **tidak** memegang lock, jadi dua fitur tidak lagi saling mengunci.
    """

    def __init__(self, host: str, size: int = POOL_SIZE):
        self.host, self.size = host, size
        self._idle = []
        self._lock = threading.Lock()

    def acquire(self) -> _Conn:
        while True:
            with self._lock:
                conn = self._idle.pop() if self._idle else None
            if conn is None:
                break
            if conn.alive():
                return conn
            conn.close()                        # basi: buang, lalu coba koneksi lain / buka baru
        return _Conn(self.host).open()

    def release(self, conn: _Conn, reusable: bool = True):
        if conn is None:
            return
        if not reusable:
            conn.close()
            return
        conn.last_used = time.monotonic()
        with self._lock:
            if len(self._idle) < self.size:
                self._idle.append(conn)
                return
        conn.close()

    def close_all(self):
        with self._lock:
            idle, self._idle = self._idle, []
        for conn in idle:
            conn.close()


class Client:
    """Klien Gemini. Satu klien punya pool koneksi sendiri; boleh dipakai banyak thread."""

    HOST, PORT = "generativelanguage.googleapis.com", None
    SCHEME = "https"
    PREFIX = "/v1beta"

    def __init__(self, api_key: str = "", model: str = "", tier: str = DEFAULT_TIER,
                 timeout: int = DEFAULT_TIMEOUT, max_output: int = None,
                 mode: str = None, hedge: bool = True):
        self.api_key = (api_key or "").strip()
        if not self.api_key:
            raise ValueError("API key kosong.")
        self.tier = tier if tier in TIERS else DEFAULT_TIER
        self.mode = mode if mode in AI_MODES else None
        self.model = ((model or "").strip()
                      or (mode_model(self.mode) if self.mode else model_for(self.tier)))
        # Tingkat berpikir mengikuti mode bila dipilih; kalau tidak, diturunkan dari model.
        self.think_level = mode_thinking(self.mode) if self.mode else thinking_level(self.model)
        self.timeout = timeout
        self.max_output = int(max_output or MAX_OUTPUT.get(self.tier, 1400))
        self.hedge = hedge
        # Bila server menolak thinkingConfig (400), setelan itu dimatikan sementara lalu
        # dicoba lagi otomatis setelah THINKING_REPROBE — tidak memperlambat selamanya.
        self.thinking_ok = True
        self._thinking_rejected_at = 0.0
        self.usage_total = {"prompt": 0, "completion": 0, "thoughts": 0, "total": 0, "calls": 0}
        self.models, self.chats = _Models(self), _Chats(self)
        self._pool = _Pool(self.HOST)

    # ---------- koneksi ----------
    def close(self):
        self._pool.close_all()

    def _headers(self, data=None) -> dict:
        h = {"Content-Type": "application/json", "User-Agent": "FloatingAI",
             "x-goog-api-key": self.api_key}
        if data is not None:
            h["Content-Length"] = str(len(data))
        return h

    # ---------- parameter generasi ----------
    def _thinking_enabled(self) -> bool:
        """Boleh mengirim thinkingConfig sekarang? (dicoba lagi setelah THINKING_REPROBE)."""
        if self.thinking_ok:
            return True
        if time.monotonic() - self._thinking_rejected_at >= THINKING_REPROBE:
            self.thinking_ok = True                # coba lagi sekali; ditolak -> mati lagi
            return True
        return False

    def _generation_config(self, thinking: bool = None) -> dict:
        """Setelan generasi: jawaban pendek + berpikir seringkas mungkin."""
        cfg = {"temperature": 0.2, "maxOutputTokens": self.max_output}
        use = self._thinking_enabled() if thinking is None else thinking
        if use:                                  # thinkingLevel: MINIMAL/LOW -> jauh lebih cepat
            cfg["thinkingConfig"] = {"thinkingLevel": self.think_level}
        return cfg

    def _thinking_fallback(self, err: "AIError") -> bool:
        """True bila error 400 bisa diatasi dengan mematikan thinkingConfig."""
        if not self.thinking_ok or getattr(err, "code", 0) != 400:
            return False
        self.thinking_ok = False                 # jangan kirim lagi untuk sementara
        self._thinking_rejected_at = time.monotonic()
        return True

    @staticmethod
    def _backoff(attempt: int, retry_after=None):
        """Jeda sebelum percobaan ulang: hormati Retry-After bila ada, sisanya backoff + jitter."""
        try:
            delay = min(10.0, float(retry_after)) if retry_after else \
                0.4 * (2 ** attempt) + random.uniform(0, 0.2)
        except (TypeError, ValueError):
            delay = 0.4 * (2 ** attempt)
        time.sleep(delay)

    # ---------- permintaan biasa (satu jawaban utuh) ----------
    def _request(self, method: str, path: str, body=None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = self._headers(data)
        last_err = None
        for attempt in range(RETRY_MAX + 1):
            conn = None
            try:
                conn = self._pool.acquire()
                conn.sock.settimeout(SEND_TIMEOUT)
                conn.http.request(method, self.PREFIX + path, body=data, headers=headers)
                conn.sock.settimeout(self.timeout)
                r = conn.http.getresponse()
                raw = r.read().decode("utf-8", "replace")
                self._pool.release(conn, not r.will_close and r.status < 500)
                conn = None
                if r.status < 400:
                    return json.loads(raw) if raw.strip() else {}
                err = self._error_from(r.status, raw)
                retry_after = r.getheader("Retry-After")
                if attempt < RETRY_MAX and (err.code in RETRY_CODES
                                            or (err.code == 429 and retry_after)):
                    last_err = err
                    self._backoff(attempt, retry_after)
                    continue
                raise err
            except (OSError, http.client.HTTPException) as e:
                if conn is not None:
                    conn.close()            # koneksi rusak: jangan dipakai ulang
                last_err = ConnectionError(f"connect error: {e}")
                if attempt < RETRY_MAX:
                    self._backoff(attempt)
                    continue
                raise ConnectionError(f"connect error: {e}") from None
        raise last_err                                  # pragma: no cover

    # ---------- minta jawaban ----------
    def _generate(self, model: str, contents: list) -> Response:
        t0 = time.monotonic()
        raw = self._generate_raw(model, contents)
        resp = self._parse(raw, model)
        resp.timings = {"ttfb": time.monotonic() - t0, "first": time.monotonic() - t0,
                        "total": time.monotonic() - t0}
        reason = (raw.get("promptFeedback") or {}).get("blockReason")
        if reason and not resp.text:
            raise AIError(400, "BLOCKED", f"Permintaan diblokir oleh Gemini ({reason}).")
        self._count(resp)
        _log_timing("generate", model, resp)
        return resp

    def _generate_raw(self, model: str, contents: list) -> dict:
        """POST generateContent; bila thinkingConfig ditolak (400), ulangi tanpa setelan itu."""
        path = f"/{_model_path(model)}:generateContent"
        body = {"contents": contents, "generationConfig": self._generation_config()}
        try:
            return self._request("POST", path, body)
        except AIError as e:
            if not self._thinking_fallback(e):
                raise
            body = {"contents": contents,
                    "generationConfig": self._generation_config(thinking=False)}
            return self._request("POST", path, body)

    @staticmethod
    def _parse(raw: dict, model: str) -> Response:
        cands = raw.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        return Response(text, _usage_of(raw.get("usageMetadata")), model,
                        cands[0].get("finishReason") if cands else None, raw)

    def _count(self, resp: Response):
        self.usage_total["calls"] += 1
        for k in ("prompt", "completion", "thoughts", "total"):
            self.usage_total[k] += int(resp.usage.get(k, 0) or 0)

    # ---------- jawaban bertahap (streaming) ----------
    @staticmethod
    def _stopped(*events) -> bool:
        """True bila salah satu event (batal pengguna / pemenang lain) sudah diset."""
        return any(ev is not None and ev.is_set() for ev in events)

    def generate_stream(self, model: str, contents: list, on_delta=None,
                        cancel_event=None) -> Response:
        """Minta jawaban bertahap; on_delta(potongan) dipanggil tiap potongan teks tiba.

        Memakai endpoint SSE (streamGenerateContent?alt=sse). Bila server menolak
        thinkingConfig (400), permintaan diulang sekali tanpa setelan itu.
        """
        try:
            return self._stream_dispatch(model, contents, on_delta, cancel_event)
        except AIError as e:
            if not self._thinking_fallback(e):
                raise
            return self._stream_dispatch(model, contents, on_delta, cancel_event)

    def _stream_dispatch(self, model: str, contents: list, on_delta=None,
                         cancel_event=None) -> Response:
        """Satu percobaan; bila byte pertama lama datang, permintaan kembar ikut dijalankan."""
        if not self.hedge:
            return self._stream_once(model, contents, on_delta, cancel_event)

        first, done = threading.Event(), threading.Event()
        gate, state = threading.Lock(), {"winner": None}
        stops = [threading.Event(), threading.Event()]
        results, errors = [None, None], [None, None]

        def claim(idx: int) -> bool:
            """Tandai pemenang (sekali saja) dan hentikan percobaan yang kalah."""
            with gate:
                if state["winner"] is None:
                    state["winner"] = idx
                won = state["winner"] == idx
            if not won:
                stops[idx].set()
            return won

        def make_delta(idx: int):
            def cb(piece):
                if state["winner"] is not None and state["winner"] != idx:
                    return                      # kalah: sisa potongannya dibuang
                if not claim(idx):
                    return
                first.set()
                if on_delta:
                    on_delta(piece)
            return cb

        def run(idx: int):
            try:
                results[idx] = self._stream_once(model, contents, make_delta(idx), cancel_event,
                                                 extra_stop=stops[idx], on_first=first.set)
            except BaseException as e:          # noqa: BLE001  (diteruskan ke pemanggil)
                errors[idx] = e
            finally:
                if idx == 0:
                    done.set()

        threads = [threading.Thread(target=run, args=(0,), daemon=True)]
        threads[0].start()
        hedged = False
        if not first.wait(HEDGE_DELAY) and not done.is_set() and not self._stopped(cancel_event):
            hedged = True                       # byte pertama lama: kirim kembarannya
            threads.append(threading.Thread(target=run, args=(1,), daemon=True))
            threads[-1].start()
        for t in threads:
            t.join()

        win = state["winner"]
        if win is not None and results[win] is not None:
            results[win].timings["hedge"] = hedged
            _log_timing("stream", model, results[win], " (kembar)" if hedged else "")
            return results[win]
        for i in (0, 1):                        # tidak ada potongan teks: pakai hasil yang ada
            if results[i] is not None:
                results[i].timings["hedge"] = hedged
                _log_timing("stream", model, results[i], " (tanpa teks)")
                return results[i]
        for i in (0, 1):                        # utamakan error Gemini (pesannya jelas)
            if isinstance(errors[i], AIError):
                raise errors[i]
        for i in (0, 1):
            if errors[i] is not None:
                raise errors[i]
        return Response("", _usage_of({}), model, "EMPTY", timings={"hedge": hedged})

    def _stream_once(self, model: str, contents: list, on_delta=None, cancel_event=None,
                     extra_stop=None, on_first=None) -> Response:
        """Satu permintaan SSE. Tidak memegang lock saat membaca, jadi tidak memblokir fitur lain."""
        body = {"contents": contents, "generationConfig": self._generation_config()}
        data = json.dumps(body).encode("utf-8")
        path = self.PREFIX + f"/{_model_path(model)}:streamGenerateContent?alt=sse"
        t0 = time.monotonic()
        timings, usage = {}, {}
        text, finish, cancelled, reusable = [], None, False, False
        conn = None
        try:
            conn = self._pool.acquire()
            timings["connect"] = time.monotonic() - t0
            conn.sock.settimeout(SEND_TIMEOUT)
            conn.http.request("POST", path, body=data, headers=self._headers(data))
            conn.sock.settimeout(FIRST_BYTE_TIMEOUT)          # byte pertama: jangan menunggu lama
            resp = conn.http.getresponse()
            timings["ttfb"] = time.monotonic() - t0
            if on_first is not None:
                on_first()
            if resp.status >= 400:
                raw = resp.read().decode("utf-8", "replace")
                raise self._error_from(resp.status, raw)
            conn.sock.settimeout(CHUNK_IDLE_TIMEOUT)           # antar potongan
            while True:
                if self._stopped(cancel_event, extra_stop):
                    cancelled = True
                    break
                if time.monotonic() - t0 > self.timeout:
                    cancelled = True
                    timings["timeout"] = True
                    break
                try:
                    line = resp.readline()
                except (OSError, http.client.HTTPException):
                    break                                      # jeda panjang/putus: pakai teks ada
                if not line:
                    reusable = True                            # SSE selesai: koneksi boleh dipakai
                    break
                line = line.strip()
                if not line or line.startswith(b":") or not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload in (b"[DONE]", b""):
                    continue
                try:
                    chunk = json.loads(payload)
                except ValueError:
                    continue
                cands = chunk.get("candidates") or []
                if cands:
                    finish = cands[0].get("finishReason") or finish
                    for p in ((cands[0].get("content") or {}).get("parts") or []):
                        piece = p.get("text") if isinstance(p, dict) else None
                        if piece:
                            if "first" not in timings:
                                timings["first"] = time.monotonic() - t0
                            text.append(piece)
                            if on_delta:
                                on_delta(piece)
                if chunk.get("usageMetadata"):
                    usage = chunk["usageMetadata"]
        except AIError:
            reusable = False
            raise
        except (OSError, http.client.HTTPException) as e:
            if not text and not cancelled:
                raise ConnectionError(f"connect error: {e}") from None
        finally:
            if conn is not None:
                if cancelled:
                    conn.close()              # tutup soket supaya stream benar-benar berhenti
                else:
                    self._pool.release(conn, reusable)
        out = "".join(text)
        timings["total"] = time.monotonic() - t0
        timings.setdefault("first", timings["total"])
        if not out and not cancelled and finish is None:
            # Server menutup tanpa satu pun teks dan tanpa alasan -> SSE tampaknya tidak didukung.
            log.info("ai stream kosong model=%s -> ulang sekali tanpa SSE", model)
            return self._generate(model, contents)
        r = Response(out, _usage_of(usage), model,
                     "CANCELLED" if cancelled else finish, timings=timings)
        self._count(r)
        return r

    @staticmethod
    def _error_from(status: int, raw: str) -> AIError:
        """Ubah body error HTTP menjadi AIError (dipakai jalur streaming)."""
        try:
            err = json.loads(raw).get("error") or {}
        except ValueError:
            err = {}
        if not isinstance(err, dict):
            err = {"message": str(err)}
        code = int(err.get("code") or status)
        msg = str(err.get("message") or raw[:200] or "HTTP %d" % status).replace("'", "’")
        st = (err.get("status")
              or http.client.responses.get(status, "HTTP_%d" % status).upper().replace(" ", "_"))
        return AIError(code, st, msg)

    # ---------- tes koneksi ----------
    def ping(self) -> str:
        """Pastikan key & model hidup: minta satu kata (paling ringan & cepat).

        Daftar model tidak dibaca lagi di sini karena `start_connection_test()` sudah
        melakukannya — satu permintaan lebih sedikit berarti tes terasa lebih cepat.
        """
        resp = self.models.generate_content(model=self.model,
                                           contents="Balas hanya dengan satu kata: OK")
        return resp.model or self.model


def tier_note(tier: str) -> str:
    """Keterangan singkat tingkat -> model, untuk UI."""
    return f"{tier_label(tier)} · {model_for(tier)}"


class _Models:
    def __init__(self, client: "Client"):
        self._c = client

    def generate_content(self, model: str, contents) -> Response:
        return self._c._generate(model, [{"role": "user", "parts": to_parts(contents)}])

    def generate_content_stream(self, model: str, contents, on_delta=None) -> Response:
        return self._c.generate_stream(model, [{"role": "user", "parts": to_parts(contents)}],
                                       on_delta)

    def list(self):
        data = self._c._request("GET", "/models?pageSize=50")
        return iter(data.get("models", []))


class _Chats:
    def __init__(self, client: "Client"):
        self._c = client

    def create(self, model: str) -> "Chat":
        return Chat(self._c, model)


class Chat:
    """Percakapan multi-giliran; riwayat disimpan sebagai data ringan (bukan objek gambar).

    Riwayat dipangkas berdasarkan jumlah giliran, jumlah gambar, dan perkiraan panjang teks
    supaya gambar lama tidak ikut terkirim ulang setiap giliran (itu yang dulu membuat chat
    makin lambat).
    """

    PLACEHOLDER = {"role": "user", "parts": [{"text": "(... pesan sebelumnya dipotong ...)"}]}

    def __init__(self, client: "Client", model: str):
        self._client, self._model = client, model
        self.history: list = []
        self.usage = {"prompt": 0, "completion": 0, "thoughts": 0, "total": 0}

    def reset(self):
        self.history = []
        self.usage = {"prompt": 0, "completion": 0, "thoughts": 0, "total": 0}

    def send_message(self, message) -> Response:
        user = self._user(message)
        return self._after(user, self._client._generate(self._model, self.history + [user]))

    def send_message_stream(self, message, on_delta=None, cancel_event=None) -> Response:
        """Seperti send_message, tetapi jawaban dikirim bertahap lewat on_delta()."""
        user = self._user(message)
        return self._after(user, self._client.generate_stream(
            self._model, self.history + [user], on_delta, cancel_event=cancel_event))

    # ---------- bantu ----------
    @staticmethod
    def _user(message) -> dict:
        return {"role": "user", "parts": to_parts(message)}

    def _after(self, user: dict, resp: Response) -> Response:
        """Simpan giliran (user + jawaban) ke riwayat, dipangkas; akumulasi token."""
        if resp.text:                                    # riwayat hanya bertambah jika ada jawaban
            self.history = self.history + [user, {"role": "model", "parts": [{"text": resp.text}]}]
            self._trim()
        for k in self.usage:
            self.usage[k] += resp.usage.get(k, 0)
        return resp

    def _trim(self):
        """Buang giliran terlama, gambar lama, dan teks berlebih agar payload tidak membengkak."""
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]
            self.history[0] = dict(self.PLACEHOLDER)
        seen = 0
        for msg in reversed(self.history):               # hanya N gambar terakhir yang dikirim
            if msg.get("role") != "user":
                continue
            parts = msg.get("parts") or []
            if not any(isinstance(p, dict) and "inline_data" in p for p in parts):
                continue
            seen += 1
            if seen > KEEP_IMAGES:
                keep = [p for p in parts
                        if not (isinstance(p, dict) and "inline_data" in p)]
                msg["parts"] = keep + [{"text": "[gambar sebelumnya]"}]
        while len(self.history) > 2 and self._chars() > MAX_HISTORY_CHARS:
            self.history = self.history[2:]              # buang satu giliran (user+model)
            self.history[0] = dict(self.PLACEHOLDER)

    def _chars(self) -> int:
        """Perkiraan panjang isi riwayat (teks + data gambar) untuk batas memori/payload."""
        total = 0
        for msg in self.history:
            for p in msg.get("parts") or []:
                if isinstance(p, dict):
                    total += len(p.get("text") or "")
                    total += len((p.get("inline_data") or {}).get("data") or "")
        return total
