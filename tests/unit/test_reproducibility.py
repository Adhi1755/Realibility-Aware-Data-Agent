from uuid import uuid4

from app.core.config import Settings
from app.schemas.analysis import AnalysisPlan
from app.services.reproducibility import (
    compare_reports,
    environment_info,
    library_versions,
    settings_snapshot,
    sha256_file,
    sha256_json,
    specification_set_hash,
)
from tests.fakes import plan_dict
from tests.unit.test_report_builder import AID, _build, _stable
from tests.helpers import make_record

PLAN_HASH = sha256_json(AnalysisPlan.model_validate(plan_dict()).model_dump(mode="json"))


def _report(records=None, dataset_hash="abc", plan_hash=PLAN_HASH, specs=None):
    r = _build(records or _stable())
    r.reproducibility.update(
        dataset={"sha256": dataset_hash}, plan_sha256=plan_hash,
        specification_set_sha256=specs or specification_set_hash(x.spec.spec_hash for x in (records or _stable())),
        environment={"libraries": {"pandas": "2"}},
    )  # fmt: skip
    return r


def test_identical_reports_are_reproduced():
    # records get fresh run_ids each call but identical choices -> must still match by specification
    a, b = _report(_stable()), _report(_stable())
    cmp = compare_reports(a, b)
    assert cmp["reproduced"] and cmp["max_abs_effect_difference"] == 0 and cmp["reliability_score_difference"] == 0
    assert cmp["same_dataset"] and cmp["same_plan"] and cmp["same_specification_set"]


def test_changed_effects_dataset_or_plan_break_reproduction():
    base = _report(_stable())
    shifted = _report([make_record(i, effect=2.5 + 0.01 * i, baseline=(i == 0)) for i in range(10)])
    cmp = compare_reports(base, shifted)
    assert not cmp["reproduced"] and cmp["max_abs_effect_difference"] > 0.4
    assert not compare_reports(base, _report(dataset_hash="other"))["reproduced"]
    assert not compare_reports(base, _report(plan_hash="other"))["same_plan"]


def test_hashes_are_deterministic_and_order_insensitive():
    assert specification_set_hash(["b", "a"]) == specification_set_hash(["a", "b"])
    assert sha256_json({"a": 1, "b": 2}) == sha256_json({"b": 2, "a": 1})
    assert sha256_json({"a": 1}) != sha256_json({"a": 2})


def test_sha256_file(tmp_path):
    p = tmp_path / "f.bin"
    p.write_bytes(b"hello")
    assert sha256_file(p) == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    assert sha256_file(tmp_path / "missing") is None


def test_environment_and_settings_snapshot_have_no_secrets():
    libs = library_versions()
    assert {"pandas", "numpy", "scipy", "statsmodels", "fastapi"} <= set(libs) and libs["pandas"] != "unknown"
    env = environment_info(Settings(_env_file=None))
    assert env["python"] and env["app_version"]
    snap = settings_snapshot(Settings(_env_file=None, gemini_api_key="gm-secret", anthropic_api_key="sk-secret", database_url="postgresql://u:pw@h/db"))
    assert "sk-secret" not in str(snap) and "gm-secret" not in str(snap) and "pw@" not in str(snap)
    assert snap["llm_provider"] == "gemini" and snap["planner_model"] == "gemini-3.5-flash-lite"
    assert snap["reliability_weights"]["conclusion"] == 0.30
