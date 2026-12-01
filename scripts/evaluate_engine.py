"""Measure the RADA query engine on SYNTHETIC data with known ground truth and write docs/EVALUATION.md.

Run:  python scripts/evaluate_engine.py
Everything reported is measured by this script on this machine; nothing is copied from elsewhere.
"""

import copy
import platform
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engine.executor import execute_plan  # noqa: E402
from app.engine.explain import check_explanation, narrate  # noqa: E402
from app.engine.intent import build_schema_view, interpret_rules  # noqa: E402
from app.engine.pipeline import environment, result_digest, run_pipeline  # noqa: E402
from app.engine.plan import QueryPlan  # noqa: E402
from app.engine.typing_ import infer_types  # noqa: E402
from app.engine.validator import validate_plan  # noqa: E402
from app.engine.verifier import verify_computation  # noqa: E402

DS = {"id": "eval", "filename": "synthetic", "fingerprint": "0" * 64}
rng_master = np.random.default_rng(2026)


def synth(n: int, seed: int, dirty: bool = False) -> pd.DataFrame:
    r = np.random.default_rng(seed)
    df = pd.DataFrame({
        "date": pd.Timestamp("2023-01-01") + pd.to_timedelta(r.integers(0, 700, n), unit="D"),
        "channel": r.choice(["Email", "Search", "Social", "Display", "Referral"], n),
        "revenue": r.gamma(2.0, 60.0, n).round(2),
        "orders": r.integers(1, 30, n),
        "cancelled": r.choice(["yes", "no"], n, p=[0.1, 0.9]),
    })
    df["orders"] = (df["orders"] + (df["revenue"] / 40)).round(0)
    if dirty:
        df["revenue"] = df["revenue"].astype(object)
        idx = r.choice(n, size=max(2, n // 20), replace=False)
        df.loc[idx[: len(idx) // 2], "revenue"] = None
        df.loc[idx[len(idx) // 2:], "revenue"] = "n/a"
    return df


def truth_group(df: pd.DataFrame, agg: str, flt: bool) -> dict:
    d = df[df["cancelled"] == "no"] if flt else df
    d = d.assign(rv=pd.to_numeric(d["revenue"], errors="coerce")).dropna(subset=["rv"])
    return d.groupby("channel")["rv"].agg(agg).to_dict()


def numerical_correctness() -> tuple[int, int, list[str]]:
    ok = total = 0
    bad: list[str] = []
    for seed in range(40):
        for dirty in (False, True):
            df = synth(300 + seed * 17, seed, dirty)
            for agg in ("sum", "mean", "median", "min", "max"):
                for flt in (False, True):
                    plan = dict(operation="group_aggregate", aggregation=agg, metric="revenue", group_by="channel")
                    if flt:
                        plan["filters"] = [{"column": "cancelled", "op": "eq", "value": False}]
                    rec = run_pipeline(df, QueryPlan(**plan), dataset=DS, question="eval", interpreter={})
                    truth = truth_group(df, agg, flt)
                    got = {r[0]: r[1] for r in (rec["result"]["table"]["rows"] if rec["result"] else [])}
                    total += 1
                    if got.keys() == truth.keys() and all(abs(got[k] - truth[k]) <= 1e-9 * max(1, abs(truth[k])) for k in truth):
                        ok += 1
                    else:
                        bad.append(f"seed={seed} dirty={dirty} agg={agg} filter={flt}")
    return ok, total, bad


def corr_correctness() -> tuple[int, int]:
    ok = total = 0
    for seed in range(40):
        df = synth(200 + seed, seed)
        for method in ("pearson", "spearman"):
            rec = run_pipeline(df, QueryPlan(operation="correlation", columns=["revenue", "orders"], correlation_method=method), dataset=DS, question="e", interpreter={})
            from scipy import stats

            r = (stats.pearsonr if method == "pearson" else stats.spearmanr)(df["revenue"], df["orders"])[0]
            total += 1
            ok += abs(rec["result"]["extra"]["r"] - r) < 1e-9
    return ok, total


PLANS = [
    dict(operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel", include_share=True),
    dict(operation="group_aggregate", aggregation="mean", metric="revenue", group_by="channel"),
    dict(operation="aggregate", aggregation="median", metric="revenue"),
    dict(operation="time_aggregate", aggregation="sum", metric="revenue", date_column="date", time_grain="month"),
    dict(operation="correlation", columns=["revenue", "orders"]),
    dict(operation="distribution", metric="revenue"),
    dict(operation="missing_values"),
    dict(operation="duplicates"),
]


def perturb(obj, rng):
    """Corrupt one numeric leaf of a result; returns True if something was changed."""
    leaves = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v not in (0, None):
                    leaves.append((o, k))
                else:
                    walk(v)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
                    leaves.append((o, i))
                else:
                    walk(v)

    walk(obj)
    if not leaves:
        return False
    holder, key = leaves[rng.integers(len(leaves))]
    holder[key] = holder[key] * 1.013 + 0.7
    return True


def fault_injection() -> dict:
    caught = tampered = false_pos = clean = 0
    rng = np.random.default_rng(5)
    for seed in range(25):
        df = synth(400, seed)
        types = infer_types(df)
        for plan_d in PLANS:
            plan = QueryPlan(**plan_d)
            comp = execute_plan(df, plan, types)
            clean += 1
            if any(not c.passed for c in verify_computation(df, plan, types, comp)):
                false_pos += 1
            for _ in range(4):
                bad = comp.model_copy(deep=True)
                target = bad.result.model_dump()
                if not perturb(target, rng):
                    continue
                bad.result = type(bad.result).model_validate(target)
                tampered += 1
                if any(not c.passed for c in verify_computation(df, plan, types, bad)):
                    caught += 1
    swap_caught = swap_total = 0  # non-numeric tampering: swap two row labels (table + chart) of ranked/time results
    for seed in range(25):
        df = synth(400, seed)
        types = infer_types(df)
        for plan_d in (PLANS[0], PLANS[1], PLANS[3]):
            plan = QueryPlan(**plan_d)
            comp = execute_plan(df, plan, types)
            bad = comp.model_copy(deep=True)
            rows = bad.result.table.rows
            rows[0][0], rows[1][0] = rows[1][0], rows[0][0]
            bad.result.chart.labels[0], bad.result.chart.labels[1] = bad.result.chart.labels[1], bad.result.chart.labels[0]
            swap_total += 1
            swap_caught += any(not c.passed for c in verify_computation(df, plan, types, bad))
    return dict(caught=caught, tampered=tampered, false_pos=false_pos, clean=clean, swap_caught=swap_caught, swap_total=swap_total)


def explanation_consistency() -> dict:
    ok = total = fp = clean = 0
    for seed in range(20):
        df = synth(300, seed)
        types = infer_types(df)
        for plan_d in PLANS[:5]:
            plan = QueryPlan(**plan_d)
            comp = execute_plan(df, plan, types)
            acc = comp.accounting.model_dump()
            text = narrate(plan, comp.result, acc)
            clean += 1
            fp += bool(check_explanation(text, comp.result, acc, plan))
            corrupted = []
            if "highest" in text:
                lo = comp.result.extra["lowest"]["group"]
                corrupted.append(text.replace(comp.result.extra["highest"]["group"] + " had", lo + " had", 1))
            import re

            nums = list(re.finditer(r"\d[\d,]*\.?\d*", text))
            if nums:
                m = nums[len(nums) // 2]
                corrupted.append(text[: m.start()] + "98765.4321" + text[m.end():])
            for c in corrupted:
                total += 1
                ok += bool(check_explanation(c, comp.result, acc, plan))
    return dict(caught=ok, total=total, false_pos=fp, clean=clean)


def validation_corpus() -> tuple[int, int]:
    types = infer_types(synth(50, 1))
    bad = [
        dict(operation="aggregate", aggregation="sum", metric="nope"), dict(operation="aggregate", aggregation="sum", metric="channel"),
        dict(operation="aggregate", aggregation="mean"), dict(operation="group_aggregate", aggregation="sum", metric="revenue"),
        dict(operation="group_aggregate", aggregation="sum", metric="revenue", group_by="revenue"),
        dict(operation="aggregate", aggregation="sum", metric="revenue", group_by="channel"),
        dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "revenue", "op": "gt", "value": "x"}]),
        dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "channel", "op": "gt", "value": "a"}]),
        dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "zzz", "op": "eq", "value": 1}]),
        dict(operation="correlation", columns=["revenue"]), dict(operation="correlation", columns=["revenue", "channel"]),
        dict(operation="time_aggregate", aggregation="sum", metric="revenue", date_column="revenue", time_grain="day"),
        dict(operation="distribution"), dict(operation="dataset_info", metric="revenue"),
    ]
    rejected = sum(bool(validate_plan(QueryPlan(**p), types)) for p in bad)
    return rejected, len(bad)


