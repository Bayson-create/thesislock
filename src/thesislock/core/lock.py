"""The fact lock: compare a passage before and after a rewrite.

Two layers with different consequences:

* **Protected tokens** (numbers with units, citations, formulas, references, links) are compared as
  multisets. A missing, added or altered token *blocks* the edit.
* **Meaning risks** (negation, certainty, direction, bounds, scope, order, names) cannot be decided by
  counting tokens. They never block; they ask the author to *confirm*.

The lock compares surface facts. It does not understand the text, so a passed check is not proof that the
meaning survived. `evals/` measures how often it misses.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Verdict = Literal["kept", "confirm", "blocked"]


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    start: int
    end: int


@dataclass(frozen=True)
class Change:
    """A protected token that does not survive the rewrite unchanged."""

    kind: str
    change: Literal["removed", "added"]
    value: str
    count: int = 1


@dataclass(frozen=True)
class Risk:
    """A wording change that may alter the claim and needs a human decision."""

    kind: str
    before: tuple[str, ...]
    after: tuple[str, ...]


@dataclass(frozen=True)
class Report:
    verdict: Verdict
    changes: tuple[Change, ...]
    risks: tuple[Risk, ...]
    before: tuple[Token, ...]
    after: tuple[Token, ...]


# ------------------------------------------------------------------ protected tokens

_MATH = re.compile(
    r"\$\$(?P<a>.+?)\$\$"
    r"|\\\[(?P<b>.+?)\\\]"
    r"|\\\((?P<c>.+?)\\\)"
    r"|\\begin\{(?P<env>equation|align|gather|multline|eqnarray)(?P<star>\*?)\}(?P<d>.+?)\\end\{(?P=env)(?P=star)\}"
    r"|(?<![\\$])\$(?!\s)(?P<e>[^$\n]+?)(?<![\s\\])\$(?!\d)",
    re.S,
)
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\]})>,;，。；]+")
_URL = re.compile(r"\bhttps?://[^\s\]})>，。；]+")
_CITE_TEX = re.compile(r"\\[A-Za-z]*cite[A-Za-z]*\*?(?P<opt>(?:\[[^\]]*\]){0,2})\{(?P<keys>[^}]*)\}")
_CITE_MD = re.compile(r"(?<![\w@.])@(?P<key>[A-Za-z0-9_](?:[\w:.#$%&\-+?<>~/]*[A-Za-z0-9_])?)")
_CITE_NUM = re.compile(r"(?<![\w\])])\[(?P<n>\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*)\](?![(\[])")
_CITE_AUTHOR = re.compile(
    r"(?P<n1>[A-Z][\w'’-]+)(?:(?:\s+et\s+al\.?|\s*(?:and|&)\s*[A-Z][\w'’-]+),?\s*\(?|\s*\()"
    r"(?P<y1>(?:19|20)\d\d[a-z]?)\b"
    r"|\((?P<n2>[A-Z][\w'’-]+),\s*(?P<y2>(?:19|20)\d\d[a-z]?)\b"
)
_REF = re.compile(r"\\(?P<cmd>[a-zA-Z]*ref|label|input|include|bibliography)\*?\{(?P<v>[^}]*)\}")
_FIGURE = re.compile(r"!\[[^\]]*\]\((?P<md>[^)\s]+)[^)]*\)|\\includegraphics(?:\[[^\]]*\])?\{(?P<tex>[^}]*)\}")
_SIUNITX = re.compile(r"\\(?:SI|qty)(?:\[[^\]]*\])?\{([^}]*)\}\{([^}]*)\}|\\num(?:\[[^\]]*\])?\{([^}]*)\}")
_DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
_TIME = re.compile(r"(?<![\d:])\d{1,2}:\d{2}(?::\d{2})?(?![\d:])")
_LIST_MARKER = re.compile(r"(?m)^(\s*)\d+([.)])(?=\s)")

# fmt: off
_UNIT_ALIASES: dict[str, str] = {
    "percentage points": "pp", "percentage point": "pp", "个百分点": "pp", "百分点": "pp",
    "percent": "%", "per cent": "%", "％": "%", "\\%": "%", "%": "%", "‰": "‰",
    "milliseconds": "ms", "millisecond": "ms", "毫秒": "ms", "microseconds": "µs", "μs": "µs",
    "seconds": "s", "second": "s", "sec": "s", "秒": "s", "minutes": "min", "minute": "min", "分钟": "min",
    "hours": "h", "hour": "h", "hrs": "h", "小时": "h",
    "days": "d", "day": "d", "天": "d", "weeks": "wk", "week": "wk", "周": "wk",
    "months": "mo", "month": "mo", "个月": "mo", "years": "yr", "year": "yr", "年": "yr",
    "kilometres": "km", "kilometers": "km", "kilometre": "km", "kilometer": "km", "千米": "km", "公里": "km",
    "centimetres": "cm", "centimeters": "cm", "厘米": "cm", "millimetres": "mm", "millimeters": "mm",
    "毫米": "mm", "metres": "m", "meters": "m", "metre": "m", "meter": "m", "米": "m",
    "kilograms": "kg", "千克": "kg", "公斤": "kg", "grams": "g", "克": "g", "℃": "°C",
    "摄氏度": "°C", "degrees": "°", "倍": "x", "×": "x", "times": "x", "-fold": "x",
}
_UNIT_SYMBOLS = (
    "µs", "ms", "min", "s", "h", "kHz", "MHz", "GHz", "Hz", "km/h", "m/s²", "m/s^2", "m/s", "km", "cm", "mm",
    "nm", "µm", "m²", "m³", "m", "kg", "mg", "µg", "g", "kN", "N", "kPa", "MPa", "GPa", "hPa", "Pa", "mV", "kV", "V",
    "mA", "A", "mW", "kWh", "MWh", "Wh", "kW", "MW", "GW", "W", "kJ", "MJ", "J", "K", "dB", "KB", "MB", "GB", "TB",
    "px", "fps", "ppm", "ppb", "psu", "mol", "mmol", "µmol", "lx", "rpm", "bar", "ha", "mL", "L", "°C", "°F", "°", "x",
)
_SCALES = {
    "hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9, "trillion": 10**12,
    "百": 100, "千": 1000, "万": 10**4, "亿": 10**8,
}
_SMALL = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_FACTORS = {
    "half": "1/2", "halved": "1/2", "a third": "1/3", "one third": "1/3", "one-third": "1/3",
    "two thirds": "2/3", "two-thirds": "2/3", "a quarter": "1/4", "one quarter": "1/4", "three quarters": "3/4",
    "twice": "2 x", "double": "2 x", "doubled": "2 x", "doubles": "2 x",
    "triple": "3 x", "tripled": "3 x", "triples": "3 x", "一半": "1/2", "翻倍": "2 x",
}
# fmt: on

_BASE_UNIT = "|".join(re.escape(u) for u in sorted({*_UNIT_ALIASES, *_UNIT_SYMBOLS}, key=len, reverse=True))
_POWER = r"(?:[²³]|\^\{?-?\d\}?)?"
# Compound units such as L/m² or µg/m^3.
_UNIT = rf"(?:{_BASE_UNIT}){_POWER}(?:[/·](?:{_BASE_UNIT}){_POWER})*"
_SPACE = r"(?:\s|~|\\,|\u00a0)?"
_NUM = r"[-−+]?\d+(?:,\d{3})+(?:\.\d+)?|[-−+]?\d+(?:\.\d+)?(?:[eE][-+−]?\d+)?"
_SCALE = r"(?i:hundred|thousand|million|billion|trillion)|[百千万亿](?![米克])"
_NUMBER = re.compile(
    rf"(?<![\w.,])(?P<a>{_NUM})(?:{_SPACE}(?P<sa>{_SCALE}))?(?:{_SPACE}(?P<ua>{_UNIT})(?![A-Za-z0-9]))?"
    rf"(?:\s*(?:–|—|--?|~|～|\bto\b|至|到)\s*"
    rf"(?P<b>{_NUM})(?:{_SPACE}(?P<sb>{_SCALE}))?(?:{_SPACE}(?P<ub>{_UNIT})(?![A-Za-z0-9]))?)?",
)
# A number that follows CJK text has no word boundary, because CJK characters count as word characters.
_NUMBER_CJK = re.compile(_NUMBER.pattern.replace(r"(?<![\w.,])", r"(?<=[\u3400-\u9fff])", 1))
_WORDS = re.compile(
    r"\b(?:"
    rf"(?P<factor>{'|'.join(sorted((w for w in _FACTORS if w.isascii()), key=len, reverse=True))})"
    rf"|(?P<tens>{'|'.join(_TENS)})(?:[- ](?P<ones>one|{'|'.join(list(_SMALL)[:8])}))?"
    rf"|(?P<small>{'|'.join(_SMALL)}))\b"
    r"(?:[ ](?P<scale>hundred|thousand|million|billion)\b)?"
    rf"(?:[ ](?P<unit>{'|'.join(u for u in _UNIT_ALIASES if u.isascii() and u[0].isalpha() and len(u) > 2)})\b)?"
    r"|(?P<zh>一半|翻倍)",
    re.I,
)
_ZH_DIGIT = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}
_ZH_NUMBER = re.compile(
    r"(?P<pct>百分之)?(?P<n>[零〇一二两三四五六七八九十百千]+)(?P<m>个百分点|个月|分钟|小时|毫秒|公里|厘米|毫米"
    r"|[个种次组倍项类名位条章轮台层年天周秒米份篇座点步批处艘套])?"
)


def _decimal(raw: str, scale: str | None) -> str:
    text = raw.replace(",", "").replace("−", "-").lstrip("+").lower()
    if scale is None:
        return text
    return format((Decimal(text) * _SCALES[scale.lower()]).normalize(), "f")


def _unit(raw: str | None) -> str:
    if not raw:
        return ""
    return _UNIT_ALIASES.get(raw) or "/".join(_UNIT_ALIASES.get(part, part) for part in raw.split("/"))


def _join(number: str, unit: str) -> str:
    return f"{number} {unit}" if unit else number


def _zh_value(text: str) -> int:
    """Chinese numeral below ten thousand; a run of plain digits is read digit by digit."""
    if all(c in _ZH_DIGIT for c in text):
        return int("".join(str(_ZH_DIGIT[c]) for c in text))
    total, digit = 0, 0
    for char in text:
        if char in _ZH_DIGIT:
            digit = _ZH_DIGIT[char]
        else:
            total += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
            digit = 0
    return total + digit


_Found = list[tuple[str, str]]


class _Scanner:
    """Extracts tokens and blanks what it has consumed so later patterns cannot match inside it."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens: list[Token] = []

    def take(self, pattern: re.Pattern[str], handler: Callable[[re.Match[str]], _Found]) -> None:
        def replace(match: re.Match[str]) -> str:
            found = handler(match)
            if not found:
                return match.group(0)
            self.tokens += [Token(kind, value, match.start(), match.end()) for kind, value in found]
            return " " * len(match.group(0))

        self.text = pattern.sub(replace, self.text)


