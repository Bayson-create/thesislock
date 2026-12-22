"""The core flow in a real browser: `pytest -m e2e` (needs a built web client and `playwright install chromium`)."""

import os
import re
import subprocess
import sys
import time
import zipfile

import httpx
import pytest

from conftest import FILES, make_zip

pytestmark = pytest.mark.e2e
PORT = os.environ.get("THESISLOCK_E2E_PORT", "8766")
URL = f"http://127.0.0.1:{PORT}"


@pytest.fixture
def server():
    process = subprocess.Popen([sys.executable, "-m", "thesislock", "serve", "--demo", "--port", PORT])
    try:
        for _ in range(100):
            try:
                httpx.get(f"{URL}/api/state")
                break
            except httpx.TransportError:
                time.sleep(0.1)
        yield
    finally:
        process.terminate()
        process.wait(10)


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        chromium = p.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(locale="en-GB", viewport={"width": 1440, "height": 900}, accept_downloads=True)
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    context.set_default_timeout(8000)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None)
    page.goto(URL)
    page.locator(".cm-content").wait_for()
    yield page
    context.close()
    assert errors == []


def import_thesis(page, name):
    page.locator("input[type=file]").set_input_files(
        {"name": f"{name}.zip", "mimeType": "application/zip", "buffer": make_zip(FILES)}
    )
    page.get_by_text(f"{name} imported").wait_for()
    page.get_by_role("button", name="main.md").click()
    page.get_by_role("heading", name="main.md").wait_for()


def compose(page, sentence, replacement):
    page.locator(".cm-line", has_text=sentence).first.click()
    page.get_by_role("button", name="Rewrite", exact=True).click()
    page.get_by_role("textbox", name="Rewrite", exact=True).fill(replacement)


def test_demo_shows_three_verdicts_and_never_accepts_changed_facts(page):
    for verdict in ("Facts kept", "Check meaning", "Facts changed"):
        assert page.get_by_role("button", name=re.compile(verdict)).count() >= 1
    # What was blocked is what opens first.
    card = page.locator(".card.open")
    assert card.locator(".collation .changed .cell").all_inner_texts() == ["0.3\u00a0°C", "0.2\u00a0°C"]
    assert card.get_by_role("button", name="Accept").count() == 0
    assert card.get_by_role("button", name="Edit by hand").is_visible()


def test_rewrite_accept_undo_restore_export(page):
    import_thesis(page, "Flow")
    original = "The pump ran for 36 hours [@oak]. It may fail after 40 hours."
    compose(page, original, original.replace("36", "63"))
    page.locator(".composer .verdict.blocked").wait_for()
    page.get_by_role("textbox", name="Rewrite", exact=True).fill(original.replace("ran", "worked"))
    page.locator(".composer .verdict.kept").wait_for()
    page.get_by_role("button", name="Add to review", exact=True).click()
    page.get_by_role("button", name="Accept", exact=True).click()
    page.locator(".cm-content", has_text="worked for 36 hours").wait_for()
    page.get_by_role("button", name="Undo").click()
    page.locator(".cm-content", has_text="ran for 36 hours").wait_for()
    page.get_by_role("button", name="Accept", exact=True).wait_for()
    page.get_by_role("tab", name="Versions").click()
    page.get_by_role("button", name=re.compile("Rewrite accepted")).click()
    page.get_by_role("button", name="Restore", exact=True).click()
    page.locator(".cm-content", has_text="worked for 36 hours").wait_for()
    with page.expect_download() as download:
        page.get_by_role("button", name="Export").click()
    assert download.value.suggested_filename == "Flow.zip"


def test_typing_saving_and_conflict(page):
    import_thesis(page, "Conflict")
    page.locator(".cm-line", has_text="# Introduction").click()
    page.keyboard.press("End")
    page.keyboard.type(" mine")
    page.get_by_text("Not saved").wait_for()
    page.keyboard.press("Control+s")
    page.get_by_text("Version 2").wait_for()
    project = next(p for p in httpx.get(f"{URL}/api/state").json()["projects"] if p["name"] == "Conflict")["id"]
    body = {"path": "main.md", "content": "# Elsewhere\n", "base_version": 2}
    httpx.put(f"{URL}/api/projects/{project}/file", json=body, headers={"X-ThesisLock": "1"}).raise_for_status()
    page.keyboard.type(" again")
    page.keyboard.press("Control+s")
    page.get_by_role("button", name="Keep mine").click()
    page.get_by_text("Version 4").wait_for()
    assert "mine again" in page.locator(".cm-content").inner_text()


