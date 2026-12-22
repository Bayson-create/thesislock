"""Wording for rule ids, lock changes and risks. The web client imports the same JSON file."""

from __future__ import annotations

import json
from importlib import resources

_DATA: dict[str, dict[str, dict[str, str]]] = json.loads(
    (resources.files("thesislock") / "messages.json").read_text("utf-8")
)
RULES = _DATA["rules"]
LOCK = _DATA["lock"]
GROUPS = _DATA["groups"]
