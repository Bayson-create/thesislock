"""Errors the API turns into a status code and a stable `code` that clients translate."""

from __future__ import annotations


class AppError(Exception):
    status = 400

    def __init__(self, code: str, status: int | None = None, **data: object) -> None:
        super().__init__(code)
        self.code = code
        self.data = data
        if status is not None:
            self.status = status


class NotFound(AppError):
    status = 404


class Conflict(AppError):
    status = 409
