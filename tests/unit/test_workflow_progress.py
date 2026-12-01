import pytest

from app.schemas.workflow import WORKFLOW_STEPS, StepStatus, WorkflowState
from app.services.workflow_progress import (
    STEP_WEIGHTS,
    build_steps,
    current_step,
    is_terminal,
    new_steps,
    overall_progress,
)


def test_weights_cover_every_step_and_sum_to_one():
    assert set(STEP_WEIGHTS) == set(WORKFLOW_STEPS)
    assert sum(STEP_WEIGHTS.values()) == pytest.approx(1.0)


def test_new_steps_are_all_pending():
    raw = new_steps()
    steps = build_steps(raw, run_fraction=0.5, audit_fraction=0.5)
    assert [s.step for s in steps] == list(WORKFLOW_STEPS)
    assert all(s.status is StepStatus.PENDING and s.progress == 0 for s in steps)
    assert overall_progress(WorkflowState.CREATED, steps) == 0


def test_running_steps_use_live_fractions():
    raw = new_steps()
    for s in ("planning", "primary_analysis", "generating_specifications"):
        raw[s]["status"] = "completed"
    raw["running_multiverse"]["status"] = "running"
    steps = build_steps(raw, run_fraction=0.5, audit_fraction=0.9)
    assert next(s for s in steps if s.step is WorkflowState.RUNNING_MULTIVERSE).progress == 0.5
    assert overall_progress(WorkflowState.RUNNING_MULTIVERSE, steps) == pytest.approx(0.25 + 0.40 * 0.5)
    raw["running_multiverse"]["status"] = "completed"
    raw["auditing"]["status"] = "running"
    steps = build_steps(raw, run_fraction=1, audit_fraction=0.4)
    assert overall_progress(WorkflowState.AUDITING, steps) == pytest.approx(0.65 + 0.25 * 0.4)


def test_skipped_counts_as_done_and_completed_is_one():
    raw = new_steps()
    raw["planning"]["status"] = "skipped"
    assert build_steps(raw, run_fraction=0, audit_fraction=0)[0].progress == 1.0
    assert overall_progress(WorkflowState.COMPLETED, build_steps(new_steps(), run_fraction=0, audit_fraction=0)) == 1.0


def test_fractions_are_clamped_and_timestamps_parsed():
    raw = new_steps()
    raw["running_multiverse"] = {"status": "running", "started_at": "2026-10-10T10:00:00+00:00"}
    step = next(s for s in build_steps(raw, run_fraction=7, audit_fraction=-1) if s.step is WorkflowState.RUNNING_MULTIVERSE)
    assert step.progress == 1.0 and step.started_at.year == 2026


def test_state_helpers():
    assert current_step(WorkflowState.AUDITING) is WorkflowState.AUDITING
    assert current_step(WorkflowState.COMPLETED) is None and current_step(WorkflowState.CREATED) is None
    assert is_terminal(WorkflowState.FAILED) and is_terminal(WorkflowState.CANCELLED) and not is_terminal(WorkflowState.AUDITING)


def test_step_counts_come_from_live_data_and_the_job_record():
    from app.services.workflow_progress import audit_counts

    raw = new_steps()
    raw["running_multiverse"]["status"] = "running"
    raw["auditing"].update(status="running", done=7, total=24)
    steps = build_steps(raw, run_fraction=0.4, audit_fraction=7 / 24, run_counts=(12, 30))
    by = {s.step: s for s in steps}
    assert (by[WorkflowState.RUNNING_MULTIVERSE].done, by[WorkflowState.RUNNING_MULTIVERSE].total) == (12, 30)
    assert (by[WorkflowState.AUDITING].done, by[WorkflowState.AUDITING].total) == (7, 24)
    assert by[WorkflowState.AUDITING].progress == pytest.approx(7 / 24, abs=1e-3)
    assert (by[WorkflowState.PLANNING].done, by[WorkflowState.PLANNING].total) == (None, None)
    assert audit_counts(raw) == (7, 24) and audit_counts(new_steps()) == (None, None)
