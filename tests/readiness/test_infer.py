"""Type inference and confidence rules: each documented example from the product spec."""

import numpy as np
import pandas as pd
import pytest

from app.schemas.readiness import Confidence, RecKind
from tests.readiness.helpers import col, rec


def test_numeric_strings_are_high_confidence_and_safe():
    r = rec("Sales", ["1200", "1500", "900", "1800"])
    assert r.kind is RecKind.CONVERT_NUMERIC and r.confidence is Confidence.HIGH and r.safe_to_bulk_apply
    assert (r.stats.total_non_missing, r.stats.convertible, r.stats.failed, r.stats.new_missing_if_applied) == (4, 4, 0, 0)


def test_mixed_numeric_and_unknown_needs_review_and_reports_what_would_change():
    c = col("Sales", ["1200", "1500", "unknown", "1800"])
    r = c.recommendation
    assert r.kind is RecKind.CONVERT_NUMERIC and r.confidence is Confidence.MEDIUM and not r.safe_to_bulk_apply
    assert (r.stats.convertible, r.stats.marker_values, r.stats.new_missing_if_applied) == (3, 1, 1)
    assert c.invalid_count == 1 and c.counts.marker == 1


def test_genuinely_invalid_text_is_counted_as_failed_not_silently_dropped():
    r = rec("Sales", ["1200", "1500", "12abc", "1800", "2000", "2100", "2200", "2300", "2400", "2500", "2600", "2700", "2800", "2900", "3000", "3100", "3200", "3300", "3400", "3500", "3600"])
    assert r.stats.failed == 1 and r.stats.failed_examples == ["12abc"] and r.confidence is Confidence.MEDIUM


def test_mostly_text_is_not_recommended_as_numeric():
    assert rec("Notes", ["a", "b", "c", "1", "d", "e"]) is None


def test_dates_iso_high_ambiguous_medium_with_choices():
    iso = rec("When", ["2026-01-15", "2026-01-16", "2026-01-17"])
    assert iso.kind is RecKind.CONVERT_DATETIME and iso.confidence is Confidence.HIGH and not iso.requires_choice
    amb = rec("When", ["01/02/2026", "03/04/2026"])
    assert amb.confidence is Confidence.MEDIUM and amb.requires_choice and set(amb.choices) == {"%d/%m/%Y", "%m/%d/%Y"} and not amb.safe_to_bulk_apply
    clear = rec("When", ["13/02/2026", "03/04/2026"])
    assert not clear.requires_choice and clear.params["format"] == "%d/%m/%Y"


def test_numeric_identifiers_stay_text_and_lost_zeros_are_restorable():
    assert rec("Customer_ID", ["00125", "00126", "00127"]) is None  # text: keep as is
    c = col("Customer_ID", ["00125", "00126", "00127"], typed=pd.Series([125, 126, 127]))
    assert c.semantic_type == "identifier"
    r = c.recommendation
    assert r.kind is RecKind.CONVERT_TEXT and r.confidence is Confidence.HIGH and r.safe_to_bulk_apply
    plain = col("Order_ID", ["101", "102", "103"], typed=pd.Series([101, 102, 103]))
    assert plain.semantic_type == "identifier" and plain.recommendation.confidence is Confidence.MEDIUM and not plain.recommendation.safe_to_bulk_apply


def test_currency_and_thousands_are_medium_with_unit_warning():
    r = rec("Price", ["₹1,200", "₹1,500", "₹900"])
    assert r.kind is RecKind.CONVERT_NUMERIC and r.confidence is Confidence.MEDIUM and any("₹" in w for w in r.warnings)
    assert "currency prefix" in " ".join(r.reasons)


def test_arbitrary_characters_are_not_stripped():
    assert rec("Code", ["A1200", "B1500", "C900"]) is None