def _math(match: re.Match[str]) -> _Found:
    body = next(g for g in (match["a"], match["b"], match["c"], match["d"], match["e"]) if g is not None)
    labels = [("reference", f"label:{m['v'].strip()}") for m in _REF.finditer(body) if m["cmd"] == "label"]
    return [("formula", re.sub(r"\\label\{[^}]*\}|\s+", "", body)), *labels]


def _cite_tex(match: re.Match[str]) -> _Found:
    keys = [("citation", "@" + key.strip()) for key in match["keys"].split(",") if key.strip()]
    return keys + [("number", n) for n in re.findall(r"\d+", match["opt"])]


def _reference(match: re.Match[str]) -> _Found:
    prefix = "label" if match["cmd"] == "label" else "ref"
    return [("reference", f"{prefix}:{v.strip()}") for v in match["v"].split(",") if v.strip()]


def _number(match: re.Match[str]) -> _Found:
    first, unit_a = _decimal(match["a"], match["sa"]), _unit(match["ua"])
    if match["b"] is None:
        return [("number", _join(first, unit_a))]
    second, unit_b = _decimal(match["b"].lstrip("-−"), match["sb"]), _unit(match["ub"])
    if unit_a and unit_a != unit_b:
        return [("number", _join(first, unit_a)), ("number", _join(second, unit_b))]
    return [("number", _join(f"{first}..{second}", unit_b))]


