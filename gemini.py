"""
Klien Gemini ringan untuk Floating AI: langsung ke REST API lewat urllib (pustaka standar).

Menggantikan library google-genai yang menarik puluhan modul tambahan (pydantic, httpx, google-auth, ...),
sehingga RAM, ukuran .exe, dan waktu startup jauh lebih kecil. Bentuk API-nya sengaja meniru yang dipakai
program: client.models.generate_content(...), client.models.list(), client.chats.create(...).send_message(...).

Modul ini tidak bergantung pada tkinter. Pillow hanya diimpor saat ada gambar yang dikirim.
"""

import base64
import io
import json
import time
import urllib.error
import urllib.request

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_TIMEOUT = 90
RETRY_CODES = (500, 503)          # gangguan sementara di sisi server; 429 (kuota) tidak diulang


class GeminiError(Exception):
    """Error dari server Gemini. str(e) berbentuk '403 PERMISSION_DENIED. {...}' agar mudah dipetakan."""

    def __init__(self, code: int, status: str, message: str):
        self.code, self.status, self.message = code, status, message
        super().__init__(f"{code} {status}. {{'error': {{'code': {code}, "
                         f"'message': '{message}', 'status': '{status}'}}}}")


class Part:
    """Data biner inline (mis. PDF) untuk dikirim bersama teks."""

    def __init__(self, data: bytes, mime_type: str):
        self.data, self.mime_type = data, mime_type

    @classmethod
    def from_bytes(cls, data: bytes, mime_type: str) -> "Part":
        return cls(data, mime_type)


class Response:
    def __init__(self, raw: dict):
        self.raw = raw
        cands = raw.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        self.text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        self.finish_reason = cands[0].get("finishReason") if cands else None


def _image_part(img) -> dict:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=90)       # jauh lebih kecil dari PNG untuk screenshot
    return {"inline_data": {"mime_type": "image/jpeg",
                            "data": base64.b64encode(buf.getvalue()).decode("ascii")}}


def to_parts(item) -> list:
    """str / Part / gambar Pillow / daftar campuran -> daftar 'parts' format REST."""
    if isinstance(item, (list, tuple)):
        return [p for x in item for p in to_parts(x)]
    if isinstance(item, str):
        return [{"text": item}]
    if isinstance(item, Part):
        return [{"inline_data": {"mime_type": item.mime_type,
                                 "data": base64.b64encode(item.data).decode("ascii")}}]
    if hasattr(item, "convert") and hasattr(item, "save"):   # gambar Pillow
        return [_image_part(item)]
    raise TypeError(f"Jenis isi tidak didukung: {type(item).__name__}")


def _model_path(model: str) -> str:
    return model if model.startswith("models/") else f"models/{model}"


class Chat:
    """Percakapan multi-giliran; riwayat disimpan sebagai data ringan (bukan objek gambar)."""

    def __init__(self, client: "Client", model: str):
        self._client, self._model = client, model
        self.history: list = []

    def send_message(self, message) -> Response:
        contents = self.history + [{"role": "user", "parts": to_parts(message)}]
        resp = self._client._generate(self._model, contents)
        if resp.text:                                       # riwayat hanya bertambah jika ada jawaban
            self.history = contents + [{"role": "model", "parts": [{"text": resp.text}]}]
        return resp


class _Models:
    def __init__(self, client: "Client"):
        self._c = client

    def generate_content(self, model: str, contents) -> Response:
        return self._c._generate(model, [{"role": "user", "parts": to_parts(contents)}])

    def list(self):
        data = self._c._request("GET", "/models?pageSize=5")
        return iter(data.get("models", []))


class _Chats:
    def __init__(self, client: "Client"):
        self._c = client

    def create(self, model: str) -> Chat:
        return Chat(self._c, model)


class Client:
    def __init__(self, api_key: str, timeout: int = DEFAULT_TIMEOUT):
        if not api_key:
            raise ValueError("API key kosong.")
        self.api_key, self.timeout = api_key, timeout
        self.models, self.chats = _Models(self), _Chats(self)

    # ---------- inti ----------
    def _request(self, method: str, path: str, body=None) -> dict:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            BASE_URL + path, data=data, method=method,
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json",
                     "User-Agent": "FloatingAI"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", "replace")
                try:
                    err = json.loads(raw).get("error", {})
                except ValueError:
                    err = {}
                code = int(err.get("code") or e.code)
                if code in RETRY_CODES and attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                msg = str(err.get("message") or raw[:200] or e.reason).replace("'", "’")
                raise GeminiError(code, err.get("status") or str(e.reason).upper().replace(" ", "_"),
                                  msg) from None
            except urllib.error.URLError as e:
                raise ConnectionError(f"connect error: {e.reason}") from None
            except TimeoutError:
                raise ConnectionError("timeout: server tidak menjawab") from None
        raise ConnectionError("connect error: gagal setelah beberapa percobaan")   # pragma: no cover

    def _generate(self, model: str, contents: list) -> Response:
        raw = self._request("POST", f"/{_model_path(model)}:generateContent", {"contents": contents})
        resp = Response(raw)
        reason = (raw.get("promptFeedback") or {}).get("blockReason")
        if reason and not resp.text:
            raise GeminiError(400, "BLOCKED", f"Permintaan diblokir oleh Gemini ({reason}).")
        return resp
