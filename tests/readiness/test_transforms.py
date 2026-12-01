"""Transformations produce the expected VALUES, never silently drop data, and keep the original recoverable."""

import numpy as np
import pandas as pd
import pytest

from app.core.exceptions import InvalidTransformError, TransformBlockedError
from app.readiness import transforms as T
from app.schemas.readiness import (
    ConvertBoolean, ConvertDatetime, ConvertNumeric, ConvertText, DropColumns, DropDuplicates, DropRowsMissing, Impute,
    NormalizeCategories, SetMissingMarkers, TreatOutliers,
)
from tests.readiness.helpers import ws_from_csv

CSV = (
    "id,sales,price,joined,active,city,score\n"
    "00125,1200,\"₹1,200\",2026-01-15,Yes,Bengaluru,10\n"
    "00126,1500,\"₹1,500\",2026-01-16,No,Bangalore,12\n"
    "00127,unknown,\"₹900\",2026-01-17,Yes,bangalore,11\n"
    "00128,1800,\"₹2,000\",2026-01-18,No, Bengaluru ,9\n"
    "00128,1800,\"₹2,000\",2026-01-18,No, Bengaluru ,9\n"
    "00130,2000,\"₹1,100\",2026-01-19,Yes,Chennai,500\n"
)


@pytest.fixture
def ws(tmp_path):
    return ws_from_csv(tmp_path, CSV)


def test_workspace_keeps_raw_text_exactly(ws):
    assert ws.raw["id"].tolist()[:2] == ["00125", "00126"]  # the typed frame lost the zeros
    assert ws.typed["id"].tolist()[:2] == [125, 126]
    assert ws.raw["sales"].tolist()[2] == "unknown"


def test_numeric_conversion_with_failures_is_blocked_until_approved(ws):
    prev = T.preview(ws, ConvertNumeric(column="sales"))
    assert not prev.can_apply and prev.failed == 1 and prev.converted == 5 and "unknown" in " ".join(r.original or "" for r in prev.sample)
    assert any("cannot" in b or "missing-marker" in b for b in prev.blocking)
    with pytest.raises(TransformBlockedError):
        T.apply(ws, ConvertNumeric(column="sales"))
    with pytest.raises(TransformBlockedError) as e:  # chosen policy but no approval
        T.apply(ws, ConvertNumeric(column="sales", failed_policy="to_missing"))
    assert "approval" in e.value.message
    out, report = T.apply(ws, ConvertNumeric(column="sales", failed_policy="to_missing", approved_failed_as_missing=True))
    s = out.typed["sales"]
    assert s.dtype == float and s.isna().sum() == 1 and s.tolist()[:2] == [1200.0, 1500.0] and s.iloc[3] == 1800.0
    assert report["converted"] == 5 and report["failed"] == 1 and report["new_missing"] == 1
    assert ws.typed["sales"].dtype == object  # the input workspace is untouched


def test_clean_numeric_conversion_becomes_integer_with_exact_values(tmp_path):
    w = ws_from_csv(tmp_path, "v\n1200\n1500\n900\n")
    # typed is already int; force a text conversion path through raw
    out, rep = T.apply(w, ConvertNumeric(column="v"))
    assert out.typed["v"].tolist() == [1200, 1500, 900] and str(out.typed["v"].dtype) == "int64" and rep["failed"] == 0


def test_currency_values_convert_and_unit_is_recorded(ws):
    out, rep = T.apply(ws, ConvertNumeric(column="price"))
    assert out.typed["price"].tolist() == [1200, 1500, 900, 2000, 2000, 1100]
    assert rep["details"]["unit"] == "₹" and any("₹" in w for w in rep["warnings"])


def test_percent_and_unit_handling_is_explicit(tmp_path):
    w = ws_from_csv(tmp_path, "r\n50%\n25%\n")
    out, rep = T.apply(w, ConvertNumeric(column="r"))
    assert out.typed["r"].tolist() == [50, 25] and any("50% becomes 50" in x for x in rep["warnings"])


