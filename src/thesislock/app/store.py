"""SQLite persistence. Every write to a file appends a version in the same transaction."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errors import Conflict, NotFound

Row = dict[str, Any]
SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  path TEXT NOT NULL, content TEXT NOT NULL, version INTEGER NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (project_id, path)
);
CREATE TABLE IF NOT EXISTS versions (
  project_id TEXT NOT NULL, path TEXT NOT NULL, version INTEGER NOT NULL,
  content TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, path, version),
  FOREIGN KEY (project_id, path) REFERENCES files(project_id, path) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS suggestions (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, path TEXT NOT NULL,
  original TEXT NOT NULL, replacement TEXT NOT NULL, note TEXT NOT NULL, source TEXT NOT NULL,
  start INTEGER NOT NULL, base_version INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'accepted', 'dismissed', 'stale')),
  confirmed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, resolved_at TEXT,
  FOREIGN KEY (project_id, path) REFERENCES files(project_id, path) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS suggestions_open ON suggestions (project_id, path, status);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """One connection guarded by a lock: a single-user tool does not need a pool."""

    def __init__(self, path: Path | str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._mutex = threading.RLock()
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(_SCHEMA)
        self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._mutex:
            if self._db.in_transaction:
                yield
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _all(self, sql: str, *params: object) -> list[Row]:
        with self._mutex:
            return [dict(row) for row in self._db.execute(sql, params).fetchall()]

    def _one(self, sql: str, *params: object) -> Row | None:
        rows = self._all(sql, *params)
        return rows[0] if rows else None

    def _run(self, sql: str, *params: object) -> int:
        with self._mutex:
            return self._db.execute(sql, params).rowcount

    # projects

    def projects(self) -> list[Row]:
        return self._all(
            "SELECT p.*, count(f.path) AS files FROM projects p LEFT JOIN files f ON f.project_id = p.id"
            " GROUP BY p.id ORDER BY p.created_at DESC, p.rowid DESC"
        )

    def project(self, project_id: str) -> Row:
        row = self._one("SELECT * FROM projects WHERE id = ?", project_id)
        if not row:
            raise NotFound("project_not_found")
        return row

    def create_project(self, name: str, files: Mapping[str, str]) -> Row:
        project_id, stamp = uuid.uuid4().hex[:12], now()
        with self.transaction():
            self._run("INSERT INTO projects VALUES (?, ?, ?)", project_id, name, stamp)
            for path, content in files.items():
                self._run("INSERT INTO files VALUES (?, ?, ?, 1, ?)", project_id, path, content, stamp)
                self._run("INSERT INTO versions VALUES (?, ?, 1, ?, 'import', ?)", project_id, path, content, stamp)
        return self.project(project_id)

    def delete_project(self, project_id: str) -> None:
        if not self._run("DELETE FROM projects WHERE id = ?", project_id):
            raise NotFound("project_not_found")

    # files

    def files(self, project_id: str) -> list[Row]:
        self.project(project_id)
        return self._all("SELECT * FROM files WHERE project_id = ? ORDER BY path", project_id)

    def contents(self, project_id: str) -> dict[str, str]:
        return {row["path"]: row["content"] for row in self.files(project_id)}

    def file(self, project_id: str, path: str) -> Row:
        row = self._one("SELECT * FROM files WHERE project_id = ? AND path = ?", project_id, path)
        if not row:
            raise NotFound("file_not_found")
        return row

    def save(self, project_id: str, path: str, content: str, base_version: int, reason: str) -> Row:
        """Write a new version, or refuse when someone else has written since `base_version`."""
        with self.transaction():
            current = self.file(project_id, path)
            if current["version"] != base_version:
                raise Conflict("version_conflict", version=current["version"])
            if current["content"] == content:
                return current
            version, stamp = base_version + 1, now()
            self._run(
                "UPDATE files SET content = ?, version = ?, updated_at = ? WHERE project_id = ? AND path = ?",
                content, version, stamp, project_id, path,
            )  # fmt: skip
            self._run(
                "INSERT INTO versions VALUES (?, ?, ?, ?, ?, ?)", project_id, path, version, content, reason, stamp
            )
            return self.file(project_id, path)

    def versions(self, project_id: str, path: str) -> list[Row]:
        self.file(project_id, path)
        return self._all(
            "SELECT version, reason, created_at, length(content) AS size, content FROM versions"
            " WHERE project_id = ? AND path = ? ORDER BY version DESC",
            project_id, path,
        )  # fmt: skip

    def version(self, project_id: str, path: str, version: int) -> Row:
        row = self._one(
            "SELECT * FROM versions WHERE project_id = ? AND path = ? AND version = ?", project_id, path, version
        )
        if not row:
            raise NotFound("version_not_found")
        return row

    # suggestions

    def add_suggestion(
        self, project_id: str, path: str, *, original: str, replacement: str, start: int, base_version: int,
        source: str, note: str = "",
    ) -> Row:  # fmt: skip
        """A newer proposal for the same passage replaces the older open one, which then has no `resolved_at`."""
        suggestion_id, stamp = uuid.uuid4().hex, now()
        with self.transaction():
            self._run(
                "UPDATE suggestions SET status = 'stale' WHERE project_id = ? AND path = ?"
                " AND original = ? AND start = ? AND status = 'open'",
                project_id, path, original, start,
            )  # fmt: skip
            self._run(
                "INSERT INTO suggestions (id, project_id, path, original, replacement, note, source, start,"
                " base_version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                suggestion_id, project_id, path, original, replacement, note, source, start, base_version, stamp,
            )  # fmt: skip
        return self.suggestion(project_id, suggestion_id)

    def suggestion(self, project_id: str, suggestion_id: str) -> Row:
        row = self._one("SELECT * FROM suggestions WHERE project_id = ? AND id = ?", project_id, suggestion_id)
        if not row:
            raise NotFound("suggestion_not_found")
        return row

    def suggestions(self, project_id: str, path: str | None = None, status: str = "open") -> list[Row]:
        sql = "SELECT * FROM suggestions WHERE project_id = ? AND status = ?"
        params: list[object] = [project_id, status]
        if path is not None:
            sql += " AND path = ?"
            params.append(path)
        return self._all(sql + " ORDER BY start, created_at", *params)

    def resolve_suggestion(self, suggestion_id: str, status: str, *, confirmed: bool = False) -> None:
        self._run(
            "UPDATE suggestions SET status = ?, confirmed = ?, resolved_at = ? WHERE id = ?",
            status, int(confirmed), now(), suggestion_id,
        )  # fmt: skip

    def reopen_suggestion(self, suggestion_id: str) -> None:
        self._run(
            "UPDATE suggestions SET status = 'open', confirmed = 0, resolved_at = NULL, base_version = 0 WHERE id = ?",
            suggestion_id,
        )

    def move_suggestion(self, suggestion_id: str, start: int, base_version: int) -> None:
        self._run("UPDATE suggestions SET start = ?, base_version = ? WHERE id = ?", start, base_version, suggestion_id)
