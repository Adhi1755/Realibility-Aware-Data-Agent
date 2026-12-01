"""Typed pieces of an execution record (what is persisted and shown as evidence)."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

RECORD_VERSION = 1


class EvidenceStatus(str, Enum):
    VERIFIED = "verified"  # numeric result; every independent check passed; no unresolved data-quality exclusions
    VERIFIED_WITH_LIMITATIONS = "verified_with_limitations"  # checks passed, but rows were excluded as missing/invalid
    STATISTICAL_EVIDENCE = "statistical_evidence"  # an association estimate with its uncertainty, not a proof
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"  # the data cannot answer (no eligible rows, too few pairs, ...)
    UNSUPPORTED = "unsupported"  # the question/plan is outside what the engine can do
    VERIFICATION_FAILED = "verification_failed"  # a check failed; the numbers must not be presented as an answer


class Step(BaseModel):
    id: str
    kind: str  # dataset | columns | filter | transform | calculation | result
    label: str
    detail: dict[str, Any] = Field(default_factory=dict)
    rows_in: int | None = None
    rows_out: int | None = None
    columns: list[str] = Field(default_factory=list)


class Check(BaseModel):
    name: str
    passed: bool
    detail: str
    independent: bool = False  # True = recomputed by a separate implementation; False = an invariant over the output


class Table(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool = False


class Chart(BaseModel):
    type: str  # bar | line | histogram
    x_label: str
    y_label: str
    labels: list[str]
    values: list[float | None]


class Headline(BaseModel):
    label: str
    value: float | int | str | None
    display: str


class Result(BaseModel):
    kind: str  # scalar | table | profile | association
    headline: Headline | None = None
    table: Table | None = None
    chart: Chart | None = None
    extra: dict[str, Any] = Field(default_factory=dict)  # winner/loser/trend/correlation statistics


class Accounting(BaseModel):
    rows_total: int
    rows_after_filters: int
    rows_used: int
    excluded: dict[str, int] = Field(default_factory=dict)  # reason -> rows; sums to rows_total - rows_used


class Method(BaseModel):
    name: str
    formula: str
    assumptions: list[str] = Field(default_factory=list)
    policies: dict[str, str] = Field(default_factory=dict)


class Computation(BaseModel):
    """Raw output of the executor (before verification and narration)."""

    result: Result | None
    steps: list[Step]
    accounting: Accounting
    method: Method
    columns_used: list[dict[str, str]]
    limitations: list[str] = Field(default_factory=list)
    insufficient_reason: str | None = None
