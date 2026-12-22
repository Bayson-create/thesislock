"""Deterministic writing rules with stable identifiers.

A rule reports a position, never a judgement about the science. Messages live in the clients, keyed by rule
id, so this module carries no user-facing language. Every automatic fix must pass the fact lock; a test
enforces that.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Literal

from . import bib

Severity = Literal["error", "warning", "info"]

LONG_SENTENCE_WORDS = 35
LONG_SENTENCE_CHARS = 90
MIN_END_CITED_SENTENCES = 3


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: Severity
    start: int
    end: int
    data: Mapping[str, str | int] = field(default_factory=dict)
    fix: str | None = None


@dataclass(frozen=True)
class Document:
    path: str
    text: str
    prose: str
    latex: bool


RULES: dict[str, Severity] = {
    "CIT001": "warning", "CIT002": "info", "CIT003": "error", "CIT004": "info", "CIT005": "error", "CIT006": "info",
    "FMT001": "warning", "FMT002": "info", "FMT003": "info", "FMT004": "warning", "FMT005": "error",
    "FMT006": "warning", "FMT007": "error", "FMT008": "error",
    "STY001": "warning", "STY002": "info", "STY003": "info", "STY004": "info", "STY005": "warning",
    "STY006": "info", "STY007": "warning", "STY008": "info",
    "ZH001": "warning", "ZH002": "warning", "ZH003": "info", "ZH004": "warning",
}  # fmt: skip

_MD_HIDDEN = re.compile(
    r"\A---\n.*?\n---\n|```.*?```|~~~.*?~~~|`[^`\n]+`|<!--.*?-->|\$\$.+?\$\$|(?<!\\)\$(?!\s)[^$\n]+?(?<!\s)\$(?!\d)"
    r"|!\[[^\]]*\]\([^)]*\)|(?<=\])\([^)\s]*\)|https?://\S+|^\s*\|.*$",
    re.S | re.M,
)
_TEX_HIDDEN = re.compile(
    r"(?<!\\)%[^\n]*|\\begin\{(equation|align|gather|verbatim|lstlisting|tabular)(\*?)\}.*?\\end\{\1\2\}"
    r"|\\\[.+?\\\]|\\\(.+?\\\)|(?<!\\)\$[^$]+\$|\\includegraphics(?:\[[^\]]*\])?\{[^}]*\}"
    r"|\\(?:begin|end|label|usepackage|documentclass|input|include|bibliography|bibliographystyle)"
    r"(?:\[[^\]]*\])?\{[^}]*\}",
    re.S,
)


def _blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def document(path: str, text: str) -> Document:
    latex = path.lower().endswith(".tex")
    return Document(path, text, (_TEX_HIDDEN if latex else _MD_HIDDEN).sub(_blank, text), latex)


# ------------------------------------------------------------------ text units

_HEADING_MD = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*$", re.M)
_HEADING_TEX = re.compile(r"\\(chapter|section|subsection|subsubsection)\*?\{([^}]*)\}")
_TEX_LEVEL = {"chapter": 1, "section": 2, "subsection": 3, "subsubsection": 4}
_ABBREVIATION = "".join(rf"|(?<=\b{word})\." for word in ("al", "Fig", "Eq", "cf", "vs", "No"))
_SENTENCE = re.compile(
    r"[^\s.!?。！？](?:[^.!?。！？\n]|\n(?!\s*\n)|[.!?](?=[^\s])|(?<=\be\.g)\.|(?<=\bi\.e)\."
    + _ABBREVIATION
    + r")*[.!?。！？]?"
)
_CJK = re.compile(r"[\u3400-\u9fff]")
_CITATION = re.compile(r"\[[^\]]*@[^\]]*\]|\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*\}|(?<![\w\]])\[\d{1,3}\]")


@dataclass(frozen=True)
class Heading:
    level: int
    title: str
    start: int
    end: int


def headings(doc: Document) -> list[Heading]:
    if doc.latex:
        return [Heading(_TEX_LEVEL[m[1]], m[2], m.start(), m.end()) for m in _HEADING_TEX.finditer(doc.prose)]
    return [Heading(len(m[1]), m[2], m.start(), m.end()) for m in _HEADING_MD.finditer(doc.prose)]


def paragraphs(doc: Document) -> Iterator[tuple[int, str]]:
    """Prose paragraphs with their offsets; headings, lists of links and markup lines are skipped."""
    source = (_HEADING_TEX if doc.latex else _HEADING_MD).sub(_blank, doc.prose)
    for match in re.finditer(r"\S(?:.|\n(?!\s*\n))*", source):
        body = match.group(0)
        if re.match(r"[-*+>|]\s|\d+[.)]\s", body) or not re.search(r"[A-Za-z\u3400-\u9fff]{2}", body):
            continue
        yield match.start(), body


def sentences(offset: int, paragraph: str) -> list[tuple[int, str]]:
    return [(offset + m.start(), m.group(0)) for m in _SENTENCE.finditer(paragraph) if m.group(0).strip()]


def _all_sentences(doc: Document) -> Iterator[tuple[int, str]]:
    for offset, paragraph in paragraphs(doc):
        yield from sentences(offset, paragraph)


# ------------------------------------------------------------------ rules on one document

_FILLERS = {
    "in order to": "to", "due to the fact that": "because", "in spite of the fact that": "although",
    "for the purpose of": "for", "at this point in time": "now", "it should be noted that": "",
    "it is worth noting that": "", "it is important to note that": "", "as a matter of fact,": "",
}  # fmt: skip
_FILLER = re.compile(r"\b(" + "|".join(map(re.escape, _FILLERS)) + r")(\s+[A-Za-z])?", re.I)
_CONTRACTIONS = {
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "isn't": "is not", "aren't": "are not",
    "wasn't": "was not", "weren't": "were not", "can't": "cannot", "couldn't": "could not", "won't": "will not",
    "wouldn't": "would not", "shouldn't": "should not", "hasn't": "has not", "haven't": "have not",
    "it's": "it is", "that's": "that is", "we're": "we are", "they're": "they are", "there's": "there is",
}  # fmt: skip
_CONTRACTION = re.compile(r"\b(" + "|".join(w.replace("'", "['’]") for w in _CONTRACTIONS) + r")\b", re.I)
_VARIANTS = (
    ("behavior", "behaviour"), ("color", "colour"), ("center", "centre"), ("modeling", "modelling"),
    ("analyze", "analyse"), ("analyzed", "analysed"), ("labeled", "labelled"), ("neighbor", "neighbour"),
    ("optimization", "optimisation"), ("optimize", "optimise"), ("generalize", "generalise"), ("gray", "grey"),
    ("normalized", "normalised"), ("summarize", "summarise"), ("meters", "metres"), ("favor", "favour"),
)  # fmt: skip
_ZH_FILLERS = {
    "众所周知，": "",
    "值得注意的是，": "",
    "需要指出的是，": "",
    "毋庸置疑，": "",
    "进行了分析": "",
    "起到了": "",
}


def _match_case(source: str, target: str) -> str:
    return target[:1].upper() + target[1:] if source[:1].isupper() else target


def _citation_style(doc: Document) -> Iterator[Finding]:
    for m in re.finditer(
        r"\b(?:see|cf\.?)\s+(?=\[[^\]]*@|\\[a-z]*cite)|参见\s*(?=\[[^\]]*@|\\[a-z]*cite)", doc.prose, re.I
    ):
        yield Finding("CIT001", "warning", m.start(), m.end(), {"text": m.group(0).strip()}, "")
    for offset, paragraph in paragraphs(doc):
        parts = sentences(offset, paragraph)
        cited = [i for i, (_, s) in enumerate(parts) if _CITATION.search(s)]
        if len(parts) >= MIN_END_CITED_SENTENCES and cited == [len(parts) - 1]:
            start, last = parts[-1]
            yield Finding("CIT002", "info", start, start + len(last), {"count": len(parts)})


def _structure(doc: Document) -> Iterator[Finding]:
    found = headings(doc)
    for a, b in itertools.pairwise(found):
        if b.level > a.level and not doc.text[a.end : b.start].strip():
            yield Finding("FMT001", "warning", a.start, a.end, {"text": a.title})
        if b.level > a.level + 1:
            yield Finding("FMT004", "warning", b.start, b.end, {"text": b.title})


def _markup(doc: Document) -> Iterator[Finding]:
    bold = r"\\textbf\{[^}]*\}" if doc.latex else r"\*\*[^*\n]+\*\*"
    for offset, paragraph in paragraphs(doc):
        for m in re.finditer(bold, paragraph):
            yield Finding("FMT002", "info", offset + m.start(), offset + m.end(), {"text": m.group(0)})
    for m in re.finditer(r"\\underline\{[^}]*\}|<u>.*?</u>", doc.prose):
        yield Finding("FMT006", "warning", m.start(), m.end(), {"text": m.group(0)})
    for m in re.finditer(r"!\[[^\]]*\]\(([^)\s]+\.(?:png|jpe?g|gif|bmp))|\\includegraphics(?:\[[^\]]*\])?"
                         r"\{([^}]+\.(?:png|jpe?g|gif|bmp))\}", doc.text, re.I):  # fmt: skip
        yield Finding("FMT003", "info", m.start(), m.end(), {"text": m[1] or m[2]})
    for m in re.finditer(r"\bTODO\b|\bTBD\b|\bFIXME\b|\?\?\?|【待补】|待补充", doc.prose):
        yield Finding("FMT008", "error", m.start(), m.end(), {"text": m.group(0)})


def _english(doc: Document) -> Iterator[Finding]:
    for start, sentence in _all_sentences(doc):
        words = len(re.findall(r"[A-Za-z0-9][\w'’-]*", _CITATION.sub("", sentence)))
        if words > LONG_SENTENCE_WORDS and not _CJK.search(sentence):
            yield Finding("STY001", "warning", start, start + len(sentence), {"count": words})
    for m in _FILLER.finditer(doc.prose):
        phrase, tail = m[1], m[2] or ""
        replacement = _FILLERS[phrase.lower()]
        if replacement:
            fixed = _match_case(phrase, replacement) + tail
        elif tail:
            fixed = _match_case(phrase, tail.strip())
        else:
            continue
        yield Finding("STY002", "info", m.start(), m.end(), {"text": phrase}, fixed)
    for m in re.finditer(r"\b(?:I|my|My|we|We|our|Our)\b(?![.\w])", doc.prose):
        yield Finding("STY003", "info", m.start(), m.end(), {"text": m.group(0)})
    for m in re.finditer(
        r"\b(?:very|extremely|obviously|clearly|undoubtedly|remarkably|incredibly|truly)\b", doc.prose, re.I
    ):
        yield Finding("STY004", "info", m.start(), m.end(), {"text": m.group(0)})
    for m in _CONTRACTION.finditer(doc.prose):
        fixed = _match_case(m[1], _CONTRACTIONS[m[1].lower().replace("’", "'")])
        yield Finding("STY005", "warning", m.start(), m.end(), {"text": m[1]}, fixed)
    for m in re.finditer(r"\b([A-Za-z]{2,})\s+\1\b", doc.prose):
        if m[1].lower() not in {"that", "had"}:
            yield Finding("STY007", "warning", m.start(), m.end(), {"text": m.group(0)}, m[1])
    for m in re.finditer(r"(?<![\w.{/-])(\d+(?:\.\d+)?)(ms|km|cm|mm|kg|Hz|kHz|MHz|GHz|kW|kWh|MB|GB)\b", doc.prose):
        yield Finding("STY008", "info", m.start(), m.end(), {"text": m.group(0)}, f"{m[1]} {m[2]}")


def _chinese(doc: Document) -> Iterator[Finding]:
    marks = {",": "，", ";": "；", ":": "：", "?": "？", "!": "！", ".": "。"}
    for m in re.finditer(
        r"(?<=[\u3400-\u9fff])[,;:?!](?=\s?[\u3400-\u9fff])|(?<=[\u3400-\u9fff])\.(?=\s*(?:\n|$))", doc.prose
    ):
        yield Finding("ZH001", "warning", m.start(), m.end(), {"text": m.group(0)}, marks[m.group(0)])
    for start, sentence in _all_sentences(doc):
        size = len(_CJK.findall(sentence))
        if size > LONG_SENTENCE_CHARS:
            yield Finding("ZH002", "warning", start, start + len(sentence), {"count": size})
    for phrase in ("众所周知，", "值得注意的是，", "需要指出的是，", "毋庸置疑，"):
        for m in re.finditer(phrase, doc.prose):
            yield Finding("ZH003", "info", m.start(), m.end(), {"text": phrase}, "")
    for m in re.finditer(r"的的|了了|是是(?!非)|和和|在在", doc.prose):
        yield Finding("ZH004", "warning", m.start(), m.end(), {"text": m.group(0)}, m.group(0)[0])


_DOCUMENT_RULES: tuple[Callable[[Document], Iterable[Finding]], ...] = (
    _citation_style, _structure, _markup, _english, _chinese,
)  # fmt: skip


# ------------------------------------------------------------------ rules across a project


def _spelling(docs: Mapping[str, Document]) -> dict[str, list[Finding]]:
    out: dict[str, list[Finding]] = {}
    counts: Counter[str] = Counter()
    for doc in docs.values():
        counts.update(w.lower() for w in re.findall(r"[A-Za-z]+", doc.prose))
    for pair in _VARIANTS:
        if not all(counts[w] for w in pair):
            continue
        minority, majority = sorted(pair, key=lambda w: counts[w])
        for path, doc in docs.items():
            for m in re.finditer(rf"\b{minority}\b", doc.prose, re.I):
                fixed = _match_case(m.group(0), majority)
                out.setdefault(path, []).append(
                    Finding("STY006", "info", m.start(), m.end(), {"text": m.group(0), "other": majority}, fixed)
                )
    return out


def _references(docs: Mapping[str, Document]) -> dict[str, list[Finding]]:
    out: dict[str, list[Finding]] = {}
    texts = {p: re.sub(r"(?<!\\)%[^\n]*", _blank, d.text) if d.latex else d.text for p, d in docs.items()}
    labels = Counter(
        m[1] for t in texts.values() for m in re.finditer(r"\\label\{([^}]+)\}|\{#([\w:.-]+)\}", t) if m[1]
    )
    for path, text in texts.items():
        for m in re.finditer(r"\\(?:eq|c|C|auto|page|name)?ref\*?\{([^}]+)\}", text):
            for name in (n.strip() for n in m[1].split(",")):
                if name not in labels:
                    out.setdefault(path, []).append(Finding("FMT005", "error", m.start(), m.end(), {"text": name}))
        seen: set[str] = set()
        for m in re.finditer(r"\\label\{([^}]+)\}", text):
            if labels[m[1]] > 1 and m[1] not in seen:
                seen.add(m[1])
                out.setdefault(path, []).append(Finding("FMT007", "error", m.start(), m.end(), {"text": m[1]}))
    return out


def _bibliography(docs: Mapping[str, Document], bibs: Mapping[str, str]) -> dict[str, list[Finding]]:
    out: dict[str, list[Finding]] = {}
    if not bibs:
        return out
    report = bib.audit({p: d.prose for p, d in docs.items()}, bibs)
    for path, doc in docs.items():
        for key in report.missing:
            for m in re.finditer(rf"(?<![\w]){re.escape(key)}(?![\w:-])", doc.prose):
                context = doc.prose[max(0, m.start() - 200) : m.start()]
                if re.search(r"@$|\\[A-Za-z]*cite[A-Za-z]*\*?(?:\[[^\]]*\])*\{[^}]*$", context):
                    out.setdefault(path, []).append(Finding("CIT003", "error", m.start(), m.end(), {"text": key}))
    for path, text in bibs.items():
        for entry in bib.parse(text):
            for rule, keys in (
                ("CIT004", report.unused),
                ("CIT005", report.duplicates),
                ("CIT006", report.without_doi),
            ):
                if entry.key in keys:
                    at = text.index(entry.key, entry.start)
                    out.setdefault(path, []).append(
                        Finding(rule, RULES[rule], at, at + len(entry.key), {"text": entry.key})
                    )
    return out


def is_document(path: str) -> bool:
    return path.lower().endswith((".md", ".tex"))


def is_bibliography(path: str) -> bool:
    return path.lower().endswith(".bib")


def check(files: Mapping[str, str], disabled: Iterable[str] = ()) -> dict[str, list[Finding]]:
    """Run every rule over a project. Findings are sorted by position."""
    off = set(disabled)
    docs = {p: document(p, t) for p, t in files.items() if is_document(p)}
    bibs = {p: t for p, t in files.items() if is_bibliography(p)}
    found: dict[str, list[Finding]] = {p: [f for rule in _DOCUMENT_RULES for f in rule(d)] for p, d in docs.items()}
    for extra in (_spelling(docs), _references(docs), _bibliography(docs, bibs)):
        for path, items in extra.items():
            found.setdefault(path, []).extend(items)
    return {
        path: sorted((f for f in items if f.rule not in off), key=lambda f: (f.start, f.rule))
        for path, items in found.items()
    }
