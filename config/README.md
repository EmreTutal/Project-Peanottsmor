# Versioned configuration

Small, reviewed, secret-free rules. API responses and downloaded catalogs do not live here; the
series catalog is under `data/catalog/`. Keys come from the environment (`.env` is git-ignored).

| Path | Holds | Read by |
|---|---|---|
| `sources/bddk_monthly.json`, `sources/evds.json` | source family, allowed endpoints and fetch options | `ingestion/` |
| `metrics/housing_first_slice.json` | the locked data window (2021-01..2026-06, 66 months) and first-slice series | `ingestion/cli.py`; pinned by `tests/test_d_gate_acceptance.py` |
| `scripts/registry.v1.json`, `scripts/registry.v1.schema.json` | **generated** script registry and its JSON Schema; compared byte for byte by `tests/test_mvp_recipes.py`; LF pinned in `.gitattributes`. Never edit by hand; see [`docs/SCRIPT_REGISTRY_PLANI.md`](../docs/SCRIPT_REGISTRY_PLANI.md) §3 | selector, tests |
| `web/source_policy.v1.json` | which domains and paths count as official (`official_only / official_first / open_web`) | `web/source_policy.py`, web recipes |
| `web/globalsign-rsa-ov-ssl-ca-2018.pem` | reviewed intermediate CA for the BDDK host (Q17, via `WEB_CA_BUNDLE`); its bytes are hash-pinned by a test, hence `-text` in `.gitattributes` | `config/settings.py` (`WEB_CA_BUNDLE`), `web/tls.py` |
| `data/agent_question_sources_v1.json` | canonical mapping of the 21 questions' sources to series ids | `scripts/build_agent_question_*.py` |

File names are lowercase snake_case.
