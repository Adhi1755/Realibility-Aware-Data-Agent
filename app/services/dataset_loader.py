"""Load an uploaded CSV/XLSX file into a DataFrame and validate it."""

from pathlib import Path

import pandas as pd
from pandas.errors import EmptyDataError

from app.core.exceptions import EmptyDatasetError, InvalidFileError

XLSX_MAGIC = b"PK\x03\x04"


def _read_csv(path: Path) -> pd.DataFrame:
    with path.open("rb") as fh:
        if b"\x00" in fh.read(8192):
            raise InvalidFileError("File does not look like a text CSV.")
    try:
        return pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="latin-1", low_memory=False)


def _read_xlsx(path: Path) -> pd.DataFrame:
    with path.open("rb") as fh:
        if fh.read(4) != XLSX_MAGIC:
            raise InvalidFileError("File is not a valid XLSX workbook.")
    return pd.read_excel(path, engine="openpyxl")


def _parse_file(path: Path, file_type: str) -> pd.DataFrame:
    try:
        return _read_csv(path) if file_type == "csv" else _read_xlsx(path)
    except InvalidFileError:
        raise
    except EmptyDataError as exc:
        raise EmptyDatasetError("The file contains no data.") from exc
    except Exception as exc:  # parsers (pandas, openpyxl, zipfile) raise assorted types on corrupt files
        raise InvalidFileError(f"The file could not be parsed as {file_type.upper()}.") from exc


def finalize_frame(df: pd.DataFrame) -> tuple[pd.DataFrame, "pd.Series"]:
    """Drop fully empty rows and normalise column names. Returns (frame, boolean keep-mask over the input rows)."""
    keep = df.notna().any(axis=1)
    out = df[keep]
    if out.shape[1] == 0 or out.shape[0] == 0:
        raise EmptyDatasetError("The dataset has no rows or no columns.")
    out = out.copy()
    out.columns = [str(c) for c in out.columns]
    return out.reset_index(drop=True), keep


def load_dataframe(path: Path, file_type: str) -> pd.DataFrame:
    """Read the file, raising InvalidFileError / EmptyDatasetError on bad input.

    `file_type` is the lowercase extension without the dot ("csv" or "xlsx").
    """
    return finalize_frame(_parse_file(path, file_type))[0]
