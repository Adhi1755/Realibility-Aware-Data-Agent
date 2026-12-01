"""Deterministic fixtures for readiness tests (SYNTHETIC data with known expected results)."""

import pandas as pd

from app.readiness.infer import analyze_column
from app.readiness.workspace import Workspace


def ws_from_csv(tmp_path, text: str, name: str = "d.csv") -> Workspace:
    from app.readiness.workspace import load_workspace

    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return load_workspace(p, "csv")


def col(name: str, values, typed=None):
    raw = pd.Series(values, dtype=object)
    return analyze_column(name, 0, raw, raw if typed is None else typed, len(raw))


def rec(name: str, values, typed=None):
    return col(name, values, typed).recommendation
