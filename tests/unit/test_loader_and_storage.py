import io

import pytest
from fastapi import UploadFile

from app.core.exceptions import (
    EmptyDatasetError,
    FileTooLargeError,
    InvalidFileError,
    UnsupportedFileTypeError,
)
from app.services.dataset_loader import load_dataframe
from app.services.file_storage import sanitize_filename


def test_load_csv(tmp_path, sample_csv):
    p = tmp_path / "a.csv"
    p.write_bytes(sample_csv)
    df = load_dataframe(p, "csv")
    assert df.shape == (6, 5)


def test_load_csv_latin1(tmp_path):
    p = tmp_path / "a.csv"
    p.write_bytes("name,v\ncaf\xe9,1\n".encode("latin-1"))
    assert load_dataframe(p, "csv")["name"][0] == "café"


def test_load_xlsx(tmp_path, sample_xlsx):
    p = tmp_path / "a.xlsx"
    p.write_bytes(sample_xlsx)
    assert load_dataframe(p, "xlsx").shape == (4, 2)


@pytest.mark.parametrize("content", [b"", b"a,b,c\n"])
def test_empty_csv(tmp_path, content):
    p = tmp_path / "e.csv"
    p.write_bytes(content)
    with pytest.raises(EmptyDatasetError):
        load_dataframe(p, "csv")


def test_fake_xlsx_rejected(tmp_path):
    p = tmp_path / "f.xlsx"
    p.write_bytes(b"this is not a workbook")
    with pytest.raises(InvalidFileError):
        load_dataframe(p, "xlsx")


def test_binary_csv_rejected(tmp_path):
    p = tmp_path / "b.csv"
    p.write_bytes(b"\x89PNG\r\n\x00\x00\x00binary")
    with pytest.raises(InvalidFileError):
        load_dataframe(p, "csv")


def test_sanitize_filename():
    assert sanitize_filename("../../etc/passwd.csv") == "passwd.csv"
    assert sanitize_filename("C:\\x\\data.csv") == "data.csv"
    assert sanitize_filename("a\x00b.csv") == "ab.csv"


def test_validate_filename(storage):
    assert storage.validate_filename("My Data.CSV") == ("My Data.CSV", "csv")
    with pytest.raises(UnsupportedFileTypeError):
        storage.validate_filename("x.exe")
    with pytest.raises(InvalidFileError):
        storage.validate_filename(None)


async def test_save_generates_unique_names_and_enforces_limit(storage):
    def up(data: bytes) -> UploadFile:
        return UploadFile(io.BytesIO(data), filename="same.csv")

    n1, _ = await storage.save(up(b"a\n1\n"), "csv")
    n2, size = await storage.save(up(b"a\n1\n"), "csv")
    assert n1 != n2 and size == 4
    assert (storage.upload_dir / n1).exists()

    with pytest.raises(FileTooLargeError):
        await storage.save(up(b"x" * (storage.max_size_bytes + 1)), "csv")
    assert len(list(storage.upload_dir.iterdir())) == 2  # oversize file cleaned up

    with pytest.raises(InvalidFileError):
        await storage.save(up(b""), "csv")
