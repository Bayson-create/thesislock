import asyncio
import json

import httpx
import pytest

from conftest import FILES, make_zip
from thesislock.app import archive
from thesislock.app.crossref import find_dois, match
from thesislock.app.demo import load_demo
from thesislock.app.errors import AppError, Conflict, NotFound
from thesislock.app.model import Model, ModelConfig, json_objects
from thesislock.app.service import Service, _chunks
from thesislock.app.store import Store
from thesislock.core.bib import parse

TEXT = FILES["main.md"]


def span(quote, text=TEXT):
    start = text.index(quote)
    return start, start + len(quote)


def propose(service, project, quote, replacement, version=1):
    text = service.store.file(project, "main.md")["content"]
    return service.propose(project, "main.md", *span(quote, text), replacement, version)


# ---- storage


def test_save_appends_versions_and_detects_conflicts(service, project):
    store = service.store
    assert store.save(project, "main.md", "new", 1, "edit")["version"] == 2
    assert store.save(project, "main.md", "new", 2, "edit")["version"] == 2
    with pytest.raises(Conflict) as error:
        store.save(project, "main.md", "other", 1, "edit")
    assert error.value.data == {"version": 2}
    restored = service.restore(project, "main.md", 1, 2)
    assert (restored["content"], restored["version"]) == (TEXT, 3)
    assert [v["reason"] for v in store.versions(project, "main.md")] == ["restore:1", "edit", "import"]


def test_missing_things(service, project):
    store = service.store
    for call in (
        lambda: store.project("x"),
        lambda: store.delete_project("x"),
        lambda: store.file(project, "x"),
        lambda: store.version(project, "main.md", 9),
        lambda: store.suggestion(project, "x"),
    ):
        with pytest.raises(NotFound):
            call()


def test_delete_removes_everything(service, project):
    propose(service, project, "The pump ran for 36 hours", "The pump worked for 36 hours")
    service.store.delete_project(project)
    for table in ("files", "versions", "suggestions"):
        assert service.store._all(f"SELECT * FROM {table}") == []


def test_data_survives_a_restart(tmp_path):
    path = tmp_path / "deep" / "t.db"
    first = Store(path)
    project = first.create_project("P", FILES)["id"]
    first.close()
    second = Store(path)
    assert second.contents(project) == FILES
    second.close()


def test_failed_transaction_rolls_back(service, project):
    with pytest.raises(RuntimeError), service.store.transaction():
        service.store.save(project, "main.md", "half", 1, "edit")
        raise RuntimeError
    assert service.store.file(project, "main.md")["content"] == TEXT


# ---- suggestions and the lock


def test_accept_applies_only_the_passage(service, project):
    s = propose(service, project, "The pump ran for 36 hours", "The pump worked for 36 hours")
    assert s["lock"]["verdict"] == "kept"
    saved = service.accept(project, s["id"])
    assert saved["content"] == TEXT.replace("ran for", "worked for")
    with pytest.raises(Conflict, match="suggestion_closed"):
        service.accept(project, s["id"])
    with pytest.raises(Conflict, match="suggestion_closed"):
        service.dismiss(project, s["id"])


def test_changed_facts_can_never_be_accepted(service, project):
    s = propose(service, project, "ran for 36 hours", "ran for 63 hours")
    for confirm in (False, True):
        with pytest.raises(Conflict, match="facts_changed"):
            service.accept(project, s["id"], confirm=confirm)
    assert service.store.file(project, "main.md")["content"] == TEXT


def test_meaning_change_needs_an_explicit_yes(service, project):
    s = propose(service, project, "It may fail after 40 hours", "It fails after 40 hours")
    with pytest.raises(Conflict, match="needs_confirmation"):
        service.accept(project, s["id"])
    service.accept(project, s["id"], confirm=True)
    assert service.store.suggestion(project, s["id"])["confirmed"] == 1


def test_repeated_sentence_changes_where_it_was_selected(service, project):
    second = TEXT.rindex("The pump ran.")
    s = service.propose(project, "main.md", second, second + 13, "The pump stopped.", 1)
    first = propose(service, project, "The pump ran for 36 hours", "The old pump ran for 36 hours")
    service.accept(project, first["id"])
    result = service.accept(project, s["id"])["content"]
    assert result.endswith("The pump ran.\n\nThe pump stopped.\n")


def test_suggestions_before_and_across_an_edit(service, project):
    before = propose(service, project, "The pump ran for", "A pump ran for")
    overlap = propose(service, project, "hours [@oak]. It may", "hours [@oak]. Later it may")
    after = propose(service, project, "[@oak]. It may fail", "[@oak]. This may fail")
    service.accept(project, after["id"])
    listed = [s["id"] for s in service.suggestions(project, "main.md")]
    assert listed == [before["id"]]
    assert service.store.suggestion(project, overlap["id"])["status"] == "stale"


