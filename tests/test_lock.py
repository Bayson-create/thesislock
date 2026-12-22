import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from thesislock.core.lock import compare, protected_tokens


def values(text):
    return [t.value for t in protected_tokens(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,240 samples", ["1240"]),
        ("5 percent and 5% and 5\\% and 5％", ["5 %"] * 4),
        ("3 percentage points", ["3 pp"]),
        ("误差降低 15 个百分点", ["15 pp"]),
        ("误差降低百分之十五", ["15 %"]),
        ("5–10 ms", ["5..10 ms"]),
        ("5 ms to 10 ms", ["5..10 ms"]),
        ("5 ms to 10 s", ["5 ms", "10 s"]),
        ("2 million and 2,000,000", ["2000000", "2000000"]),
        ("3 万人", ["30000"]),
        ("twenty-five sensors", ["25"]),
        ("twenty sensors", ["20"]),
        ("twenty-one sensors", ["21"]),
        ("two hundred metres", ["200 m"]),
        ("twelve hours", ["12 h"]),
        ("half of them", ["50 %"]),
        ("half million", ["500000"]),
        ("数量翻倍", ["2 x"]),
        ("共二十三个", ["23"]),
        ("二〇二〇年", ["2020 yr"]),
        ("一个方法，三思而行", []),
        ("14:00", ["14:00"]),
        ("on 2021-03-04", ["2021-03-04"]),
        ("1.5e-3 s", ["1.5e-3 s"]),
        ("−4 °C", ["-4 °C"]),
        ("\\SI{5}{ms} and \\num{7}", ["5 ms", "7"]),
        ("5~ms", ["5 ms"]),
        ("12 L/m² and 3 µg/m^3", ["12 L/m²", "3 µg/m^3"]),
        ("5 grams/day and 90 km/h", ["5 g/d", "90 km/h"]),
        ("1. first\n2) second", []),
        ("[@a; @b, p. 5]", ["@a", "@b", "5"]),
        ("\\citep[p.~5]{a, b}", ["@a", "@b", "5"]),
        ("as in [3, 4–6]", ["[3,4-6]"]),
        ("Smith et al. (2020) and (Smith, 2020)", ["Smith 2020", "Smith 2020"]),
        ("mail me@example.org", []),
        ("$x + 1$", ["x+1"]),
        ("\\(a\\) \\[b\\] $$c$$", ["a", "b", "c"]),
        ("\\begin{align}a&=1\\label{eq:a}\\end{align}", ["a&=1", "label:eq:a"]),
        ("it costs $5 and $10", ["5", "10"]),
        ("\\ref{a} \\cref{b,c} \\label{d}", ["ref:a", "ref:b", "ref:c", "label:d"]),
        ("![x](fig/a.pdf) \\includegraphics[width=3cm]{b.png}", ["fig/a.pdf", "b.png"]),
        ("https://example.org/a. 10.1000/ABC.", ["https://example.org/a", "10.1000/abc"]),
        ("RQ1 and ResNet50", []),
    ],
)
def test_tokens(text, expected):
    assert values(text) == expected


def test_token_positions_point_at_the_source():
    text = "It took 12 ms at $x$ [@k]."
    assert [text[t.start : t.end] for t in protected_tokens(text)] == ["12 ms", "$x$", "@k"]