def test_leading_zero_identifier_is_restored_as_text(ws):
    out, rep = T.apply(ws, ConvertText(column="id"))
    assert out.typed["id"].tolist()[:3] == ["00125", "00126", "00127"] and rep["new_type"] == "Text"
    assert any("leading zeros" in w for w in rep["warnings"])
    # converting that identifier to a number is allowed only as an explicit choice and warns about the loss
    prev = T.preview(ws, ConvertNumeric(column="id"))
    assert any("leading zeros" in w for w in prev.warnings)


def test_datetime_conversion_and_ambiguity_requires_explicit_format(tmp_path, ws):
    out, _ = T.apply(ws, ConvertDatetime(column="joined", format="%Y-%m-%d"))
    assert out.typed["joined"].iloc[0] == pd.Timestamp("2026-01-15") and str(out.typed["joined"].dtype).startswith("datetime64")
    amb = ws_from_csv(tmp_path, "d\n01/02/2026\n03/04/2026\n", "a.csv")
    o1, _ = T.apply(amb, ConvertDatetime(column="d", format="%d/%m/%Y"))
    o2, _ = T.apply(amb, ConvertDatetime(column="d", format="%m/%d/%Y"))
    assert o1.typed["d"].iloc[0] == pd.Timestamp("2026-02-01") and o2.typed["d"].iloc[0] == pd.Timestamp("2026-01-02")
    with pytest.raises(InvalidTransformError):
        T.preview(amb, ConvertDatetime(column="d", format="%x"))
    bad = ws_from_csv(tmp_path, "d\n2026-01-15\nnot a date\n", "b.csv")
    with pytest.raises(TransformBlockedError):
        T.apply(bad, ConvertDatetime(column="d", format="%Y-%m-%d"))


def test_boolean_mapping_is_applied_as_approved(ws):
    out, rep = T.apply(ws, ConvertBoolean(column="active", mapping={"yes": True, "no": False}))
    assert out.typed["active"].tolist() == [True, False, True, False, False, True] and rep["failed"] == 0
    inverted, _ = T.apply(ws, ConvertBoolean(column="active", mapping={"yes": False, "no": True}))
    assert inverted.typed["active"].tolist() == [False, True, False, True, True, False]
    with pytest.raises(InvalidTransformError):
        T.preview(ws, ConvertBoolean(column="active", mapping={"yes": True, "no": True}))
    with pytest.raises(TransformBlockedError):  # a value not covered by the mapping is a failure, not silently False
        T.apply(ws, ConvertBoolean(column="active", mapping={"yes": True, "maybe": False}))


def test_set_missing_markers_only_touches_chosen_strings(ws):
    out, rep = T.apply(ws, SetMissingMarkers(column="sales", markers=["unknown"]))
    assert out.typed["sales"].isna().sum() == 1 and rep["new_missing"] == 1
    with pytest.raises(TransformBlockedError):
        T.apply(ws, SetMissingMarkers(column="city", markers=["unknown"]))  # nothing to change


def test_category_normalisation_uses_the_exact_user_mapping(ws):
    spec = NormalizeCategories(column="city", mapping={"bangalore": "Bengaluru", "Bangalore": "Bengaluru", " Bengaluru ": "Bengaluru"})
    out, rep = T.apply(ws, spec)
    assert out.typed["city"].tolist() == ["Bengaluru"] * 5 + ["Chennai"] and rep["affected_values"] == 4
    assert ws.typed["city"].tolist()[2] == "bangalore"  # original recoverable


def test_duplicates_are_never_dropped_without_approval(ws):
    assert T.preview(ws, DropDuplicates()).affected_values == 1
    with pytest.raises(TransformBlockedError):
        T.apply(ws, DropDuplicates())
    out, rep = T.apply(ws, DropDuplicates(approved=True))
    assert len(out.typed) == 5 and len(out.raw) == 5 and rep["rows_before"] == 6 and rep["rows_after"] == 5
    assert out.raw["id"].tolist().count("00128") == 1  # raw and typed filtered together


