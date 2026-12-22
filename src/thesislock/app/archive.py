"""Zip import and export for untrusted archives."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping
from pathlib import PurePosixPath

from .errors import AppError

MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_FILES = 400
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MAX_PATH = 240
TEXT_SUFFIXES = {".md", ".tex", ".bib"}


def clean_path(raw: str) -> str:
    """A relative POSIX path that stays inside the project, or an error."""
    path = raw.replace("\\", "/").strip()
    parts = PurePosixPath(path).parts
    if (
        not path
        or len(path) > MAX_PATH
        or path.startswith("/")
        or re.match(r"[A-Za-z]:", path)
        or ".." in parts
        or any(ord(c) < 32 for c in path)
    ):
        raise AppError("bad_path", path=path[:MAX_PATH])
    return str(PurePosixPath(*parts))


def is_text(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in TEXT_SUFFIXES


def read_zip(data: bytes) -> dict[str, str]:
    """Text files of a thesis archive. Other file types are ignored; unsafe archives are refused whole."""
    if len(data) > MAX_ARCHIVE_BYTES:
        raise AppError("archive_too_large", 413)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError) as error:
        raise AppError("bad_archive") from error
    members = [m for m in archive.infolist() if not m.is_dir()]
    if len(members) > MAX_FILES:
        raise AppError("archive_too_many_files", 413)
    files: dict[str, str] = {}
    total = 0
    for member in members:
        path = clean_path(member.filename)
        if path.startswith("__MACOSX/") or PurePosixPath(path).name.startswith("._") or not is_text(path):
            continue
        # The declared size can lie, so the read itself is bounded.
        try:
            with archive.open(member) as stream:
                raw = stream.read(MAX_FILE_BYTES + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError) as error:
            raise AppError("bad_archive", path=path) from error
        total += len(raw)
        if len(raw) > MAX_FILE_BYTES:
            raise AppError("archive_too_large", 413, path=path)
        if total > MAX_TOTAL_BYTES:
            raise AppError("archive_too_large", 413)
        try:
            files[path] = raw.decode("utf-8-sig").replace("\r\n", "\n")
        except UnicodeDecodeError as error:
            raise AppError("not_utf8", path=path) from error
    if not files:
        raise AppError("archive_empty")
    return files


def write_zip(files: Mapping[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[path])
    return buffer.getvalue()
