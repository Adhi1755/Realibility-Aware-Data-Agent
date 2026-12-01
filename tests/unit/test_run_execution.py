import time

import numpy as np
import pandas as pd
import pytest

from app.core.exceptions import AnalysisExecutionError
from app.schemas.analysis import AnalysisPlan
from app.schemas.multiverse import RunStatus
from app.schemas.specification import AnalysisSpecification
from app.services.run_execution import SpecificationRunner
from tests.fakes import plan_dict

PLAN = AnalysisPlan.model_validate(plan_dict())
SPEC = AnalysisSpecification(model="simple_linear_regression", target="sales", predictor="advertising")


@pytest.fixture
def df():
    rng = np.random.default_rng(0)
    x = rng.uniform(0, 10, 50)
    return pd.DataFrame({"advertising": x, "sales": 3 * x + rng.normal(size=50)})


async def test_success_uses_the_phase2_executor(df):
    out = await SpecificationRunner().run(df, PLAN, SPEC)
    assert out.status is RunStatus.COMPLETED and out.error_code is None
    assert out.result.effect_estimate == pytest.approx(3, abs=0.3) and out.duration_ms > 0


async def test_domain_error_is_captured_with_its_code(df):
    def compute(*_):
        raise AnalysisExecutionError("nope", details={"code": "zero_variance", "column": "x"})

    out = await SpecificationRunner(compute=compute).run(df, PLAN, SPEC)
    assert out.status is RunStatus.FAILED and out.error_code == "zero_variance"
    assert out.error_details["column"] == "x" and out.result is None


async def test_unexpected_exception_is_captured_not_raised(df):
    def compute(*_):
        raise ZeroDivisionError("boom")

    out = await SpecificationRunner(compute=compute).run(df, PLAN, SPEC)
    assert out.status is RunStatus.FAILED and out.error_code == "internal_error"
    assert out.error_details["exception"] == "ZeroDivisionError"


async def test_timeout(df):
    def compute(*_):
        time.sleep(0.5)

    out = await SpecificationRunner(timeout_seconds=0.05, compute=compute).run(df, PLAN, SPEC)
    assert out.status is RunStatus.FAILED and out.error_code == "run_timeout"
