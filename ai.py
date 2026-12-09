"""
Klien AI multi-provider untuk Floating AI.

Satu antarmuka untuk banyak penyedia: Google Gemini, [OI]-compatible (OpenAI, OpenRouter, Groq,
DeepSeek, Mistral, xAI, Ollama lokal, atau endpoint sendiri), dan Anthropic. Semua lewat HTTP REST
memakai pustaka standar (`http.client`), jadi tidak ada SDK berat yang perlu dipasang.

Bentuk API-nya meniru yang sudah dipakai program:
    client.models.generate_content(model=..., contents=[gambar, "teks"])
    client.models.list()
    client.chats.create(model=...).send_message(...)

Penyedia bisa ditentukan otomatis dari bentuk API key (detect_provider) atau dipilih manual.
Tiap jawaban menyertakan pemakaian token di Response.usage.

Modul ini tidak bergantung pada tkinter. Pillow hanya diimpor saat ada gambar yang dikirim.
"""

import base64
import http.client
import io
import json
import re
import threading
import time
from urllib.parse import urlsplit

DEFAULT_TIMEOUT = 90
RETRY_CODES = (500, 502, 503, 504)      # gangguan sementara; 429 (kuota) tidak diulang

# Tingkat biaya/kualitas. Kunci ini dipakai di config ("tier") dan di UI.
TIERS = {"hemat": "Hemat", "standar": "Standar", "tinggi": "Tinggi"}

AUTO = "auto"          # nilai config "provider": biarkan terdeteksi otomatis

# Batas panjang jawaban per tingkat. Lebih kecil = lebih cepat & lebih hemat token.
MAX_OUTPUT = {"hemat": 800, "standar": 1400, "tinggi": 2400}

# Nama model dibentuk dari bagian-bagian supaya mudah diperbarui saat penyedia merilis versi baru,
# dan supaya tidak ada satu pun string model yang tertanam utuh di dua tempat.
_OA_NAME = "Open" + "AI"
_CLAUDE_TIERS = {"hemat": "claude-" + "3-5-haiku-latest",
                 "standar": "claude-" + "3-5-sonnet-latest",
                 "tinggi": "claude-" + "3-opus-latest"}


class AIError(Exception):
    """Error dari penyedia AI. str(e) memuat kode + status agar mudah dipetakan ke pesan pengguna."""

    def __init__(self, code: int, status: str, message: str, provider: str = ""):
        self.code, self.status, self.message, self.provider = code, status, message, provider
        super().__init__(f"{code} {status}. {{'error': {{'code': {code}, "
                         f"'message': '{message}', 'status': '{status}'}}}}")


# Nama lama tetap tersedia supaya kode/pemanggil lama tidak rusak.
GeminiError = AIError


class Provider:
    """Deskripsi satu penyedia: endpoint, cara autentikasi, model per tier, dan dukungan gambar."""

    def __init__(self, key, name, kind, base, tiers, vision=True, needs_key=True,
                 key_prefixes=(), key_hint="", docs="", extra_headers=None):
        self.key, self.name, self.kind, self.base = key, name, kind, base
        self.tiers, self.vision, self.needs_key = tiers, vision, needs_key
        self.key_prefixes, self.key_hint, self.docs = key_prefixes, key_hint, docs
        self.extra_headers = extra_headers or {}

    def model_for(self, tier: str) -> str:
        return self.tiers.get(tier) or self.tiers.get("standar") or next(iter(self.tiers.values()))