def test_boolean_rules():
    t = rec("Active", ["true", "false", "TRUE", "False"])
    assert t.kind is RecKind.CONVERT_BOOLEAN and t.confidence is Confidence.HIGH and t.params["mapping"] == {"true": True, "false": False}
    y = rec("Subscribed", ["Yes", "No", "Yes", "No"])
    assert y.confidence is Confidence.MEDIUM and y.params["mapping"] == {"yes": True, "no": False} and not y.safe_to_bulk_apply
    qty = rec("Qty", ["1", "0", "1", "0"])  # 0/1 without a boolean-like name is NOT assumed boolean
    assert qty.kind is RecKind.CONVERT_NUMERIC
    flag = rec("is_active", ["1", "0", "1", "0"])
    assert flag is not None and flag.kind is RecKind.CONVERT_BOOLEAN and flag.confidence is Confidence.MEDIUM


def test_categorical_numbers_are_flagged_as_possibly_ordinal_not_converted():
    c = col("Satisfaction_Rating", ["1", "2", "3", "2", "1", "3"], typed=pd.Series([1, 2, 3, 2, 1, 3]))
    assert c.semantic_type == "rating_or_ordinal" and c.recommendation is None
    assert any(i.code == "possible_ordinal" for i in c.issues)


def test_text_ordinal_candidate_drops_to_medium_confidence():
    r = rec("Satisfaction_Rating", ["1", "2", "3", "2", "1", "3"])
    assert r.confidence is Confidence.MEDIUM and any("ordinal" in x for x in r.reasons)


def test_huge_integers_warn_about_precision():
    r = rec("Big", ["9007199254740993", "9007199254740995"])
    assert r.confidence is Confidence.MEDIUM and any("2^53" in w for w in r.warnings)


def test_missing_values_distinguish_null_empty_whitespace_and_markers():
    c = col("x", ["1", None, "", "   ", "NA", "unknown", "7"])
    assert (c.counts.null, c.counts.empty, c.counts.whitespace, c.counts.marker, c.counts.value) == (1, 1, 1, 2, 2)
    assert c.missing_count == 3 and c.missing_pct == pytest.approx(3 / 7 * 100, abs=0.01)


def test_markers_in_categorical_column_are_offered_not_applied():
    c = col("Segment", ["Gold", "Silver", "unknown", "Gold", "N/A", "Silver"])
    r = c.recommendation
    assert r.kind is RecKind.SET_MISSING_MARKERS and r.confidence is Confidence.LOW and set(r.params["markers"]) == {"unknown", "n/a"}
    assert c.counts.marker == 2 and c.missing_count == 0  # not counted as missing until the user decides


def test_inconsistent_categories_get_mapping_but_similarity_alone_is_low_confidence():
    c = col("City", ["Bengaluru", "Bangalore", "bangalore", " Bengaluru ", "Chennai", "Chennai"])
    r = c.recommendation
    assert r.kind is RecKind.NORMALIZE_CATEGORIES and r.confidence is Confidence.MEDIUM
    assert " Bengaluru " in r.params["mapping"] and r.params["mapping"][" Bengaluru "] == "Bengaluru"
    only_similar = col("City", ["Bengaluru", "Bangalore", "Chennai", "Chennai"]).recommendation
    assert only_similar is None or only_similar.confidence is Confidence.LOW


def test_constant_and_empty_columns_and_infinite_values():
    c = col("Flag", ["x", "x", "x", "x"])
    assert any(i.code == "constant_column" for i in c.issues)
    e = col("Nothing", [None, "", "  "])
    assert e.semantic_type == "empty" and any(i.code == "empty_column" for i in e.issues)
    inf = col("v", ["1", "2"], typed=pd.Series([1.0, np.inf]))
    assert any(i.code == "infinite_values" and i.certainty == "confirmed" for i in inf.issues)


def test_numeric_stats_and_outlier_count_on_inferred_numbers():
    c = col("v", ["1", "2", "3", "4", "5", "6", "7", "8", "9", "1000"])
    assert c.stats["max"] == 1000 and c.stats["iqr_outliers"] == 1 and c.stats["median"] == 5.5


def test_status_reflects_user_decisions():
    from app.readiness.infer import analyze_column

    raw = pd.Series(["1", "2", "3"], dtype=object)
    assert analyze_column("v", 0, raw, raw, 3, decision="ignored").status == "ignored"
    assert analyze_column("v", 0, raw, raw, 3, decision="kept_original").status == "kept_original"
    assert analyze_column("v", 0, raw, raw, 3).status == "needs_action"
