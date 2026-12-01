"""Readiness gate for the existing analysis workflow: block an analysis whose task cannot run safely on the working dataset."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.readiness.evaluate import evaluate
from app.readiness.profile import build_columns, dataset_issues
from app.readiness.transforms import replay
from app.readiness.workspace import load_workspace
from app.schemas.analysis import AnalysisPlan
from app.schemas.readiness import ReadinessSummary, TaskSpec


def task_from_plan(plan: AnalysisPlan) -> TaskSpec:
    if plan.analysis_type.value == "correlation":
        return TaskSpec(type="correlation", target=plan.target_variable, predictors=list(plan.predictor_variables[:1]))
    return TaskSpec(type="regression", target=plan.target_variable, predictors=list(plan.predictor_variables) + list(plan.covariates))


def evaluate_plan_readiness(path: Path, file_type: str, specs: list[dict[str, Any]] | None, plan: AnalysisPlan) -> ReadinessSummary:
    ws = load_workspace(path, file_type)
    specs = list(specs or [])
    if specs:
        ws = replay(ws, specs)
    columns = build_columns(ws, specs, {})
    return evaluate(ws, columns, dataset_issues(ws, columns), task_from_plan(plan))