@pytest.mark.parametrize(
    ("before", "after", "kind"),
    [
        ("It did not work.", "It worked.", "negation"),
        ("It is stable.", "It is unstable.", "negation"),
        ("It may work.", "It works.", "certainty"),
        ("A is correlated with B.", "A causes B.", "relation"),
        ("Some sites failed.", "All sites failed.", "scope"),
        ("At least 5 failed.", "At most 5 failed.", "bound"),
        ("It rose.", "It fell.", "direction"),
        ("We used ResNet50.", "We used ResNet.", "name"),
        ("Group A won.", "Group B won.", "name"),
        ("A took 5 s, B took 9 s.", "A took 9 s, B took 5 s.", "order"),
        ("As shown [@a] and [@b].", "As shown [@b] and [@a].", "order"),
        (
            "Small firms fell, while large firms were stable.",
            "Large firms fell, whereas small firms were stable.",
            "order",
        ),
        ("性别的影响不显著，而年龄的影响显著。", "年龄的影响不显著，而性别的影响显著。", "order"),
        ("Children older than 6 took part.", "Children aged 6 and older took part.", "bound"),
        ("合金在600 ℃以下稳定。", "合金在600 ℃以上稳定。", "bound"),
        ("补贴抑制了创新。", "补贴促进了创新。", "effect"),
        ("出口年均增长6.8%。", "出口累计增长6.8%。", "measure"),
        ("知县顾廷璋下令修桥。", "知县顾廷章下令修桥。", "name"),
        ("Teachers in northern Tessaly answered.", "Teachers in Tessaly answered.", "scope"),
        ("两个村庄都没有建立合作社。", "两个村庄并非都建立了合作社。", "scope"),
    ],
)
def test_risks_need_confirmation(before, after, kind):
    report = compare(before, after)
    assert report.verdict == "confirm"
    assert kind in {r.kind for r in report.risks}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("It was not stable.", "It was unstable."),
        ("It is not only fast but small.", "It is fast and small."),
        ("The sensor by Alder failed.", "Alder built the sensor that failed."),
        ("At least 5 failed.", "No fewer than 5 failed."),
        ("不同方法", "各种方法"),
    ],
)
def test_safe_rewrites_are_kept(before, after):
    assert compare(before, after).verdict == "kept"


def test_blocked_names_both_sides():
    report = compare("Two runs took 5 ms. Two more followed.", "Two runs took 6 ms.")
    assert report.verdict == "blocked"
    assert {(c.change, c.value) for c in report.changes} == {("removed", "5 ms"), ("removed", "2"), ("added", "6 ms")}


number = st.integers(0, 10**7)
unit = st.sampled_from(["", " ms", " %", " kg", " °C"])
filler = st.text(alphabet="abcdefgh ,.\n", max_size=30)


@given(st.text(max_size=300))
@settings(max_examples=300)
def test_identity_is_always_kept(text):
    assert compare(text, text).verdict == "kept"


@given(filler, number, unit, filler, number)
def test_any_changed_number_is_blocked(left, a, u, right, b):
    before, after = f"{left} value {a}{u} {right}", f"{left} value {b}{u} {right}"
    assert (compare(before, after).verdict == "blocked") == (a != b)


@given(st.text(max_size=200), st.text(max_size=200))
def test_verdict_is_symmetric(a, b):
    assert compare(a, b).verdict == compare(b, a).verdict


@given(st.text(max_size=300))
def test_tokens_stay_inside_the_text(text):
    assert all(0 <= t.start < t.end <= len(text) for t in protected_tokens(text))


def test_long_hostile_input_is_fast():
    import time

    for text in ("$" * 20_000, "\\cite{" * 5_000, "1," * 20_000, "[1," * 8_000, "a " * 40_000, "不" * 40_000):
        start = time.perf_counter()
        compare(text, text + "x")
        assert time.perf_counter() - start < 5


def test_evaluation_does_not_regress():
    from evals.run import evaluate

    recorded = json.loads((Path(__file__).parents[1] / "evals" / "results.json").read_text("utf-8"))
    assert [evaluate(r["split"]) for r in recorded] == recorded


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("从2008年到2016年，人口从310万增加到425万。", "人口由2008年的310万增加到2016年的425万。"),
        ("It was significant ($p < .01$).", "It was significant ($p < 0.01$)."),
        ("收入高出约三成。", "收入高出约30%。"),
        ("试件养护28天。", "试件养护28 d。"),
        ("They were heated up to 450 °C for 2 hours.", "They were heated to 450 °C for 2 h."),
        ("该药物没有对心率造成影响。", "该药物对心率无影响。"),
    ],
)
def test_same_fact_in_another_form(before, after):
    report = compare(before, after)
    assert report.verdict in ("kept", "confirm")
    assert not report.changes, report
