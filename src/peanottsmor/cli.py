"""CLI entry point for the staged Q01/Q02/Q21 runtime."""

from __future__ import annotations

import argparse
import json
import sys

from .config import Settings, SettingsError
from .contracts import ActiveArtifactRef, ExecutionStatus, QuestionRequest
from .evidence import ArtifactStore
from .llm import MiaSelector
from .orchestration import answer_question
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


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if bool(args.artifact_id) != bool(args.artifact_version):
        print("--artifact-id and --artifact-version must be supplied together", file=sys.stderr)
        return 2
    try:
        settings = Settings.from_env()
        selector = MiaSelector(settings)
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
        print(json.dumps(answer.model_dump(mode="json"), ensure_ascii=False, indent=2))
    else:
        print(answer.answer_tr)
        for warning in answer.warnings_tr:
            print(f"Uyarı: {warning}")
        for artifact in answer.artifacts:
            print(f"{artifact.kind}: {artifact.relative_path}")
        if answer.error_code:
            print(f"Hata kodu: {answer.error_code}", file=sys.stderr)
    return 0 if answer.status is ExecutionStatus.OK else 1


if __name__ == "__main__":
    raise SystemExit(main())

