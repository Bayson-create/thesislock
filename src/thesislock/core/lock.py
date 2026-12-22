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
from difflib import SequenceMatcher
from itertools import pairwise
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
_STATISTIC = re.compile(r"(?<![A-Za-z])[Ftχ]\s*\(\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)")
_BARE_DECIMAL = re.compile(r"(?<![\w.)\]])\.(\d+)(?![\d.]*\w)")
_DEGREE_TEX = re.compile(r"\$?\^\{?\\circ\}?\s*(?:\\mathrm\{C\}|\\text\{C\}|C)?\$?\s*C?(?![A-Za-z])")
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
    "摄氏度": "°C",
    "\\degreeCelsius": "°C", "\\celsius": "°C", "\\percent": "%", "um": "µm",
    "μm": "µm", "degrees": "°", "倍": "x", "×": "x", "times": "x", "-fold": "x",
}
_UNIT_SYMBOLS = (
    "µs", "ms", "min", "s", "h", "d", "kHz", "MHz", "GHz", "Hz", "km/h", "m/s²", "m/s^2", "m/s", "km", "cm", "mm",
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
    "half": "50 %", "halved": "50 %", "a third": "1/3", "one third": "1/3", "one-third": "1/3",
    "two thirds": "2/3", "two-thirds": "2/3", "a quarter": "25 %", "one quarter": "25 %", "three quarters": "75 %",
    "twice": "2 x", "double": "2 x", "doubled": "2 x", "doubles": "2 x",
    "triple": "3 x", "tripled": "3 x", "triples": "3 x", "一半": "50 %", "半数": "50 %", "翻倍": "2 x",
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
_SCIENTIFIC = re.compile(
    r"\$?(?P<n>[-−]?\d+(?:\.\d+)?)\s*(?:\\times|×|\\cdot)\s*10\^\{?(?P<e>[-−+]?\d+)\}?\$?"
    rf"(?:{_SPACE}(?P<u>{_UNIT})(?![A-Za-z0-9]))?"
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
    r"|(?P<zh>一半|半数|翻倍)",
    re.I,
)
_ZH_DIGIT = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "〇": 0}
_ZH_NUMBER = re.compile(
    r"(?P<pct>百分之)?(?P<n>[零〇一二两三四五六七八九十百千]+)(?P<m>个百分点|个月|分钟|小时|毫秒|公里|厘米|毫米"
    r"|成(?!为|了|功|立|本|分|果|长|员|熟|都|效|绩|年|人|就|因)|[个种次组倍项类名位条章轮台层年天周秒米份篇座点步批处艘套])?"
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
    body = re.sub(r"\\label\{[^}]*\}|\s+", "", body)
    return [("formula", re.sub(r"(?<![\d.])\.(?=\d)", "0.", body)), *labels]  # p<.01 is p<0.01


def _scientific(match: re.Match[str]) -> _Found:
    value = Decimal(match["n"].replace("−", "-")).scaleb(int(match["e"].replace("−", "-")))
    return [("number", _join(format(value.normalize(), "f"), _unit(match["u"])))]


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
        if value.endswith(" %") and match["scale"]:  # half a million, half million
            part = Decimal(value[:-2]) / 100 * _SCALES[match["scale"].lower()]
            return [("number", format(part.normalize(), "f"))]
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
    if (raw == "一" and measure != "成") or not measure:
        return []
    if measure == "成":  # 三成 is thirty per cent
        return [("number", f"{_zh_value(raw) * 10} %")]
    return [("number", _join(str(_zh_value(raw)), _UNIT_ALIASES.get(measure, "")))]


def protected_tokens(text: str) -> list[Token]:
    """Every fact the lock can recognise, in reading order."""
    scan = _Scanner(_LIST_MARKER.sub(lambda m: " " * len(m.group(0)), text))
    scan.text = _DEGREE_TEX.sub(lambda m: ("°C" if "C" in m[0] else "°").ljust(len(m[0])), scan.text)
    scan.take(_SCIENTIFIC, _scientific)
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
    scan.take(_STATISTIC, lambda m: [("number", m[1]), ("number", m[2])])
    scan.take(_BARE_DECIMAL, lambda m: [("number", f"0.{m[1]}")])
    scan.take(_NUMBER, _number)
    scan.take(_NUMBER_CJK, _number)
    scan.take(_WORDS, _word_number)
    scan.take(_ZH_NUMBER, _zh_number)
    return sorted(scan.tokens, key=lambda t: t.start)


# ------------------------------------------------------------------ meaning risks

_NEGATION = re.compile(
    r"\bnot\b(?!\s+only\b)|n['’]t\b|\bcannot\b|\bfail(?:s|ed)?\s+to\b"
    r"|\b(?:no|never|without|neither|nor|none|unable|lacks?|lacking)\b(?!\s+(?:fewer|less|more)\s+than)"
    r"|\brather\s+than\b|\binstead\s+of\b|\bpreclud\w+|没有|并非|而非|无法|未(?![来必])|不(?![同仅断但过少超至足])|无(?![论需法])|(?<![是能])否(?!则)",
    re.I,
)
_NEGATIVE_PREFIX = re.compile(r"^(?:un|in|im|ir|il|non-?|dis)(?=[a-z]{3})", re.I)

_Groups = tuple[tuple[str, re.Pattern[str]], ...]


def _groups(**patterns: str) -> _Groups:
    return tuple((name, re.compile(pattern, re.I)) for name, pattern in patterns.items())


_CERTAINTY = _groups(
    tentative=r"\b(?:may|might|could|possibly|perhaps|maybe|likely|probably|potentially|suggests?|suggested|"
    r"appears?|appeared|seems?|seemed|tends?|presumably)\b|可能|也许|或许|或(?=[可许能])|似乎|推测",
    certain=r"\b(?:proves?|proved|proven|certainly|definitely|undoubtedly|always|must|guarantees?|guaranteed)\b"
    r"|(?<!加以)证明|必然|一定(?!程度|范围|的)|必定|总是|毫无疑问",
    obliged=r"\b(?:shall|should(?!\s+be\s+noted)|ought|obliged|required\s+to)\b|应当|应该|必须|有义务",
)
_RELATION = _groups(
    association=r"\b(?:associat\w+|correlat\w+|relat(?:ed|es?|ion|ionship)|linked)\b|相关|关联|有关",
    cause=r"\b(?:caus(?:es?|ed|ing)|leads?\s+to|led\s+to|results?\s+in|resulted\s+in|drives?|drove)\b"
    r"|导致|引起|造成(?![^，。；]{0,10}(?:影响|限制))|致使",
)
_SCOPE = _groups(
    notall=r"\bnot\s+(?:all|every)\b|并非都|并不都|不都|并非(?:所有|全部)",
    all=r"(?<!not )\b(?:all|every|each|entire)\b|(?<!并非)(?:所有|全部)|每个|一切|均(?![值匀衡线])",
    some=r"\b(?:some|several|certain|partly|partially)\b|部分|某些|若干",
    most=r"\b(?:most|majority|mostly)\b|大多数|多数",
    few=r"\b(?:few|rarely|seldom|hardly)\b|少数|很少",
    mainly=r"\b(?:particularly|especially|mainly|primarily|chiefly)\b|尤其|特别是|主要",
    only=r"(?<!not )\b(?:only|solely|exclusively)\b|(?<!不)仅|只有|只在|只能",
)
_BOUND = _groups(
    ge=r"\bat\s+least\b|\bno\s+(?:fewer|less)\s+than\b|≥|>=|至少|不少于|不低于"
    r"|(?:and|or)\s+(?:older|over|above|more|higher)\b|(?<=[\d℃%岁年人名元天倍])\s*(?:及|或)?以上",
    le=r"\bat\s+most\b|\bno\s+more\s+than\b|(?<!heated )(?<!cooled )\bup\s+to\b|≤|<=|至多|最多|不超过|不高于"
    r"|(?:and|or)\s+(?:younger|under|less|fewer|lower)\b|(?<=[\d℃%岁年人名元天倍])\s*(?:及|或)?以下",
    gt=r"(?<!no )\bmore\s+than\b|\bgreater\s+than\b|\bexceed(?:s|ed|ing)?\b|(?<![-=])>(?!=)"
    r"|\bolder\s+than\b|\b(?:over|above)\s+(?=\d|half)|(?<!不)超过|大于|(?<!不)高于(?=\s*\d)",
    lt=r"(?<!no )\b(?:less|fewer)\s+than\b|\bbelow\b|\byounger\s+than\b|\bunder\s+(?=\d)"
    r"|<(?![=!/a-zA-Z])|小于|(?<!不)低于(?=\s*\d)",
)
_DIRECTION = _groups(
    up=r"\b(?:increas\w+|rises?|rose|risen|rising|grows?|grew|growth|higher|climb\w*|gain(?:s|ed)?|rais\w+)\b"
    r"|高于(?!\s*\d)|比[^，。；]{1,20}?高|增加|提高|上升|升高|增长|增大|增至|升至|增多",
    down=r"\b(?:decreas\w+|reduc\w+|drop(?:s|ped)?|declin\w+|lower(?:s|ed)?|cuts?|cutting|fell|falls?|shrank|shrinks?)\b"
    r"|低于(?!\s*\d)|比[^，。；]{1,20}?低|减少|降低|下降|减小|降至|减至|缩短",
    better=r"\b(?:improv\w+|better|outperform\w*|robust|faster|superior)\b|改善|优于|更好|更快|较快|稳健",
    worse=r"\b(?:worsen\w*|worse|degrad\w+|underperform\w*|sensitive|slower|slowly|inferior|deteriorat\w+)\b"
    r"|恶化|劣于|更差|更慢|较慢|敏感",
)
_EFFECT = _groups(
    promotes=r"\b(?:promot\w+|enhanc\w+|strengthen\w*|stimulat\w+|facilitat\w+|widen\w*)\b"
    r"|促进|推动|增强|加快|扩大|拉大",
    hinders=r"\b(?:inhibit\w*|suppress\w*|weaken\w*|hinder\w*|imped\w+|prevent\w*|narrow(?:s|ed|ing)?)\b"
    r"|抑制|削弱|减弱|阻碍|放缓|缩小",
)
_MEASURE = _groups(
    approximate=r"\b(?:approximately|roughly|almost|nearly)\b"
    r"|(?<!information )\b(?:about|around)(?=\s+(?:\d|half|one|two|three|four|five|six|ten|a\s))"
    r"|几乎|大约|大概|将近|接近|约(?![束定翰])",
    significant=r"\b(?:in|non-?)?significan\w+|显著",
    yearly=r"\b(?:annual(?:ly)?|yearly|per\s+year|a\s+year|each\s+year|every\s+year)\b|年均|每年",
    cumulative=r"\b(?:cumulative(?:ly)?|in\s+total|overall)\b|累计|合计",
    mean=r"\b(?:mean|average[sd]?)\b|平均|均值|年均",
    median=r"\bmedian\b|中位数?",
)
# Words that narrow down who or what was studied. Losing one widens the claim.
_QUALIFIER = re.compile(
    r"\b(northern|southern|eastern|western|central|urban|rural|male|female|adults?|children|older|younger|elderly"
    r"|primary|secondary|private|public|small|large|manufacturing|industrial|severe|mild|acute|chronic)\b"
    r"|([东西南北中]部|城市|农村|城镇|男性|女性|老年|儿童|成年|青年|国有|民营|私营|重度|轻度|急性|慢性|制造业|服务业|中小)",
    re.I,
)
_NAMED = re.compile(r"[A-Z][A-Za-z]*[₀-₉]*[⁰¹²³⁴-⁹]*[⁺⁻]|\b(?=\w*[A-Z]\w*[A-Z]|\w*[A-Z]\w*\d)[A-Za-z][A-Za-z0-9]*\b")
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
    for pattern in (_MATH, _FIGURE, _URL, _CITE_TEX, _REF, _CITE_MD, _SIUNITX):
        text = pattern.sub(" ", text)
    return text


def _names(text: str) -> set[str]:
    return {*_NAMED.findall(text), *_LABELLED.findall(text), *_PROPER.findall(text)}


def _absent(names: set[str], text: str) -> tuple[str, ...]:
    """A name may move to or from the start of a sentence, so look for it anywhere in the other text."""
    return tuple(sorted(n for n in names if not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)))


