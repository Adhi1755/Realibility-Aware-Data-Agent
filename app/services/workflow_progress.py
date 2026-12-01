"""Progress / step bookkeeping for the workflow. Pure functions."""

from datetime import datetime
from typing import Any

from app.schemas.workflow import (
    TERMINAL_STATES,
    WORKFLOW_STEPS,
    StepInfo,
    StepStatus,
    WorkflowState,
)

# Share of the overall progress bar each step accounts for (sums to 1).
STEP_WEIGHTS = {
    WorkflowState.PLANNING: 0.10,
    WorkflowState.PRIMARY_ANALYSIS: 0.10,
    WorkflowState.GENERATING_SPECIFICATIONS: 0.05,
    WorkflowState.RUNNING_MULTIVERSE: 0.40,
    WorkflowState.AUDITING: 0.25,
    WorkflowState.CALCULATING_RELIABILITY: 0.10,
}
_DONE = (StepStatus.COMPLETED, StepStatus.SKIPPED)


def new_steps() -> dict[str, dict[str, Any]]:
    return {s.value: {"status": StepStatus.PENDING.value} for s in WORKFLOW_STEPS}


def _dt(value: Any) -> datetime | None:
    if isinstance(value, datetime) or value is None:
        return value
    return datetime.fromisoformat(value)


def audit_counts(raw: dict[str, Any]) -> tuple[int | None, int | None]:
    rec = raw.get(WorkflowState.AUDITING.value) or {}
    return rec.get("done"), rec.get("total")


def build_steps(
    raw: dict[str, Any],
    *,
    run_fraction: float,
    audit_fraction: float,
    run_counts: tuple[int, int] | None = None,
) -> list[StepInfo]:
    """Turn stored step records into StepInfo with a 0-1 progress each; live fractions come from the DB."""
    out = []
    for step in WORKFLOW_STEPS:
        rec = raw.get(step.value) or {}
        status = StepStatus(rec.get("status", StepStatus.PENDING.value))
        if status in _DONE:
            progress = 1.0
        elif status is StepStatus.RUNNING:
            progress = {
                WorkflowState.RUNNING_MULTIVERSE: run_fraction,
                WorkflowState.AUDITING: audit_fraction,
            }.get(step, 0.0)
        else:
            progress = 0.0
        done, total = rec.get("done"), rec.get("total")
        if step is WorkflowState.RUNNING_MULTIVERSE and run_counts and run_counts[1]:
            done, total = run_counts
        out.append(
            StepInfo(
                step=step, status=status, progress=round(min(1.0, max(0.0, progress)), 4),
                started_at=_dt(rec.get("started_at")), finished_at=_dt(rec.get("finished_at")),
                detail=rec.get("detail"), done=done, total=total,
            )  # fmt: skip
        )
    return out


def overall_progress(state: WorkflowState, steps: list[StepInfo]) -> float:
    if state is WorkflowState.COMPLETED:
        return 1.0
    return round(sum(STEP_WEIGHTS[s.step] * s.progress for s in steps), 4)


def current_step(state: WorkflowState) -> WorkflowState | None:
    return state if state in STEP_WEIGHTS else None


def is_terminal(state: WorkflowState) -> bool:
    return state in TERMINAL_STATES
