"""A checklist of what the text can and cannot establish.

There is deliberately no overall score. Items that need subject knowledge are returned as ``not_judged`` so
that nobody mistakes a clean checklist for a good thesis.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from . import bib, rules

Status = Literal["pass", "attention", "not_judged"]

_SECTIONS = {
    "introduction": r"introduction|引言|绪论",
    "background": r"background|related work|state of the art|literature|相关工作|研究现状|文献综述|背景",
    "methods": r"method|approach|implementation|materials|experiment(?:al)? (?:setup|design)|方法|实验设计|材料",
    "results": r"result|finding|evaluation|结果",
    "conclusion": r"conclusion|summary|outlook|结论|总结|展望",
}
_LIMITATION = re.compile(r"\blimitations?\b|\bthreats? to validity\b|局限|不足之处", re.I)
_FUTURE = re.compile(r"\bfuture (?:work|research|studies)\b|\boutlook\b|未来工作|未来研究|后续研究|展望", re.I)
_QUESTION = re.compile(r"\bresearch questions?\b|\bRQ\s?\d\b|\bhypothes[ei]s\b|研究问题|研究假设", re.I)
_FIGURE = re.compile(r"!\[[^\]]*\]\([^)\s]+?\.(\w+)[^)]*\)|\\includegraphics(?:\[[^\]]*\])?\{[^}]+?\.(\w+)\}")
_VECTOR = {"pdf", "svg", "eps", "tikz"}
MAX_TOP_LEVEL = 8
NOT_JUDGED = ("novelty", "method_fit", "claims_supported", "sources_read")


@dataclass(frozen=True)
class Item:
    id: str
    status: Status
    data: Mapping[str, str | int] = field(default_factory=dict)


def _ratio(id_: str, part: int, whole: int, path: str | None = None) -> Item:
    """`path` is the first file with something left to do."""
    if whole == 0:
        return Item(id_, "not_judged", {"part": 0, "whole": 0})
    if part == whole:
        return Item(id_, "pass", {"part": part, "whole": whole})
    return Item(id_, "attention", {"part": part, "whole": whole, **({"path": path} if path else {})})


def assess(files: Mapping[str, str]) -> list[Item]:
    docs = [rules.document(p, t) for p, t in files.items() if rules.is_document(p)]
    heads = [h for d in docs for h in rules.headings(d)]
    prose = "\n".join(d.prose for d in docs)
    items = []

    missing = [name for name, pattern in _SECTIONS.items() if not any(re.search(pattern, h.title, re.I) for h in heads)]
    items.append(
        Item(
            "structure",
            "attention" if missing else "pass",
            {"part": len(_SECTIONS) - len(missing), "whole": len(_SECTIONS), "missing": ",".join(missing)},
        )
    )
    for id_, pattern in (("question", _QUESTION), ("limitations", _LIMITATION), ("future", _FUTURE)):
        items.append(
            Item(id_, "pass" if pattern.search(prose) else "attention", {"count": len(pattern.findall(prose))})
        )

    top = min((h.level for h in heads), default=0)
    chapters = sum(1 for h in heads if h.level == top)
    items.append(Item("chapters", "pass" if chapters <= MAX_TOP_LEVEL else "attention", {"count": chapters}))

    libraries = {p: t for p, t in files.items() if rules.is_bibliography(p)}
    report = bib.audit({d.path: d.prose for d in docs}, libraries)
    unlisted = next((d.path for d in docs if set(report.missing) & set(bib.cited_keys(d.prose))), None)
    incomplete = next((p for p, t in libraries.items() if any(e.key in report.without_doi for e in bib.parse(t))), None)
    items.append(_ratio("sources_listed", report.cited - len(report.missing), report.cited, unlisted))
    listed = report.cited - len(report.missing)
    items.append(_ratio("doi", listed - len(report.without_doi), listed, incomplete))

    figures = [(d.path, (a or b).lower()) for d in docs for a, b in _FIGURE.findall(d.text)]
    raster = next((path for path, kind in figures if kind not in _VECTOR), None)
    items.append(_ratio("vector_figures", sum(kind in _VECTOR for _, kind in figures), len(figures), raster))
    items += [Item(id_, "not_judged") for id_ in NOT_JUDGED]
    return items
