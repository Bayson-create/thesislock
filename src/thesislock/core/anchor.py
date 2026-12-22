"""Find the exact place a suggestion refers to, or refuse.

An edit that cannot be tied to one place in the current text must not be applied: guessing would change a
sentence the author never looked at.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MIN_LOOSE_LENGTH = 12


class AnchorError(ValueError):
    """`reason` is one of: empty, missing, ambiguous."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Anchor:
    start: int
    end: int


def _occurrences(text: str, quote: str) -> list[int]:
    found, at = [], text.find(quote)
    while at >= 0:
        found.append(at)
        at = text.find(quote, at + 1)
    return found


def locate(text: str, quote: str, hint: int | None = None) -> Anchor:
    """Return the unique position of `quote`.

    `hint` is the offset recorded when the quote was taken. Pass it only while the text is still the version
    it was recorded in; it settles repeated passages.
    """
    if not quote.strip():
        raise AnchorError("empty")
    if hint is not None and hint >= 0 and text.startswith(quote, hint):
        return Anchor(hint, hint + len(quote))
    exact = _occurrences(text, quote)
    if len(exact) == 1:
        return Anchor(exact[0], exact[0] + len(quote))
    if len(exact) > 1:
        raise AnchorError("ambiguous")
    words = quote.split()
    if len(" ".join(words)) < MIN_LOOSE_LENGTH:
        raise AnchorError("missing")
    loose = list(re.finditer(r"\s+".join(map(re.escape, words)), text))
    if not loose:
        raise AnchorError("missing")
    if len(loose) > 1:
        raise AnchorError("ambiguous")
    return Anchor(loose[0].start(), loose[0].end())


def splice(text: str, anchor: Anchor, replacement: str) -> str:
    return text[: anchor.start] + replacement + text[anchor.end :]