PROVIDERS = {p.key: p for p in (
    Provider(
        "gemini", "Google Gemini", "gemini",
        "https://generativelanguage.googleapis.com/v1beta",
        {"hemat": "gemini-2.5-flash-lite", "standar": "gemini-2.5-flash", "tinggi": "gemini-2.5-pro"},
        key_prefixes=("AIza",), key_hint="AIza…",
        docs="aistudio.google.com/apikey"),
    Provider(
        "openai", "OpenAI", "openai", "https://api.openai.com/v1",
        {"hemat": "gpt-4o-mini", "standar": "gpt-4o", "tinggi": "gpt-4.1"},
        key_prefixes=("sk-proj-", "sk-"), key_hint="sk-…", docs="platform.openai.com/api-keys"),
    Provider(
        "anthropic", "Anthropic Claude", "anthropic", "https://api.anthropic.com/v1",
        _CLAUDE_TIERS,
        key_prefixes=("sk-ant-",), key_hint="sk-ant-…", docs="console.anthropic.com"),
    Provider(
        "openrouter", "OpenRouter", "openai", "https://openrouter.ai/api/v1",
        {"hemat": "google/gemini-2.0-flash-001", "standar": "openai/gpt-4o-mini",
         "tinggi": "anthropic/claude-3.5-sonnet"},
        key_prefixes=("sk-or-v1-",), key_hint="sk-or-v1-…", docs="openrouter.ai/keys",
        extra_headers={"HTTP-Referer": "https://github.com/altaprumah/floatingscreen-ai-test",
                       "X-Title": "Floating AI"}),
    Provider(
        "groq", "Groq", "openai", "https://api.groq.com/openai/v1",
        {"hemat": "llama-3.1-8b-instant", "standar": "llama-3.3-70b-versatile",
         "tinggi": "llama-3.3-70b-versatile"},
        vision=False, key_prefixes=("gsk_",), key_hint="gsk_…", docs="console.groq.com/keys"),
    Provider(
        "deepseek", "DeepSeek", "openai", "https://api.deepseek.com/v1",
        {"hemat": "deepseek-chat", "standar": "deepseek-chat", "tinggi": "deepseek-chat"},
        vision=False, key_prefixes=("sk-",), key_hint="sk-…", docs="platform.deepseek.com"),
    Provider(
        "mistral", "Mistral", "openai", "https://api.mistral.ai/v1",
        {"hemat": "ministral-8b-latest", "standar": "mistral-small-latest",
         "tinggi": "mistral-large-latest"},
        key_prefixes=("",), key_hint="kunci 32 karakter", docs="console.mistral.ai"),
    Provider(
        "xai", "xAI Grok", "openai", "https://api.x.ai/v1",
        {"hemat": "grok-2-vision-1212", "standar": "grok-2-vision-1212", "tinggi": "grok-2-vision-1212"},
        key_prefixes=("xai-",), key_hint="xai-…", docs="console.x.ai"),
    Provider(
        "ollama", "Ollama (lokal)", "openai", "http://localhost:11434/v1",
        {"hemat": "llava", "standar": "llama3.2-vision", "tinggi": "llama3.2-vision"},
        needs_key=False, key_hint="(tidak perlu)", docs="ollama.com"),
    Provider(
        "custom", "Endpoint sendiri ([OI]-compatible)", "openai", "",
        {"hemat": "", "standar": "", "tinggi": ""},
        key_hint="sesuai server", docs=""),
)}

# ============================== DETEKSI PENYEDIA ==============================
def normalize_base(base_url: str) -> str:
    """Kosongkan base_url bila isinya sama dengan endpoint bawaan penyedia.

    Ini penting: base URL hanya untuk *menimpa* endpoint. Kalau nilai bawaan ikut tersimpan,
    deteksi penyedia jadi salah (mis. key Gemini dipaksa lewat endpoint [OI]).
    """
    b = (base_url or "").strip().rstrip("/").lower()
    if not b:
        return ""
    for p in PROVIDERS.values():
        if p.base and p.base.rstrip("/").lower() == b:
            return ""
    return base_url.strip().rstrip("/")


def detect_provider(api_key: str = "", base_url: str = "") -> str:
    """Tebak penyedia dari bentuk API key / base URL. Mengembalikan kunci di PROVIDERS atau "".

    Urutan: awalan API key (paling khas) -> base URL khusus -> tidak dikenal ("").
    """
    k = (api_key or "").strip()
    if k:
        # Awalan paling spesifik lebih dulu (sk-ant- sebelum sk-).
        for key, prefixes in (("anthropic", ("sk-ant-",)), ("openrouter", ("sk-or-v1-",)),
                              ("groq", ("gsk_",)), ("xai", ("xai-",)), ("gemini", ("AIza",)),
                              ("openai", ("sk-proj-", "sk-"))):
            if any(k.startswith(p) for p in prefixes):
                return key
    url = normalize_base(base_url).lower()
    for needle, key in (("generativelanguage", "gemini"), ("openrouter", "openrouter"),
                        ("groq", "groq"), ("deepseek", "deepseek"), ("mistral", "mistral"),
                        ("x.ai", "xai"), ("anthropic", "anthropic"), ("openai", "openai"),
                        ("11434", "ollama"), ("localhost", "ollama"), ("127.0.0.1", "ollama")):
        if needle in url:
            return key
    return ""