_FILLER = frozenset(
    [
        "that",
        "this",
        "with",
        "from",
        "were",
        "have",
        "been",
        "which",
        "their",
        "there",
        "when",
        "while",
        "whereas",
        "both",
        "each",
        "also",
        "than",
        "then",
        "they",
        "into",
        "those",
        "these",
        "such",
        "more",
        "most",
        "very",
        "only",
        "over",
        "under",
        "between",
    ]
)
_CLAUSE = re.compile(r"[，。；！？]|[,;.!?](?=\s|$)|\b(?:while|whereas|but)\b|而(?!且)", re.I)


def _clauses(text: str) -> list[set[str]]:
    """Content words, Chinese character pairs and numbers of each clause."""
    found = []
    for clause in _CLAUSE.split(text):
        words = {w.lower()[:6] for w in re.findall(r"[A-Za-z]{4,}", clause) if w.lower() not in _FILLER}
        runs = re.findall(r"[\u3400-\u9fff]+", clause)
        pairs = {run[i : i + 2] for run in runs for i in range(len(run) - 1)}
        found.append(words | pairs | set(re.findall(r"\d+(?:\.\d+)?", clause)))
    return [c for c in found if c]


def _swapped(before: str, after: str) -> tuple[str, str] | None:
    """Two things that traded places: 'A fell, B rose' became 'B fell, A rose'."""
    a, b = _clauses(before), _clauses(after)
    count_a, count_b = (Counter(w for clause in side for w in clause) for side in (a, b))
    shared = {w for w in count_a if count_a[w] == 1 and count_b[w] == 1}
    home_a, home_b = ({w: i for i, clause in enumerate(side) for w in clause & shared} for side in (a, b))
    moves: dict[tuple[int, int], str] = {}
    for word in sorted(shared):
        moves.setdefault((home_a[word], home_b[word]), word)
    # A clause pair is crossed when the words of both clauses ended up in both clauses.
    for (i, j), first in moves.items():
        for (k, m), second in moves.items():
            if i != k and j != m and (i, m) in moves and (k, j) in moves:
                return first, second
    return None