def _word_number(match: re.Match[str]) -> _Found:
    factor = match["factor"] or match["zh"]
    if factor:
        value = _FACTORS[factor.lower()]
        return [("number", " ".join(p for p in (value, match["scale"], _unit(match["unit"])) if p))]
    if match["tens"]:
        ones = (match["ones"] or "").lower()
        amount = _TENS[match["tens"].lower()] + (1 if ones == "one" else _SMALL.get(ones, 0))
    else:
        amount = _SMALL[match["small"].lower()]
    if match["scale"]:
        amount *= _SCALES[match["scale"].lower()]
    unit = match["unit"]
    return [("number", _join(str(amount), _unit(unit.lower() if unit else None)))]


def _zh_number(match: re.Match[str]) -> _Found:
    raw, measure = match["n"], match["m"]
    if match["pct"]:
        return [("number", f"{_zh_value(raw)} %")]
    # A bare "一个" is usually an article, and numerals without a measure word are often idioms.
    if raw == "一" or not measure:
        return []
    return [("number", _join(str(_zh_value(raw)), _UNIT_ALIASES.get(measure, "")))]


def protected_tokens(text: str) -> list[Token]:
    """Every fact the lock can recognise, in reading order."""
    scan = _Scanner(_LIST_MARKER.sub(lambda m: " " * len(m.group(0)), text))
    scan.take(_MATH, _math)
    scan.take(_FIGURE, lambda m: [("figure", (m["md"] or m["tex"]).strip())])
    scan.take(_URL, lambda m: [("link", m.group(0).rstrip(".:"))])
    scan.take(_DOI, lambda m: [("link", m.group(0).rstrip(".:").lower())])
    scan.take(_CITE_TEX, _cite_tex)
    scan.take(_REF, _reference)
    scan.take(_CITE_MD, lambda m: [("citation", "@" + m["key"])])
    scan.take(_CITE_NUM, lambda m: [("citation", "[" + re.sub(r"\s", "", m["n"]).replace("–", "-") + "]")])
    scan.take(_CITE_AUTHOR, lambda m: [("citation", f"{m['n1'] or m['n2']} {m['y1'] or m['y2']}")])
    scan.text = _SIUNITX.sub(lambda m: (f"{m[1]} {m[2]}" if m[1] else m[3]).ljust(len(m[0])), scan.text)
    scan.take(_DATE, lambda m: [("number", m.group(0))])
    scan.take(_TIME, lambda m: [("number", m.group(0))])
    scan.take(_NUMBER, _number)
    scan.take(_NUMBER_CJK, _number)
    scan.take(_WORDS, _word_number)
    scan.take(_ZH_NUMBER, _zh_number)
    return sorted(scan.tokens, key=lambda t: t.start)


