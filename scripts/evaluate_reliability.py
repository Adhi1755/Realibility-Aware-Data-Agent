"""Test whether the RADA reliability score separates robust from fragile findings, on SYNTHETIC data with a known truth.

Run:  python scripts/evaluate_reliability.py [--datasets-per-scenario 30]   ->  writes docs/RELIABILITY_EVALUATION.md

No LLM and no database: each dataset is analysed with the real specification generator, the real executor, the real
deterministic audit checks and the real `compute_reliability`. Only the planner is replaced by a hand-written plan.

Two independent "truths" are used, both fixed by how the data is generated (not by the score):
  1. Fragility by design - scenarios built so the headline conclusion depends on an analytical choice (an outlier cluster,
     an omitted confounder, an underpowered sample, heteroskedastic noise) versus scenarios where it does not.
  2. Baseline correctness - the true effect is known (zero or positive), so we can say whether the baseline analysis
     reached the right conclusion, and what share of all specifications did.
"""

import argparse
import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
import scipy
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.schemas.analysis import AnalysisPlan, AnalysisType, Hypothesis, RunStatus, StatisticalMethod  # noqa: E402
from app.schemas.audit import AuditVerdict  # noqa: E402
from app.schemas.multiverse import MultiverseConfig  # noqa: E402
from app.schemas.profile import ColumnType  # noqa: E402
from app.schemas.reliability import Conclusion, ReliabilityConfig  # noqa: E402
from app.services.analysis_executor import execute_analysis  # noqa: E402
from app.services.audit_checks import DatasetContext, deterministic_verdict, run_deterministic_checks  # noqa: E402
from app.services.profiling import infer_column_type, profile_dataframe  # noqa: E402
from app.services.reliability import _effect_stability, compute_reliability  # noqa: E402
from app.services.run_records import RunRecord, conclusion_of  # noqa: E402
from app.services.specification_generator import baseline_hash, generate_specifications  # noqa: E402

COMPONENTS = ("conclusion_agreement", "significance_stability", "effect_stability", "audit_pass_rate", "data_quality")
SHORT = {"conclusion_agreement": "C", "significance_stability": "S", "effect_stability": "E", "audit_pass_rate": "A", "data_quality": "Q"}
DEFAULT_W = np.array([0.30, 0.20, 0.20, 0.15, 0.15])
HIGH, MODERATE = 75.0, 60.0


# ----------------------------------------------------------------------------- scenarios
@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    fragile: bool  # fragile by design
    true_conclusion: Conclusion  # what a correct analysis should conclude
    covariates: tuple[str, ...]  # covariates in the planner's (baseline) model
    make: object  # (rng) -> DataFrame with x, y, z1, z2


def _noise(r, n):
    return r.normal(0, 1, n)


def strong(r):
    n = 150
    x, z1, z2 = _noise(r, n), _noise(r, n), _noise(r, n)
    return pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": 0.8 * x + 0.5 * z1 + _noise(r, n)})


def null(r):
    n = 150
    x, z1, z2 = _noise(r, n), _noise(r, n), _noise(r, n)
    return pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": 0.5 * z1 + _noise(r, n)})


def strong_with_covariates(r):
    n = 150
    z1, z2 = _noise(r, n), _noise(r, n)
    x = 0.5 * z1 + _noise(r, n)
    return pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": 0.8 * x + 1.0 * z1 + _noise(r, n)})


def outlier_driven(r):
    n = 150
    df = pd.DataFrame({"x": _noise(r, n), "z1": _noise(r, n), "z2": _noise(r, n), "y": _noise(r, n)})
    idx = r.choice(n, 4, replace=False)
    df.loc[idx, "x"] = r.uniform(5, 8, 4)
    df.loc[idx, "y"] = r.uniform(5, 8, 4)
    return df


def confounded(r):
    n = 150
    z1, z2 = _noise(r, n), _noise(r, n)
    x = 0.9 * z1 + 0.5 * _noise(r, n)
    return pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": 1.0 * z1 + _noise(r, n)})  # x has NO effect on y


def weak_small_n(r):
    n = 40
    x, z1, z2 = _noise(r, n), _noise(r, n), _noise(r, n)
    return pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": 0.3 * x + _noise(r, n)})


def heteroskedastic(r):
    n = 80
    x, z1, z2 = _noise(r, n), _noise(r, n), _noise(r, n)
    return pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": 0.25 * x + _noise(r, n) * (0.3 + np.abs(x) * 1.2)})


