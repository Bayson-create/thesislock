"""BibTeX reading and citation checks."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field

from .lock import protected_tokens

_ENTRY = re.compile(r"@(\w+)\s*[{(]\s*([^,\s}]+)\s*,")
_FIELD = re.compile(r"\s*,?\s*([A-Za-z][\w-]*)\s*=\s*")
_IGNORED = {"comment", "string", "preamble"}
# Reports, theses and web pages often have no DOI, so its absence says nothing there.
_EXPECTS_DOI = {"article", "inproceedings", "conference", "incollection"}


@dataclass(frozen=True)
class Entry:
    key: str
    kind: str
    start: int
    end: int
    head_end: int
    fields: Mapping[str, str] = field(default_factory=dict)

    def plain(self, name: str) -> str:
        return re.sub(r"[{}]", "", self.fields.get(name, "")).strip()


def _value(text: str, at: int) -> tuple[str, int]:
    """Read one field value: braced, quoted or bare."""
    if at < len(text) and text[at] in '{"':
        opener, depth, index = text[at], 0, at
        while index < len(text):
            char = text[index]
            if char == "\\":
                index += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            if (opener == "{" and depth == 0) or (opener == '"' and char == '"' and index > at and depth == 0):
                return text[at + 1 : index], index + 1
            index += 1
        return text[at + 1 :], len(text)
    match = re.compile(r"[^,}\n]*").match(text, at)
    return (match.group(0).strip(), match.end()) if match else ("", at)


def parse(text: str) -> list[Entry]:
    entries = []
    at = 0
    while match := _ENTRY.search(text, at):
        kind, key = match.group(1).lower(), match.group(2)
        at = match.end()
        if kind in _IGNORED:
            continue
        fields: dict[str, str] = {}
        while found := _FIELD.match(text, at):
            value, at = _value(text, found.end())
            fields[found.group(1).lower()] = " ".join(value.split())
        close = re.compile(r"[\s,]*[})]").match(text, at)
        end = close.end() if close else at
        entries.append(Entry(key, kind, match.start(), end, match.end(), fields))
        at = max(end, match.end())
    return entries


def cited_keys(text: str) -> Counter[str]:
    return Counter(t.value[1:] for t in protected_tokens(text) if t.kind == "citation" and t.value.startswith("@"))


def title_key(title: str) -> str:
    """Normalised title for exact comparison: case, accents, braces and punctuation removed."""
    plain = unicodedata.normalize("NFKD", re.sub(r"<[^>]+>|\\[a-zA-Z]+|[{}]", "", title))
    return re.sub(r"[^\w]+", " ", "".join(c for c in plain if not unicodedata.combining(c))).strip().lower()


def with_doi(entry: Entry, doi: str) -> str:
    """The text to insert right after the entry key."""
    return f"\n  doi = {{{doi}}},"


@dataclass(frozen=True)
class BibReport:
    entries: int
    cited: int
    missing: tuple[str, ...]
    unused: tuple[str, ...]
    duplicates: tuple[str, ...]
    without_doi: tuple[str, ...]


def audit(documents: Mapping[str, str], bibliographies: Mapping[str, str]) -> BibReport:
    entries = [e for text in bibliographies.values() for e in parse(text)]
    keys = Counter(e.key for e in entries)
    cited: Counter[str] = Counter()
    for text in documents.values():
        cited.update(cited_keys(text))
    cited.pop("*", None)
    return BibReport(
        entries=len(entries),
        cited=len(cited),
        missing=tuple(sorted(k for k in cited if k not in keys)),
        unused=tuple(sorted(k for k in keys if k not in cited)),
        duplicates=tuple(sorted(k for k, n in keys.items() if n > 1)),
        without_doi=tuple(
            sorted({e.key for e in entries if e.key in cited and e.kind in _EXPECTS_DOI and not e.fields.get("doi")})
        ),
    )
