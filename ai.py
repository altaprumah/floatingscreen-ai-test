"""
Klien Google Gemini untuk Floating AI.

Langsung ke REST API lewat `http.client` (pustaka standar) — tanpa SDK berat, sehingga RAM,
ukuran .exe, dan waktu startup kecil. Koneksi dipakai ulang (keep-alive) supaya tiap permintaan
tidak perlu jabat tangan TLS baru.

Bentuk API meniru yang dipakai program:
    client.models.generate_content(model=..., contents=[gambar, "teks"])
    client.models.list()
    client.chats.create(model=...).send_message(...)

Catatan performa: model Gemini 3 ke atas dikirimi `thinkingConfig.thinkingLevel` = MINIMAL/LOW
agar Gemini tidak "berpikir panjang" lebih dulu (itu yang dulu membuat jawaban 3 detik menjadi
10 detik). Bila server menolak setelan itu (400), permintaan diulang sekali tanpa setelan tersebut.

Modul ini tidak bergantung pada tkinter. Pillow hanya diimpor saat ada gambar dikirim.
"""

import base64
import http.client
import io
import json
import threading
import time

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_TIMEOUT = 90
RETRY_CODES = (500, 502, 503, 504)      # gangguan sementara; 429 (kuota) tidak diulang

# Hanya satu tingkat: Standar (seimbang antara cepat, mutu, dan biaya).
# Tiga tingkat lama (Hemat/Standar/Tinggi) dihapus supaya tidak ada lagi pilihan yang
# membuat model tidak cocok / ditolak server.
DEFAULT_TIER = "standar"
TIERS = {"standar": "Standar"}
MODELS = {"standar": "gemini-3.6-flash"}

# Batas panjang jawaban. Lebih kecil = lebih cepat & lebih hemat token.
MAX_OUTPUT = {"standar": 1400}

# Tingkat "berpikir" (thinkingConfig.thinkingLevel) per model. Gemini 3 ke atas memakai
# thinkingLevel; angka thinkingBudget hanya untuk model generasi lama dan ditolak (400)
# oleh model baru. MINIMAL/LOW = jawaban keluar jauh lebih cepat.
FAST_THINKING = {"lite": "MINIMAL"}       # model *-lite: paling ringan
DEFAULT_THINKING = "LOW"                  # model flash/pro: tetap cepat

# Riwayat chat dibatasi agar gambar lama tidak menumpuk di memori.
MAX_HISTORY = 12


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
    """Jawaban Gemini lengkap dengan pemakaian token."""

    def __init__(self, text: str, usage: dict = None, model: str = "", finish_reason=None, raw=None):
        self.text = text or ""
        self.usage = usage or {"prompt": 0, "completion": 0, "total": 0}
        self.model, self.finish_reason, self.raw = model, finish_reason, raw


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


