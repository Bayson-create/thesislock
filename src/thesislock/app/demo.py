"""Load the bundled fictional thesis."""

from __future__ import annotations

import json
from importlib import resources

from .archive import is_text
from .service import Service


def demo_files() -> dict[str, str]:
    root = resources.files("thesislock") / "demo"
    return {item.name: item.read_text("utf-8").replace("\r\n", "\n") for item in root.iterdir() if is_text(item.name)}


def load_demo(service: Service) -> str:
    project = service.store.create_project("Moss Roofs", demo_files())
    raw = (resources.files("thesislock") / "demo" / "suggestions.json").read_text("utf-8")
    for item in json.loads(raw):
        row = service.store.file(project["id"], item["path"])
        start = row["content"].index(item["original"])
        service.store.add_suggestion(
            project["id"], item["path"], original=item["original"], replacement=item["replacement"],
            start=start, base_version=1, source="example",
        )  # fmt: skip
    return str(project["id"])
