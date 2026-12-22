import json

import pytest

from conftest import FILES
from thesislock import cli


@pytest.fixture
def thesis(tmp_path):
    (tmp_path / "chapters").mkdir()
    (tmp_path / "chapters" / "a.md").write_text(FILES["main.md"] + "\nTODO\n", "utf-8")
    (tmp_path / "refs.bib").write_text(FILES["refs.bib"], "utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.md").write_text("TODO", "utf-8")
    return tmp_path


def test_check_text(thesis, capsys):
    assert cli.main(["check", str(thesis)]) == 1
    out = capsys.readouterr().out
    assert "chapters/a.md:9:1  error   FMT008" in out
    assert "node_modules" not in out
    assert cli.main(["check", str(thesis), "--fail-on", "never", "--lang", "zh"]) == 0
    assert "未完成标记" in capsys.readouterr().out
    assert cli.main(["check", str(thesis), "--disable", "FMT008"]) == 0
    assert cli.main(["check", str(thesis), "--disable", "FMT008", "--fail-on", "info"]) == 1


def test_check_json_and_sarif(thesis, capsys):
    cli.main(["check", str(thesis), "--format", "json"])
    assert json.loads(capsys.readouterr().out)["findings"][0]["line"] == 9
    cli.main(["check", str(thesis), "--format", "sarif"])
    run = json.loads(capsys.readouterr().out)["runs"][0]
    region = run["results"][0]["locations"][0]["physicalLocation"]["region"]
    assert region == {"startLine": 9, "startColumn": 1, "endLine": 9, "endColumn": 5}
    assert {r["ruleId"] for r in run["results"]} <= {r["id"] for r in run["tool"]["driver"]["rules"]}


def test_check_single_file_uses_the_bibliography_beside_it(tmp_path, capsys):
    (tmp_path / "a.md").write_text("Shown [@oak] and [@nope].", "utf-8")
    (tmp_path / "refs.bib").write_text(FILES["refs.bib"], "utf-8")
    assert cli.main(["check", str(tmp_path / "a.md")]) == 1
    out = capsys.readouterr().out
    assert "nope" in out
    assert "refs.bib:" not in out


def test_usage_errors(tmp_path, capsys):
    (tmp_path / "bad.md").write_bytes(b"\xff\xfe\xfa")
    for args in (["check", str(tmp_path / "missing")], ["check", str(tmp_path)], ["guard", "nope", "nope"]):
        assert cli.main(args) == 2
    (tmp_path / "bad.md").unlink()
    assert cli.main(["check", str(tmp_path)]) == 2
    (tmp_path / "a.md").write_text("x", "utf-8")
    assert cli.main(["check", str(tmp_path), "--disable", "NOPE1"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_guard(tmp_path, capsys):
    def run(before, after, *flags):
        (tmp_path / "a.md").write_text(before, "utf-8")
        (tmp_path / "b.md").write_text(after, "utf-8")
        return cli.main(["guard", str(tmp_path / "a.md"), str(tmp_path / "b.md"), *flags])

    assert run("It took 5 ms.", "It took 6 ms.") == 1
    assert "removed number: 5 ms" in capsys.readouterr().out
    assert run("It may work.", "It works.") == 0
    assert "certainty: tentative -> none" in capsys.readouterr().out
    assert run("It may work.", "It works.", "--strict") == 1
    capsys.readouterr()
    assert run("Same.", "Same.", "--format", "json") == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "kept"


def test_serve_wiring(monkeypatch, tmp_path, capsys):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: calls.append((app, kw)))
    monkeypatch.setenv("THESISLOCK_HOME", str(tmp_path))
    monkeypatch.delenv("THESISLOCK_MODEL", raising=False)
    assert cli.main(["serve", "--demo", "--port", "8766"]) == 0
    assert calls[0][1]["host"] == "127.0.0.1"
    assert not (tmp_path / "thesislock.db").exists()
    assert cli.main(["serve", "--host", "0.0.0.0"]) == 0
    assert "no login" in capsys.readouterr().err
    assert (tmp_path / "thesislock.db").exists()
