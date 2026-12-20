"""AI provider registry and real adapters.

Design rules taken from the platform brief:
* every capability goes through an adapter, never a hard-coded vendor call;
* local providers report their true availability (model downloads included);
* remote API keys are encrypted at rest and never returned to the browser;
* an unconfigured capability is reported as unavailable, never faked.

Only adapters implemented in this repository are listed.  There is deliberately
no "video generation" adapter because no supported engine exists here; the UI
shows that limitation instead of pretending.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import re
import shutil
import ssl
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Any

from cryptography.fernet import Fernet, InvalidToken

CATEGORIES = [
    {"id": "llm", "name": "LLM / Script", "icon": "✍️"},
    {"id": "translation", "name": "Translation", "icon": "🌐"},
    {"id": "tts", "name": "Khmer TTS", "icon": "🎙"},
    {"id": "asr", "name": "Speech Recognition", "icon": "📝"},
    {"id": "separation", "name": "Audio Separation", "icon": "🎚"},
    {"id": "image", "name": "Image Generation", "icon": "🖼"},
    {"id": "media", "name": "Media Search", "icon": "🔎"},
    {"id": "video", "name": "Video Generation", "icon": "🎬"},
]

# `test` is always executed for real.  `modules` are checked without importing
# (importing torch/transformers would load gigabytes just to draw a settings page).
CATALOG: list[dict[str, Any]] = [
    {
        "id": "bionic-llm", "name": "Bionic / LM Studio (local)", "category": "llm", "kind": "local-llm",
        "description": "Your own Bionic (LM Studio) server on this PC: OpenAI-compatible, no key, nothing leaves the PC.",
        "capabilities": ["script", "rewrite", "expand", "summarize", "translate"], "enabled": True, "default": True,
        "default_config": {"base_url": "http://127.0.0.1:1235/v1", "model": "qwen/qwen4-35b-a3b"},
        "note": "Start Bionic and load the model (lms load qwen/qwen4-35b-a3b). When it does not answer, "
                "script writing falls back to Local Qwen 2.5-3B.",
    },
    {
        "id": "local-qwen", "name": "Local Qwen 2.5-3B", "category": "llm", "kind": "local",
        "description": "Offline script writing, rewriting and shortening (scripts/studio/dubfit.py).",
        "capabilities": ["script", "rewrite", "expand", "summarize", "condense", "motion-plan"],
        "modules": ["torch", "transformers", "dubfit"], "enabled": True, "default": False,
        "note": "Model weights download on first use (~6 GB). Khmer output is written in English then translated by NLLB.",
    },
    {
        "id": "local-nllb", "name": "Meta NLLB-200", "category": "translation", "kind": "local",
        "description": "Offline 200-language neural translation used by the existing translate pipeline.",
        "capabilities": ["translate", "language-detect"], "modules": ["torch", "transformers", "translate"],
        "enabled": True, "default": True, "note": "1.3B model by default; downloads on first use.",
    },
    {
        "id": "local-voxcpm", "name": "VoxCPM2 Khmer", "category": "tts", "kind": "local",
        "description": "Local Khmer TTS and voice cloning (VoxCPM2 / ravuthz Khmer fine-tune).",
        "capabilities": ["tts", "voice-clone", "khmer"], "modules": ["torch", "voxcpm", "khmer_tts"],
        "enabled": True, "default": True, "note": "GPU recommended. 48 kHz; first run downloads model weights.",
    },
    {
        "id": "local-whisper-khmer", "name": "Whisper Khmer fine-tune", "category": "asr", "kind": "local",
        "description": "Khmer speech recognition (seanghay/whisper-small-khmer-v2, medium).",
        "capabilities": ["asr", "word-timestamps", "khmer"], "modules": ["torch", "transformers"],
        "enabled": True, "default": True, "note": "Used for Khmer speech; multilingual Whisper is used for other languages.",
    },
    {
        "id": "local-whisper-multi", "name": "Whisper large-v3-turbo", "category": "asr", "kind": "local",
        "description": "Multilingual speech recognition and spoken-language detection (Chinese, English, ...).",
        "capabilities": ["asr", "language-detect", "multilingual"], "modules": ["torch", "transformers"],
        "enabled": True, "default": False, "note": "Large download; loaded on demand.",
    },
    {
        "id": "local-demucs", "name": "HDemucs (torchaudio)", "category": "separation", "kind": "local",
        "description": "Dialogue / background separation used to keep music and effects while replacing speech.",
        "capabilities": ["dialogue-separation", "music-preservation", "sfx-preservation"],
        "modules": ["torch", "torchaudio"], "enabled": True, "default": True,
        "note": "Splits voice from accompaniment. Manual stem review is provided; original audio is always kept.",
    },
    {
        "id": "wikimedia-stock", "name": "Wikimedia Commons", "category": "media", "kind": "wikimedia",
        "description": "Licence-checked free photos (CC0 / public domain / CC BY) with attribution.",
        "capabilities": ["image-search", "licensed-download"], "enabled": True, "default": True,
        "note": "Only licences allowed in commercial video are accepted; credit lines are stored.",
    },
    {
        "id": "openai-llm", "name": "OpenAI-compatible LLM", "category": "llm", "kind": "http",
        "description": "Optional remote chat model (OpenAI, Azure-compatible gateway, local vLLM, ...).",
        "capabilities": ["script", "rewrite", "expand", "summarize", "translate"], "requires_key": True,
        "enabled": False, "default": False,
        "default_config": {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
        "note": "Key is encrypted on disk. Leave disabled to stay fully offline.",
    },
    {
        "id": "openai-image", "name": "OpenAI-compatible Image", "category": "image", "kind": "http",
        "description": "Optional remote image generation for storyboards (images/generations endpoint).",
        "capabilities": ["image-generate"], "requires_key": True, "enabled": False, "default": False,
        "default_config": {"base_url": "https://api.openai.com/v1", "model": "gpt-image-1", "size": "1536x1024"},
        "note": "Without a configured key storyboards use approved free stock photos.",
    },
    {
        "id": "local-sd", "name": "Local Stable Diffusion", "category": "image", "kind": "local-http",
        "description": "Offline storyboard images from a local Automatic1111 /sdapi server (no cloud key).",
        "capabilities": ["image-generate"], "enabled": False, "default": False,
        "default_config": {"base_url": "", "steps": 25, "width": 1024, "height": 576, "sampler": "Euler a"},
        "note": "Start Automatic1111 with --api, then set its URL here. Reported unavailable until it answers.",
    },
]

_BY_ID = {p["id"]: p for p in CATALOG}


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


class ProviderRegistry:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.file = self.data_dir / "providers.json"
        self.key_file = self.data_dir / ".secret.key"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._fernet: Fernet | None = None
        self._probe_cache: dict[str, tuple[float, bool]] = {}

    # ------------------------------------------------------------- crypto
    def _cipher(self) -> Fernet:
        if self._fernet is None:
            if not self.key_file.exists():
                self.key_file.write_bytes(Fernet.generate_key())
                try:
                    os.chmod(self.key_file, 0o600)
                except OSError:
                    pass
            self._fernet = Fernet(self.key_file.read_bytes())
        return self._fernet

    def _encrypt(self, value: str) -> str:
        return self._cipher().encrypt(value.encode("utf-8")).decode("ascii")

    def _decrypt(self, token: str) -> str:
        try:
            return self._cipher().decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return ""

    # ------------------------------------------------------------- state
    def _state(self) -> dict[str, Any]:
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
        except Exception:
            d = {}
        providers = d.get("providers") if isinstance(d.get("providers"), dict) else {}
        for p in CATALOG:
            cur = providers.get(p["id"]) or {}
            providers[p["id"]] = {
                "enabled": bool(cur.get("enabled", p.get("enabled", False))),
                "default": bool(cur.get("default", p.get("default", False))),
                "config": {**p.get("default_config", {}), **(cur.get("config") or {})},
                "key": cur.get("key") or "",
            }
        return {"providers": providers, "updated": d.get("updated")}

    def _save(self, state: dict[str, Any]) -> None:
        state["updated"] = time.time()
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.file)

    def _env_key(self, provider_id: str) -> str:
        if provider_id.startswith("openai"):
            return os.environ.get("OPENAI_API_KEY", "")
        return os.environ.get(f"AI_STUDIO_{provider_id.upper().replace('-', '_')}_KEY", "")

    def key_for(self, provider_id: str) -> str:
        state = self._state()
        row = state["providers"].get(provider_id) or {}
        return (self._decrypt(row.get("key") or "") if row.get("key") else "") or self._env_key(provider_id)

    def has_key(self, provider_id: str) -> bool:
        return bool(self.key_for(provider_id))

    # ------------------------------------------------------------- views
    def _local_status(self, item: dict[str, Any]) -> tuple[str, str]:
        missing = [m for m in item.get("modules", []) if not _has_module(m)]
        if missing:
            return "unavailable", "missing Python module(s): " + ", ".join(missing)
        return "available", "installed locally"

    def _probe_local_http(self, base: str, path: str = "/sdapi/v1/options") -> bool:
        """Cheap reachability check for a local inference server, cached 15s."""
        base = base.rstrip("/")
        hit = self._probe_cache.get(base + path)
        if hit and time.time() - hit[0] < 15:
            return hit[1]
        ok = False
        try:
            url = base + path
            req = urllib.request.Request(url, headers={"User-Agent": "KhmerStudio/1.0"})
            with urllib.request.urlopen(req, timeout=0.6, context=ssl.create_default_context()) as r:
                ok = r.status < 500
        except Exception:
            ok = False
        self._probe_cache[base + path] = (time.time(), ok)
        return ok

    def status(self, provider_id: str) -> dict[str, Any]:
        item = _BY_ID[provider_id]
        state = self._state()["providers"][provider_id]
        enabled = bool(state.get("enabled"))
        if item["kind"] == "local":
            status, note = self._local_status(item)
        elif item["kind"] == "local-llm":
            base = str((state.get("config") or {}).get("base_url") or "").strip()
            if not enabled:
                status, note = "disabled", "provider is disabled"
            elif not base:
                status, note = "unavailable", "Set the server URL in Configuration"
            elif self._probe_local_http(base, "/models"):
                status, note = "available", "local LLM server reachable"
            else:
                status, note = "unavailable", f"cannot reach {base} (is Bionic running?)"
        elif item["kind"] == "local-http":
            base = str((state.get("config") or {}).get("base_url") or "").strip()
            if not enabled:
                status, note = "disabled", "provider is disabled"
            elif not base:
                status, note = "unavailable", "Set the local server URL in Configuration"
            elif self._probe_local_http(base):
                status, note = "available", "local server reachable"
            else:
                status, note = "unavailable", f"cannot reach {base}"
        elif item["kind"] == "wikimedia":
            status, note = "available", "network service; download requires internet"
            enabled = True
        else:
            status = "needs_key" if not self.has_key(provider_id) else "available"
            note = "API key stored encrypted" if self.has_key(provider_id) else "configure an API key"
        if not enabled and status == "available":
            status, note = "disabled", "provider is disabled"
        return {"id": provider_id, "status": status, "note": note, "enabled": enabled,
                "default": bool(state.get("default")), "has_key": self.has_key(provider_id),
                "config": {k: v for k, v in state.get("config", {}).items() if "key" not in k.lower()},
                "requires_key": bool(item.get("requires_key"))}

    def view(self) -> dict[str, Any]:
        rows = []
        for p in CATALOG:
            rows.append({**p, **self.status(p["id"]),
                         "modules": p.get("modules", []), "configured": self.has_key(p["id"])
                         if p.get("requires_key") else True})
        return {"categories": CATEGORIES, "providers": rows,
                "defaults": {c["id"]: self.default_for(c["id"]) for c in CATEGORIES}}

    def default_for(self, category: str) -> str | None:
        rows = [p for p in CATALOG if p["category"] == category]
        state = self._state()["providers"]
        for p in rows:
            if state.get(p["id"], {}).get("default") and self.status(p["id"])["status"] == "available":
                return p["id"]
        for p in rows:
            if self.status(p["id"])["status"] == "available":
                return p["id"]
        return None

    def update(self, provider_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        if provider_id not in _BY_ID:
            raise KeyError(provider_id)
        state = self._state()
        row = state["providers"][provider_id]
        if "enabled" in patch:
            row["enabled"] = bool(patch["enabled"])
        if "config" in patch and isinstance(patch["config"], dict):
            row["config"].update({str(k): v for k, v in patch["config"].items() if v is not None})
        if "api_key" in patch:
            key = str(patch.get("api_key") or "").strip()
            row["key"] = self._encrypt(key) if key else ""
        if patch.get("default"):
            for pid, pr in state["providers"].items():
                if pid in _BY_ID and _BY_ID[pid]["category"] == _BY_ID[provider_id]["category"]:
                    pr["default"] = pid == provider_id
        self._save(state)
        return self.status(provider_id)

    # ------------------------------------------------------------- connection test
    def test(self, provider_id: str) -> dict[str, Any]:
        if provider_id not in _BY_ID:
            raise KeyError(provider_id)
        item = _BY_ID[provider_id]
        started = time.time()
        st = self.status(provider_id)
        if st["status"] == "unavailable":
            return {"ok": False, "detail": st["note"], "latency_ms": 0}
        if st["status"] == "disabled":
            return {"ok": False, "detail": "Provider is disabled", "latency_ms": 0}
        if st["status"] == "needs_key":
            return {"ok": False, "detail": "API key is required", "latency_ms": 0}
        try:
            if item["kind"] == "local":
                detail = "Python modules present; model is loaded on first real use."
                if provider_id == "local-voxcpm" and not shutil.which("ffmpeg"):
                    return {"ok": False, "detail": "FFmpeg is not installed", "latency_ms": 0}
            elif item["kind"] == "local-http":
                base = str(st["config"].get("base_url") or "").rstrip("/")
                if not base:
                    raise RuntimeError("Set the local server URL in Configuration")
                req = urllib.request.Request(base + "/sdapi/v1/options",
                                             headers={"User-Agent": "KhmerStudio/1.0"})
                with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as r:
                    if r.status >= 400:
                        raise RuntimeError(f"HTTP {r.status}")
                detail = f"Local image server reachable at {base}"
            elif item["kind"] == "local-llm":
                base = str(st["config"].get("base_url") or "").rstrip("/")
                model = str(st["config"].get("model") or "")
                req = urllib.request.Request(base + "/models", headers={"User-Agent": "KhmerStudio/1.0"})
                with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as r:
                    ids = [m.get("id") for m in json.loads(r.read().decode("utf-8")).get("data", [])]
                if model and model not in ids:
                    raise RuntimeError(f"Model '{model}' not found on {base}; available: {', '.join(ids[:8])}")
                detail = f"Bionic reachable at {base} · model {model or '(server default)'}"
            elif item["kind"] == "wikimedia":
                req = urllib.request.Request("https://commons.wikimedia.org/w/api.php?action=query&meta=siteinfo&format=json",
                                             headers={"User-Agent": "KhmerStudio/1.0"})
                with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as r:
                    if r.status != 200:
                        raise RuntimeError(f"HTTP {r.status}")
                detail = "Wikimedia Commons reachable"
            else:
                base = str(st["config"].get("base_url") or "").rstrip("/")
                key = self.key_for(provider_id)
                if not base or not key:
                    raise RuntimeError("base_url and API key are required")
                req = urllib.request.Request(base + "/models", headers={"Authorization": f"Bearer {key}"})
                try:
                    with urllib.request.urlopen(req, timeout=10, context=ssl.create_default_context()) as r:
                        if r.status >= 400:
                            raise RuntimeError(f"HTTP {r.status}")
                except urllib.error.HTTPError as exc:
                    # some gateways do not expose /models; a 401/403 still proves auth is wrong
                    if exc.code in (401, 403):
                        raise RuntimeError(f"Authentication failed (HTTP {exc.code})") from exc
                detail = "Network connection and credentials accepted"
            return {"ok": True, "detail": detail, "latency_ms": int((time.time() - started) * 1000)}
        except Exception as exc:
            return {"ok": False, "detail": str(exc), "latency_ms": int((time.time() - started) * 1000)}

    # ------------------------------------------------------------- real generation adapters
    def chat(self, provider_id: str, system: str, user: str, *,
             max_tokens: int = 600, temperature: float = 0.4,
             on_token: Callable[[str, int], None] | None = None) -> str:
        """OpenAI-compatible chat completion.  Only called when a remote provider is the default."""
        item = _BY_ID.get(provider_id)
        if not item or item["category"] != "llm":
            raise ValueError("Not an LLM provider")
        st = self.status(provider_id)
        if st["status"] != "available":
            raise RuntimeError(f"Provider {provider_id} is not available: {st['note']}")
        base = str(st["config"].get("base_url") or "").rstrip("/")
        model = str(st["config"].get("model") or "gpt-4o-mini")
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature, "max_tokens": max_tokens,
        }
        if on_token is not None:
            payload["stream"] = True
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        key = self.key_for(provider_id)
        if key:  # a local server (Bionic / LM Studio) needs none
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(base + "/chat/completions", data=body, method="POST", headers=headers)
        timeout = 300 if item["kind"] == "local-llm" else 120
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            if on_token is None:
                data = json.loads(r.read().decode("utf-8"))
                text = str(data["choices"][0]["message"].get("content") or "")
            else:
                text = _read_stream(r, on_token)
        # reasoning models may put their thinking inline
        return re.sub(r"(?s)<think>.*?</think>", "", text).strip()

    def generate_image(self, provider_id: str, prompt: str, out_path: Path,
                       size: str | None = None) -> dict[str, Any]:
        """Remote image generation; saves PNG/JPEG bytes and returns metadata."""
        item = _BY_ID.get(provider_id)
        if not item or item["category"] != "image":
            raise ValueError("Not an image provider")
        st = self.status(provider_id)
        if st["status"] != "available":
            raise RuntimeError(f"Provider {provider_id} is not available: {st['note']}")
        base = str(st["config"].get("base_url") or "").rstrip("/")
        if item["kind"] == "local-http":
            if not base:
                raise RuntimeError("Set the local server URL in Configuration")
            try:
                w, h = str(size or "").lower().split("x")
                width, height = int(w), int(h)
            except Exception:
                width = int(st["config"].get("width") or 1024)
                height = int(st["config"].get("height") or 576)
            payload = {"prompt": prompt[:3800], "steps": int(st["config"].get("steps") or 25),
                       "width": width, "height": height, "cfg_scale": 7,
                       "sampler_name": str(st["config"].get("sampler") or "Euler a")}
            req = urllib.request.Request(base + "/sdapi/v1/txt2img",
                                         data=json.dumps(payload).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=300, context=ssl.create_default_context()) as r:
                data = json.loads(r.read().decode("utf-8"))
            images = data.get("images") or []
            if not images:
                raise RuntimeError("Local image server returned no image")
            raw = base64.b64decode(str(images[0]).split(",", 1)[-1])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(raw)
            return {"provider": provider_id, "model": "local-sd", "size": f"{width}x{height}",
                    "path": str(out_path), "bytes": len(raw)}
        payload = {"model": st["config"].get("model") or "gpt-image-1", "prompt": prompt[:3800],
                   "size": size or st["config"].get("size") or "1536x1024", "n": 1}
        if not payload["model"].startswith("dall-e"):
            payload["response_format"] = "b64_json"
        req = urllib.request.Request(base + "/images/generations", data=json.dumps(payload).encode("utf-8"),
                                     method="POST", headers={
                                         "Content-Type": "application/json",
                                         "Authorization": f"Bearer {self.key_for(provider_id)}"})
        with urllib.request.urlopen(req, timeout=300, context=ssl.create_default_context()) as r:
            data = json.loads(r.read().decode("utf-8"))
        item0 = (data.get("data") or [{}])[0]
        raw: bytes
        if item0.get("b64_json"):
            raw = base64.b64decode(item0["b64_json"])
        elif item0.get("url"):
            with urllib.request.urlopen(item0["url"], timeout=120, context=ssl.create_default_context()) as r:
                raw = r.read()
        else:
            raise RuntimeError("Image provider returned no image")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)
        return {"provider": provider_id, "model": payload["model"], "size": payload["size"],
                "path": str(out_path), "bytes": len(raw)}


def _read_stream(resp: Any, on_token: Callable[[str, int], None]) -> str:
    """Read an OpenAI-style server-sent-events stream. on_token(kind, count) is told after every piece:
    kind 'think' while a reasoning model is thinking, 'write' while it writes the answer."""
    parts: list[str] = []
    counts = {"think": 0, "write": 0}
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            delta = (json.loads(data).get("choices") or [{}])[0].get("delta") or {}
        except Exception:
            continue
        if delta.get("reasoning_content") or delta.get("reasoning"):
            counts["think"] += 1
            on_token("think", counts["think"])
        piece = delta.get("content")
        if piece:
            parts.append(piece)
            counts["write"] += 1
            on_token("write", counts["write"])
    return "".join(parts)