def test_fix_language_and_theme(page):
    page.get_by_role("button", name="01-introduction.md").click()
    page.get_by_role("heading", name="01-introduction.md").wait_for()
    page.get_by_role("tab", name="Issues").click()
    page.get_by_role("button", name="Fix", exact=True).first.click()
    page.locator(".cm-content", has_text="It is not known").wait_for()
    page.get_by_role("button", name="中文").click()
    page.get_by_role("tab", name="问题").wait_for()
    page.get_by_role("button", name="深色").click()
    page.reload()
    page.get_by_role("tab", name="问题", selected=True).wait_for()
    page.get_by_role("heading", name="01-introduction.md").wait_for()
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"


def test_phone_layout_reaches_every_pane(browser, server):
    context = browser.new_context(locale="en-GB", viewport={"width": 320, "height": 568})
    context.set_default_timeout(8000)
    page = context.new_page()
    page.goto(URL)
    page.get_by_role("button", name=re.compile("^Review")).click()
    page.locator(".card.open").wait_for()
    page.get_by_role("button", name="Files").click()
    page.get_by_role("button", name="03-methods.md").click()
    page.get_by_role("heading", name="03-methods.md").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= 320
    context.close()


def test_delete_asks_first(page):
    import_thesis(page, "Gone")
    page.get_by_role("button", name="Delete thesis").click()
    page.get_by_role("button", name="Cancel").click()
    assert page.get_by_role("combobox", name="Thesis").locator("option", has_text="Gone").count() == 1
    page.get_by_role("button", name="Delete thesis").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("combobox", name="Thesis").locator("option", has_text="Gone").wait_for(state="detached")


def test_typing_during_a_slow_save_is_kept(page):
    def slow(route):
        time.sleep(0.6)
        route.continue_()

    page.route("**/file", lambda route: slow(route) if route.request.method == "PUT" else route.continue_())
    import_thesis(page, "Slow")
    page.locator(".cm-line", has_text="# Introduction").click()
    page.keyboard.press("End")
    page.keyboard.type(" one")
    page.keyboard.press("Control+s")
    page.keyboard.type(" two")
    page.get_by_text("Not saved").wait_for()
    page.keyboard.press("Control+s")
    page.get_by_text("Version 3").wait_for()
    assert "# Introduction one two" in page.locator(".cm-content").inner_text()


def test_marks_follow_unsaved_edits(page):
    page.locator(".cm-line", has_text="# Results").first.click()
    page.keyboard.press("Home")
    page.keyboard.type("Early words. ")
    page.get_by_role("button", name=re.compile("Check meaning")).click()
    assert page.locator(".m-rewrite.active:not(.m-sign)").all_inner_texts()[0].startswith("The data suggest")


def test_nothing_is_lost_by_a_slip(page):
    card = page.locator(".card.open")
    card.get_by_role("button", name="Put facts back").click()
    page.locator(".card.open .verdict.kept").wait_for()
    card.get_by_role("button", name="Dismiss").click()
    page.get_by_role("button", name="Undo").click()
    page.locator(".card.open .verdict.kept").wait_for()
    page.locator(".cm-line", has_text="# ").first.click()
    page.get_by_role("button", name="Rewrite", exact=True).click()
    field = page.get_by_role("textbox", name="Rewrite", exact=True)
    field.fill("half a thought")
    page.get_by_role("tab", name="Issues").click()
    page.get_by_role("tab", name="Rewrites").click()
    assert field.input_value() == "half a thought"
    page.keyboard.press("Tab")
    field.press("Escape")
    page.get_by_role("button", name="Undo").click()
    assert field.input_value() == "half a thought"


