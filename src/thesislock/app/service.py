"""Use cases. The lock is applied here, on the server, so no client can skip it."""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

import httpx

from ..core import bib, rubric, rules
from ..core.anchor import Anchor, AnchorError, locate, splice
from ..core.lock import Report, compare, protected_tokens
from . import archive, crossref
from .errors import AppError, Conflict
from .model import Model
from .store import Row, Store

MAX_PASSAGE = 12_000
MAX_CLOSED = 30
REVIEW_CHUNK = 12_000
REVIEW_LIMIT = 12


def _found(text: str, passage: str) -> bool:
    try:
        locate(text, passage)
    except AnchorError:
        return False
    return True


class Service:
    def __init__(
        self, store: Store, model: Model | None = None, crossref_transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.store = store
        self.model = model
        self._crossref_transport = crossref_transport

    # projects and files

    def import_archive(self, name: str, data: bytes) -> Row:
        wanted = name.strip()[:120] or "Thesis"
        taken = {str(p["name"]) for p in self.store.projects()}
        name, n = wanted, 2
        while name in taken:  # two theses with one name invite deleting the wrong one
            name, n = f"{wanted} ({n})", n + 1
        return self.store.create_project(name, archive.read_zip(data))

    def export_archive(self, project_id: str) -> bytes:
        return archive.write_zip(self.store.contents(project_id))

    def overview(self, project_id: str) -> dict[str, Any]:
        rows = self.store.files(project_id)
        found = rules.check({r["path"]: r["content"] for r in rows})
        waiting = self.store.suggestions(project_id)
        return {
            "project": self.store.project(project_id),
            "files": [
                {
                    "path": r["path"],
                    "version": r["version"],
                    "errors": sum(f.severity == "error" for f in found.get(r["path"], [])),
                    "warnings": sum(f.severity == "warning" for f in found.get(r["path"], [])),
                    "issues": len(found.get(r["path"], [])),
                    "fixes": sum(f.fix is not None for f in found.get(r["path"], [])),
                    "suggestions": sum(s["path"] == r["path"] for s in waiting),
                    "blocked": sum(s["path"] == r["path"] and _lock(s).verdict == "blocked" for s in waiting),
                }
                for r in rows
            ],
        }

    def findings(self, project_id: str, path: str) -> dict[str, Any]:
        row = self.store.file(project_id, path)
        found = rules.check(self.store.contents(project_id)).get(path, [])
        locks = protected_tokens(row["content"]) if rules.is_document(path) else []
        return {
            "version": row["version"],
            "findings": [asdict(f) for f in found],
            "locks": [[t.start, t.end] for t in locks],
        }

    def checklist(self, project_id: str) -> list[dict[str, Any]]:
        return [asdict(item) for item in rubric.assess(self.store.contents(project_id))]

    def restore(self, project_id: str, path: str, version: int, base_version: int) -> Row:
        old = self.store.version(project_id, path, version)
        return self.store.save(project_id, path, old["content"], base_version, f"restore:{version}")

    def fix(self, project_id: str, path: str, rule: str, start: int, base_version: int) -> Row:
        """Apply the automatic fix of one finding. The finding is recomputed, never taken from the client."""
        with self.store.transaction():
            row = self._at_version(project_id, path, base_version)
            found = rules.check(self.store.contents(project_id)).get(path, [])
            finding = next((f for f in found if f.rule == rule and f.start == start and f.fix is not None), None)
            if finding is None or finding.fix is None:
                raise Conflict("finding_gone")
            text = splice(row["content"], Anchor(finding.start, finding.end), finding.fix)
            return self.store.save(project_id, path, text, base_version, f"fix:{rule}")

    def _at_version(self, project_id: str, path: str, version: int) -> Row:
        row = self.store.file(project_id, path)
        if row["version"] != version:
            raise Conflict("version_conflict", version=row["version"])
        return row

    # suggestions

    @staticmethod
    def _view(row: Row) -> dict[str, Any]:
        return {
            **row,
            "confirmed": bool(row["confirmed"]),
            "lock": asdict(_lock(row)),
        }

    def suggestions(self, project_id: str, path: str) -> list[dict[str, Any]]:
        """Open suggestions that still have a place in the text. The others wait as stale until it is back."""
        current = self.store.file(project_id, path)
        for row in self.store.suggestions(project_id, path, "stale"):
            # Without a time it was replaced by a newer rewrite and stays away.
            if row["resolved_at"] and _found(current["content"], row["original"]):
                self.store.reopen_suggestion(row["id"])
        views = []
        for row in self.store.suggestions(project_id, path):
            try:
                anchor = self._anchor(current, row)
            except AnchorError:
                self.store.resolve_suggestion(row["id"], "stale")
                continue
            views.append({**self._view(row), "start": anchor.start, "end": anchor.end})
        return sorted(views, key=lambda v: v["start"])

    @staticmethod
    def _anchor(current: Row, row: Row) -> Anchor:
        hint = row["start"] if current["version"] == row["base_version"] else None
        return locate(current["content"], row["original"], hint)

    def _passage(self, project_id: str, path: str, start: int, end: int, base_version: int) -> tuple[Row, str]:
        row = self._at_version(project_id, path, base_version)
        if not 0 <= start < end <= len(row["content"]):
            raise AppError("bad_selection")
        passage = row["content"][start:end]
        if not passage.strip():
            raise AppError("bad_selection")
        if len(passage) > MAX_PASSAGE:
            raise AppError("passage_too_long", 413)
        return row, passage

    def _propose(self, row: Row, original: str, replacement: str, start: int, source: str, note: str = "") -> Row:
        if original == replacement:
            raise AppError("no_change")
        return self.store.add_suggestion(
            row["project_id"], row["path"], original=original, replacement=replacement, start=start,
            base_version=row["version"], source=source, note=note,
        )  # fmt: skip

    def propose(
        self, project_id: str, path: str, start: int, end: int, replacement: str, base_version: int, parent: str = ""
    ) -> dict[str, Any]:
        """A rewrite that the author wrote or pasted from any tool. A corrected model answer stays a model answer."""
        if len(replacement) > MAX_PASSAGE:
            raise AppError("passage_too_long", 413)
        row, passage = self._passage(project_id, path, start, end, base_version)
        made = self.store.suggestion(project_id, parent)["source"] if parent else "author"
        return self._view(self._propose(row, passage, replacement, start, "model" if made == "model" else "author"))

    def accept(self, project_id: str, suggestion_id: str, *, confirm: bool = False) -> Row:
        with self.store.transaction():
            row = self.store.suggestion(project_id, suggestion_id)
            if row["status"] != "open":
                raise Conflict("suggestion_closed")
            report = _lock(row)
            if report.verdict == "blocked":
                raise Conflict("facts_changed", lock=asdict(report))
            if report.verdict == "confirm" and not confirm:
                raise Conflict("needs_confirmation", lock=asdict(report))
            current = self.store.file(project_id, row["path"])
            try:
                anchor = self._anchor(current, row)
            except AnchorError as error:
                raise Conflict("anchor_" + error.reason) from error
            text = splice(current["content"], anchor, row["replacement"])
            saved = self.store.save(project_id, row["path"], text, current["version"], f"suggestion:{row['source']}")
            self.store.resolve_suggestion(suggestion_id, "accepted", confirmed=report.verdict == "confirm")
            self._shift(project_id, row["path"], current["version"], saved["version"], anchor, row["replacement"])
            return saved

    def closed(self, project_id: str, path: str) -> list[dict[str, Any]]:
        """Rewrites that are no longer open, the latest first. `lost` ones have no place in the text at present."""
        self.suggestions(project_id, path)  # Clients ask for both lists at once, so either call sorts them.
        text = self.store.file(project_id, path)["content"]
        rows = [r for s in ("accepted", "dismissed", "stale") for r in self.store.suggestions(project_id, path, s)]
        # A rewrite that a newer one for the same passage replaced is not worth a line of its own.
        rows = [r for r in rows if r["resolved_at"]]
        views = []
        for row in sorted(rows, key=lambda r: str(r["resolved_at"]), reverse=True)[:MAX_CLOSED]:
            passage = row["replacement" if row["status"] == "accepted" else "original"]
            views.append({**self._view(row), "lost": not _found(text, passage)})
        return views

    def withdraw(self, project_id: str, suggestion_id: str) -> Row:
        """Take back one accepted or dismissed rewrite and leave every later edit alone."""
        with self.store.transaction():
            row = self.store.suggestion(project_id, suggestion_id)
            current = self.store.file(project_id, row["path"])
            if row["status"] == "accepted":
                try:
                    anchor = locate(current["content"], row["replacement"])
                except AnchorError as error:
                    raise Conflict("anchor_" + error.reason) from error
                text = splice(current["content"], anchor, row["original"])
                saved = self.store.save(project_id, row["path"], text, current["version"], "withdraw")
                self._shift(project_id, row["path"], current["version"], saved["version"], anchor, row["original"])
                current = saved
            else:
                try:
                    locate(current["content"], row["original"])
                except AnchorError as error:
                    raise Conflict("anchor_" + error.reason) from error
            self.reopen(project_id, suggestion_id)
            return current

    def versions(self, project_id: str, path: str) -> list[dict[str, Any]]:
        """Every version with the first words that it changed."""
        rows = self.store.versions(project_id, path)
        older = [row["content"] for row in rows[1:]] + [None]
        return [
            {
                **{key: value for key, value in row.items() if key != "content"},
                "excerpt": "" if before is None else _excerpt(before, row["content"]),
            }
            for row, before in zip(rows, older, strict=True)
        ]

    def _shift(self, project_id: str, path: str, old: int, new: int, anchor: Anchor, replacement: str) -> None:
        """Keep the offsets of the other open suggestions valid after an accepted edit."""
        delta = len(replacement) - (anchor.end - anchor.start)
        for row in self.store.suggestions(project_id, path):
            end = row["start"] + len(row["original"])
            if row["base_version"] != old:
                continue
            if row["start"] >= anchor.end:
                self.store.move_suggestion(row["id"], row["start"] + delta, new)
            elif end <= anchor.start:
                self.store.move_suggestion(row["id"], row["start"], new)

    def dismiss(self, project_id: str, suggestion_id: str) -> None:
        with self.store.transaction():
            if self.store.suggestion(project_id, suggestion_id)["status"] != "open":
                raise Conflict("suggestion_closed")
            self.store.resolve_suggestion(suggestion_id, "dismissed")

    def reopen(self, project_id: str, suggestion_id: str) -> None:
        """Take back an accept or a dismissal. The passage is searched again, so older offsets do no harm."""
        with self.store.transaction():
            if self.store.suggestion(project_id, suggestion_id)["status"] == "open":
                raise Conflict("suggestion_closed")
            self.store.reopen_suggestion(suggestion_id)

    # model and network, both only on request

    def _require_model(self) -> Model:
        if self.model is None:
            raise AppError("model_not_configured")
        return self.model

    async def edit(
        self, project_id: str, path: str, start: int, end: int, instruction: str, base_version: int
    ) -> dict[str, Any]:
        model = self._require_model()
        row, passage = self._passage(project_id, path, start, end, base_version)
        context = row["content"][max(0, start - 800) : end + 800]
        revised, reason = await model.edit(passage, instruction.strip()[:500], context)
        # The author may have saved while the model was answering.
        self._at_version(project_id, path, base_version)
        return self._view(self._propose(row, passage, revised, start, "model", reason))

    async def review(self, project_id: str, path: str) -> dict[str, int]:
        model = self._require_model()
        row = self.store.file(project_id, path)
        if not rules.is_document(path):
            raise AppError("not_a_document")
        added = dropped = 0
        for chunk in _chunks(row["content"], REVIEW_CHUNK)[:4]:
            for original, revised, reason in await model.review(chunk, REVIEW_LIMIT):
                self._at_version(project_id, path, row["version"])
                try:
                    anchor = locate(row["content"], original)
                    exact = row["content"][anchor.start : anchor.end]
                    self._propose(row, exact, revised, anchor.start, "model", reason)
                    added += 1
                except (AnchorError, AppError):
                    dropped += 1
        return {"added": added, "dropped": dropped}

    async def find_dois(self, project_id: str) -> dict[str, int]:
        """Ask Crossref about cited entries without a DOI and store certain matches as suggestions."""
        rows = {r["path"]: r for r in self.store.files(project_id)}
        texts = {p: r["content"] for p, r in rows.items()}
        documents = {p: t for p, t in texts.items() if rules.is_document(p)}
        bibs = {p: t for p, t in texts.items() if rules.is_bibliography(p)}
        wanted = set(bib.audit(documents, bibs).without_doi)
        checked = added = failed = 0
        for path, text in bibs.items():
            entries = [e for e in bib.parse(text) if e.key in wanted]
            found, failures = await crossref.find_dois(entries, self._crossref_transport)
            checked += len(entries)
            failed += failures
            for entry in entries:
                if entry.key in found:
                    head = text[entry.start : entry.head_end]
                    row = self._at_version(project_id, path, rows[path]["version"])
                    self._propose(row, head, head + bib.with_doi(entry, found[entry.key]), entry.start, "crossref")
                    added += 1
        return {"checked": checked, "added": added, "failed": failed}


def _lock(row: Row) -> Report:
    """The lock verdict of a suggestion.

    A DOI suggestion adds a link on purpose. Only this server creates that source, and only an insertion of
    exactly one DOI field after an untouched entry head is let through.
    """
    original, replacement = str(row["original"]), str(row["replacement"])
    if row["source"] == "crossref" and replacement.startswith(original):
        inserted = replacement[len(original) :]
        if re.fullmatch(r"\n  doi = \{10\.\d{4,9}/[^\s{}]+\},", inserted):
            return compare(original, original)
    return compare(original, replacement)


def _excerpt(before: str, after: str, size: int = 60) -> str:
    start = next(
        (i for i, (a, b) in enumerate(zip(before, after, strict=False)) if a != b), min(len(before), len(after))
    )
    text = after if start < len(after) else before
    # Begin with a whole word, at most a few characters earlier.
    head = max(text.rfind(" ", 0, start), text.rfind("\n", 0, start)) + 1
    head = head if start - head < 20 else start
    return " ".join(text[head : head + size].split())


def _chunks(text: str, size: int) -> list[str]:
    """Split at blank lines so that no sentence is cut."""
    chunks, current = [], ""
    for part in re.split(r"(?<=\n)\s*\n", text):
        if current and len(current) + len(part) > size:
            chunks.append(current)
            current = ""
        current += part + "\n\n"
    if current.strip():
        chunks.append(current)
    return chunks