def _content(text: str) -> list[str]:
    """Content words and Chinese character pairs in reading order."""
    found = []
    for match in re.finditer(r"[A-Za-z]{4,}|[\u3400-\u9fff]+", text):
        run = match.group(0)
        if run.isascii():
            found += [run.lower()[:6]] if run.lower() not in _FILLER else []
        else:
            found += [run[i : i + 2] for i in range(len(run) - 1)]
    return found


_PASSIVE = re.compile(r"\bby\b|被|由", re.I)


def _traded(before: str, after: str) -> tuple[str, str] | None:
    """'The buyer sued the seller' became 'The seller sued the buyer': each took the other's neighbour."""
    if bool(_PASSIVE.search(before)) != bool(_PASSIVE.search(after)):
        return None  # a change of voice moves the same words around
    a, b = _content(before), _content(after)
    count_a, count_b = Counter(a), Counter(b)
    a, b = ([w for w in side if count_a[w] == 1 == count_b[w]] for side in (a, b))
    place_b = {w: i for i, w in enumerate(b)}
    next_a, next_b = dict(pairwise(a)), dict(pairwise(b))
    owner_b = {follower: word for word, follower in next_b.items()}
    for i, first in enumerate(a[:-1]):
        second = owner_b.get(next_a[first])  # now stands where `first` stood
        if second is None or second == first or second not in next_a or second not in a[i + 1 :]:
            continue
        if next_a[second] == next_b.get(first) and place_b[second] < place_b[first]:
            return first, second
    return None