def test_ambiguous_after_edit_is_refused(service, project):
    second = TEXT.rindex("The pump ran.")
    s = service.propose(project, "main.md", second, second + 13, "The pump stopped.", 1)
    service.store.save(project, "main.md", "x" + TEXT, 1, "edit")
    with pytest.raises(Conflict, match="anchor_ambiguous"):
        service.accept(project, s["id"])


def test_newer_proposal_replaces_older(service, project):
    a = propose(service, project, "It may fail", "It might fail")
    b = propose(service, project, "It may fail", "It could fail")
    assert [s["id"] for s in service.suggestions(project, "main.md")] == [b["id"]]
    assert service.store.suggestion(project, a["id"])["status"] == "stale"


@pytest.mark.parametrize(("start", "end"), [(-1, 4), (4, 4), (5, 4), (0, 10**6), (14, 16)])
def test_bad_selection(service, project, start, end):
    with pytest.raises(AppError, match="bad_selection"):
        service.propose(project, "main.md", start, end, "x", 1)


def test_proposal_limits(service, project):
    with pytest.raises(AppError, match="no_change"):
        propose(service, project, "It may fail", "It may fail")
    with pytest.raises(AppError, match="passage_too_long"):
        propose(service, project, "It may fail", "x" * 12_001)
    big = service.store.create_project("Big", {"a.md": "word " * 3000})["id"]
    with pytest.raises(AppError, match="passage_too_long"):
        service.propose(big, "a.md", 0, 15_000, "x", 1)
    with pytest.raises(Conflict, match="version_conflict"):
        propose(service, project, "It may fail", "It might fail", version=7)


def test_fix_is_recomputed_on_the_server(service):
    project = service.store.create_project("P", {"a.md": "It doesn't run."})["id"]
    with pytest.raises(Conflict, match="finding_gone"):
        service.fix(project, "a.md", "STY005", 0, 1)
    assert service.fix(project, "a.md", "STY005", 3, 1)["content"] == "It does not run."


def test_overview_counts(service, project):
    propose(service, project, "It may fail", "It might fail")
    main = next(f for f in service.overview(project)["files"] if f["path"] == "main.md")
    assert main["suggestions"] == 1


def test_demo_shows_every_verdict(service):
    project = load_demo(service)
    verdicts = [s["lock"]["verdict"] for s in service.suggestions(project, "04-results.md")]
    assert sorted(verdicts) == ["blocked", "confirm", "kept", "kept"]


# ---- archives


def test_zip_round_trip(service):
    data = make_zip(
        {"t/main.tex": "a\r\nb", "t/refs.bib": "@misc{a,}", "t/x.png": b"\x89", "__MACOSX/t/._main.tex": "x"}
    )
    project = service.import_archive("  ", data)
    assert project["name"] == "Thesis"
    assert archive.read_zip(service.export_archive(project["id"])) == {"t/main.tex": "a\nb", "t/refs.bib": "@misc{a,}"}


@pytest.mark.parametrize(
    "name", ["../evil.md", "/etc/evil.md", "a/../../evil.md", "C:/evil.md", "..\\evil.md", "a\x01.md"]
)
def test_paths_that_escape_are_refused(name):
    with pytest.raises(AppError, match="bad_path"):
        archive.clean_path(name)


def test_zip_slip_refuses_the_whole_archive(service):
    with pytest.raises(AppError, match="bad_path"):
        service.import_archive("x", make_zip({"ok.md": "fine", "../evil.md": "x"}))
    assert service.store.projects() == []


def test_archive_limits(monkeypatch):
    with pytest.raises(AppError, match="bad_archive"):
        archive.read_zip(b"not a zip")
    with pytest.raises(AppError, match="archive_empty"):
        archive.read_zip(make_zip({"a.png": b"x"}))
    with pytest.raises(AppError, match="not_utf8"):
        archive.read_zip(make_zip({"a.md": b"\xff\xfe\xfa"}))
    monkeypatch.setattr(archive, "MAX_FILES", 1)
    with pytest.raises(AppError, match="archive_too_many_files"):
        archive.read_zip(make_zip({"a.md": "", "b.md": ""}))
    monkeypatch.setattr(archive, "MAX_FILE_BYTES", 10)
    with pytest.raises(AppError, match="archive_too_large"):
        archive.read_zip(make_zip({"a.md": "x" * 100_000}))
    monkeypatch.setattr(archive, "MAX_ARCHIVE_BYTES", 5)
    with pytest.raises(AppError, match="archive_too_large"):
        archive.read_zip(make_zip({"a.md": "x"}))


# ---- Crossref


