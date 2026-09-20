# Versioned configuration

Small, reviewed, secret-free rules. API responses and downloaded catalogs do not live here; the
series catalog is under `data/catalog/`. Keys come from the environment (`.env` is git-ignored).

| Path | Holds | Read by |
|---|---|---|
| `capabilities.v1.json` | per-question support status and the evidence each claim rests on | `ui/app.py`, `tests/test_capability_matrix.py` |
| `catalog/sources.json` | the source registry: which source ids a catalog row may name | `catalog/loader.py` |
| `domains/finance/column_semantics.json` | what a finance column measures and what it is derived from; the core discovers any `domains/*` record generically | `analytics/column_semantics.py` |
| `web/source_policy.v1.json` | which domains and paths count as official (`official_only / official_first / open_web`) | `web/source_policy.py`, `tools/web_url.py` |
| `web/globalsign-rsa-ov-ssl-ca-2018.pem` | reviewed intermediate CA for the BDDK host (via `WEB_CA_BUNDLE`); its bytes are hash-pinned by a test, hence `-text` in `.gitattributes` | `config/settings.py` (`WEB_CA_BUNDLE`), `web/tls.py` |
| `data/agent_question_sources_v1.json` | canonical mapping of the 21 questions' sources to series ids | `scripts/build_agent_question_*.py` |

File names are lowercase snake_case.