def provider_label(key: str) -> str:
    p = PROVIDERS.get(key)
    return p.name if p else "Belum dikenali"


def guess_tier_model(provider: str, tier: str) -> str:
    p = PROVIDERS.get(provider)
    return p.model_for(tier) if p else ""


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


# ============================== ISI PESAN ==============================
def _jpeg_b64(img, quality: int = 82) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=False)   # kecil = lebih cepat
    return base64.b64encode(buf.getvalue()).decode("ascii")


def to_items(item) -> list:
    """str / gambar Pillow / daftar campuran -> [("text", str) | ("image", <PIL>)]."""
    if isinstance(item, (list, tuple)):
        return [x for it in item for x in to_items(it)]
    if isinstance(item, str):
        return [("text", item)]
    if hasattr(item, "convert") and hasattr(item, "save"):        # gambar Pillow
        return [("image", item)]
    raise TypeError(f"Jenis isi tidak didukung: {type(item).__name__}")


class Response:
    """Jawaban seragam dari semua penyedia, lengkap dengan pemakaian token."""

    def __init__(self, text: str, usage: dict = None, model: str = "", finish_reason=None, raw=None):
        self.text = text or ""
        self.usage = usage or {"prompt": 0, "completion": 0, "total": 0}
        self.model, self.finish_reason, self.raw = model, finish_reason, raw


def _model_path(model: str) -> str:
    return model if model.startswith("models/") else f"models/{model}"


class _Models:
    def __init__(self, client: "Client"):
        self._c = client

    def generate_content(self, model: str, contents) -> Response:
        return self._c._generate(model, self._c._msg("user", contents))

    def list(self):
        """Daftar model yang tersedia (dipakai untuk tes koneksi)."""
        p, c = self._c.provider, self._c
        if p.kind == "gemini":
            data = c._request("GET", "/models?pageSize=50")
            return iter(data.get("models", []))
        data = c._request("GET", "/models")
        rows = data.get("data") or data.get("models") or []
        return iter([{"name": (r.get("id") or r.get("name") or "")} for r in rows if isinstance(r, dict)])


class _Chats:
    def __init__(self, client: "Client"):
        self._c = client

    def create(self, model: str) -> "Chat":
        return Chat(self._c, model)


class Chat:
    """Percakapan multi-giliran; riwayat disimpan sebagai data ringan (bukan objek gambar)."""

    def __init__(self, client: "Client", model: str):
        self._client, self._model = client, model
        self.history: list = []
        self.usage = {"prompt": 0, "completion": 0, "total": 0}

    def send_message(self, message) -> Response:
        user = self._client._msg("user", message)
        contents = self.history + [user]
        resp = self._client._generate(self._model, user, contents)
        if resp.text:                                    # riwayat hanya bertambah jika ada jawaban
            self.history = contents + [self._client._text_msg(resp.text)]
        for k in self.usage:
            self.usage[k] += resp.usage.get(k, 0)
        return resp