_RESPECTIVE = re.compile(r"\brespectively\b|分别|依次", re.I)


def _listed_differently(before: str, after: str) -> bool:
    """With 'respectively', the order of the list decides which value belongs to which item."""
    if not (_RESPECTIVE.search(before) and _RESPECTIVE.search(after)):
        return False
    a, b = _content(before), _content(after)
    shared = [w for w in a if a.count(w) == 1 == b.count(w)]
    return shared != [w for w in b if w in set(shared)]


# Characters that mostly build phrases such as 我们可以发现 or 呈现出. Losing them is good editing.
_LIGHT = frozenset(
    "的地得了着过在是和与并且或及可能将把被其该此这那做作像象以为对于到至达更较很已经也都又还再就才只仅个从由"
    "我们你他它样当之间中进行使用有没个自己看出呈现态度表示具而通因所来去们上下里内外时候则即若如果但却虽然"
    "说明显知道众周值注意所皆一二三四五六七八九十百千万亿零〇两分几每各某些方面情况问题存关系数代加开始产生受到"
    "人名第节章表图式计算发增减高低升降新本文研究结果据根按照系目前后先随给向让令叫被所以及"
)


def _left_out(before: str, after: str) -> tuple[str, ...]:
    """Chinese phrases of `before` that left no trace in `after`, such as a dropped condition."""
    present = set(after)
    runs = re.findall(r"[\u3400-\u9fff]+", "".join(c if c not in present else " " for c in before))
    return tuple(run for run in runs if sum(c not in _LIGHT for c in run) >= 3)


