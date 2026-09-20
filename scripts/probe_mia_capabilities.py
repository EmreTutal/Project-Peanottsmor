"""Measure the remaining D03 MIA capabilities without storing model output."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from openai import OpenAI


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://mia.csp.kloudeks.com/v1"
CHAT_MODEL = "kkbhackathon2026/Qwen3.8-27B"
EMBEDDING_MODEL = "kkbhackathon2026/Qwen3-Embedding-8B"
OCR_MODEL = "kkbhackathon2026/Unlimited-OCR"
IMAGE = ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png"
DEFAULT_RECORD = ROOT / "config" / "acceptance" / "D03_MIA_CAPABILITIES.json"


def _client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url=BASE_URL, timeout=90.0, max_retries=0)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _content(response) -> str:
    choices = getattr(response, "choices", None) or []
    if not choices:
        raise RuntimeError("MIA returned no choice")
    content = choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("MIA returned empty content")
    return content


def _timed(call):
    started = time.perf_counter()
    value = call()
    return value, round(time.perf_counter() - started, 3)


def _text_call(api_key: str, marker: str) -> dict[str, object]:
    response, elapsed = _timed(
        lambda: _client(api_key).chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": f"Yalnızca {marker} yaz.",
                }
            ],
            max_tokens=32,
            temperature=0.0,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
    )
    output = _content(response).strip()
    return {
        "succeeded": True,
        "elapsed_seconds": elapsed,
        "output_sha256": _digest(output),
        "nonempty": True,
    }


def run_probe(api_key: str) -> dict[str, object]:
    image_bytes = IMAGE.read_bytes()
    image_url = "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii")

    embedding, embedding_elapsed = _timed(
        lambda: _client(api_key).embeddings.create(
            model=EMBEDDING_MODEL,
            input="Mart ayında konut satışları azaldı.",
            encoding_format="float",
        )
    )
    vector = embedding.data[0].embedding
    if not vector:
        raise RuntimeError("MIA embedding vector is empty")

    vision_response, vision_elapsed = _timed(
        lambda: _client(api_key).chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_url}},
                        {
                            "type": "text",
                            "text": "Görseldeki iki dönem başlığını kısa biçimde yaz.",
                        },
                    ],
                }
            ],
            max_tokens=128,
            temperature=0.0,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
    )
    vision_output = _content(vision_response)

    ocr_response, ocr_elapsed = _timed(
        lambda: _client(api_key).chat.completions.create(
            model=OCR_MODEL,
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
    )
    ocr_output = _content(ocr_response)

    markers = ("D03_CONCURRENCY_A", "D03_CONCURRENCY_B")
    concurrency_started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        concurrent = list(pool.map(lambda marker: _text_call(api_key, marker), markers))
    concurrency_elapsed = round(time.perf_counter() - concurrency_started, 3)

    return {
        "schema_version": "1.0",
        "gate_id": "D03",
        "status": "provider_limits_pending",
        "measured_at_utc": datetime.now(UTC).isoformat(),
        "base_url": BASE_URL,
        "models": {
            "chat": CHAT_MODEL,
            "embedding": EMBEDDING_MODEL,
            "ocr": OCR_MODEL,
        },
        "embedding": {
            "succeeded": True,
            "dimension": len(vector),
            "elapsed_seconds": embedding_elapsed,
        },
        "vision": {
            "succeeded": True,
            "input_image_sha256": hashlib.sha256(image_bytes).hexdigest(),
            "output_sha256": _digest(vision_output),
            "output_nonempty": True,
            "elapsed_seconds": vision_elapsed,
        },
        "ocr": {
            "succeeded": True,
            "input_image_sha256": hashlib.sha256(image_bytes).hexdigest(),
            "output_sha256": _digest(ocr_output),
            "output_nonempty": True,
            "contains_layout_tokens": "<|ref|>" in ocr_output or "<|det|>" in ocr_output,
            "elapsed_seconds": ocr_elapsed,
        },
        "concurrency": {
            "attempted": 2,
            "succeeded": sum(bool(item["succeeded"]) for item in concurrent),
            "wall_seconds": concurrency_elapsed,
            "calls": concurrent,
            "meaning": "İki eşzamanlı çağrının çalıştığını gösteren alt sınır; sağlayıcı tavanı değildir.",
        },
        "provider_limits": {
            "exact_rate_quota": None,
            "exact_concurrency_limit": None,
            "exact_context_limit": None,
            "status": "organizatörden yazılı bilgi bekleniyor",
        },
        "secrets_recorded": False,
        "raw_model_outputs_recorded": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_RECORD)
    args = parser.parse_args()
    api_key = os.environ.get("MIA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("MIA_API_KEY is required")
    record = run_probe(api_key)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        "MEASURED: D03; "
        f"embedding={record['embedding']['dimension']}, "
        f"concurrency={record['concurrency']['succeeded']}/2, "
        "provider limits pending"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
