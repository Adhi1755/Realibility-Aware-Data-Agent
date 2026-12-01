"""Per-column analysis: counts, value-based type, semantic type, explicit-rule confidence, recommendations.

Confidence rules (each testable; see tests/readiness/test_infer.py):

numeric conversion of text
  HIGH    every non-missing value parses in the *plain* format, no missing-marker strings, no precision risk, not an
          identifier, not an ordinal-rating candidate.
  MEDIUM  every value parses but needs interpretation (thousands separators, currency, percent), OR missing-marker
          strings are present, OR the column may be an ordinal rating, OR integers exceed 2^53, OR >=95% parse and
          the rest must be handled by the user.
  LOW     50% <= parse ratio < 95%.   (< 50%: no numeric recommendation)
boolean conversion
  HIGH    the two values are true/false (case-insensitive).   MEDIUM  yes/no, y/n, t/f, on/off, or 1/0 with a boolean-like name.
datetime conversion
  HIGH    exactly one supported format parses every value.   MEDIUM  every value parses but formats are ambiguous (user must choose)
          or >=90% parse.   LOW  50% <= parse ratio < 90%.
identifiers
  numeric-looking identifiers are never converted to numbers; leading zeros that were lost are restored (HIGH, lossless).
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Any

import numpy as np
import pandas as pd

from app.readiness.cells import AMBIGUOUS_MARKERS, classify, stripped_values
from app.readiness.parsing import (
    DATE_FORMAT_LABELS,
    MAX_SAFE_INT,
    MAX_YEAR,
    MIN_YEAR,
    boolean_pair,
    detect_dates,
    parse_dates,
    parse_numbers,
)
from app.schemas.readiness import CellCounts, ColumnReadiness, Confidence, ConversionStats, Issue, RecKind, Recommendation

ID_TOKENS = {"id", "ids", "uuid", "guid", "key", "code", "zip", "zipcode", "postal", "pincode", "pin", "phone", "mobile", "ssn", "account", "acct", "sku", "isbn", "passport"}
ORDINAL_TOKENS = {"rating", "ratings", "score", "rank", "level", "grade", "satisfaction", "stars", "stage", "priority"}
BOOL_NAME_TOKENS = {"is", "has", "flag", "active", "enabled", "disabled", "paid", "churned", "churn", "passed", "verified", "valid", "approved"}
EXAMPLES = 5
NEAR_CONSTANT = 0.99
HIGH_CARDINALITY_MIN = 50


def name_tokens(name: str) -> set[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return {t for t in re.split(r"[^a-z0-9]+", spaced.lower()) if t}


def friendly_dtype(dtype: Any) -> str:
    if pd.api.types.is_bool_dtype(dtype):
        return "Yes / No"
    if pd.api.types.is_integer_dtype(dtype):
        return "Whole number"
    if pd.api.types.is_float_dtype(dtype):
        return "Decimal number"
    if pd.api.types.is_datetime64_any_dtype(dtype):
        return "Date / time"
    return "Text"


def _trunc(v: object, n: int = 40) -> str:
    s = str(v)
    return s if len(s) <= n else s[: n - 1] + "…"


def _iqr_outliers(x: pd.Series, k: float = 1.5) -> int:
    if len(x) < 4:
        return 0
    q1, q3 = x.quantile(0.25), x.quantile(0.75)
    iqr = q3 - q1
    return int(((x < q1 - k * iqr) | (x > q3 + k * iqr)).sum())


def numeric_stats(x: pd.Series) -> dict[str, Any]:
    x = x.replace([np.inf, -np.inf], np.nan).dropna()
    if x.empty:
        return {}
    return {
        "min": float(x.min()), "max": float(x.max()), "mean": float(x.mean()), "median": float(x.median()),
        "std": float(x.std(ddof=1)) if len(x) > 1 else None, "iqr_outliers": _iqr_outliers(x),
    }


def category_groups(vals: pd.Series) -> tuple[dict[str, str], list[list[str]], list[str]]:
    """(case/whitespace mapping variant->canonical, similar-spelling groups, notes). Never merges automatically."""
    counts = vals.value_counts()
    keyed: dict[str, list[str]] = {}
    for v in counts.index:
        keyed.setdefault(re.sub(r"\s+", " ", v.strip()).lower(), []).append(v)
    mapping: dict[str, str] = {}
    for variants in keyed.values():
        if len(variants) > 1:
            canonical = re.sub(r"\s+", " ", max(variants, key=lambda x: (counts[x], x == x.strip())).strip())
            for v in variants:
                if v != canonical:
                    mapping[v] = canonical
    similar: list[list[str]] = []
    keys = list(keyed)
    if len(keys) <= 300:
        seen: set[str] = set()
        for i, a in enumerate(keys):
            if a in seen:
                continue
            grp = [a]
            for b in keys[i + 1:]:
                if b not in seen and abs(len(a) - len(b)) <= 3 and SequenceMatcher(None, a, b).ratio() >= 0.85:
                    grp.append(b)
            if len(grp) > 1:
                seen.update(grp)
                similar.append([max(keyed[k], key=lambda x: counts[x]) for k in grp])
    return mapping, similar, []


def analyze_column(name: str, position: int, raw: pd.Series, typed: pd.Series, n_rows: int, *, resolved: bool = False, decision: str | None = None) -> ColumnReadiness:
    masks = classify(raw)
    c = masks.counts()
    vals = stripped_values(raw, masks)
    n_vals = len(vals)
    missing = int(typed.isna().sum()) if resolved else int(masks.missing.sum())  # corrected columns: what the working data really holds
    distinct = int(typed.nunique(dropna=True)) if resolved else int(vals.nunique())
    unique_pct = round(100.0 * distinct / max(1, n_rows - missing if resolved else n_vals), 2) if (n_vals or resolved) else 0.0
    toks = name_tokens(name)
    issues: list[Issue] = []
    dtype = typed.dtype
    typed_numeric = pd.api.types.is_numeric_dtype(dtype) and not pd.api.types.is_bool_dtype(dtype)
    typed_text = not (typed_numeric or pd.api.types.is_bool_dtype(dtype) or pd.api.types.is_datetime64_any_dtype(dtype))

    inferred, semantic, reasons = "text", "text", []
    stats: dict[str, Any] = {}
    rec: Recommendation | None = None
    invalid = 0
    samples = [_trunc(v) for v in vals.drop_duplicates().head(EXAMPLES)]

    if n_vals == 0 and c["marker"] == 0:
        inferred, semantic = "empty", "empty"
        if n_rows:
            issues.append(Issue(code="empty_column", severity="warning", certainty="confirmed", column=name, message=f"'{name}' has no values.", action="Consider dropping the column."))
    else:
        if resolved:  # the user already converted this column: describe the typed result, recommend nothing
            inferred, semantic, stats, reasons = _describe_typed(typed, toks)
        else:
            inferred, semantic, reasons, stats, rec, invalid = _infer_text(name, raw, vals, masks, typed, toks, n_vals, issues)

    # constants / near constants / cardinality (on real values)
    if n_vals > 1 and distinct == 1:
        issues.append(Issue(code="constant_column", severity="warning", certainty="confirmed", column=name, message=f"'{name}' has a single value; it carries no information for modelling.", action="Consider dropping it."))
    elif n_vals >= 20 and distinct > 1:
        top_share = vals.value_counts().iloc[0] / n_vals
        if top_share >= NEAR_CONSTANT:
            issues.append(Issue(code="near_constant_column", severity="info", certainty="possible", column=name, message=f"{top_share:.1%} of '{name}' is one value.", action="Check whether the column is useful."))
    if semantic in ("category", "text") and distinct >= HIGH_CARDINALITY_MIN and unique_pct > 50:
        issues.append(Issue(code="high_cardinality", severity="info", certainty="possible", column=name, message=f"'{name}' has {distinct} distinct values; it is unlikely to work as a category.", action=None))
    if c["whitespace"] or c["empty"]:
        issues.append(Issue(code="blank_values", severity="info", certainty="confirmed", column=name, message=f"{c['empty'] + c['whitespace']} blank value(s) (empty or spaces only) are counted as missing."))
    if typed_numeric and pd.api.types.is_float_dtype(dtype) and int(np.isinf(typed.to_numpy(dtype=float, na_value=np.nan)).sum()):
        issues.append(Issue(code="infinite_values", severity="error", certainty="confirmed", column=name, message=f"'{name}' contains infinite values.", action="Replace them with missing values or remove the rows."))

    status = "converted" if resolved else "ok"
    if rec is not None and not resolved:
        status = "needs_action"
    if decision == "ignored" and rec is not None:
        status = "ignored"
    if decision == "kept_original" and rec is not None:
        status = "kept_original"

    return ColumnReadiness(
        name=name, position=position, storage_type=str(dtype), current_label=friendly_dtype(dtype), inferred_type=inferred, semantic_type=semantic,
        semantic_reasons=reasons, counts=CellCounts(**c), non_null_count=n_rows - int(masks.null.sum()), missing_count=missing,
        missing_pct=round(100.0 * missing / n_rows, 2) if n_rows else 0.0, distinct_count=distinct, unique_pct=unique_pct, samples=samples,
        invalid_count=invalid, stats=stats, issues=issues, recommendation=rec, status=status,
    )


def _describe_typed(typed: pd.Series, toks: set[str]) -> tuple[str, str, dict[str, Any], list[str]]:
    dtype = typed.dtype
    reasons = ["Converted by an approved transformation."]
    if pd.api.types.is_bool_dtype(dtype) or (typed.dtype == object and typed.dropna().map(lambda v: isinstance(v, bool)).all() and typed.notna().any()):
        return "boolean", "boolean", {"true": int((typed == True).sum()), "false": int((typed == False).sum())}, reasons  # noqa: E712
    if pd.api.types.is_datetime64_any_dtype(dtype):
        d = typed.dropna()
        return "datetime", "datetime", ({"min": d.min().isoformat(), "max": d.max().isoformat()} if len(d) else {}), reasons
    if pd.api.types.is_numeric_dtype(dtype):
        inferred = "integer" if pd.api.types.is_integer_dtype(dtype) else "decimal"
        return inferred, "measurement", numeric_stats(typed), reasons
    top = typed.dropna().astype(str).value_counts().head(5)
    return "text", "category", {"top_values": [{"value": _trunc(k), "count": int(v)} for k, v in top.items()]}, reasons


def _infer_text(name, raw, vals, masks, typed, toks, n_vals, issues):
    """Value-based inference + recommendation for a column that has not been converted."""
    c = masks.counts()
    marker_vals = raw[masks.marker].astype(str).str.strip().str.lower()
    marker_counts = Counter(marker_vals)
    typed_numeric = pd.api.types.is_numeric_dtype(typed.dtype) and not pd.api.types.is_bool_dtype(typed.dtype)
    typed_dt = pd.api.types.is_datetime64_any_dtype(typed.dtype)
    typed_text = not (typed_numeric or typed_dt or pd.api.types.is_bool_dtype(typed.dtype))
    id_name = bool(toks & ID_TOKENS)
    inferred, semantic, reasons, stats, rec, invalid = "text", "text", [], {}, None, 0

    # ---- boolean
    pair = boolean_pair(vals, hint=bool(toks & BOOL_NAME_TOKENS)) if n_vals else None
    # ---- numbers / dates (only meaningful when something is left to parse)
    num = parse_numbers(vals) if n_vals else None
    ratio = (num.n_parsed / n_vals) if (num is not None and n_vals) else 0.0

    if typed_dt:
        inferred, semantic = "datetime", "datetime"
        d = typed.dropna()
        stats = {"min": d.min().isoformat(), "max": d.max().isoformat()} if len(d) else {}
        reasons = ["Stored as a date/time already."]
        return inferred, semantic, reasons, stats, None, 0

    if pair is not None:
        t, f = pair
        inferred, semantic = "boolean", "boolean"
        conf = Confidence.HIGH if (t, f) == ("true", "false") else Confidence.MEDIUM
        mapping = {t: True, f: False}
        reasons = [f"Only two distinct values, '{t}' and '{f}' (case-insensitive)."]
        if conf is Confidence.MEDIUM:
            reasons.append("This token pair is conventional but not unambiguous; confirm the mapping." if (t, f) != ("1", "0") else "Column name suggests a yes/no flag; 0/1 is not assumed Boolean by default.")
        stats = {"true": int(vals.str.lower().eq(t).sum()), "false": int(vals.str.lower().eq(f).sum())}
        cs = ConversionStats(total_non_missing=n_vals, convertible=n_vals, marker_values=c["marker"], new_missing_if_applied=c["marker"], formats={f"{t}/{f}": n_vals})
        if not (typed.dtype == bool):
            rec = Recommendation(
                kind=RecKind.CONVERT_BOOLEAN, target_label="Yes / No", confidence=conf, reasons=reasons, stats=cs, params={"mapping": mapping},
                safe_to_bulk_apply=conf is Confidence.HIGH and c["marker"] == 0,
                spec={"kind": "convert_boolean", "column": name, "mapping": mapping, "failed_policy": "abort"},
            )
        return inferred, semantic, reasons, stats, rec, 0

    # ---- dates (text columns only)
    if typed_text and n_vals:
        det = detect_dates(vals)
        if det is not None:
            fmt = det.best_format
            parsed = parse_dates(vals, fmt)
            ok = int(parsed.notna().sum())
            failed = n_vals - ok
            ratio_d = ok / n_vals
            if ratio_d >= 0.5:
                inferred, semantic = "datetime", "datetime"
                bad_rng = int(((parsed.dt.year < MIN_YEAR) | (parsed.dt.year > MAX_YEAR)).sum())
                if det.ambiguous:
                    conf = Confidence.MEDIUM
                    reasons = [f"All values parse, but they are consistent with more than one format ({', '.join(DATE_FORMAT_LABELS[f] for f in det.formats)}); the intended one cannot be inferred."]
                elif failed == 0 and c["marker"] == 0:
                    conf, reasons = Confidence.HIGH, [f"Every value matches {DATE_FORMAT_LABELS[fmt]} and only that supported format."]
                elif ratio_d >= 0.9:
                    conf, reasons = Confidence.MEDIUM, [f"{ok:,} of {n_vals:,} values match {DATE_FORMAT_LABELS[fmt]}; the rest need handling."]
                else:
                    conf, reasons = Confidence.LOW, [f"Only {ratio_d:.0%} of values match {DATE_FORMAT_LABELS[fmt]}."]
                warns = []
                if bad_rng:
                    warns.append(f"{bad_rng} date(s) fall outside {MIN_YEAR}–{MAX_YEAR}.")
                    issues.append(Issue(code="date_out_of_range", severity="warning", certainty="possible", column=name, message=f"{bad_rng} date(s) outside {MIN_YEAR}–{MAX_YEAR}."))
                p_ok = parsed.dropna()
                stats = {"format": DATE_FORMAT_LABELS[fmt], "min": p_ok.min().isoformat() if len(p_ok) else None, "max": p_ok.max().isoformat() if len(p_ok) else None, "out_of_range": bad_rng}
                bad_vals = vals[parsed.isna()]
                cs = ConversionStats(total_non_missing=n_vals, convertible=ok, failed=failed, marker_values=c["marker"], new_missing_if_applied=failed + c["marker"],
                                     failed_examples=[_trunc(v) for v in bad_vals.drop_duplicates().head(EXAMPLES)], formats={DATE_FORMAT_LABELS[fmt]: ok})
                invalid = failed
                rec = Recommendation(
                    kind=RecKind.CONVERT_DATETIME, target_label="Date / time", confidence=conf, reasons=reasons, warnings=warns, stats=cs,
                    params={"format": fmt, "format_label": DATE_FORMAT_LABELS[fmt]}, requires_choice=det.ambiguous, choices=list(det.formats),
                    safe_to_bulk_apply=conf is Confidence.HIGH and failed == 0 and c["marker"] == 0 and not bad_rng,
                    spec={"kind": "convert_datetime", "column": name, "format": fmt, "failed_policy": "abort"},
                )
                if det.ambiguous:
                    issues.append(Issue(code="ambiguous_date_format", severity="warning", certainty="confirmed", column=name, message="Dates like 01/02/2026 could be day/month or month/day. Choose the intended format.", action="Pick a format before converting."))
                return inferred, semantic, reasons, stats, rec, invalid

    # ---- numbers
    if num is not None and ratio >= 0.5 and (typed_text or id_name or num.leading_zero):
        formats = Counter(num.formats[num.parsed.notna()])
        integer_like = bool(((num.parsed.dropna() % 1) == 0).all()) and not any(("." in v) for v in vals[num.parsed.notna()].head(2000))
        failed = int(num.failed.sum())
        parsed_vals = num.parsed.dropna()
        id_like = id_name or num.leading_zero > 0 and integer_like
        inferred = "integer" if integer_like else "decimal"
        failed_vals = vals[num.failed]
        cs = ConversionStats(total_non_missing=n_vals, convertible=num.n_parsed, failed=failed, marker_values=c["marker"], new_missing_if_applied=failed + c["marker"],
                             failed_examples=[_trunc(v) for v in failed_vals.drop_duplicates().head(EXAMPLES)], formats=dict(formats))
        invalid = failed + c["marker"]
        if id_like and (num.leading_zero or id_name):
            semantic = "identifier"
            reasons = ["Column name and/or leading zeros indicate an identifier, not a quantity."] + (
                [f"{num.leading_zero} value(s) have leading zeros that numeric conversion would erase."] if num.leading_zero else [])
            issues.append(Issue(code="identifier_column", severity="info", certainty="possible", column=name, message=f"'{name}' looks like an identifier; keep it as text and avoid using it as a numeric feature."))
            if typed_numeric:  # the parser stored the identifier as a number: offer to restore the original text
                conf = Confidence.HIGH if num.leading_zero else Confidence.MEDIUM
                rec = Recommendation(kind=RecKind.CONVERT_TEXT, target_label="Text (identifier)", confidence=conf, reasons=reasons + ["Restoring the original text is lossless."],
                                     stats=ConversionStats(total_non_missing=n_vals, convertible=n_vals, formats={"text": n_vals}), safe_to_bulk_apply=bool(num.leading_zero),
                                     spec={"kind": "convert_text", "column": name})
                return inferred, semantic, reasons, stats, rec, 0
            return inferred, semantic, reasons, stats, None, invalid
        if failed == 0 or ratio >= 0.5:
            plain_only = set(formats) <= {"plain"}
            ordinal = bool(toks & ORDINAL_TOKENS) and integer_like and distinct_small(vals)
            semantic = "rating_or_ordinal" if ordinal else "measurement"
            warns: list[str] = []
            conf = Confidence.HIGH
            rs: list[str] = []
            if failed == 0 and c["marker"] == 0:
                rs.append(f"All {n_vals:,} non-missing values parse as numbers.")
            else:
                rs.append(f"{num.n_parsed:,} of {n_vals:,} values parse as numbers ({ratio:.1%}).")
            if not plain_only:
                conf = Confidence.MEDIUM
                rs.append("Values include " + ", ".join(sorted(k.replace("_", " ") for k in formats if k != "plain")) + " formatting that must be interpreted.")
                if num.currency_symbols:
                    warns.append("Currency symbol(s) " + " ".join(sorted(num.currency_symbols)) + " will not be kept in the numbers; the unit is recorded in the transformation history.")
                if num.has_percent:
                    warns.append("'%' values are converted without dividing by 100 (50% → 50).")
            if c["marker"] or failed:
                conf = Confidence.MEDIUM if (failed == 0 or ratio >= 0.95) else Confidence.LOW
                if c["marker"]:
                    rs.append("Marker strings present: " + ", ".join(f"'{k}' ×{v}" for k, v in marker_counts.most_common(4)) + " (they could be genuine labels).")
            if ordinal:
                conf = min_conf(conf, Confidence.MEDIUM)
                rs.append("Name and values suggest an ordinal rating; confirm it should be treated as a measurement.")
            if len(parsed_vals) and float(parsed_vals.abs().max()) > MAX_SAFE_INT:
                conf = min_conf(conf, Confidence.MEDIUM)
                warns.append("Values exceed 2^53; floating-point conversion would lose precision.")
            reasons = rs
            stats = numeric_stats(parsed_vals)
            if typed_numeric:  # already numeric in storage and not an identifier: nothing to convert
                return inferred, semantic, rs, stats, None, 0
            rec = Recommendation(
                kind=RecKind.CONVERT_NUMERIC, target_label="Whole number" if integer_like else "Decimal number", confidence=conf, reasons=rs, warnings=warns, stats=cs,
                safe_to_bulk_apply=conf is Confidence.HIGH and failed == 0 and c["marker"] == 0 and plain_only,
                spec={"kind": "convert_numeric", "column": name, "failed_policy": "abort"},
            )
            if failed:
                issues.append(Issue(code="mixed_types", severity="warning", certainty="confirmed", column=name, message=f"{failed:,} value(s) in '{name}' cannot be read as numbers (e.g. {', '.join(repr(x) for x in cs.failed_examples[:3])}).", action="Review before converting."))
            return inferred, semantic, rs, stats, rec, invalid

    # ---- typed numeric storage that deserves a second look (identifier / lost leading zeros)
    if typed_numeric and n_vals:
        raw_num = parse_numbers(vals)
        nums = typed.dropna()
        inferred = "integer" if pd.api.types.is_integer_dtype(typed.dtype) or bool(((nums % 1) == 0).all()) else "decimal"
        stats = numeric_stats(nums.astype(float))
        zeros = raw_num.leading_zero
        ordinal = bool(toks & ORDINAL_TOKENS) and inferred == "integer" and distinct_small(vals)
        semantic = "measurement"
        reasons = ["Stored as a number."]
        if zeros or id_name:
            semantic = "identifier"
            reasons = ["Column name and/or leading zeros indicate an identifier, not a quantity."]
            if zeros:
                reasons.append(f"{zeros} value(s) in the file have leading zeros that the parser already dropped.")
                cs = ConversionStats(total_non_missing=n_vals, convertible=n_vals, formats={"text": n_vals})
                rec = Recommendation(kind=RecKind.CONVERT_TEXT, target_label="Text (identifier)", confidence=Confidence.HIGH, reasons=reasons + ["Restoring the original text is lossless."],
                                     stats=cs, safe_to_bulk_apply=True, spec={"kind": "convert_text", "column": name})
            else:
                cs = ConversionStats(total_non_missing=n_vals, convertible=n_vals, formats={"text": n_vals})
                rec = Recommendation(kind=RecKind.CONVERT_TEXT, target_label="Text (identifier)", confidence=Confidence.MEDIUM, reasons=reasons + ["Keeping it numeric lets models treat IDs as quantities."],
                                     stats=cs, safe_to_bulk_apply=False, spec={"kind": "convert_text", "column": name})
            issues.append(Issue(code="identifier_column", severity="info", certainty="possible", column=name, message=f"'{name}' looks like an identifier; it should not be used as a numeric feature."))
        elif ordinal:
            semantic = "rating_or_ordinal"
            reasons = ["Few distinct whole numbers under a rating-like name: possibly an ordinal scale, not a continuous measurement."]
            issues.append(Issue(code="possible_ordinal", severity="info", certainty="possible", column=name, message=f"'{name}' may be an ordinal rating; confirm how it should be analysed."))
        elif pair_01(vals, toks):
            inferred, semantic = "boolean", "boolean"
            mapping = {"1": True, "0": False}
            reasons = ["Only 0 and 1 and the name suggests a yes/no flag."]
            rec = Recommendation(kind=RecKind.CONVERT_BOOLEAN, target_label="Yes / No", confidence=Confidence.MEDIUM, reasons=reasons, params={"mapping": mapping},
                                 stats=ConversionStats(total_non_missing=n_vals, convertible=n_vals, formats={"1/0": n_vals}), spec={"kind": "convert_boolean", "column": name, "mapping": mapping, "failed_policy": "abort"})
        return inferred, semantic, reasons, stats, rec, 0

    # ---- plain text / categories
    distinct = int(vals.nunique())
    semantic = "category" if (distinct <= max(20, int(0.5 * n_vals)) or distinct <= HIGH_CARDINALITY_MIN) else "text"
    if id_name:
        semantic = "identifier"
        reasons = ["Column name indicates an identifier."]
    top = vals.value_counts().head(5)
    stats = {"top_values": [{"value": _trunc(k), "count": int(v)} for k, v in top.items()]}
    if semantic == "category" and distinct and distinct <= 500:
        mapping, similar, _ = category_groups(raw[masks.value].astype(str))  # unstripped: whitespace variants must stay visible
        if mapping:
            ex = ", ".join(f"'{k}' → '{v}'" for k, v in list(mapping.items())[:3])
            issues.append(Issue(code="inconsistent_categories", severity="warning", certainty="confirmed", column=name, message=f"{len(mapping)} label(s) differ only by case or spacing (e.g. {ex}).", action="Review the suggested mapping."))
            rec = Recommendation(kind=RecKind.NORMALIZE_CATEGORIES, target_label="Consistent labels", confidence=Confidence.MEDIUM,
                                 reasons=["Labels that differ only in case/whitespace usually mean the same thing; confirm before merging."],
                                 stats=ConversionStats(total_non_missing=n_vals, convertible=n_vals, new_missing_if_applied=0), params={"mapping": mapping, "similar_groups": similar},
                                 spec={"kind": "normalize_categories", "column": name, "mapping": mapping})
        if similar:
            issues.append(Issue(code="similar_categories", severity="info", certainty="possible", column=name, message="Possibly the same category spelled differently: " + "; ".join(" / ".join(repr(x) for x in g) for g in similar[:3]) + ". Similarity alone is not proof; nothing is merged automatically.", action="Edit the mapping if they are the same."))
            if rec is None:
                flat = {x: g[0] for g in similar for x in g[1:]}
                rec = Recommendation(kind=RecKind.NORMALIZE_CATEGORIES, target_label="Consistent labels", confidence=Confidence.LOW,
                                     reasons=["Similar spellings were found, but string similarity alone cannot establish that they are the same category."],
                                     stats=ConversionStats(total_non_missing=n_vals, convertible=n_vals), params={"mapping": flat, "similar_groups": similar},
                                     spec={"kind": "normalize_categories", "column": name, "mapping": flat})
    if c["marker"] and rec is None:
        amb = [m for m in marker_counts if m in AMBIGUOUS_MARKERS]
        conf = Confidence.LOW if amb else Confidence.MEDIUM
        markers = sorted(marker_counts)
        reasons2 = ["These strings often mean 'no value': " + ", ".join(f"'{k}' ×{v}" for k, v in marker_counts.most_common(5)) + "."]
        if amb:
            reasons2.append("Some of them (e.g. 'unknown') can be legitimate categories, so nothing is changed unless you approve.")
        issues.append(Issue(code="missing_markers", severity="info", certainty="possible", column=name, message=f"{c['marker']} value(s) look like missing-value markers.", action="Decide whether to treat them as missing."))
        rec = Recommendation(kind=RecKind.SET_MISSING_MARKERS, target_label="Mark as missing", confidence=conf, reasons=reasons2,
                             stats=ConversionStats(total_non_missing=n_vals + c["marker"], convertible=c["marker"], marker_values=c["marker"], new_missing_if_applied=c["marker"]),
                             params={"markers": markers}, spec={"kind": "set_missing_markers", "column": name, "markers": markers})
    return inferred, semantic, reasons, stats, rec, invalid


def distinct_small(vals: pd.Series, limit: int = 10) -> bool:
    return vals.nunique() <= limit


def pair_01(vals: pd.Series, toks: set[str]) -> bool:
    return bool(toks & BOOL_NAME_TOKENS) and set(vals.unique()) <= {"0", "1"} and vals.nunique() == 2


_ORDER = {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}


def min_conf(a: Confidence, b: Confidence) -> Confidence:
    return a if _ORDER[a] <= _ORDER[b] else b
