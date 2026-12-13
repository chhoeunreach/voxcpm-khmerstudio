"""Provider adapters (P0 foundation).

Wraps existing local modules where available. No fake success: unavailable
providers return status=unavailable with a clear reason.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class ProviderResult:
    ok: bool
    status: str  # ok | unavailable | error
    provider: str
    data: dict[str, Any]
    message: str = ""


class LLMProvider:
    name = "local-qwen"

    def generate_script(self, **kwargs) -> ProviderResult:
        from scriptwriter import generate_script
        try:
            data = generate_script(**kwargs)
            return ProviderResult(True, "ok", data.get("meta", {}).get("provider", self.name), data)
        except Exception as e:
            return ProviderResult(False, "error", self.name, {}, str(e))


class TTSProvider:
    name = "local-voxcpm"

    def synthesize(self, text: str, **kwargs) -> ProviderResult:
        # Real synthesis is handled by existing /api/tts endpoints; this adapter reports capability.
        return ProviderResult(True, "ok", self.name, {
            "message": "Use existing /api/tts or /api/tts/stream endpoints for synthesis.",
            "supports": ["khmer", "voice_clone", "preset_styles"],
        })


class MediaSearchProvider:
    name = "wikimedia-commons"

    def search(self, query: str, limit: int = 12) -> ProviderResult:
        try:
            import stock
            items = stock.search(query, limit=limit)
            return ProviderResult(True, "ok", self.name, {"items": items})
        except Exception as e:
            return ProviderResult(False, "error", self.name, {"items": []}, str(e))


class ImageGenProvider:
    name = "not-configured"

    def generate(self, prompt: str, **kwargs) -> ProviderResult:
        return ProviderResult(False, "unavailable", self.name, {}, "No image generation provider configured. Use stock images or upload a reference image.")


class VideoGenProvider:
    name = "not-configured"

    def generate(self, prompt: str, **kwargs) -> ProviderResult:
        return ProviderResult(False, "unavailable", self.name, {}, "No AI video generation provider configured. Use motion-graphic fallback / FFmpeg render.")


def get_providers() -> dict[str, dict[str, Any]]:
    return {
        "llm": {"name": LLMProvider.name, "configured": True, "mode": "local"},
        "tts": {"name": TTSProvider.name, "configured": True, "mode": "local"},
        "media_search": {"name": MediaSearchProvider.name, "configured": True, "mode": "local"},
        "image_generation": {"name": ImageGenProvider.name, "configured": False, "mode": "none"},
        "video_generation": {"name": VideoGenProvider.name, "configured": False, "mode": "none"},
    }
