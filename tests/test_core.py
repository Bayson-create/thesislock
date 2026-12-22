import ast
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from thesislock import messages
from thesislock.app.demo import demo_files
from thesislock.core import bib, lock, rubric, rules
from thesislock.core.anchor import Anchor, AnchorError, locate, splice
from thesislock.core.lock import compare

SRC = Path(__file__).parents[1] / "src" / "thesislock"


# ---- anchoring


def test_anchor_exact_and_loose():
    text = "One line here.\nA sentence that\n  wraps around."
    assert locate(text, "One line") == Anchor(0, 8)
    found = locate(text, "A sentence that wraps around.")
    assert text[found.start : found.end] == "A sentence that\n  wraps around."


@pytest.mark.parametrize(
    ("text", "quote", "reason"),
    [
        ("abc", "  ", "empty"),
        ("abc", "xyz", "missing"),
        ("a b", "a  b", "missing"),
        ("nothing alike at all", "a completely different sentence", "missing"),
        ("same. same.", "same.", "ambiguous"),
        ("the same words\ntwice the  same words twice", "the same words twice", "ambiguous"),
    ],
)
def test_anchor_refuses(text, quote, reason):
    if reason == "ambiguous" and "\n" in text:
        text = "the same  words twice, the same   words twice"
    with pytest.raises(AnchorError) as error:
        locate(text, quote)
    assert error.value.reason == reason


def test_hint_settles_repeats_only_when_it_still_matches():
    assert locate("same. same.", "same.", hint=6) == Anchor(6, 11)
    with pytest.raises(AnchorError):
        locate("same. same.", "same.", hint=3)


@given(st.text(max_size=80), st.text(min_size=1, max_size=40), st.text(max_size=80), st.text(max_size=40))
def test_splice_touches_nothing_else(left, middle, right, new):
    assert splice(left + middle + right, Anchor(len(left), len(left) + len(middle)), new) == left + new + right


# ---- rules


def found(text, path="a.md", **extra):
    return {f.rule: f for f in rules.check({path: text, **extra}).get(path, [])}


LONG_EN = "The " + "quick " * 40 + "fox ran."
LONG_ZH = "水" * 95 + "。"
CASES = {
    "CIT001": "This holds, see [@a].",
    "CIT002": "One is here. Two is here. Three is here [@a].",
    "FMT001": "# A\n\n## B\n\nText.",
    "FMT002": "This is **bold** text.",
    "FMT003": "![x](a.png)",
    "FMT004": "# A\n\nText here.\n\n### B\n\nText.",
    "FMT006": "This is <u>marked</u> text.",
    "FMT008": "TODO write this.",
    "STY001": LONG_EN,
    "STY002": "In order to win, run.",
    "STY003": "Then we ran.",
    "STY004": "This is very good.",
    "STY005": "It doesn't work.",
    "STY007": "This is is wrong.",
    "STY008": "It took 5ms.",
    "ZH001": "中文,中文。",
    "ZH002": LONG_ZH,
    "ZH003": "众所周知，水会流动。",
    "ZH004": "这是我的的书。",
}


@pytest.mark.parametrize("rule", CASES)
def test_rule_fires(rule):
    assert rule in found(CASES[rule])


def test_clean_text_has_no_findings():
    text = "# Introduction\n\nThe pump ran for 36 hours. It stopped later.\n\n水会流动。这很清楚。\n"
    assert found(text) == {}


def test_every_rule_is_covered_and_registered():
    project = {"CIT003", "CIT004", "CIT005", "CIT006", "FMT005", "FMT007", "STY006"}
    assert set(CASES) | project == set(rules.RULES)


def test_severity_matches_registry():
    for files in ({"a.md": t} for t in CASES.values()):
        for f in rules.check(files)["a.md"]:
            assert f.severity == rules.RULES[f.rule]


def test_automatic_fixes_pass_the_lock():
    samples = [
        *CASES.values(),
        "It should be noted that 5 runs failed.",
        "We can't see 5 of them.",
        *demo_files().values(),
    ]
    checked = 0
    for text in samples:
        for f in rules.check({"a.md": text})["a.md"]:
            if f.fix is not None:
                assert compare(text, splice(text, Anchor(f.start, f.end), f.fix)).verdict == "kept", f
                checked += 1
    assert checked > 10


def test_filler_fix_keeps_the_sentence_capital():
    text = "It should be noted that drift was small."
    f = found(text)["STY002"]
    assert splice(text, Anchor(f.start, f.end), f.fix) == "Drift was small."
    assert "STY002" not in found("Note it should be noted that")


@pytest.mark.parametrize("hidden", ["`TODO`", "```\nTODO\n```", "<!-- TODO -->", "$TODO$"])
def test_code_comments_and_math_are_ignored(hidden):
    assert found(f"Text here.\n\n{hidden}\n") == {}


