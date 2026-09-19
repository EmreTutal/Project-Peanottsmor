# MIA: API facts, measured capabilities and limits (gate D03)

State: 15 September 2026 measurements; gate status **`waiting_external`** in
`docs/analysis/D_GATE_STATUS.json` (provider limits unknown). This is the single entry point for
D03. It merges the organizer's MIA guide (`MIA_Hackathon_Rehberi.md`, removed 19 Sept) with the
project's own measurements. Details: [`analysis/MIA_SELECTOR_PROBE.md`](analysis/MIA_SELECTOR_PROBE.md)
and [`analysis/D03_MIA_CAPABILITIES.json`](analysis/D03_MIA_CAPABILITIES.json). Raw model answers,
user questions and the API key are never written to these records.

## API facts (organizer's guide)

- Base URL `https://mia.csp.kloudeks.com/v1`, used through the OpenAI Python client. Only these
  Kloudeks-hosted models are allowed, in development and in the demo. Model ids must be exact,
  prefix included.

| Model id | Use | Endpoint | Limit |
|---|---|---|---|
| `kkbhackathon2026/Qwen3.8-27B` | chat and vision | `/v1/chat/completions` | at most 5 images per prompt |
| `kkbhackathon2026/Qwen3-Embedding-8B` | embeddings | `/v1/embeddings` | `encoding_format="float"` |
| `kkbhackathon2026/Unlimited-OCR` | OCR | chat endpoint | at most 3 images per prompt |

- OCR call: image as a base64 `image_url` block (no external URL), prompt text
  `<image>\ndocument parsing`, `max_tokens=8192`, `temperature=0`,
  `extra_body={"skip_special_tokens": False, "vllm_xargs": {"ngram_size": 35, "window_size": 128}}`;
  `window_size` 1024 for several images. A PDF is rendered to PNG per page first. Output may carry
  `<|ref|>` / `<|det|>` layout tags. An empty OCR answer usually means the `<image>` prefix or
  `skip_special_tokens: False` is missing.
- HTTP 429 means rate or quota. The guide gives no numbers.

## Measured on the live endpoint

| Capability | Result |
|---|---|
| `response_format=json_schema` | unusable: HTTP 200 with empty `choices` |
| Tool calling | unusable: `tool_calls` empty |
| vLLM `guided_json` | returns JSON but does not enforce the schema |
| JSON-only prompt (`json_prompt`) | works; product default |
| Qwen thinking mode | must be off: reasoning tokens count against `max_tokens` and starved the answer at 512 and at 4096 tokens |
| Selector, 50 phrasings | JSON parse 50/50; correct recipe + arguments 48/50; mean 0.97 s, p50 0.624 s, p95 2.468 s |
| Vision input (`Qwen3.8-27B`, local PNG as base64) | works |
| OCR (`Unlimited-OCR`) | works, with layout tokens |
| Embedding | works; dimension **4096** |
| Concurrency lower bound | 2 of 2 parallel short calls succeeded; this is not the provider ceiling |

Vision and OCR used the versioned fixture `tests/fixtures/web/q19_total_credit.png`, SHA-256
`94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6`.

## Unknown provider limits

Token or request quota per minute/day, the exact concurrency ceiling and the context limit per
model are not published. They are not to be found by load-testing. Until the organizer or Kloudeks
answers in writing, application limits must not be presented as provider limits, and no model
bake-off or capacity claim can be made. D03 becomes `pass` only when those numbers are recorded
here with source and date.

## Product decisions that follow

- The selector uses `json_prompt` with thinking disabled (`llm/selector.py`; regression test
  `tests/test_mia_selector.py::test_selection_request_disables_qwen_thinking`).
- An invalid semantic selection is never hidden by format repair (`MIA_ENABLE_FORMAT_REPAIR=0`).
- Later routing measurements: `analysis/MIA_ROUTING_PROBE_V2.md`, `_V3.md`, `_T02.md`,
  `analysis/MIA_ANALYTICS_ROUTING_PROBE.md`, `analysis/MIA_REFUSAL_PROBE.md`.

## Reproduce

```powershell
python scripts/probe_mia_structured_output.py
python scripts/probe_mia_capabilities.py
```

Both read the key only from `MIA_API_KEY` (environment or the git-ignored `.env`).
