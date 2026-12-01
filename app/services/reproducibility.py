"""Reproducibility metadata and rerun comparison. Pure helpers (the file hash is the only I/O)."""

import hashlib
import platform
from collections.abc import Iterable, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.schemas.report import FinalReport

_LIBRARIES = ("fastapi", "pydantic", "sqlalchemy", "pandas", "numpy", "scipy", "statsmodels", "openpyxl", "anthropic")
METRIC_TOLERANCE = 1e-9


def library_versions() -> dict[str, str]:
    out = {}
    for name in _LIBRARIES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "unknown"
    return out


def environment_info(settings: Settings) -> dict[str, Any]:
    return {
        "app_version": settings.app_version,
        "python": platform.python_version(),
        "platform": platform.platform(terse=True),
        "libraries": library_versions(),
    }


def sha256_file(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    import json

    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def specification_set_hash(spec_hashes: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(spec_hashes)).encode()).hexdigest()


def settings_snapshot(settings: Settings) -> dict[str, Any]:
    """Server settings that influence results (never secrets)."""
    return {
        "multiverse_max_runs": settings.multiverse_max_runs,
        "multiverse_min_runs": settings.multiverse_min_runs,
        "multiverse_run_timeout_seconds": settings.multiverse_run_timeout_seconds,
        "llm_provider": settings.llm_provider,
        "planner_model": settings.planner_model,
        "auditor_model": settings.auditor_model,
        "reliability_weights": {
            "conclusion": settings.reliability_weight_conclusion,
            "significance": settings.reliability_weight_significance,
            "effect": settings.reliability_weight_effect,
            "audit": settings.reliability_weight_audit,
            "quality": settings.reliability_weight_quality,
            "effect_dispersion_cap": settings.reliability_effect_dispersion_cap,
        },
    }


def _curve_key(point) -> tuple:
    c = point.choices
    return (c.model, tuple(c.covariates), c.outlier_strategy, c.standard_error)


def compare_reports(previous: FinalReport, current: FinalReport) -> dict[str, Any]:
    """How well did a rerun reproduce the previous report? Deterministic fields must match exactly."""
    prev = {_curve_key(p): p for p in previous.specification_curve.points}
    cur = {_curve_key(p): p for p in current.specification_curve.points}
    shared = prev.keys() & cur.keys()
    diffs = [abs(prev[k].effect - cur[k].effect) for k in shared]
    max_diff = max(diffs) if diffs else None

    same_dataset = previous.reproducibility.get("dataset", {}).get("sha256") == current.reproducibility.get("dataset", {}).get("sha256")
    same_plan = previous.reproducibility.get("plan_sha256") == current.reproducibility.get("plan_sha256")
    same_specs = previous.reproducibility.get("specification_set_sha256") == current.reproducibility.get("specification_set_sha256")
    primary_diff = None
    if previous.primary_result and current.primary_result:
        primary_diff = abs(previous.primary_result.effect_estimate - current.primary_result.effect_estimate)
    reproduced = (
        same_dataset and same_plan and same_specs
        and prev.keys() == cur.keys()
        and (max_diff is not None and max_diff <= METRIC_TOLERANCE)
        and (primary_diff is None or primary_diff <= METRIC_TOLERANCE)
        and previous.headline.dominant_conclusion == current.headline.dominant_conclusion
    )  # fmt: skip
    return {
        "previous_job_id": str(previous.job_id) if previous.job_id else None,
        "same_dataset": same_dataset,
        "same_plan": same_plan,
        "same_specification_set": same_specs,
        "matched_specifications": len(shared),
        "unmatched_specifications": len(prev.keys() ^ cur.keys()),
        "max_abs_effect_difference": max_diff,
        "primary_effect_difference": primary_diff,
        "same_dominant_conclusion": previous.headline.dominant_conclusion == current.headline.dominant_conclusion,
        "previous_reliability_score": previous.headline.reliability_score,
        "current_reliability_score": current.headline.reliability_score,
        "reliability_score_difference": round(current.headline.reliability_score - previous.headline.reliability_score, 4),
        "library_versions_changed": previous.reproducibility.get("environment", {}).get("libraries")
        != current.reproducibility.get("environment", {}).get("libraries"),
        "reproduced": reproduced,
    }