# ------------------------------------------------------------------ meaning risks

_NEGATION = re.compile(
    r"\bnot\b(?!\s+only\b)|n['’]t\b|\bcannot\b|\bfail(?:s|ed)?\s+to\b"
    r"|\b(?:no|never|without|neither|nor|none|unable|lacks?|lacking)\b(?!\s+(?:fewer|less|more)\s+than)"
    r"|没有|并非|无法|未(?![来必])|不(?![同仅断但过少超至足])|无(?![论需法])|(?<![是能])否(?!则)",
    re.I,
)
_NEGATIVE_PREFIX = re.compile(r"^(?:un|in|im|ir|il|non-?|dis)(?=[a-z]{3})", re.I)

_Groups = tuple[tuple[str, re.Pattern[str]], ...]


def _groups(**patterns: str) -> _Groups:
    return tuple((name, re.compile(pattern, re.I)) for name, pattern in patterns.items())


_CERTAINTY = _groups(
    tentative=r"\b(?:may|might|could|possibly|perhaps|maybe|likely|probably|potentially|suggests?|suggested|"
    r"appears?|appeared|seems?|seemed|tends?|presumably)\b|可能|也许|或许|似乎|大概|推测",
    certain=r"\b(?:proves?|proved|proven|certainly|definitely|undoubtedly|always|must|guarantees?|guaranteed)\b"
    r"|证明|必然|一定|必定|总是|毫无疑问",
)
_RELATION = _groups(
    association=r"\b(?:associat\w+|correlat\w+|relat(?:ed|es?|ion|ionship)|linked)\b|相关|关联|有关",
    cause=r"\b(?:caus(?:es?|ed|ing)|leads?\s+to|led\s+to|results?\s+in|resulted\s+in|drives?|drove)\b"
    r"|导致|引起|造成|致使",
)
_SCOPE = _groups(
    all=r"\b(?:all|every|each|entire)\b|所有|全部|每个|一切",
    some=r"\b(?:some|several|certain|partly|partially)\b|部分|某些|若干",
    most=r"\b(?:most|majority|mostly)\b|大多数|多数",
    few=r"\b(?:few|rarely|seldom|hardly)\b|少数|很少",
    only=r"(?<!not )\b(?:only|solely|exclusively)\b|(?<!不)仅|只有|只在",
)
_BOUND = _groups(
    ge=r"\bat\s+least\b|\bno\s+(?:fewer|less)\s+than\b|≥|>=|至少|不少于|不低于",
    le=r"\bat\s+most\b|\bno\s+more\s+than\b|\bup\s+to\b|≤|<=|至多|最多|不超过|不高于",
    gt=r"(?<!no )\bmore\s+than\b|\bgreater\s+than\b|\bexceed(?:s|ed)?\b|(?<![-=])>(?!=)|(?<!不)超过|大于|(?<!不)高于",
    lt=r"(?<!no )\b(?:less|fewer)\s+than\b|\bbelow\b|<(?![=!/a-zA-Z])|小于|(?<!不)低于",
)
_DIRECTION = _groups(
    up=r"\b(?:increas\w+|rises?|rose|risen|rising|grows?|grew|growth|higher|climb\w*|gain(?:s|ed)?)\b"
    r"|增加|提高|上升|升高|增长|增大|增至|升至|增多",
    down=r"\b(?:decreas\w+|reduc\w+|drop(?:s|ped)?|declin\w+|lower(?:s|ed)?|fell|falls?|shrank|shrinks?)\b"
    r"|减少|降低|下降|减小|降至|减至|缩短",
    better=r"\b(?:improv\w+|better|outperform\w*|robust|faster|superior)\b|改善|优于|更好|稳健",
    worse=r"\b(?:worsen\w*|worse|degrad\w+|underperform\w*|sensitive|slower|inferior|deteriorat\w+)\b"
    r"|恶化|劣于|更差|敏感",
)
_NAMED = re.compile(r"\b(?=\w*[A-Z]\w*[A-Z]|\w*[A-Z]\w*\d)[A-Za-z][A-Za-z0-9]*\b")
_LABELLED = re.compile(
    r"\b(?:[Gg]roup|[Mm]odel|[Mm]ethod|[Vv]ariant|[Ss]ite|[Cc]lass|[Pp]hase|[Aa]ppendix)\s+([A-Z])\b"
)
_PROPER = re.compile(r"(?<=[a-z,;:]\s)[A-Z][a-z]{2,}\b")


