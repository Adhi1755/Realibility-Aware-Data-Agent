"""One entry point for every consumer that needs the dataset the analysis should see."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from app.readiness.transforms import replay
from app.readiness.workspace import load_workspace
from app.services.dataset_loader import load_dataframe


def load_working_dataframe(path: Path, file_type: str, specs: list[dict[str, Any]] | None) -> pd.DataFrame:
    """The validated working dataset. With no approved transformations this is exactly the pre-existing loader's output
    (so behaviour without readiness changes is unchanged); otherwise the stored specs are replayed on the original file."""
    if not specs:
        return load_dataframe(path, file_type)
    return replay(load_workspace(path, file_type), specs).typed