def _put_in(before: str, after: str) -> tuple[str, ...]:
    """English words that only the rewrite has, when it has clearly gained content."""
    ours, theirs = (
        {w.lower()[:5]: w for w in re.findall(r"[A-Za-z]{4,}", t) if w.lower() not in _FILLER} for t in (before, after)
    )
    came = [word for stem, word in theirs.items() if stem not in ours]
    return tuple(came) if len(came) - len(ours.keys() - theirs.keys()) >= 3 else ()


_ENDINGS = re.compile(r"(?:ide|ate|ite|ane|ene|yne|ic|ous)$")


def _chemical_swaps(source: set[str], target: set[str]) -> list[tuple[str, str]]:
    """chloride is not chlorate, and nitric is not nitrous."""
    found = []
    for old in source - target:
        for new in target - source:
            root = _ENDINGS.sub("", old)
            if root != old and len(root) >= 4 and root == _ENDINGS.sub("", new) and new != root:
                found.append((old, new))
    return sorted(found)


_EARLIER = re.compile(r"\b(?:before|prior\s+to)\b|之前|以前", re.I)
_LATER = re.compile(r"\b(?:after|following|once)\b|之后|以后", re.I)


def _time_reversed(a: str, b: str) -> bool:
    early_a, late_a, early_b, late_b = (bool(p.search(t)) for t in (a, b) for p in (_EARLIER, _LATER))
    return (early_a, late_a, early_b, late_b) in ((True, False, False, True), (False, True, True, False))


_LONG = 4000
_GLUE = frozenset(
    "的地得了着过在是和与并且或及可能将把被其该此这那做作像象以为对于到至达更较很已经也都又还再就才只仅个从由"
)


def _changed_characters(before: str, after: str) -> list[tuple[str, str]]:
    """One Chinese character replaced inside otherwise identical text, as in a misspelt name."""
    found: list[tuple[str, str]] = []
    if max(len(before), len(after)) > _LONG:  # the comparison is quadratic
        return found
    blocks = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    for k, (op, i1, i2, j1, j2) in enumerate(blocks):
        if op != "replace" or i2 - i1 != 1 or j2 - j1 != 1 or not 0 < k < len(blocks) - 1:
            continue
        old, new = before[i1], after[j1]
        if not all("\u3400" <= c <= "\u9fff" and c not in _GLUE for c in (old, new)):
            continue
        if blocks[k - 1][0] == blocks[k + 1][0] == "equal" and blocks[k - 1][2] - blocks[k - 1][1] >= 3:
            found.append((before[max(0, i1 - 2) : i2], after[max(0, j1 - 2) : j2]))
    return found


