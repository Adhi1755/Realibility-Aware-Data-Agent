import hashlib
import re
import unicodedata
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.exceptions import FileTooLargeError, InvalidFileError, UnsupportedFileTypeError

CHUNK_SIZE = 1024 * 1024
_MAX_NAME_LENGTH = 255


def sanitize_filename(filename: str | None) -> str:
    """Return a display-safe version of the client filename (never used as a path)."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if len(name) > _MAX_NAME_LENGTH:
        stem, dot, ext = name.rpartition(".")
        name = stem[: _MAX_NAME_LENGTH - len(ext) - 1] + dot + ext
    return name


class FileStorage:
    def __init__(self, upload_dir: Path, max_size_bytes: int, allowed_extensions: tuple[str, ...]) -> None:
        self.upload_dir = upload_dir
        self.max_size_bytes = max_size_bytes
        self.allowed_extensions = allowed_extensions

    def validate_filename(self, filename: str | None) -> tuple[str, str]:
        """Return (safe display name, extension without dot) or raise."""
        safe = sanitize_filename(filename)
        if not safe:
            raise InvalidFileError("A filename is required.")
        ext = Path(safe).suffix.lower()
        if ext not in self.allowed_extensions:
            allowed = ", ".join(self.allowed_extensions)
            raise UnsupportedFileTypeError(f"Unsupported file type '{ext or 'none'}'. Allowed: {allowed}.")
        return safe, ext.lstrip(".")

    async def save(self, upload: UploadFile, file_type: str) -> tuple[str, int]:
        """Stream the upload to disk under a generated name. Returns (stored_filename, size)."""
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid.uuid4().hex}.{file_type}"
        path = self.upload_dir / stored_name
        size = 0
        try:
            with path.open("wb") as out:
                while chunk := await upload.read(CHUNK_SIZE):
                    size += len(chunk)
                    if size > self.max_size_bytes:
                        raise FileTooLargeError(
                            f"File exceeds the maximum size of {self.max_size_bytes // (1024 * 1024)} MB."
                        )
                    out.write(chunk)
            if size == 0:
                raise InvalidFileError("The uploaded file is empty.")
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return stored_name, size

    def path_for(self, stored_name: str) -> Path:
        return self.upload_dir / Path(stored_name).name

    def delete(self, stored_name: str) -> None:
        self.path_for(stored_name).unlink(missing_ok=True)

    def sha256(self, stored_name: str) -> str | None:
        """Content fingerprint of a stored file, or None if the file no longer exists."""
        path = self.path_for(stored_name)
        if not path.is_file():
            return None
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            while chunk := fh.read(CHUNK_SIZE):
                digest.update(chunk)
        return digest.hexdigest()