def record(title, year, doi):
    return {"title": [title], "issued": {"date-parts": [[year]]}, "DOI": doi}


def test_doi_match_is_exact():
    entry = parse(FILES["refs.bib"])[0]
    assert match(entry, [record("Quiet pumps!", 2015, "10.1000/A")]) == "10.1000/a"
    assert match(entry, [record("Quiet Pumps", 2016, "10.1000/a")]) is None
    assert match(entry, [record("Quiet Pumps II", 2015, "10.1000/a")]) is None
    assert match(entry, [record("Quiet Pumps", 2015, "10.1000/a"), record("Quiet Pumps", 2015, "10.1000/b")]) is None
    assert match(entry, [{}, {"title": [], "issued": {"date-parts": [[None]]}}]) is None
    assert match(parse("@misc{x, year = {2015}}")[0], [record("", 2015, "10.1000/a")]) is None


def transport(handler):
    return httpx.MockTransport(handler)


def test_doi_becomes_an_acceptable_suggestion(service, project):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"message": {"items": [record("Quiet Pumps", 2015, "10.1000/a")]}})

    service._crossref_transport = transport(handler)
    assert asyncio.run(service.find_dois(project)) == {"checked": 1, "added": 1, "failed": 0}
    assert seen[0].url.host == "api.crossref.org"
    s = service.suggestions(project, "refs.bib")[0]
    assert s["lock"]["verdict"] == "kept"
    text = service.accept(project, s["id"])["content"]
    assert parse(text)[0].fields == {"doi": "10.1000/a", "title": "Quiet Pumps", "year": "2015"}


def test_a_crossref_row_cannot_smuggle_other_changes(service, project):
    row = service.store.add_suggestion(
        project, "refs.bib", original="@article{oak,", replacement="@article{oak,\n  doi = {10.1000/a}, year = {1999},",
        start=0, base_version=1, source="crossref",
    )  # fmt: skip
    with pytest.raises(Conflict, match="facts_changed"):
        service.accept(project, row["id"])


def test_doi_failures_are_counted():
    entries = parse(FILES["refs.bib"])
    for response in (httpx.Response(500), httpx.Response(200, json={"message": None}), httpx.Response(200, text="<")):
        assert asyncio.run(find_dois(entries, transport(lambda _, r=response: r))) == ({}, 1)


# ---- model


def answering(content, status=200):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})

    return Model(ModelConfig("http://model.test/v1", "m", "sk-test-value"), transport(handler)), seen


def test_config_from_env():
    assert ModelConfig.from_env({}) is None
    config = ModelConfig.from_env(
        {"THESISLOCK_MODEL": "m", "THESISLOCK_BASE_URL": "http://x/v1/", "THESISLOCK_API_KEY": "k9"}
    )
    assert config.base_url == "http://x/v1"
    assert "k9" not in repr(config)


def test_model_edit_goes_through_the_lock(service, project):
    service.model, seen = answering('Sure. {"revised": "ran for 63 hours", "reason": "shorter"}')
    s = asyncio.run(service.edit(project, "main.md", *span("ran for 36 hours"), "shorter", 1))
    assert (s["source"], s["note"], s["lock"]["verdict"]) == ("model", "shorter", "blocked")
    assert seen[0].headers["authorization"] == "Bearer sk-test-value"


def test_model_review_drops_what_it_cannot_anchor(service, project):
    answer = {"suggestions": [
        {"original": "It may fail after 40 hours.", "revised": "It may fail after 40 h.", "reason": "r"},
        {"original": "This sentence was never written.", "revised": "x", "reason": "r"},
        {"original": "The pump ran.", "revised": "Ambiguous.", "reason": "r"},
        {"original": 5, "revised": "x"},
    ]}  # fmt: skip
    service.model, _ = answering(json.dumps(answer))
    assert asyncio.run(service.review(project, "main.md")) == {"added": 1, "dropped": 2}
    with pytest.raises(AppError, match="not_a_document"):
        asyncio.run(service.review(project, "refs.bib"))


def test_model_errors_do_not_leak(service, project):
    for content, status, code in (("no json", 200, "model_unusable"), ("sk-test-value", 401, "model_failed")):
        service.model, _ = answering(content, status)
        with pytest.raises(AppError, match=code) as error:
            asyncio.run(service.edit(project, "main.md", *span("It may"), "x", 1))
        assert "sk-test" not in str(error.value.data)

    def offline(_):
        raise httpx.ConnectError("no route")

    service.model = Model(ModelConfig("http://model.test", "m"), transport(offline))
    with pytest.raises(AppError, match="model_failed"):
        asyncio.run(service.review(project, "main.md"))
    service.model = None
    with pytest.raises(AppError, match="model_not_configured"):
        asyncio.run(service.review(project, "main.md"))


