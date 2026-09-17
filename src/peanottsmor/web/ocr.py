"""MIA Unlimited-OCR adapter; only validated image bytes cross this boundary."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Mapping, Sequence

from openai import OpenAI

from .errors import WebError

DEFAULT_OCR_MODEL = "kkbhackathon2026/Unlimited-OCR"


def hash_ocr_payload(payload: str | bytes | Mapping[str, object]) -> str:
    """Hash the raw OCR payload. Callers hash normalized text separately."""

    if isinstance(payload, bytes):
        data = payload
    elif isinstance(payload, str):
        data = payload.encode("utf-8")
    else:
        data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hash_normalized_ocr_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_LAYOUT_TOKEN_RE = re.compile(r"<\|/?[a-z0-9_]+[^|>]*\|>", re.IGNORECASE)
_LAYOUT_COORD_RE = re.compile(
    r"\[\[\s*\d+(?:\s*,\s*\d+)*\s*\](?:\s*,\s*\[\s*\d+(?:\s*,\s*\d+)*\s*\])*\s*\]"
)


def strip_ocr_layout_tokens(text: str) -> str:
    """Drop Unlimited-OCR ``<|ref|>`` / ``<|det|>`` markup; keep readable labels."""

    without_tags = _LAYOUT_TOKEN_RE.sub(" ", text)
    without_coords = _LAYOUT_COORD_RE.sub(" ", without_tags)
    return " ".join(without_coords.split())


def regions_from_ocr_layout(payload: Mapping[str, object]) -> tuple[dict[str, str], ...]:
    """Map layout tokens/bboxes to region locators. Never invents confidence."""

    raw_tokens = payload.get("tokens")
    if raw_tokens is None:
        raw_tokens = payload.get("blocks")
    if not isinstance(raw_tokens, Sequence) or isinstance(raw_tokens, (str, bytes)):
        return ()
    regions: list[dict[str, str]] = []
    for index, token in enumerate(raw_tokens, start=1):
        if not isinstance(token, Mapping):
            continue
        text = str(token.get("text") or token.get("value") or "")
        bbox = token.get("bbox") or token.get("bounding_box")
        if isinstance(bbox, Sequence) and not isinstance(bbox, (str, bytes)) and len(bbox) >= 4:
            locator = f"region[{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}]"
        else:
            locator = f"ocr/token[{index}]"
        regions.append({"locator": locator, "text": text})
    return tuple(regions)


class MiaOcrEngine:
    name = "mia-unlimited-ocr"

    def __init__(self, *, api_key: str, base_url: str, model: str = DEFAULT_OCR_MODEL) -> None:
        self.model = model
        self.client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=15.0)

    def extract(self, image_bytes: bytes, *, media_type: str) -> str:
        # A data URL built from already fetched bytes prevents the model provider
        # from making its own request to an unvalidated remote URL.
        image_url = f"data:{media_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": image_url}},
                            {"type": "text", "text": "<image>\ndocument parsing"},
                        ],
                    }
                ],
                max_tokens=2048,
                temperature=0.0,
                extra_body={
                    "skip_special_tokens": False,
                    "vllm_xargs": {"ngram_size": 35, "window_size": 128},
                },
            )
        except Exception as exc:  # SDK exceptions vary by provider response
            raise WebError("ocr_unavailable", "OCR sağlayıcısı yanıt vermedi") from exc
        if not response.choices or not response.choices[0].message.content:
            raise WebError("ocr_failed", "OCR boş çıktı döndürdü")
        return response.choices[0].message.content