def meaning_risks(before: str, after: str) -> list[Risk]:
    a, b = _prose(before), _prose(after)
    risks: list[Risk] = []

    words_a, words_b = _words(a), _words(b)
    neg_a = [m.group(0).lower() for m in _NEGATION.finditer(a)] + _prefix_flips(words_b, words_a)
    neg_b = [m.group(0).lower() for m in _NEGATION.finditer(b)] + _prefix_flips(words_a, words_b)
    if len(neg_a) != len(neg_b):
        risks.append(Risk("negation", tuple(neg_a), tuple(neg_b)))

    for kind, groups in (
        ("certainty", _CERTAINTY),
        ("relation", _RELATION),
        ("scope", _SCOPE),
        ("effect", _EFFECT),
        ("measure", _MEASURE),
    ):
        seq_a, seq_b = _sequence(a, groups), _sequence(b, groups)
        if set(seq_a) != set(seq_b):
            risks.append(Risk(kind, seq_a, seq_b))
    for kind, groups in (("bound", _BOUND), ("direction", _DIRECTION)):
        seq_a, seq_b = _sequence(a, groups), _sequence(b, groups)
        if seq_a != seq_b:
            risks.append(Risk(kind, seq_a, seq_b))

    narrow_a, narrow_b = ({m.group(0).lower() for m in _QUALIFIER.finditer(t)} for t in (a, b))
    if narrow_a != narrow_b and not any(risk.kind == "scope" for risk in risks):
        risks.append(Risk("scope", tuple(sorted(narrow_a - narrow_b)), tuple(sorted(narrow_b - narrow_a))))
    if max(len(a), len(b)) <= _LONG:
        if swap := _swapped(before, after) or _traded(a, b):
            risks.append(Risk("order", swap, swap[::-1]))
        elif _listed_differently(a, b):
            risks.append(Risk("order", (), ()))
        dropped, added = _left_out(a, b), _left_out(b, a) + _put_in(a, b)
        if dropped or added:
            risks.append(Risk("content", dropped, added))
    if _time_reversed(a, b):
        risks.append(Risk("order", ("before",), ("after",)))
    if chemicals := _chemical_swaps(words_a, words_b):
        risks.append(Risk("name", tuple(old for old, _ in chemicals), tuple(new for _, new in chemicals)))
    if spelling := _changed_characters(a, b):
        risks.append(Risk("name", tuple(old for old, _ in spelling), tuple(new for _, new in spelling)))

    lost, new = _absent(_names(a), b), _absent(_names(b), a)
    if lost or new:
        risks.append(Risk("name", lost, new))
    return risks


def _dimension(token: Token) -> str:
    if token.kind != "number":
        return token.kind if token.kind == "citation" else ""
    value, _, unit = token.value.partition(" ")
    if not unit and re.fullmatch(r"1[5-9]\d\d|20\d\d", value):
        unit = "yr"
    return f"number {unit}"


def _order_risks(before: list[Token], after: list[Token]) -> list[Risk]:
    risks = []
    # Only like can be mistaken for like: a temperature may trade places with a duration.
    groups = {_dimension(t) for t in before}
    for group in sorted(groups):
        a = tuple(t.value for t in before if _dimension(t) == group)
        b = tuple(t.value for t in after if _dimension(t) == group)
        if a != b and Counter(a) == Counter(b) and group != "":
            risks.append(Risk("order", a, b))
    return risks


def _cancel_split_ranges(one: Counter[tuple[str, str]], other: Counter[tuple[str, str]]) -> None:
    """'from 2008 to 2016' and '2008 ... 2016' hold the same two numbers."""
    for key in [k for k in one if k[0] == "number" and ".." in k[1]]:
        ends, _, unit = key[1].partition(" ")
        pair = Counter(("number", _join(end, unit)) for end in ends.split(".."))
        if not pair - other:
            del one[key]
            other -= pair


def compare(before: str, after: str) -> Report:
    """Decide whether a rewrite keeps the facts of the original passage."""
    tokens_a, tokens_b = protected_tokens(before), protected_tokens(after)
    count_a = Counter((t.kind, t.value) for t in tokens_a)
    count_b = Counter((t.kind, t.value) for t in tokens_b)
    lost, new = count_a - count_b, count_b - count_a
    _cancel_split_ranges(lost, new)
    _cancel_split_ranges(new, lost)
    # A number that is still there but is now said once more, or once less, is a matter for the author.
    repeats = [k for side in (lost, new) for k in side if k[0] == "number" and count_a[k] and count_b[k]]
    if set(lost) | set(new) != set(repeats):
        repeats = []  # something else changed too, so show the whole difference
    for key in repeats:
        lost.pop(key, None)
        new.pop(key, None)
    changes = [Change(kind, "removed", value, n) for (kind, value), n in lost.items()]
    changes += [Change(kind, "added", value, n) for (kind, value), n in new.items()]
    risks = meaning_risks(before, after) + _order_risks(tokens_a, tokens_b)
    if repeats:
        said = ([v for (k, v), n in c.items() for _ in range(n) if (k, v) in repeats] for c in (count_a, count_b))
        first, second = (tuple(values) for values in said)
        risks.append(Risk("repeat", first, second))
    verdict: Verdict = "blocked" if changes else "confirm" if risks else "kept"
    return Report(verdict, tuple(changes), tuple(risks), tuple(tokens_a), tuple(tokens_b))