QUESTIONS = [  # (question, operation, aggregation or None, group_by/metric hint)
    ("Which channel generated the highest revenue?", "group_aggregate", "sum", "channel"),
    ("average revenue by channel", "group_aggregate", "mean", "channel"),
    ("lowest total revenue by channel", "group_aggregate", "sum", "channel"),
    ("top 3 channels by revenue", "group_aggregate", "sum", "channel"),
    ("total revenue", "aggregate", "sum", None), ("what is the average revenue", "aggregate", "mean", None),
    ("median orders", "aggregate", "median", None), ("how many rows are there", "aggregate", "count", None),
    ("how many rows where cancelled is no", "aggregate", "count", None),
    ("revenue trend by month", "time_aggregate", "sum", None), ("average revenue per week", "time_aggregate", "mean", None),
    ("is revenue correlated with orders", "correlation", None, None), ("correlation between orders and revenue", "correlation", None, None),
    ("show missing values", "missing_values", None, None), ("how many missing values are in revenue", "missing_values", None, None),
    ("are there duplicate rows", "duplicates", None, None), ("describe the dataset", "dataset_info", None, None),
    ("what columns are in this dataset", "dataset_info", None, None), ("distribution of revenue", "distribution", None, None),
    ("breakdown of channel", "distribution", None, None), ("total revenue excluding Email", "aggregate", "sum", None),
    ("total revenue where orders > 20", "aggregate", "sum", None), ("max revenue", "aggregate", "max", None),
    ("Does orders significantly affect revenue?", "INFERENTIAL", None, None), ("what drives revenue", "INFERENTIAL", None, None),
    ("total sales by region", "NEEDS_CLARIFICATION", None, None), ("hello", "NEEDS_CLARIFICATION", None, None),
]