def test_truncated_model_answer_keeps_complete_items():
    text = '{"suggestions": [{"original": "a", "revised": "b"}, {"original": "c", "rev'
    assert json_objects(text) == [{"original": "a", "revised": "b"}]


def test_chunks_lose_nothing():
    text = "\n\n".join(f"Paragraph {i} " + "x" * 50 for i in range(20))
    parts = _chunks(text, 200)
    assert len(parts) > 3
    assert "".join("".join(parts).split()) == "".join(text.split())
    assert Service(Store(":memory:")).model is None


def test_a_decision_can_be_taken_back(service, project):
    original = "The pump ran for 36 hours [@oak]."
    row = service.store.file(project, "main.md")
    start = row["content"].index(original)
    item = service.propose(
        project, "main.md", start, start + len(original), original.replace("ran", "worked"), row["version"]
    )
    with pytest.raises(Conflict):
        service.reopen(project, item["id"])
    service.dismiss(project, item["id"])
    service.reopen(project, item["id"])
    saved = service.accept(project, item["id"])
    restored = service.restore(project, "main.md", row["version"], saved["version"])
    service.reopen(project, item["id"])
    assert restored["content"] == row["content"]
    assert [s["id"] for s in service.suggestions(project, "main.md")] == [item["id"]]
    assert "worked for 36 hours" in service.accept(project, item["id"])["content"]


# ---- second thoughts


def test_one_rewrite_is_taken_back_and_later_edits_stay(service, project):
    first = propose(service, project, "The pump ran for 36 hours", "The pump worked for 36 hours")
    service.accept(project, first["id"])
    text = service.store.file(project, "main.md")["content"]
    service.store.save(project, "main.md", "Note.\n\n" + text, 2, "edit")
    assert [c["status"] for c in service.closed(project, "main.md")] == ["accepted"]
    back = service.withdraw(project, first["id"])
    assert back["content"] == "Note.\n\n" + TEXT
    assert service.closed(project, "main.md") == []
    assert [s["id"] for s in service.suggestions(project, "main.md")] == [first["id"]]
    service.dismiss(project, first["id"])
    assert service.withdraw(project, first["id"])["version"] == back["version"]
    with pytest.raises(Conflict):
        service.withdraw(project, first["id"])


def test_a_rewrite_that_was_edited_since_cannot_be_taken_back(service, project):
    first = propose(service, project, "The pump ran for 36 hours", "The pump worked for 36 hours")
    service.accept(project, first["id"])
    service.store.save(project, "main.md", TEXT.replace("The pump ran", "Pumps ran"), 2, "edit")
    assert [c["lost"] for c in service.closed(project, "main.md")] == [True]
    with pytest.raises(Conflict):
        service.withdraw(project, first["id"])


def test_an_open_rewrite_whose_sentence_was_edited_is_not_lost(service, project):
    propose(service, project, "The pump ran for 36 hours", "The pump turned for 36 hours")
    item = propose(service, project, "The pump ran for 36 hours", "The pump worked for 36 hours")
    service.store.save(project, "main.md", TEXT.replace("The pump ran", "Pumps ran"), 1, "edit")
    assert service.suggestions(project, "main.md") == []
    # The first rewrite was replaced by the second one and is not listed.
    assert [(c["id"], c["lost"]) for c in service.closed(project, "main.md")] == [(item["id"], True)]
    with pytest.raises(Conflict):
        service.withdraw(project, item["id"])
    service.restore(project, "main.md", 1, 2)
    assert [c["lost"] for c in service.closed(project, "main.md")] == [False]
    service.withdraw(project, item["id"])
    assert [s["id"] for s in service.suggestions(project, "main.md")] == [item["id"]]


def test_a_corrected_model_answer_is_still_marked_as_one(service, project):
    row = service.store.file(project, "main.md")
    start, end = span("The pump ran for 36 hours")
    made = service._propose(row, TEXT[start:end], "The pump worked for 63 hours", start, "model")
    fixed = service.propose(project, "main.md", start, end, "The pump worked for 36 hours", 1, made["id"])
    assert fixed["source"] == "model"
    own = service.propose(project, "main.md", start, end, "The pump went on for 36 hours", 1)
    assert own["source"] == "author"


def test_versions_say_what_changed(service, project):
    service.store.save(project, "main.md", TEXT.replace("ran for", "worked for", 1), 1, "edit")
    rows = service.versions(project, "main.md")
    assert rows[0]["excerpt"].startswith("worked for 36 hours")
    assert rows[1]["excerpt"] == "" and "content" not in rows[0]


def test_theses_never_share_a_name(service):
    names = [service.import_archive("Moss", make_zip(FILES))["name"] for _ in range(3)]
    assert names == ["Moss", "Moss (2)", "Moss (3)"]