class Client:
    """Klien Gemini. Satu klien boleh dipakai berulang: koneksinya di-keep-alive."""

    HOST, PORT = "generativelanguage.googleapis.com", None
    SCHEME = "https"
    PREFIX = "/v1beta"

    def __init__(self, api_key: str = "", model: str = "", tier: str = DEFAULT_TIER,
                 timeout: int = DEFAULT_TIMEOUT, max_output: int = None):
        self.api_key = (api_key or "").strip()
        if not self.api_key:
            raise ValueError("API key kosong.")
        self.tier = tier if tier in TIERS else DEFAULT_TIER
        self.model = (model or "").strip() or model_for(self.tier)
        self.timeout = timeout
        self.max_output = int(max_output or MAX_OUTPUT.get(self.tier, 1400))
        # Bila server menolak thinkingConfig (400), setelan itu dimatikan sekali lalu
        # permintaan diulang otomatis — API key tetap bisa dipakai tanpa error.
        self.thinking_ok = True
        self.usage_total = {"prompt": 0, "completion": 0, "total": 0, "calls": 0}
        self.models, self.chats = _Models(self), _Chats(self)
        self._conn = None
        self._lock = threading.Lock()

    # ---------- koneksi dipakai ulang ----------
    def _connection(self):
        if self._conn is None:
            cls = (http.client.HTTPSConnection if self.SCHEME == "https"
                   else http.client.HTTPConnection)
            self._conn = cls(self.HOST, self.PORT, timeout=self.timeout)
        return self._conn

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # noqa: BLE001
                pass
        self._conn = None

    def _headers(self, data=None) -> dict:
        h = {"Content-Type": "application/json", "User-Agent": "FloatingAI",
             "x-goog-api-key": self.api_key}
        if data is not None:
            h["Content-Length"] = str(len(data))
        return h

    def _request(self, method: str, path: str, body=None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = self._headers(data)
        with self._lock:                      # satu koneksi dipakai bergantian antar-thread
            for attempt in range(3):
                try:
                    status, raw = self._send(method, self.PREFIX + path, data, headers)
                except (OSError, http.client.HTTPException) as e:
                    # koneksi keep-alive bisa mati di sisi server: buka baru lalu coba lagi
                    self.close()
                    if attempt < 2:
                        time.sleep(0.3 * (attempt + 1))
                        continue
                    raise ConnectionError(f"connect error: {e}") from None
                if status < 400:
                    return json.loads(raw) if raw.strip() else {}
                try:
                    err = json.loads(raw).get("error") or {}
                except ValueError:
                    err = {}
                if not isinstance(err, dict):
                    err = {"message": str(err)}
                code = int(err.get("code") or status)
                if code in RETRY_CODES and attempt < 2:
                    time.sleep(1.2 * (attempt + 1))
                    continue
                msg = str(err.get("message") or raw[:200] or "HTTP %d" % status).replace("'", "’")
                st = (err.get("status")
                      or http.client.responses.get(status, "HTTP_%d" % status).upper().replace(" ", "_"))
                raise AIError(code, st, msg) from None
        raise ConnectionError("connect error: gagal setelah beberapa percobaan")   # pragma: no cover

    def _send(self, method: str, path: str, data, headers):
        conn = self._connection()
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read().decode("utf-8", "replace")      # dibaca penuh agar koneksi bisa dipakai ulang
        return r.status, raw

    # ---------- parameter generasi (kecepatan & biaya) ----------
    def _generation_config(self, thinking: bool = None) -> dict:
        """Setelan generasi: jawaban pendek + berpikir ringan (paling cepat)."""
        cfg = {"temperature": 0.2, "maxOutputTokens": self.max_output}
        use = self.thinking_ok if thinking is None else thinking
        if use:                                  # thinkingLevel: MINIMAL/LOW -> jauh lebih cepat
            cfg["thinkingConfig"] = {"thinkingLevel": thinking_level(self.model)}
        return cfg

    def _thinking_fallback(self, err: "AIError") -> bool:
        """True bila error 400 bisa diatasi dengan mematikan thinkingConfig."""
        if not self.thinking_ok or getattr(err, "code", 0) != 400:
            return False
        self.thinking_ok = False                 # jangan kirim lagi untuk klien ini
        return True

    # ---------- minta jawaban ----------
    def _generate(self, model: str, contents: list) -> Response:
        raw = self._generate_raw(model, contents)
        resp = self._parse(raw, model)
        reason = (raw.get("promptFeedback") or {}).get("blockReason")
        if reason and not resp.text:
            raise AIError(400, "BLOCKED", f"Permintaan diblokir oleh Gemini ({reason}).")
        self._count(resp)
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
        u = raw.get("usageMetadata") or {}
        usage = {"prompt": u.get("promptTokenCount") or 0,
                 "completion": u.get("candidatesTokenCount") or 0,
                 "total": u.get("totalTokenCount") or 0}
        if not usage["total"]:
            usage["total"] = usage["prompt"] + usage["completion"]
        return Response(text, usage, model, cands[0].get("finishReason") if cands else None, raw)

    def _count(self, resp: Response):
        self.usage_total["calls"] += 1
        for k in ("prompt", "completion", "total"):
            self.usage_total[k] += int(resp.usage.get(k, 0) or 0)

    # ---------- jawaban bertahap (streaming) ----------
    def generate_stream(self, model: str, contents: list, on_delta=None,
                        cancel_event=None) -> Response:
        """Minta jawaban bertahap; on_delta(potongan) dipanggil tiap potongan teks tiba.

        Memakai endpoint SSE (streamGenerateContent?alt=sse). Kalau server tidak mendukung
        streaming, otomatis jatuh ke cara biasa (satu jawaban utuh) agar fitur tetap jalan.
        Bila server menolak thinkingConfig (400), permintaan diulang sekali tanpa setelan itu
        supaya API key tetap terpakai.
        """
        try:
            return self._stream_once(model, contents, on_delta, cancel_event)
        except AIError as e:
            if not self._thinking_fallback(e):
                raise
            return self._stream_once(model, contents, on_delta, cancel_event)

    def _stream_once(self, model: str, contents: list, on_delta=None,
                     cancel_event=None) -> Response:
        body = {"contents": contents, "generationConfig": self._generation_config()}
        data = json.dumps(body).encode("utf-8")
        path = self.PREFIX + f"/{_model_path(model)}:streamGenerateContent?alt=sse"
        text, usage, finish, cancelled = [], {}, None, False
        with self._lock:                    # satu koneksi dipakai bergantian antar-thread
            resp = None
            for attempt in range(3):
                if cancel_event is not None and cancel_event.is_set():
                    return Response("", {"prompt": 0, "completion": 0, "total": 0}, model, "CANCELLED")
                try:
                    conn = self._connection()
                    conn.request("POST", path, body=data, headers=self._headers(data))
                    resp = conn.getresponse()
                    break
                except (OSError, http.client.HTTPException) as e:
                    self.close()
                    if attempt < 2:
                        time.sleep(0.3 * (attempt + 1))
                        continue
                    raise ConnectionError(f"connect error: {e}") from None
            if resp is None:                # pragma: no cover
                raise ConnectionError("connect error: gagal memulai streaming")
            if resp.status >= 400:
                raw = resp.read().decode("utf-8", "replace")
                self.close()
                raise self._error_from(resp.status, raw)
            try:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
                    line = resp.readline()
                    if not line:            # koneksi selesai
                        break
                    line = line.strip()
                    if not line or line.startswith(b":"):
                        continue
                    if not line.startswith(b"data:"):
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
                                text.append(piece)
                                if on_delta:
                                    on_delta(piece)
                    if chunk.get("usageMetadata"):
                        usage = chunk["usageMetadata"]
            finally:
                if cancelled:
                    self.close()            # tutup soket supaya stream berhenti langsung
                else:
                    try:
                        resp.read()         # habiskan sisa body agar koneksi bisa dipakai ulang
                    except Exception:  # noqa: BLE001
                        self.close()
        out = "".join(text)
        if not out and not cancelled:       # server menolak SSE -> pakai cara biasa
            return self._generate(model, contents)
        u = usage or {}
        used = {"prompt": u.get("promptTokenCount") or 0,
                "completion": u.get("candidatesTokenCount") or 0,
                "total": u.get("totalTokenCount") or 0}
        if not used["total"]:
            used["total"] = used["prompt"] + used["completion"]
        r = Response(out, used, model, "CANCELLED" if cancelled else finish)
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


def _model_path(model: str) -> str:
    return model if model.startswith("models/") else f"models/{model}"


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

    Riwayat dipangkas ke MAX_HISTORY giliran supaya gambar lama tidak menumpuk di memori.
    """

    def __init__(self, client: "Client", model: str):
        self._client, self._model = client, model
        self.history: list = []
        self.usage = {"prompt": 0, "completion": 0, "total": 0}

    def reset(self):
        self.history = []
        self.usage = {"prompt": 0, "completion": 0, "total": 0}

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
            if len(self.history) > MAX_HISTORY:          # buang giliran terlama (termasuk gambarnya)
                self.history = self.history[-MAX_HISTORY:]
                self.history[0] = {"role": "user",
                                   "parts": [{"text": "(... pesan sebelumnya dipotong ...)"}]}
        for k in self.usage:
            self.usage[k] += resp.usage.get(k, 0)
        return resp