def test_drop_rows_missing_and_drop_columns_need_approval(ws):
    with pytest.raises(TransformBlockedError):
        T.apply(ws, DropRowsMissing(columns=["sales"]))
    w2, _ = T.apply(ws, SetMissingMarkers(column="sales", markers=["unknown"]))
    out, _ = T.apply(w2, DropRowsMissing(columns=["sales"], approved=True))
    assert len(out.typed) == 5
    with pytest.raises(TransformBlockedError):
        T.apply(ws, DropColumns(columns=["score"]))
    out, _ = T.apply(ws, DropColumns(columns=["score"], approved=True))
    assert "score" not in out.typed.columns and "score" not in out.raw.columns
    with pytest.raises(TransformBlockedError):
        T.apply(ws, DropColumns(columns=list(ws.typed.columns), approved=True))


def test_impute_methods_compute_the_documented_values(ws):
    w, _ = T.apply(ws, ConvertNumeric(column="sales", failed_policy="to_missing", approved_failed_as_missing=True))
    mean, rep = T.apply(w, Impute(column="sales", method="mean"))
    assert mean.typed["sales"].iloc[2] == pytest.approx((1200 + 1500 + 1800 + 1800 + 2000) / 5) and rep["details"]["method"] == "mean"
    med, _ = T.apply(w, Impute(column="sales", method="median"))
    assert med.typed["sales"].iloc[2] == 1800.0
    const, _ = T.apply(w, Impute(column="sales", method="constant", value="0"))
    assert const.typed["sales"].iloc[2] == 0.0
    with pytest.raises(InvalidTransformError):
        T.preview(ws, Impute(column="city", method="mean"))
    with pytest.raises(TransformBlockedError):  # nothing missing
        T.apply(ws, Impute(column="score", method="mean"))


def test_outlier_treatment_requires_approval_and_is_exact(ws):
    prev = T.preview(ws, TreatOutliers(column="score", action="clip"))
    assert prev.affected_values == 1 and not prev.can_apply and prev.needs_approval
    out, rep = T.apply(ws, TreatOutliers(column="score", action="clip", approved=True))
    lo, hi = rep["details"]["lower"], rep["details"]["upper"]
    assert out.typed["score"].max() == pytest.approx(hi) and out.typed["score"].min() >= lo and rep["affected_values"] == 1
    dropped, _ = T.apply(ws, TreatOutliers(column="score", action="drop", approved=True))
    assert len(dropped.typed) == 5 and 500 not in dropped.typed["score"].tolist()
    z, _ = T.apply(ws, TreatOutliers(column="score", method="zscore", threshold=1.5, action="drop", approved=True))
    assert len(z.typed) < 6


def test_replay_is_deterministic_and_leaves_input_untouched(ws):
    specs = [ConvertNumeric(column="sales", failed_policy="to_missing", approved_failed_as_missing=True).model_dump(mode="json"),
             ConvertText(column="id").model_dump(mode="json"), DropDuplicates(approved=True).model_dump(mode="json")]
    a = T.replay(ws.copy(), specs)
    b = T.replay(ws.copy(), specs)
    pd.testing.assert_frame_equal(a.typed, b.typed)
    assert len(ws.typed) == 6 and ws.typed["id"].tolist()[0] == 125


def test_unknown_columns_and_malformed_specs_are_rejected(ws):
    with pytest.raises(InvalidTransformError):
        T.preview(ws, ConvertNumeric(column="nope"))
    with pytest.raises(Exception):
        T.parse_spec({"kind": "run_python", "code": "1"})
    with pytest.raises(Exception):
        T.parse_spec({"kind": "convert_numeric", "column": "x", "extra": 1})