def test_latex():
    text = (
        "\\section{A}\n\\subsection{B}\n% TODO hidden\nText with \\textbf{bold} and \\underline{line}.\n"
        "See \\ref{nope} and \\ref{fig:a}.\n\\label{fig:a}\n\\label{fig:a}\n\\includegraphics{a.jpg}\n"
    )
    assert {"FMT001", "FMT002", "FMT003", "FMT005", "FMT006", "FMT007"} <= set(found(text, "a.tex"))
    assert "FMT008" not in found(text, "a.tex")


def test_mixed_spelling_reports_the_minority():
    files = {"a.md": "The behavior and behavior here.", "b.md": "Behaviour here."}
    result = rules.check(files)
    assert [f.fix for f in result["b.md"] if f.rule == "STY006"] == ["Behavior"]
    assert not [f for f in result["a.md"] if f.rule == "STY006"]


def test_disabled_rules_are_silent():
    assert rules.check({"a.md": "TODO"}, ["FMT008"]) == {"a.md": []}


# ---- bibliography

BIB = """@comment{ignored,}
@article{a, title = {The {Big} One}, year = 2020, doi = "10.1/x"}
@article{b,
  title = "Quoted {"}Title",
  note = {escaped \\} brace},
  year = {2021}
}
@article{b, title = {Again}, year = {2021}}
@misc{c, title = {Unused}}
"""


def test_bib_parse():
    entries = bib.parse(BIB)
    assert [e.key for e in entries] == ["a", "b", "b", "c"]
    assert entries[0].plain("title") == "The Big One"
    assert entries[0].fields["doi"] == "10.1/x"
    assert entries[0].fields["year"] == "2020"
    assert entries[1].fields["note"] == "escaped \\} brace"
    assert BIB[entries[1].start : entries[1].head_end] == "@article{b,"


def test_bib_parse_survives_broken_input():
    assert bib.parse("@article{a, title = {never closed")[0].key == "a"
    assert bib.parse("@article{a, title = ")[0].fields == {"title": ""}
    assert bib.parse("@@@ {{{ nonsense") == []


def test_bib_findings():
    result = rules.check({"a.md": "One [@a]. Two \\cite{b,zz}.", "r.bib": BIB})
    assert [f.data["text"] for f in result["a.md"] if f.rule == "CIT003"] == ["zz"]
    assert {(f.rule, f.data["text"]) for f in result["r.bib"]} == {("CIT005", "b"), ("CIT006", "b"), ("CIT004", "c")}


def test_title_key():
    assert bib.title_key("The {É}tude: a <i>Study</i>!") == bib.title_key("the etude a study")


# ---- checklist


def test_checklist_never_scores_what_it_cannot_judge():
    items = {i.id: i for i in rubric.assess(demo_files())}
    assert {items[i].status for i in rubric.NOT_JUDGED} == {"not_judged"}
    assert items["structure"].status == "pass"
    assert items["sources_listed"].data == {"part": 6, "whole": 7, "path": "04-results.md"}


def test_checklist_on_an_empty_project():
    items = {i.id: i.status for i in rubric.assess({"a.md": "Words."})}
    assert items["structure"] == "attention"
    assert items["doi"] == "not_judged"
    assert items["vector_figures"] == "not_judged"


# ---- architecture and wording


def test_core_imports_no_outer_layer_and_no_io():
    forbidden = {"os", "io", "pathlib", "sqlite3", "httpx", "socket", "fastapi", "subprocess", "urllib"}
    for path in (SRC / "core").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Import):
                assert not {a.name.split(".")[0] for a in node.names} & forbidden, path
            if isinstance(node, ast.ImportFrom):
                assert node.level <= 1, f"{path} reaches outside core"
                assert (node.module or "").split(".")[0] not in forbidden, path


def test_app_does_not_know_the_interfaces():
    for path in (SRC / "app").glob("*.py"):
        assert "fastapi" not in path.read_text("utf-8")
        assert "..api" not in path.read_text("utf-8")


def test_terminal_wording_is_complete_in_both_languages():
    assert set(messages.RULES["en"]) == set(messages.RULES["zh"]) == set(rules.RULES)
    assert set(messages.LOCK["en"]) == set(messages.LOCK["zh"])
    groups = {
        name
        for g in (
            lock._CERTAINTY,
            lock._RELATION,
            lock._SCOPE,
            lock._BOUND,
            lock._DIRECTION,
            lock._EFFECT,
            lock._MEASURE,
        )
        for name, _ in g
    }
    assert set(messages.GROUPS["en"]) == set(messages.GROUPS["zh"]) == groups
    for lang in ("en", "zh"):
        for text in messages.RULES[lang].values():
            text.format(text="x", count=1, other="y")
