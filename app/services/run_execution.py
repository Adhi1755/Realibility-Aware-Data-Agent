"""Executes ONE specification through the Phase 2 executor, with timeout and error capture.

No statistics live here: `compute` is `execute_analysis`. The runner never raises; every failure
becomes a RunOutcome so one bad specification cannot take the multiverse down.
"""

import asyncio
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Any

import pandas as pd

from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.schemas.analysis import AnalysisPlan, AnalysisResult
from app.schemas.multiverse import RunStatus
from app.schemas.specification import AnalysisSpecification, ExecutionOptions
from app.services.analysis_executor import execute_analysis

logger = get_logger(__name__)

Compute = Callable[[pd.DataFrame, AnalysisPlan, ExecutionOptions], AnalysisResult]


@dataclass
class RunOutcome:
    status: RunStatus
    duration_ms: float
    result: AnalysisResult | None = None
    error_code: str | None = None
    error_message: str | None = None
    error_details: Any = None


class SpecificationRunner:
    def __init__(
        self, timeout_seconds: float = 30.0, max_workers: int = 4, compute: Compute = execute_analysis
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.compute = compute  # replaceable in tests; defaults to the single source of statistical logic
        self._pool = ThreadPoolExecutor(max_workers=max(1, max_workers), thread_name_prefix="rada-run")

    async def run(self, df: pd.DataFrame, base_plan: AnalysisPlan, spec: AnalysisSpecification) -> RunOutcome:
        start = time.perf_counter()

        def elapsed() -> float:
            return round((time.perf_counter() - start) * 1000, 3)

        loop = asyncio.get_running_loop()
        try:
            call = partial(self.compute, df, spec.to_plan(base_plan), spec.to_options())
            result = await asyncio.wait_for(loop.run_in_executor(self._pool, call), self.timeout_seconds)
            return RunOutcome(RunStatus.COMPLETED, elapsed(), result=result)
        except asyncio.TimeoutError:
            # The worker thread cannot be killed; it is abandoned and its result ignored.
            return RunOutcome(
                RunStatus.FAILED, elapsed(), error_code="run_timeout",
                error_message=f"The run exceeded the {self.timeout_seconds:g}s time limit.",
            )  # fmt: skip
        except AppError as exc:
            code = exc.details.get("code") if isinstance(exc.details, dict) and exc.details.get("code") else exc.code
            return RunOutcome(
                RunStatus.FAILED, elapsed(), error_code=code, error_message=exc.message, error_details=exc.details
            )
        except Exception as exc:
            logger.exception("run_crashed", extra={"spec_hash": spec.spec_hash})
            return RunOutcome(
                RunStatus.FAILED, elapsed(), error_code="internal_error",
                error_message=f"Unexpected {type(exc).__name__} while executing the run.",
                error_details={"exception": type(exc).__name__, "detail": str(exc)[:500]},
            )  # fmt: skip

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
