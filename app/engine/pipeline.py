"""End-to-end pure pipeline: plan → validate → execute → verify → narrate → check narration → record."""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from app.engine.executor import execute_plan
from app.engine.explain import select_explanation
from app.engine.plan import ENGINE_VERSION, QueryPlan
from app.engine.record import RECORD_VERSION, Check, EvidenceStatus
from app.engine.typing_ import infer_types
from app.engine.validator import validate_plan
from app.engine.verifier import verify_computation
from app.schemas.profile import ColumnType


def result_digest(result: dict[str, Any] | None) -> str:
    """Stable hash of a result (floats rounded to 9 significant decimals) used to compare reruns."""
    def norm(v: Any) -> Any:
        if isinstance(v, float):
            return round(v, 9)
        if isinstance(v, dict):
            return {k: norm(x) for k, x in sorted(v.items())}
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v

    return hashlib.sha256(json.dumps(norm(result), sort_keys=True, default=str).encode()).hexdigest()


def _status(checks: list[Check], excluded_bad: int, has_result: bool, association: bool, insufficient: bool) -> EvidenceStatus:
    if any(not c.passed for c in checks):
        return EvidenceStatus.VERIFICATION_FAILED
    if not has_result:
        return EvidenceStatus.INSUFFICIENT_EVIDENCE if insufficient else EvidenceStatus.VERIFICATION_FAILED
    if association:
        return EvidenceStatus.STATISTICAL_EVIDENCE
    return EvidenceStatus.VERIFIED_WITH_LIMITATIONS if excluded_bad else EvidenceStatus.VERIFIED


def environment() -> dict[str, str]:
    import numpy
    import pandas
    import scipy

    return {"engine": ENGINE_VERSION, "python": platform.python_version(), "pandas": pandas.__version__,
            "numpy": numpy.__version__, "scipy": scipy.__version__}


def run_pipeline(
    df: pd.DataFrame,
    plan: QueryPlan,
    *,
    dataset: dict[str, Any],
    question: str,
    interpreter: dict[str, Any],
    types: dict[str, ColumnType] | None = None,
    candidate_explanations: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Return a JSON-serialisable execution record. Never raises for bad plans or bad data: failures are recorded."""
    types = types or infer_types(df)
    base: dict[str, Any] = {
        "record_version": RECORD_VERSION, "engine_version": ENGINE_VERSION, "environment": environment(),
        "executed_at": datetime.now(timezone.utc).isoformat(), "question": question, "interpreter": interpreter,
        "dataset": dataset, "plan": plan.model_dump(mode="json"),
    }
    issues = validate_plan(plan, types)
    if issues:
        return {**base, "status": EvidenceStatus.UNSUPPORTED.value, "columns_used": [], "steps": [],
                "accounting": {"rows_total": len(df), "rows_after_filters": 0, "rows_used": 0, "excluded": {}},
                "method": None, "result": None, "limitations": [],
                "validation": {"status": EvidenceStatus.UNSUPPORTED.value, "checks": [], "plan_issues": [i.as_dict() for i in issues]},
                "explanation": {"text": "", "source": "none", "verified": False, "rejected": []}}

    comp = execute_plan(df, plan, types, fingerprint=dataset.get("fingerprint", ""))
    checks = verify_computation(df, plan, types, comp)
    acc = comp.accounting
    bad_rows = acc.excluded.get("missing_metric", 0) + acc.excluded.get("invalid_metric", 0) + acc.excluded.get("missing_group", 0) \
        + acc.excluded.get("missing_date", 0) + acc.excluded.get("missing_pair", 0)
    association = comp.result is not None and comp.result.kind == "association"
    status = _status(checks, bad_rows, comp.result is not None, association, comp.insufficient_reason is not None)

    explanation: dict[str, Any] = {"text": "", "source": "none", "verified": False, "rejected": []}
    if status in (EvidenceStatus.VERIFIED, EvidenceStatus.VERIFIED_WITH_LIMITATIONS, EvidenceStatus.STATISTICAL_EVIDENCE) and comp.result:
        text, source, rejected = select_explanation(candidate_explanations or [], plan, comp.result, acc.model_dump())
        explanation = {"text": text, "source": source, "verified": bool(text), "rejected": rejected}
        if not text:  # even the deterministic narration contradicts the result: refuse rather than present it
            status = EvidenceStatus.VERIFICATION_FAILED
            checks.append(Check(name="explanation_consistent_with_result", passed=False, detail="No explanation consistent with the computed result could be produced."))
    elif status is EvidenceStatus.INSUFFICIENT_EVIDENCE:
        explanation = {"text": f"There is not enough usable data to answer this: {comp.insufficient_reason}", "source": "deterministic", "verified": True, "rejected": []}
    if status in (EvidenceStatus.VERIFIED, EvidenceStatus.VERIFIED_WITH_LIMITATIONS, EvidenceStatus.STATISTICAL_EVIDENCE):
        checks.append(Check(name="explanation_consistent_with_result", passed=True, detail=f"Explanation ({explanation['source']}) contains only figures, names and directions found in the result."))

    return {
        **base, "status": status.value, "columns_used": comp.columns_used,
        "steps": [s.model_dump(mode="json") for s in comp.steps], "accounting": acc.model_dump(mode="json"),
        "method": comp.method.model_dump(mode="json"),
        "result": comp.result.model_dump(mode="json") if comp.result and status is not EvidenceStatus.VERIFICATION_FAILED else None,
        "result_digest": result_digest(comp.result.model_dump(mode="json")) if comp.result and status is not EvidenceStatus.VERIFICATION_FAILED else None,
        "limitations": comp.limitations,
        "validation": {"status": status.value, "checks": [c.model_dump(mode="json") for c in checks], "plan_issues": []},
        "explanation": explanation,
    }
