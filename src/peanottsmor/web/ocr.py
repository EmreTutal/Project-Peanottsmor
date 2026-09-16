"""MIA Unlimited-OCR adapter; only validated image bytes cross this boundary."""

from __future__ import annotations

import base64

from openai import OpenAI

from .errors import WebError

DEFAULT_OCR_MODEL = "kkbhackathon2026/Unlimited-OCR"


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