def _sequence(text: str, groups: _Groups) -> tuple[str, ...]:
    """Categories in reading order with immediate repeats collapsed."""
    hits = sorted((m.start(), name) for name, pattern in groups for m in pattern.finditer(text))
    out: list[str] = []
    for _, name in hits:
        if not out or out[-1] != name:
            out.append(name)
    return tuple(out)


def _words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z-]{3,}", text)}


def _prefix_flips(source: set[str], target: set[str]) -> list[str]:
    """Words of `target` that negate a word which `source` used without the prefix."""
    return sorted(w for w in target - source if (m := _NEGATIVE_PREFIX.match(w)) and w[m.end() :] in source - target)


def _prose(text: str) -> str:
    for pattern in (_MATH, _FIGURE, _URL, _CITE_TEX, _REF, _CITE_MD):
        text = pattern.sub(" ", text)
    return text


def _names(text: str) -> set[str]:
    return {*_NAMED.findall(text), *_LABELLED.findall(text), *_PROPER.findall(text)}


def _absent(names: set[str], text: str) -> tuple[str, ...]:
    """A name may move to or from the start of a sentence, so look for it anywhere in the other text."""
    return tuple(sorted(n for n in names if not re.search(rf"\b{re.escape(n)}\b", text)))


def meaning_risks(before: str, after: str) -> list[Risk]:
    a, b = _prose(before), _prose(after)
    risks: list[Risk] = []

    words_a, words_b = _words(a), _words(b)
    neg_a = [m.group(0).lower() for m in _NEGATION.finditer(a)] + _prefix_flips(words_b, words_a)
    neg_b = [m.group(0).lower() for m in _NEGATION.finditer(b)] + _prefix_flips(words_a, words_b)
    if len(neg_a) != len(neg_b):
        risks.append(Risk("negation", tuple(neg_a), tuple(neg_b)))

    for kind, groups in (("certainty", _CERTAINTY), ("relation", _RELATION), ("scope", _SCOPE)):
        seq_a, seq_b = _sequence(a, groups), _sequence(b, groups)
        if set(seq_a) != set(seq_b):
            risks.append(Risk(kind, seq_a, seq_b))
    for kind, groups in (("bound", _BOUND), ("direction", _DIRECTION)):
        seq_a, seq_b = _sequence(a, groups), _sequence(b, groups)
        if seq_a != seq_b:
            risks.append(Risk(kind, seq_a, seq_b))

    lost, new = _absent(_names(a), b), _absent(_names(b), a)
    if lost or new:
        risks.append(Risk("name", lost, new))
    return risks


def _order_risks(before: list[Token], after: list[Token]) -> list[Risk]:
    risks = []
    for kind in ("number", "citation"):
        a = tuple(t.value for t in before if t.kind == kind)
        b = tuple(t.value for t in after if t.kind == kind)
        if a != b and Counter(a) == Counter(b):
            risks.append(Risk("order", a, b))
    return risks


def compare(before: str, after: str) -> Report:
    """Decide whether a rewrite keeps the facts of the original passage."""
    tokens_a, tokens_b = protected_tokens(before), protected_tokens(after)
    count_a = Counter((t.kind, t.value) for t in tokens_a)
    count_b = Counter((t.kind, t.value) for t in tokens_b)
    changes = [Change(kind, "removed", value, n) for (kind, value), n in (count_a - count_b).items()]
    changes += [Change(kind, "added", value, n) for (kind, value), n in (count_b - count_a).items()]
    risks = meaning_risks(before, after) + _order_risks(tokens_a, tokens_b)
    verdict: Verdict = "blocked" if changes else "confirm" if risks else "kept"
    return Report(verdict, tuple(changes), tuple(risks), tuple(tokens_a), tuple(tokens_b))