def test_a_marked_sentence_opens_its_rewrite_on_a_phone(browser, server):
    context = browser.new_context(locale="en-GB", viewport={"width": 412, "height": 917})
    context.set_default_timeout(8000)
    page = context.new_page()
    page.goto(URL)
    # Tapping the words keeps them at hand; the bar below says what they are and leads on.
    page.locator(".m-rewrite.blocked:not(.m-sign)").first.click()
    page.locator(".pointed .verdict.blocked").wait_for()
    page.locator(".pointed").get_by_role("button", name="Review").last.click()
    page.locator(".card.open .verdict.blocked").wait_for()
    page.get_by_role("button", name="Show in text").click()
    page.locator(".m-sign.blocked").first.click()
    page.locator(".card.open .verdict.blocked").wait_for()
    context.close()


def test_an_open_checklist_item_leads_to_its_issue(page):
    page.get_by_role("tab", name="Checklist").click()
    page.get_by_role("button", name=re.compile("Cited sources are listed")).click()
    page.locator(".rows .error [aria-current]", has_text="CIT").first.wait_for()
    assert page.get_by_role("tab", name=re.compile("Issues")).get_attribute("aria-selected") == "true"


def test_a_decision_can_be_taken_back_long_after(page):
    import_thesis(page, "Later")
    original = "The pump ran for 36 hours [@oak]. It may fail after 40 hours."
    compose(
        page,
        original,
        f"Here is the rewrite:\n\n{original.replace('ran', 'worked')}\n\nLet me know if it is too short.",
    )
    page.locator(".left-out", has_text="Let me know").wait_for()
    page.get_by_role("button", name="Add to review", exact=True).click()
    page.get_by_role("button", name="Accept", exact=True).click()
    page.locator(".cm-content", has_text="worked for 36 hours").wait_for()
    page.locator(".cm-line", has_text="# Introduction").click()
    page.keyboard.press("End")
    page.keyboard.type(" later")
    page.get_by_role("button", name="Close").click()
    page.get_by_text("Handled").click()
    page.get_by_role("button", name="Take back").click()
    page.locator(".cm-content", has_text="ran for 36 hours").wait_for()
    assert "# Introduction later" in page.locator(".cm-content").inner_text()
    page.get_by_role("button", name="Dismiss").click()
    page.get_by_text("Handled").click()
    page.get_by_role("button", name="Take back").click()
    page.get_by_role("button", name="Accept", exact=True).wait_for()


def test_a_draft_survives_a_reload_and_a_second_click(page):
    page.locator(".cm-line", has_text="# ").first.click()
    page.get_by_role("button", name="Rewrite", exact=True).click()
    field = page.get_by_role("textbox", name="Rewrite", exact=True)
    field.fill("half a thought")
    page.get_by_role("button", name="Rewrite", exact=True).click()
    assert field.input_value() == "half a thought"
    page.reload()
    field.wait_for()
    assert field.input_value() == "half a thought"


def test_unsaved_words_are_in_the_export_and_survive_an_import(page, tmp_path):
    page.locator(".cm-content").click()
    page.keyboard.press("Control+Home")
    page.keyboard.type("Zebrafish. ")
    with page.expect_download() as download:
        page.get_by_role("button", name="Export").click()
    with zipfile.ZipFile(download.value.path()) as exported:
        assert any(b"Zebrafish. " in exported.read(name) for name in exported.namelist())
    page.locator(".cm-content").click()
    page.keyboard.press("Control+Home")
    page.keyboard.type("Quokka. ")
    page.get_by_text("Quokka.").wait_for()
    archive = tmp_path / "Other.zip"
    archive.write_bytes(make_zip(FILES))
    page.locator("input[type=file]").set_input_files(archive)
    page.get_by_role("status").filter(has_text="Other").wait_for()
    page.get_by_label("Thesis", exact=True).select_option(label="Moss Roofs")
    page.get_by_role("button", name="04-results.md").click()
    page.get_by_text("Quokka.").wait_for()


def test_a_rewrite_of_an_edited_sentence_is_shown_as_handled(page):
    page.locator(".cm-content").get_by_text("rooms below").first.click()
    page.keyboard.type("x")
    page.get_by_role("button", name="Save").click()
    page.locator(".toast").get_by_role("button", name="Review").click()
    line = page.locator(".closed li").first
    line.get_by_text("Text changed since").wait_for()
    line.get_by_role("button", name="Copy rewrite").wait_for()