def interpretation_accuracy() -> tuple[int, int, list[str]]:
    df = synth(200, 3)
    schema = build_schema_view(df, infer_types(df))
    ok, miss = 0, []
    for q, op, agg, grp in QUESTIONS:
        i = interpret_rules(q, schema)
        if op in ("INFERENTIAL", "NEEDS_CLARIFICATION"):
            good = i.status.value.upper() == op
        else:
            good = i.plan is not None and i.plan.operation.value == op and (agg is None or (i.plan.aggregation and i.plan.aggregation.value == agg)) and (grp is None or i.plan.group_by == grp)
        ok += good
        if not good:
            miss.append(q)
    return ok, len(QUESTIONS), miss


def reproducibility() -> tuple[int, int]:
    ok = total = 0
    for seed in range(20):
        df = synth(500, seed, dirty=seed % 2 == 0)
        for p in PLANS:
            a = run_pipeline(df, QueryPlan(**p), dataset=DS, question="q", interpreter={})
            b = run_pipeline(df.copy(), QueryPlan(**p), dataset=DS, question="q", interpreter={})
            total += 1
            ok += a["result_digest"] == b["result_digest"] and a["result_digest"] is not None
    return ok, total


def timing() -> list[tuple[int, float, float]]:
    out = []
    for n in (1_000, 10_000, 100_000, 500_000):
        df = synth(n, 1)
        plan = QueryPlan(**PLANS[0])
        types = infer_types(df)
        t0 = time.perf_counter()
        comp = execute_plan(df, plan, types)
        t1 = time.perf_counter()
        verify_computation(df, plan, types, comp)
        t2 = time.perf_counter()
        out.append((n, t1 - t0, t2 - t1))
    return out


