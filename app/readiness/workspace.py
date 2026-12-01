"""The Workspace pairs the raw text view of a dataset with its typed (analysis) view.

* `raw`   — every cell as text exactly as in the file (CSV: no NA conversion; XLSX: cell values rendered as text).
* `typed` — what the existing loader produces (pandas inference); this is what the analysis engine consumes.

Both frames share one row index. Transformations read conversions from `raw` (so "00125" is never already `125`) and write
the result into `typed`; row-removing transformations filter both frames together.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from app.core.exceptions import InvalidFileError
from app.services.dataset_loader import _parse_file, finalize_frame


@dataclass
class Workspace:
    raw: pd.DataFrame
    typed: pd.DataFrame
    duplicate_header_names: list[str]
    empty_rows_dropped: int = 0

    def copy(self) -> "Workspace":
        return Workspace(self.raw.copy(), self.typed.copy(), list(self.duplicate_header_names), self.empty_rows_dropped)

    def filter_rows(self, keep: pd.Series) -> None:
        keep = keep.reindex(self.typed.index, fill_value=False)
        self.raw = self.raw[keep].reset_index(drop=True)
        self.typed = self.typed[keep].reset_index(drop=True)


def _xlsx_cell(v: object) -> object:
    if v is None or (isinstance(v, float) and v != v):
        return None
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
    return str(v)


def _header_duplicates(path: Path, file_type: str) -> list[str]:
    try:
        if file_type == "csv":
            with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                header = next(csv.reader(fh), [])
        else:
            from openpyxl import load_workbook

            wb = load_workbook(path, read_only=True)
            header = [str(c) if c is not None else "" for c in next(wb.active.iter_rows(max_row=1, values_only=True), [])]
            wb.close()
    except Exception:  # header inspection is best-effort; parsing errors are reported by the loader
        return []
    seen: set[str] = set()
    dup: list[str] = []
    for h in (str(x).strip() for x in header):
        if h in seen and h not in dup:
            dup.append(h)
        seen.add(h)
    return dup


def _read_raw(path: Path, file_type: str) -> pd.DataFrame:
    if file_type == "csv":
        try:
            return pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False, na_filter=False, low_memory=False)
        except UnicodeDecodeError:
            return pd.read_csv(path, encoding="latin-1", dtype=str, keep_default_na=False, na_filter=False, low_memory=False)
    df = pd.read_excel(path, engine="openpyxl", dtype=object, keep_default_na=False, na_filter=False)
    return df.map(_xlsx_cell) if hasattr(df, "map") else df.applymap(_xlsx_cell)


def load_workspace(path: Path, file_type: str) -> Workspace:
    """Parse the original file into aligned raw/typed frames. Raises the loader's usual InvalidFile/EmptyDataset errors."""
    typed0 = _parse_file(path, file_type)
    typed, keep = finalize_frame(typed0)
    try:
        raw0 = _read_raw(path, file_type)
    except Exception as exc:
        raise InvalidFileError(f"The file could not be parsed as {file_type.upper()}.") from exc
    if len(raw0) != len(typed0):  # parsers disagreed about the row count: refuse rather than misalign values
        raise InvalidFileError("The file could not be read consistently; please check its formatting.")
    raw = raw0[keep.to_numpy()].reset_index(drop=True)
    raw.columns = typed.columns
    return Workspace(raw=raw, typed=typed, duplicate_header_names=_header_duplicates(path, file_type), empty_rows_dropped=int((~keep).sum()))


def specs_fingerprint(original_sha256: str | None, specs: list[dict[str, Any]]) -> str:
    payload = json.dumps({"base": original_sha256, "specs": specs}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()
