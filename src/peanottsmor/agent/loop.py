"""The agentic loop: plan one action, execute it, feed the observation back.

No LangGraph here, unlike `orchestration/langgraph_adapter.py`. That module
needs a durable checkpoint because a run can pause mid-flight for the user
(`Phase.WAITING_FOR_USER`) across a process boundary -- a Streamlit rerun is a
fresh Python call, and resuming means reading the paused state back off disk.
None of this loop's nine actions asks the user anything, so one call to
`run_agent` starts and finishes inside a single request; there is no pause to
resume from. Reaching for LangGraph's checkpoint machinery here would buy
strict msgpack rules and a dual state representation for a resume point that
cannot occur. If a pause-worthy action (an external-series confirmation, say)
is added later, this is exactly the seam where LangGraph would earn its keep --
the same way `orchestration/langgraph_adapter.py`'s `execute_step` already
self-loops on a conditional edge, which is the shape this loop's `while` copies
in plain Python.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from ..contracts import AnswerResponse, ArtifactRef, ExecutionStatus
from ..evidence.artifacts import LoadedArtifact
from ..orchestration.execution import active_metadata
from ..orchestration.refusal import explain_refusal
from .contracts import (
    AgentActionError,
    AgentBudget,
    AgentObservation,
    AgentProgressEvent,
    AgentTranscript,
    AnswerAgentAction,
    StopAgentAction,
    ToolAgentAction,
)
from .executor import execute_action
from .planner import AgentPlanner, PlannerUnavailableError
from .runtime import ToolRuntime

ProgressCallback = Callable[[AgentProgressEvent], None]


@dataclass(frozen=True)
class AgentRunResult:
    """`AnswerResponse` the UI already knows how to render, plus the full
    transcript for the trace panel -- gözlemler and their `thought_tr`s survive
    past the run, unlike the checkpointed bar where model text never does."""

    answer: AnswerResponse
    transcript: AgentTranscript


def _detail_tr(observation: AgentObservation) -> str | None:
    if observation.verified_answer_tr:
        return observation.verified_answer_tr
    if observation.warnings_tr:
        return observation.warnings_tr[0]
    return None


def _register_outcome(budget: AgentBudget, observation: AgentObservation) -> bool:
    """Update the unproductive-streak counter; return False when the run must stop."""

    if observation.status is ExecutionStatus.OK:
        budget.consecutive_unproductive = 0
        return True
    budget.consecutive_unproductive += 1
    return budget.consecutive_unproductive <= budget.max_consecutive_unproductive


def _parse_failure_observation(step_index: int, exc: Exception) -> AgentObservation:
    error_code = getattr(exc, "error_code", "action_invalid")
    status = (
        ExecutionStatus.ERROR
        if isinstance(exc, PlannerUnavailableError)
        else ExecutionStatus.INVALID
    )
    return AgentObservation(
        step_index=step_index,
        action="stop",
        thought_tr="(model çıktısı ayrıştırılamadı)",
        goal_tr="(model çıktısı ayrıştırılamadı)",
        status=status,
        error_code=error_code,
        warnings_tr=(str(exc),) if str(exc) else (),
    )


def _finish(
    run_id: str,
    observations: list[AgentObservation],
    published_tables: dict[str, ArtifactRef],
    documents: list[ArtifactRef],
    *,
    status: ExecutionStatus,
    answer_tr: str,
    error_code: str | None,
) -> AgentRunResult:
    sources = tuple(
        dict.fromkeys(source for observation in observations for source in observation.sources)
    )
    return AgentRunResult(
        answer=AnswerResponse(
            run_id=run_id,
            status=status,
            answer_tr=answer_tr,
            # Every intermediate version stays in the observations' own
            # `artifact_ids` for the trace panel; the response itself only
            # carries each table's latest version, the one a follow-up
            # question would actually continue from.
            artifacts=[*published_tables.values(), *documents],
            sources=list(sources),
            error_code=error_code,
        ),
        transcript=tuple(observations),
    )


def _verified_sentences(observations: list[AgentObservation]) -> list[str]:
    return [
        observation.verified_answer_tr
        for observation in observations
        if observation.verified_answer_tr
    ]


def _join_sentences(sentences: list[str]) -> str:
    return (
        sentences[0]
        if len(sentences) == 1
        else "\n".join(f"{index}. {text}" for index, text in enumerate(sentences, start=1))
    )


def _finish_answer(
    run_id: str,
    observations: list[AgentObservation],
    published_tables: dict[str, ArtifactRef],
    documents: list[ArtifactRef],
) -> AgentRunResult:
    """Compose the closing answer purely from verified sentences.

    The model declared `answer`; it does not get to write the answer itself.
    Every number in the final text traces back to a `render_verified_payload`
    sentence one of this run's own steps produced. A run with no such sentence
    -- web-only exploration, or every data step refused -- is honestly
    `inconclusive`, sources and all, never a confident guess dressed as one.
    """

    verified = _verified_sentences(observations)
    if not verified:
        sources = tuple(
            dict.fromkeys(source for observation in observations for source in observation.sources)
        )
        answer_tr = explain_refusal("data_limitation")
        if sources:
            answer_tr += " Bu sırada bulduğum kaynaklar: " + "; ".join(sources) + "."
        return _finish(
            run_id, observations, published_tables, documents,
            status=ExecutionStatus.INCONCLUSIVE, answer_tr=answer_tr,
            error_code="data_limitation",
        )
    return _finish(
        run_id, observations, published_tables, documents,
        status=ExecutionStatus.OK, answer_tr=_join_sentences(verified), error_code=None,
    )


#: Fixed, non-model text appended when a run stops before the model ever
#: chose `answer`, but at least one step along the way already produced a
#: verified sentence. Dropping that sentence just because the run ended
#: early -- the step cap, or too many unproductive turns in a row -- would
#: throw away exactly the material `_finish_answer` exists to preserve.
_EARLY_STOP_NOTE_TR = (
    " (Çalışma burada erken durdu; yukarıdakiler o ana kadar doğrulanmış sonuçlardır.)"
)


def _finish_incomplete(
    run_id: str,
    observations: list[AgentObservation],
    published_tables: dict[str, ArtifactRef],
    documents: list[ArtifactRef],
    *,
    fallback_code: str,
) -> AgentRunResult:
    """End a run the model never closed itself -- the step cap, or too many
    unproductive turns in a row.

    Two honesty rules the three call sites used to skip, all reporting
    `budget_exhausted` regardless of what actually happened:

    * The error code names the real cause. Only the step cap is actually a
      budget question; a run stuck on an unparseable action or a repeated
      refusal reports that step's own `error_code` (`action_invalid`,
      `planner_unavailable`, `missing_context`, ...) so `explain_refusal`
      tells the asker something they can act on instead of "try a narrower
      question", which does nothing for a parser or connectivity fault.
    * A verified sentence already earned this run does not get thrown away
      just because the run ended before the model said `answer`.
    """

    verified = _verified_sentences(observations)
    if verified:
        answer_tr = _join_sentences(verified) + _EARLY_STOP_NOTE_TR
        return _finish(
            run_id, observations, published_tables, documents,
            status=ExecutionStatus.OK, answer_tr=answer_tr, error_code=None,
        )
    error_code = fallback_code
    if fallback_code != "budget_exhausted":
        last_code = next(
            (observation.error_code for observation in reversed(observations) if observation.error_code),
            None,
        )
        error_code = last_code or fallback_code
    return _finish(
        run_id, observations, published_tables, documents,
        status=ExecutionStatus.INCONCLUSIVE,
        answer_tr=explain_refusal(error_code),
        error_code=error_code,
    )


def run_agent(
    question_tr: str,
    *,
    planner: AgentPlanner,
    runtime: ToolRuntime,
    budget: AgentBudget | None = None,
    run_id: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> AgentRunResult:
    """Run one question through the plan/act loop to a final `AnswerResponse`."""

    run_id = run_id or f"agent_run_{uuid.uuid4().hex}"
    budget = budget or AgentBudget()
    observations: list[AgentObservation] = []
    published_tables: dict[str, ArtifactRef] = {}
    documents: list[ArtifactRef] = []
    active: LoadedArtifact | None = None
    step_index = 0

    def emit(event: AgentProgressEvent) -> None:
        if on_progress is not None:
            on_progress(event)

    while True:
        if budget.agent_steps >= budget.max_agent_steps:
            return _finish_incomplete(
                run_id, observations, published_tables, documents,
                fallback_code="budget_exhausted",
            )
        step_index += 1
        budget.agent_steps += 1

        emit(AgentProgressEvent(step_index=step_index, stage="planning"))
        try:
            action = planner.plan(
                question_tr=question_tr,
                active_metadata=active_metadata(active),
                observations=tuple(observations),
                step_index=step_index,
            )
        except (AgentActionError, PlannerUnavailableError) as exc:
            observation = _parse_failure_observation(step_index, exc)
            observations.append(observation)
            if not _register_outcome(budget, observation):
                return _finish_incomplete(
                    run_id, observations, published_tables, documents,
                    fallback_code="action_invalid",
                )
            continue

        emit(
            AgentProgressEvent(
                step_index=step_index, stage="acting", action=action.action,
                thought_tr=action.thought_tr, goal_tr=action.goal_tr,
            )
        )

        if isinstance(action, AnswerAgentAction):
            emit(AgentProgressEvent(step_index=step_index, stage="done"))
            return _finish_answer(run_id, observations, published_tables, documents)

        if isinstance(action, StopAgentAction):
            observation = AgentObservation(
                step_index=step_index, action="stop",
                thought_tr=action.thought_tr, goal_tr=action.goal_tr,
                status=ExecutionStatus.INCONCLUSIVE, error_code=action.reason_code,
            )
            observations.append(observation)
            emit(AgentProgressEvent(step_index=step_index, stage="done"))
            return _finish(
                run_id, observations, published_tables, documents,
                status=ExecutionStatus.INCONCLUSIVE,
                answer_tr=explain_refusal(action.reason_code),
                error_code=action.reason_code,
            )

        assert isinstance(action, ToolAgentAction)
        outcome = execute_action(
            action, step_index=step_index, active=active, runtime=runtime,
            budget=budget, run_id=run_id,
        )
        active = outcome.active
        observations.append(outcome.observation)
        if outcome.published_table is not None:
            published_tables[outcome.published_table.artifact_id] = outcome.published_table
        if outcome.document is not None:
            documents.append(outcome.document)

        emit(
            AgentProgressEvent(
                step_index=step_index, stage="acting", action=action.action,
                thought_tr=action.thought_tr, goal_tr=action.goal_tr,
                status=outcome.observation.status, detail_tr=_detail_tr(outcome.observation),
            )
        )

        if not _register_outcome(budget, outcome.observation):
            return _finish_incomplete(
                run_id, observations, published_tables, documents,
                fallback_code="execution_failed",
            )