def main() -> None:
    t = time.time()
    nc_ok, nc_tot, nc_bad = numerical_correctness()
    co_ok, co_tot = corr_correctness()
    fi = fault_injection()
    ex = explanation_consistency()
    v_ok, v_tot = validation_corpus()
    q_ok, q_tot, q_miss = interpretation_accuracy()
    rp_ok, rp_tot = reproducibility()
    tm = timing()
    env = environment()
    lines = [
        "# RADA query engine — evaluation report",
        "",
        f"Generated by `scripts/evaluate_engine.py` on {time.strftime('%Y-%m-%d')} · Python {env['python']} · pandas {env['pandas']} · numpy {env['numpy']} · scipy {env['scipy']} · {platform.platform()} · engine {env['engine']}.",
        "All data is **synthetic** (seeded generators); ground truth comes from independent pandas/numpy/scipy code written in this script, not from the engine under test.",
        "",
        "| Dimension | Result | Notes |", "|---|---|---|",
        f"| Numerical correctness (grouped aggregates) | {nc_ok}/{nc_tot} exact | 40 seeds × clean/dirty data × 5 aggregations × with/without filter; tolerance 1e-9 relative |",
        f"| Numerical correctness (correlation) | {co_ok}/{co_tot} | Pearson and Spearman vs scipy, tolerance 1e-9 |",
        f"| Plan validity (invalid-plan rejection) | {v_ok}/{v_tot} rejected | 14 hand-written invalid plans; malformed schema (unknown fields/operations) is rejected earlier by Pydantic |",
        f"| Verification: injected faults caught | {fi['caught']}/{fi['tampered']} ({100 * fi['caught'] / max(1, fi['tampered']):.1f}%) | one numeric field of a correct result perturbed (×1.013 + 0.7) before verification |",
        f"| Verification: swapped labels caught | {fi['swap_caught']}/{fi['swap_total']} | two category/period labels exchanged in table and chart |",
        f"| Verification: false alarms on correct results | {fi['false_pos']}/{fi['clean']} | correct results flagged as failing |",
        f"| Explanation contradictions caught | {ex['caught']}/{ex['total']} | wrong winner / altered figure injected into the correct narration |",
        f"| Explanation false alarms | {ex['false_pos']}/{ex['clean']} | correct narration flagged |",
        f"| Reproducibility (identical result digest on rerun) | {rp_ok}/{rp_tot} | same data, same plan, fresh run |",
        f"| Rule-based question interpretation | {q_ok}/{q_tot} | **author-written** question set on one schema; an optimistic estimate, not a benchmark |",
        "",
        "## Response time (single process, this machine)",
        "",
        "Query = group-by sum with share on 5 groups. “verify” is the independent pure-Python recomputation.",
        "",
        "| Rows | execute | verify | total |", "|---|---|---|---|",
        *[f"| {n:,} | {a * 1000:.0f} ms | {b * 1000:.0f} ms | {(a + b) * 1000:.0f} ms |" for n, a, b in tm],
        "",
        "Verification is pure Python and scales linearly with rows; it is the dominant cost for large files. The default upload limit (50 MB) bounds the row count, and `QUERY_TIMEOUT_SECONDS` (default 30) bounds the wall-clock time of one query.",
        "",
    ]
    if nc_bad:
        lines += ["## Numerical mismatches", "", *[f"- {b}" for b in nc_bad[:20]], ""]
    if q_miss:
        lines += ["## Questions the rule interpreter got wrong", "", *[f"- {q}" for q in q_miss], ""]
    lines += [
        "## Limitations of this evaluation",
        "",
        "- Synthetic data only; real-world messiness (encodings, merged cells, locale-specific numbers) is not represented.",
        "- Fault injection perturbs numeric result fields; it does not cover every conceivable bug class (e.g. a consistently wrong *definition* shared by executor and verifier).",
        "- The verifier parses common date formats (ISO, yyyy/mm/dd, mm/dd/yyyy, named months) and boolean tokens with its own code, pinned to the executor by tests; other formats, two-digit years and time zones still fall back to the same pandas parser, so those are not independently verified.",
        "- Interpretation accuracy of the **LLM** path was not measured (no API calls are made by this script).",
        "- No comparison with any commercial product was made; no such claim is supported by this report.",
        f"- Script runtime: {time.time() - t:.0f}s.",
        "",
    ]
    Path(__file__).resolve().parents[1].joinpath("docs/EVALUATION.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