P, I = Conclusion.POSITIVE, Conclusion.INSIGNIFICANT
SCENARIOS = [
    Scenario("strong_effect", "true slope 0.8, n=150", False, P, (), strong),
    Scenario("null_effect", "no effect of x, n=150", False, I, (), null),
    Scenario("strong_with_covariates", "true slope 0.8; confounder z1 controlled in the plan", False, P, ("z1",), strong_with_covariates),
    Scenario("outlier_driven", "no effect; 4 extreme joint outliers create one", True, I, (), outlier_driven),
    Scenario("omitted_confounder", "no direct effect; x and y both driven by z1, plan omits z1", True, I, (), confounded),
    Scenario("weak_small_sample", "true slope 0.3, n=40 (underpowered)", True, P, (), weak_small_n),
    Scenario("heteroskedastic", "true slope 0.25, n=80, noise grows with |x|", True, P, (), heteroskedastic),
]


def _generic(slope, n, confounder=None, outliers=0, hetero=False):
    def make(r):
        z1, z2 = _noise(r, n), _noise(r, n)
        pull = {None: None, "z1": z1, "z2": z2}[confounder]
        x = _noise(r, n) if pull is None else 0.7 * pull + 0.7 * _noise(r, n)
        eps = _noise(r, n) * ((0.3 + np.abs(x)) if hetero else 1)
        y = slope * x + (0.8 * pull if pull is not None else 0) + eps
        df = pd.DataFrame({"x": x, "z1": z1, "z2": z2, "y": y})
        if outliers:
            idx = r.choice(n, outliers, replace=False)
            df.loc[idx, "x"] = r.uniform(5, 8, outliers)
            df.loc[idx, "y"] = r.uniform(5, 8, outliers)
        return df
    return make


# Held-out: different generators, sizes and seeds from SCENARIOS. They were NOT used to design the score change in section 6.
HELD_OUT = [
    Scenario("h_moderate_effect", "true slope 0.5, n=200", False, P, (), _generic(0.5, 200)),
    Scenario("h_null_n100", "no effect, n=100", False, I, (), _generic(0.0, 100)),
    Scenario("h_strong_small_n", "true slope 1.0, n=40", False, P, (), _generic(1.0, 40)),
    Scenario("h_outliers_3", "no effect; 3 joint outliers, n=100", True, I, (), _generic(0.0, 100, outliers=3)),
    Scenario("h_confounder_z2", "no direct effect; z2 drives x and y, plan omits it, n=200", True, I, (), _generic(0.0, 200, confounder="z2")),
    Scenario("h_underpowered", "true slope 0.2, n=60", True, P, (), _generic(0.2, 60)),
    Scenario("h_heteroskedastic", "true slope 0.2, n=100, noise grows with |x|", True, P, (), _generic(0.2, 100, hetero=True)),
]


# ----------------------------------------------------------------------------- one dataset
def make_plan(sc: Scenario) -> AnalysisPlan:
    covs = list(sc.covariates)
    return AnalysisPlan(
        target_variable="y", predictor_variables=["x"], covariates=covs, analysis_type=AnalysisType.REGRESSION,
        method=StatisticalMethod.MULTIPLE_LINEAR_REGRESSION if covs else StatisticalMethod.SIMPLE_LINEAR_REGRESSION,
        hypothesis=Hypothesis(null="x has no effect on y", alternative="x affects y"), assumptions=["synthetic"], rationale="synthetic",
    )


def analyse(sc: Scenario, seed: int) -> dict:
    df = sc.make(np.random.default_rng(seed))
    plan = make_plan(sc)
    types = {c: infer_column_type(df[c]) for c in df.columns}
    gen = generate_specifications(plan, types, MultiverseConfig(candidate_covariates=["z1", "z2"]), max_runs=30, min_runs=4)
    base_hash = baseline_hash(plan)
    ctx = DatasetContext(True, True, len(df), {k: ColumnType(v) for k, v in types.items()})

    records = []
    for i, spec in enumerate(gen.specifications):
        try:
            result = execute_analysis(df, spec.to_plan(plan), spec.to_options())
        except Exception:
            records.append(RunRecord(uuid4(), i, spec.spec_hash == base_hash, RunStatus.FAILED, spec, None, AuditVerdict.FAIL))
            continue
        checks = run_deterministic_checks(
            run_status=RunStatus.COMPLETED, error_code=None, result=result, result_error=None, spec=spec, plan=plan, ctx=ctx
        )
        records.append(RunRecord(uuid4(), i, spec.spec_hash == base_hash, RunStatus.AUDITED, spec, result, deterministic_verdict(checks)))

    quality = profile_dataframe(df).quality_score
    report = compute_reliability(uuid4(), records, quality, ReliabilityConfig())
    valid = [r for r in records if r.is_valid]
    base = next((r for r in valid if r.is_baseline), None)
    concl = [conclusion_of(r.result) for r in valid]
    return {
        "scenario": sc.name, "fragile": sc.fragile, "score": report.reliability_score, "class": report.classification.value,
        "values": [c.value for c in report.components],  # C, S, E, A, Q on 0-100
        "dispersion": report.effect.dispersion_in_standard_errors if report.effect else None,
        "effect": report.effect, "valid": len(valid), "runs": len(records), "n": len(df),
        "detail": [(r.result.effect_estimate, r.result.confidence_interval.lower, r.result.confidence_interval.upper,
                    r.result.p_value, r.result.alpha) for r in valid],
        "baseline_correct": bool(base and conclusion_of(base.result) == sc.true_conclusion),
        "share_correct": float(np.mean([c == sc.true_conclusion for c in concl])) if concl else 0.0,
        "flips": len({c for c in concl}) > 1,
    }