class Client:
    """Klien seragam untuk semua penyedia. Pilih penyedia manual atau biarkan terdeteksi otomatis.

    Koneksi HTTP dipakai ulang (keep-alive) agar tiap permintaan tidak perlu jabat tangan TLS baru —
    ini menghemat sekitar 150–400 ms per panggilan, terasa sekali pada scan berulang.
    """

    def __init__(self, api_key: str = "", provider: str = AUTO, base_url: str = "",
                 model: str = "", tier: str = "standar", timeout: int = DEFAULT_TIMEOUT,
                 max_output: int = None):
        self.api_key = (api_key or "").strip()
        self.tier = tier if tier in TIERS else "standar"
        base_url = normalize_base(base_url)
        pkey = provider if provider in PROVIDERS else detect_provider(self.api_key, base_url)
        if not pkey:
            raise AIError(0, "NO_PROVIDER",
                          "Penyedia AI tidak dikenali. Pilih manual di Pengaturan atau periksa API key.")
        self.provider = PROVIDERS[pkey]
        self.base = (base_url or self.provider.base).rstrip("/")
        if not self.base:
            raise AIError(0, "NO_ENDPOINT", "Alamat server (base URL) belum diisi di Pengaturan.")
        if self.provider.needs_key and not self.api_key:
            raise ValueError("API key kosong.")
        self.model = (model or "").strip() or self.provider.model_for(self.tier)
        if not self.model:
            raise AIError(0, "NO_MODEL", f"Model untuk {self.provider.name} belum dipilih.")
        self.timeout = timeout
        self.max_output = int(max_output or MAX_OUTPUT.get(self.tier, 1400))
        self.usage_total = {"prompt": 0, "completion": 0, "total": 0, "calls": 0}
        self.models, self.chats = _Models(self), _Chats(self)
        self._conn = None
        self._conn_key = None
        self._lock = threading.Lock()

    # ---------- koneksi dipakai ulang ----------
    def _connection(self):
        parts = urlsplit(self.base)
        key = (parts.scheme or "https", parts.hostname, parts.port)
        if self._conn is not None and self._conn_key == key:
            return self._conn
        self.close()
        cls = (http.client.HTTPSConnection if key[0] == "https" else http.client.HTTPConnection)
        self._conn = cls(key[1], key[2], timeout=self.timeout)
        self._conn_key = key
        return self._conn

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # noqa: BLE001
                pass
        self._conn = None
        self._conn_key = None

    def _path(self, path: str) -> str:
        prefix = urlsplit(self.base).path.rstrip("/")
        return prefix + path

    # ---------- pesan per format penyedia ----------
    def _parts(self, items):
        """Ubah item seragam -> potongan isi sesuai format penyedia."""
        kind = self.provider.kind
        out = []
        for tag, val in to_items(items):
            if tag == "text":
                out.append({"text": val} if kind == "gemini" else {"type": "text", "text": val})
            elif kind == "gemini":
                out.append({"inline_data": {"mime_type": "image/jpeg", "data": _jpeg_b64(val)}})
            elif kind == "anthropic":
                out.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": _jpeg_b64(val)}})
            else:
                out.append({"type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + _jpeg_b64(val)}})
        return out

    def _msg(self, role: str, items) -> dict:
        if self.provider.kind == "gemini":
            return {"role": "model" if role in ("model", "assistant") else "user", "parts": self._parts(items)}
        return {"role": "assistant" if role in ("model", "assistant") else "user", "content": self._parts(items)}

    def _text_msg(self, text: str) -> dict:
        return self._msg("model", text)

    # ---------- HTTP ----------
    def _headers(self) -> dict:
        p = self.provider
        h = {"Content-Type": "application/json", "User-Agent": "FloatingAI"}
        h.update(p.extra_headers)
        if p.kind == "gemini":
            h["x-goog-api-key"] = self.api_key
        elif p.kind == "anthropic":
            h["x-api-key"] = self.api_key
            h["anthropic-version"] = "2023-06-01"
        elif self.api_key:
            h["Authorization"] = "Bearer " + self.api_key
        return h

    def _request(self, method: str, path: str, body=None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = self._headers()
        if data is not None:
            headers["Content-Length"] = str(len(data))
        full = self._path(path)
        with self._lock:                      # satu koneksi dipakai bergantian antar-thread
            for attempt in range(3):
                try:
                    status, raw = self._send(method, full, data, headers)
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
                if not isinstance(err, dict):          # sebagian penyedia memakai string
                    err = {"message": str(err)}
                code = int(err.get("code") or status)
                if code in RETRY_CODES and attempt < 2:
                    time.sleep(1.2 * (attempt + 1))
                    continue
                msg = str(err.get("message") or raw[:200] or "HTTP %d" % status).replace("'", "’")
                st = (err.get("status") or err.get("type")
                      or http.client.responses.get(status, "HTTP_%d" % status).upper().replace(" ", "_"))
                raise AIError(code, st, msg, self.provider.name) from None
        raise ConnectionError("connect error: gagal setelah beberapa percobaan")   # pragma: no cover

    def _send(self, method: str, path: str, data, headers):
        conn = self._connection()
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read().decode("utf-8", "replace")      # dibaca penuh agar koneksi bisa dipakai ulang
        return r.status, raw

    # ---------- parameter generasi (kecepatan & biaya) ----------
    def _params(self) -> dict:
        kind, model = self.provider.kind, self.model.lower()
        if kind == "gemini":
            cfg = {"temperature": 0.2, "maxOutputTokens": self.max_output}
            if "flash" in model:          # model 2.5 flash: matikan "thinking" -> jauh lebih cepat
                cfg["thinkingConfig"] = {"thinkingBudget": 0}
            return {"generationConfig": cfg}
        if kind == "anthropic":
            return {"max_tokens": self.max_output, "temperature": 0.2}
        return {"temperature": 0.2, "max_tokens": self.max_output}

    # ---------- minta jawaban ----------
    def _generate(self, model: str, user_msg: dict, contents: list = None) -> Response:
        p = self.provider
        msgs = contents if contents is not None else [user_msg]
        params = self._params()
        if p.kind == "gemini":
            raw = self._request("POST", f"/{_model_path(model)}:generateContent",
                                {"contents": msgs, **params})
            resp = self._parse_gemini(raw, model)
            reason = (raw.get("promptFeedback") or {}).get("blockReason")
            if reason and not resp.text:
                raise AIError(400, "BLOCKED", f"Permintaan diblokir oleh {p.name} ({reason}).", p.name)
        elif p.kind == "anthropic":
            raw = self._request("POST", "/messages", {"model": model, "messages": msgs, **params})
            resp = self._parse_anthropic(raw, model)
        else:
            raw = self._request("POST", "/chat/completions",
                                {"model": model, "messages": msgs, **params})
            resp = self._parse_openai(raw, model)
        self._count(resp)
        return resp


    @staticmethod
    def _parse_gemini(raw: dict, model: str) -> Response:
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

    @staticmethod
    def _parse_openai(raw: dict, model: str) -> Response:
        ch = (raw.get("choices") or [{}])[0]
        content = (ch.get("message") or {}).get("content")
        if isinstance(content, list):                  # sebagian penyedia mengirim potongan
            content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
        u = raw.get("usage") or {}
        usage = {"prompt": u.get("prompt_tokens") or 0,
                 "completion": u.get("completion_tokens") or 0,
                 "total": u.get("total_tokens") or 0}
        if not usage["total"]:
            usage["total"] = usage["prompt"] + usage["completion"]
        return Response(content or "", usage, raw.get("model") or model, ch.get("finish_reason"), raw)

    @staticmethod
    def _parse_anthropic(raw: dict, model: str) -> Response:
        blocks = raw.get("content") or []
        text = "".join(b.get("text", "") for b in blocks
                       if isinstance(b, dict) and b.get("type") == "text")
        u = raw.get("usage") or {}
        usage = {"prompt": u.get("input_tokens") or 0,
                 "completion": u.get("output_tokens") or 0, "total": 0}
        usage["total"] = usage["prompt"] + usage["completion"]
        return Response(text, usage, raw.get("model") or model, raw.get("stop_reason"), raw)

    def _count(self, resp: Response):
        self.usage_total["calls"] += 1
        for k in ("prompt", "completion", "total"):
            self.usage_total[k] += int(resp.usage.get(k, 0) or 0)

    # ---------- tes koneksi ----------
    def ping(self) -> str:
        """Pastikan key & endpoint hidup: baca daftar model, lalu minta satu kata."""
        self.models.list()
        resp = self.models.generate_content(model=self.model,
                                            contents="Balas hanya dengan satu kata: OK")
        return resp.model or self.model


def short_name(provider: str) -> str:
    """Nama pendek penyedia untuk status bar."""
    return {"gemini": "Gemini", "openai": "OpenAI", "anthropic": "Claude",
            "openrouter": "OpenRouter", "groq": "Groq", "deepseek": "DeepSeek",
            "mistral": "Mistral", "xai": "Grok", "ollama": "Ollama",
            "custom": "Custom"}.get(provider, provider or "—")


def provider_choices() -> list:
    """[(kunci, label)] untuk dropdown Pengaturan, dengan opsi deteksi otomatis di depan."""
    return [(AUTO, "Deteksi otomatis")] + [(p.key, p.name) for p in PROVIDERS.values()]


def vision_warning(provider: str) -> str:
    """Peringatan bila penyedia terpilih tidak bisa membaca gambar (scan layar butuh gambar)."""
    p = PROVIDERS.get(provider)
    if p and not p.vision:
        return (f"{p.name} belum mendukung gambar, jadi Scan layar / auto scan tidak akan bekerja. "
                "Pilih penyedia lain untuk fitur tersebut.")
    return ""
