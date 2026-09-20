"""CLI entry point for the staged Q01/Q02/Q21 runtime."""

from __future__ import annotations

import argparse
import json
import sys

from .config import Settings, SettingsError
from .contracts import ActiveArtifactRef, AnswerResponse, ArtifactRef, ExecutionStatus, QuestionRequest
from .evidence import ArtifactStore
from .llm import build_default_selector
from .orchestration import answer_question
from .orchestration.trace import redact_recorded_url
from .scripts.registry import build_registry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="peanottsmor")
    subparsers = parser.add_subparsers(dest="command", required=True)
    ask = subparsers.add_parser("ask", help="Select and run one registered recipe")
    ask.add_argument("--question", required=True)
    ask.add_argument("--artifact-id")
    ask.add_argument("--artifact-version", type=int)
    ask.add_argument("--json", action="store_true", dest="as_json")
    return parser


def _redacted_sources(answer: AnswerResponse) -> list[str]:
    return [redact_recorded_url(source) for source in answer.sources]


def _artifact_kinds(artifacts: list[ArtifactRef]) -> list[str]:
    return [artifact.kind for artifact in artifacts]


def cli_answer_payload(answer: AnswerResponse) -> dict[str, object]:
    """JSON document for `--json`: artifacts by kind, limitation, redacted sources."""

    payload = answer.model_dump(mode="json")
    payload["sources"] = _redacted_sources(answer)
    kinds = _artifact_kinds(answer.artifacts)
    payload["artifact_kinds"] = kinds
    payload["documents"] = [
        artifact.model_dump(mode="json")
        for artifact in answer.artifacts
        if artifact.kind == "document"
    ]
    payload["evidence_artifacts"] = [
        artifact.model_dump(mode="json")
        for artifact in answer.artifacts
        if artifact.kind == "evidence"
    ]
    if answer.error_code or answer.status is not ExecutionStatus.OK:
        payload["limitation"] = {
            "error_code": answer.error_code,
            "status": answer.status.value,
            "sources": payload["sources"],
            "artifact_kinds": kinds,
        }
    return payload


def _print_text_answer(answer: AnswerResponse) -> None:
    print(answer.answer_tr)
    for warning in answer.warnings_tr:
        print(f"Uyarı: {warning}")
    kinds = _artifact_kinds(answer.artifacts)
    if kinds:
        print("Artifact türleri: " + ", ".join(kinds))
    for artifact in answer.artifacts:
        print(f"{artifact.kind}: {artifact.relative_path}")
    for source in _redacted_sources(answer):
        print(f"Kaynak: {source}")
    if answer.error_code or answer.status is not ExecutionStatus.OK:
        print(f"Sınırlama: {answer.error_code or answer.status.value}")
        print(f"Durum: {answer.status.value}")
    if answer.error_code:
        print(f"Hata kodu: {answer.error_code}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if bool(args.artifact_id) != bool(args.artifact_version):
        print("--artifact-id and --artifact-version must be supplied together", file=sys.stderr)
        return 2
    try:
        settings = Settings.from_env()
        selector = build_default_selector(settings)
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    active = (
        ActiveArtifactRef(
            artifact_id=args.artifact_id,
            version=args.artifact_version,
        )
        if args.artifact_id
        else None
    )
    answer = answer_question(
        QuestionRequest(question_tr=args.question, active_artifact=active),
        selector=selector,
        registry=build_registry(),
        artifact_store=ArtifactStore(settings.repo_root),
        repo_root=settings.repo_root,
    )
    if args.as_json:
        print(json.dumps(cli_answer_payload(answer), ensure_ascii=False, indent=2))
    else:
        _print_text_answer(answer)
    return 0 if answer.status is ExecutionStatus.OK else 1


if __name__ == "__main__":
    raise SystemExit(main())