# ----------------------------------------------------------------------------- statistics
def auc(pos: np.ndarray, neg: np.ndarray) -> float:
    """P(score_pos > score_neg) + 0.5 P(tie): the chance a 'good' dataset outscores a 'bad' one."""
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    ranks = stats.rankdata(np.concatenate([pos, neg]))
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def boot_auc(pos, neg, seed=7, B=1000) -> tuple[float, float]:
    r = np.random.default_rng(seed)
    vals = [auc(r.choice(pos, len(pos)), r.choice(neg, len(neg))) for _ in range(B)]
    return float(np.nanpercentile(vals, 2.5)), float(np.nanpercentile(vals, 97.5))


def e_with_cap(row: dict, cap: float) -> float:
    return _effect_stability(row["effect"], cap) if row["effect"] else 0.0


def old_effect_value(row: dict) -> float:
    """Effect stability as originally defined (spread in standard errors only), for the before/after comparison."""
    d = row["dispersion"]
    if d is None:
        return 100.0 if row["effect"] is None or row["effect"].std <= 1e-12 else 0.0
    return 100.0 * max(0.0, 1.0 - d / 2.0)


def main(per: int) -> None:
    rows = [analyse(sc, 10_000 * k + s) for k, sc in enumerate(SCENARIOS) for s in range(per)]
    M = np.array([r["values"] for r in rows])  # N x 5
    score = np.array([r["score"] for r in rows])
    fragile = np.array([r["fragile"] for r in rows])
    base_ok = np.array([r["baseline_correct"] for r in rows])
    share_ok = np.array([r["share_correct"] for r in rows])

    L: list[str] = []
    w = L.append
    w("# RADA reliability score — validation on synthetic data with known truth\n")
    w(f"Generated by `scripts/evaluate_reliability.py` · Python {platform.python_version()} · scipy {scipy.__version__} · {platform.platform(terse=True)}.")
    w(f"{len(SCENARIOS)} scenarios × {per} seeded datasets = {len(rows)} datasets. Each dataset goes through the real specification generator (≤30 runs, covariate candidates z1, z2), the real executor, the real deterministic audit checks and the real `compute_reliability` with the default weights.")
    w("**All data is synthetic. Labels come from how the data are generated, not from the score.** No LLM is involved. The score is a prototype metric; this report tests whether it carries signal, it does not make it a validated instrument.\n")

    w("## 1. Scenarios and mean score\n")
    w("| Scenario | Truth | Fragile by design | Mean score ± SD | C | S | E | A | Q | Baseline correct | Share of specs correct | Classes (VH/H/M/L/VL) |")
    w("|---|---|---|---|---|---|---|---|---|---|---|---|")
    order = ["VERY_HIGH", "HIGH", "MODERATE", "LOW", "VERY_LOW"]
    for sc in SCENARIOS:
        sub = [r for r in rows if r["scenario"] == sc.name]
        v = np.array([r["values"] for r in sub]).mean(0)
        s = np.array([r["score"] for r in sub])
        cls = "/".join(str(sum(r["class"] == c for r in sub)) for c in order)
        w(f"| {sc.name}<br><sub>{sc.description}</sub> | {sc.true_conclusion.value} | {'yes' if sc.fragile else 'no'} | {s.mean():.1f} ± {s.std(ddof=1):.1f} | "
          f"{v[0]:.0f} | {v[1]:.0f} | {v[2]:.0f} | {v[3]:.0f} | {v[4]:.0f} | {np.mean([r['baseline_correct'] for r in sub]):.0%} | "
          f"{np.mean([r['share_correct'] for r in sub]):.0%} | {cls} |")
    w("")

    w("## 2. Does the score separate robust from fragile findings?\n")
    lo, hi = boot_auc(score[~fragile], score[fragile])
    a = auc(score[~fragile], score[fragile])
    w(f"* **AUC (robust scores above fragile scores): {a:.3f}** (95% bootstrap CI {lo:.3f}–{hi:.3f}; 0.5 = no signal, 1.0 = perfect). n robust = {int((~fragile).sum())}, n fragile = {int(fragile.sum())}.")
    for thr, name in ((HIGH, "HIGH or better (≥75)"), (MODERATE, "MODERATE or better (≥60)")):
        fa = float((score[fragile] >= thr).mean())
        rb = float((score[~fragile] >= thr).mean())
        w(f"* At the **{name}** line: {rb:.0%} of robust datasets reach it; **{fa:.0%} of fragile datasets also do (false confidence)**.")
    lo2, hi2 = boot_auc(score[base_ok], score[~base_ok]) if (~base_ok).any() and base_ok.any() else (float('nan'),) * 2
    a2 = auc(score[base_ok], score[~base_ok])
    w(f"* **Does a high score mean the headline conclusion is right?** AUC of score for 'baseline reached the true conclusion' vs 'baseline was wrong' = **{a2:.3f}** (95% CI {lo2:.3f}–{hi2:.3f}); baseline correct in {int(base_ok.sum())}/{len(rows)} datasets.")
    rho, p = stats.spearmanr(score, share_ok)
    w(f"* Spearman correlation between score and the share of specifications that reach the true conclusion: **ρ = {rho:.3f}** (p = {p:.1e}).\n")

    w("## 3. Which components carry the signal (ablation)\n")
    w("AUC for 'robust above fragile' when using only one component, dropping one component (remaining default weights renormalised), or all five.\n")
    w("| Score variant | AUC | AUC for 'baseline correct' |")
    w("|---|---|---|")
    variants: list[tuple[str, np.ndarray]] = [("Default weights (.30/.20/.20/.15/.15)", DEFAULT_W), ("Equal weights", np.full(5, 0.2))]
    for i, k in enumerate(COMPONENTS):
        e = np.zeros(5); e[i] = 1
        variants.append((f"Only {SHORT[k]} ({k.replace('_', ' ')})", e))
    for i, k in enumerate(COMPONENTS):
        d = DEFAULT_W.copy(); d[i] = 0; d /= d.sum()
        variants.append((f"Default without {SHORT[k]}", d))
    for name, wv in variants:
        sc_ = M @ wv
        w(f"| {name} | {auc(sc_[~fragile], sc_[fragile]):.3f} | {auc(sc_[base_ok], sc_[~base_ok]):.3f} |")
    w("")

    w("## 4. Sensitivity to the weights and to the effect-stability cap\n")
    rng = np.random.default_rng(2026)
    draws = rng.dirichlet(np.ones(5), 1000)
    aucs = np.array([auc((M @ d)[~fragile], (M @ d)[fragile]) for d in draws])
    default_auc = auc((M @ DEFAULT_W)[~fragile], (M @ DEFAULT_W)[fragile])
    w(f"1,000 random weight vectors (Dirichlet(1), sum to 1): AUC median **{np.median(aucs):.3f}**, 5th–95th percentile {np.percentile(aucs, 5):.3f}–{np.percentile(aucs, 95):.3f}, min {aucs.min():.3f}, max {aucs.max():.3f}. "
      f"The default weights (AUC {default_auc:.3f}) beat {float((aucs < default_auc).mean()):.0%} of the random vectors.\n")
    w("| Effect-dispersion cap (SE) | AUC (default weights) | Mean score, robust | Mean score, fragile |")
    w("|---|---|---|---|")
    for cap in (1.0, 2.0, 3.0, 4.0):
        Mc = M.copy()
        Mc[:, 2] = [e_with_cap(r, cap) for r in rows]
        s = Mc @ DEFAULT_W
        w(f"| {cap:g}{' (default)' if cap == 2.0 else ''} | {auc(s[~fragile], s[fragile]):.3f} | {s[~fragile].mean():.1f} | {s[fragile].mean():.1f} |")
    w("")


    w("## 5. Change made because of this evaluation: relative effect stability\n")
    w("The first run of this evaluation, with E as originally defined, showed that term hurt discrimination (AUC 0.744 with all five components versus 0.896 with E removed): it measured spread only in standard errors, so a clear, correctly-signed effect whose size merely moved a little looked unstable once the sample was large (tiny SE). "
      "`strong_with_covariates` scored E≈5 although every specification agreed. E now divides the spread by max(|median estimate|, median SE): relative to the effect when it is clear, in standard errors when it is near zero. Nothing else in the formula changed (same five components, same weights).\n")
    held = [analyse(sc, 900_000 + 10_000 * k + s) for k, sc in enumerate(HELD_OUT) for s in range(per)]
    w("| Set | n datasets | Score version | AUC robust>fragile (95% CI) | AUC baseline-correct | Fragile reaching HIGH (≥75) | Robust reaching HIGH |")
    w("|---|---|---|---|---|---|---|")
    for label, rs in (("Development scenarios (used to find the problem)", rows), ("Held-out scenarios (not used to design the change)", held)):
        fr = np.array([r["fragile"] for r in rs]); bo = np.array([r["baseline_correct"] for r in rs])
        for ver, sc_ in (("original E", np.array([np.dot(DEFAULT_W, [*r["values"][:2], old_effect_value(r), *r["values"][3:]]) for r in rs])),
                         ("relative E (current)", np.array([r["score"] for r in rs]))):
            lo_, hi_ = boot_auc(sc_[~fr], sc_[fr])
            w(f"| {label} | {len(rs)} | {ver} | {auc(sc_[~fr], sc_[fr]):.3f} ({lo_:.3f}–{hi_:.3f}) | {auc(sc_[bo], sc_[~bo]):.3f} | {np.mean(sc_[fr] >= HIGH):.0%} | {np.mean(sc_[~fr] >= HIGH):.0%} |")
    w("")
    w("Held-out scenarios, mean score by scenario (current score):\n")
    w("| Scenario | Fragile | Mean ± SD | Baseline correct |")
    w("|---|---|---|---|")
    for sc in HELD_OUT:
        sub = [r for r in held if r["scenario"] == sc.name]
        s_ = np.array([r["score"] for r in sub])
        w(f"| {sc.name}<br><sub>{sc.description}</sub> | {'yes' if sc.fragile else 'no'} | {s_.mean():.1f} ± {s_.std(ddof=1):.1f} | {np.mean([r['baseline_correct'] for r in sub]):.0%} |")
    w("")
    w("A margin-from-alpha component was also tried; it helped on the development scenarios but not on held-out ones, so it was **not** adopted (that gain looked like fitting to the scenarios I wrote).\n")

    w("## 6. Reading the results\n")
    best_single = max(range(5), key=lambda i: auc(M[~fragile, i], M[fragile, i]))
    w(f"* The strongest single component here is **{SHORT[COMPONENTS[best_single]]}** (AUC {auc(M[~fragile, best_single], M[fragile, best_single]):.3f}); components whose AUC is near 0.5 add no discrimination in these scenarios (A and Q are almost constant because the synthetic data are clean and every specification passes the deterministic audit).")
    w("* Even after the change, dropping E still gives a slightly higher robust-vs-fragile AUC on the development scenarios, but a lower AUC for 'baseline is correct' (section 3), so E is kept: it is the only component that reacts to the magnitude of the estimates rather than only to their sign and significance.")
    w("* A fragile dataset that still scores HIGH is a *false confidence* case: the specifications happen to agree even though the finding is not trustworthy. Section 1 lists which scenarios produce them.")
    w("* The weight sweep shows how much the headline AUC depends on the chosen weights; a narrow band means the conclusion does not hinge on the exact values.\n")

    w("## 7. Limitations\n")
    w("* **Consistently wrong because underpowered:** when a true effect is too small for the sample, almost every specification returns the same 'insignificant' result, so agreement is high and the score stays high (see `weak_small_sample`, `h_underpowered`). Agreement across specifications cannot detect low power; a power or precision term would be needed and is not yet in the score.")
    w("* Seven author-designed scenarios (plus seven held-out); they show the score reacts to the fragility mechanisms built in, not how often those occur in real data.")
    w("* 'Fragile by design' labels reflect the generator. Some fragile datasets are not fragile in every draw (e.g. the weak-effect scenario sometimes comes out significant in every specification), which lowers measured AUC honestly.")
    w("* Data-quality (Q) and audit pass rate (A) are uninformative on clean synthetic data; they need dirty-data or LLM-audit scenarios to be evaluated.")
    w("* Only OLS regression with covariate/outlier/standard-error variation is covered (correlation plans are not).")
    w("* No LLM planner or LLM audit is exercised. Results do not establish calibration of the 0–100 scale or that the weights are optimal.")
    Path(__file__).resolve().parents[1].joinpath("docs/RELIABILITY_EVALUATION.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--datasets-per-scenario", type=int, default=30)
    main(ap.parse_args().datasets_per_scenario)
