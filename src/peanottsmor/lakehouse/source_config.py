"""Read the declared policy of one external source, or refuse to fetch from it.

The whitelist a source is fetched under is data, not code: which dataset ids an
adapter may request and which series codes are spellable live in
`config/sources/*.json`. This module is the only reader of those files.

It is strict for the same reason `catalog/loader.py` is. A config that cannot be
read is not "no restrictions"; it is a whitelist nobody can see, and falling
back to the adapter's own defaults would turn one bad comma into an unbounded
fetch. Unreadable, missing, ambiguous and incomplete configs all stop here.

A file is matched to an adapter by its declared `adapter_id` (or, for a config
whose `source_id` already is the adapter id, by that). The file name is not the
match key: `bddk_monthly.json` is the monthly report endpoint of the `bddk`
adapter, and naming conventions inferred from file names are how a renamed file
silently stops being enforced.
"""

from __future__ import annotations

import calendar
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from .datasets import LakehouseError

SOURCES_RELATIVE = Path("config") / "sources"


def _read(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LakehouseError(
            "source_config_unreadable",
            f"Kaynak yapılandırması okunamadı: {path.name} ({exc})",
        ) from exc
    if not isinstance(payload, dict):
        raise LakehouseError(
            "source_config_unreadable",
            f"Kaynak yapılandırması bir JSON nesnesi değil: {path.name}",
        )
    return payload


def load_source_config(repo_root: Path, adapter_id: str) -> dict[str, Any]:
    """The one config declaring `adapter_id`, or a typed refusal."""

    sources_dir = repo_root / SOURCES_RELATIVE
    if not sources_dir.is_dir():
        raise LakehouseError(
            "source_config_missing",
            f"Kaynak yapılandırma dizini yok: {SOURCES_RELATIVE.as_posix()}",
        )

    matches: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(sources_dir.glob("*.json")):
        payload = _read(path)
        declared = str(payload.get("adapter_id") or payload.get("source_id") or "").strip()
        if declared == adapter_id:
            matches.append((path, payload))

    if not matches:
        raise LakehouseError(
            "source_config_missing",
            f"{adapter_id!r} adaptörünü bildiren bir kaynak yapılandırması yok",
        )
    if len(matches) > 1:
        names = ", ".join(path.name for path, _ in matches)
        raise LakehouseError(
            "source_config_ambiguous",
            f"{adapter_id!r} adaptörünü birden fazla yapılandırma bildiriyor: {names}",
        )
    return matches[0][1]


def policy_overrides(config: dict[str, Any], adapter_id: str) -> dict[str, Any]:
    """The policy fields a config must declare, validated into policy kwargs.

    Both fields are required. An absent whitelist is not an empty one: a source
    that has not said which datasets it serves cannot be fetched from at all.
    """

    raw_datasets = config.get("allowed_datasets")
    if not isinstance(raw_datasets, (list, tuple)) or not raw_datasets:
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} yapılandırmasında allowed_datasets boş ya da tanımsız",
        )
    datasets: list[str] = []
    for item in raw_datasets:
        value = str(item).strip()
        if not value:
            raise LakehouseError(
                "source_config_invalid",
                f"{adapter_id!r} yapılandırmasında boş dataset kimliği var",
            )
        datasets.append(value)

    pattern = config.get("series_code_pattern")
    if not isinstance(pattern, str) or not pattern.strip():
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} yapılandırmasında series_code_pattern tanımsız",
        )
    try:
        re.compile(pattern)
    except re.error as exc:
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} yapılandırmasındaki series_code_pattern derlenemedi: {exc}",
        ) from exc

    overrides: dict[str, Any] = {
        "allowed_datasets": tuple(datasets),
        "series_code_pattern": pattern,
    }
    # A config may make a source stricter, never looser. Whether a network
    # fetch needs the user is settled by the approval policy, and a data file
    # that could answer "no" would be a second authority disagreeing with it --
    # one that is edited without review and leaves no trace in the run.
    if "require_confirmation" in config:
        if config["require_confirmation"] is not True:
            raise LakehouseError(
                "source_config_invalid",
                f"{adapter_id!r} yapılandırması kullanıcı onayını kaldıramaz; "
                "require_confirmation yalnızca true olabilir",
            )
        overrides["require_confirmation"] = True

    return overrides


def fetch_date_format(config: dict[str, Any], adapter_id: str) -> str:
    """How this source spells the dates in a fetch request.

    EVDS wants `01-01-2021` and BDDK wants `2021-01`. That difference belongs to
    the source, not to whoever asks for a series, so it is declared beside the
    rest of the source's policy instead of being branched on by source id in the
    orchestrator.
    """

    value = config.get("fetch_date_format")
    if not isinstance(value, str) or not value.strip():
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} yapılandırmasında fetch_date_format tanımsız",
        )
    try:
        date(2021, 1, 1).strftime(value)
    except ValueError as exc:
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} yapılandırmasındaki fetch_date_format geçersiz: {exc}",
        ) from exc
    return value


def _month(value: str, adapter_id: str) -> tuple[int, int]:
    try:
        year_text, month_text = value.split("-", 1)
        year, month = int(year_text), int(month_text)
        if not 1 <= month <= 12:
            raise ValueError(value)
    except ValueError as exc:
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} için istenen dönem YYYY-AA biçiminde değil: {value!r}",
        ) from exc
    return year, month


def format_fetch_window(
    start_month: str, end_month: str, date_format: str, adapter_id: str
) -> tuple[str, str]:
    """Render an ISO month window in the spelling this source expects.

    The window is asked for in whole months because that is what a route and a
    question both name. The start is the first day of its month and the end the
    last, so a window never silently drops the tail of the month it names.
    """

    start_year, start_month_no = _month(start_month, adapter_id)
    end_year, end_month_no = _month(end_month, adapter_id)
    start = date(start_year, start_month_no, 1)
    end = date(end_year, end_month_no, calendar.monthrange(end_year, end_month_no)[1])
    if end < start:
        raise LakehouseError(
            "source_config_invalid",
            f"{adapter_id!r} için istenen dönem tersine: {start_month} > {end_month}",
        )
    return start.strftime(date_format), end.strftime(date_format)
