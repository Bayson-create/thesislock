"""Command line: serve the editor, check a thesis, guard a rewrite."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import __version__
from .app.archive import MAX_FILE_BYTES, is_text
from .core import rules
from .core.lock import Report, compare
from .messages import GROUPS, LOCK, RULES

SEVERITIES = ("info", "warning", "error")
SARIF_LEVEL = {"error": "error", "warning": "warning", "info": "note"}
SKIPPED = {"node_modules", ".git", ".venv", "venv", "build", "dist", "_minted"}


class UsageError(Exception):
    pass


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise UsageError(f"{path}: file is larger than {MAX_FILE_BYTES // 1024 // 1024} MB")
        return path.read_text("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError as error:
        raise UsageError(f"{path}: not UTF-8") from error
    except OSError as error:
        raise UsageError(f"{path}: {error.strerror}") from error


def collect(root: Path) -> dict[str, str]:
    if root.is_file():
        # A single document is checked together with the bibliographies beside it.
        near = sorted(root.parent.glob("*.bib")) if rules.is_document(str(root)) else []
        return {p.name: _read(p) for p in [root, *near]}
    if not root.is_dir():
        raise UsageError(f"{root}: no such file or folder")
    files = {}
    for folder, names, entries in os.walk(root):
        names[:] = sorted(n for n in names if n not in SKIPPED and not n.startswith("."))
        for entry in sorted(entries):
            path = Path(folder) / entry
            if is_text(entry):
                files[path.relative_to(root).as_posix()] = _read(path)
    if not files:
        raise UsageError(f"{root}: no .md, .tex or .bib files")
    return files


def _position(text: str, offset: int) -> tuple[int, int]:
    return text.count("\n", 0, offset) + 1, offset - (text.rfind("\n", 0, offset) + 1) + 1


def _sarif(files: dict[str, str], found: dict[str, list[rules.Finding]], root: Path) -> dict[str, Any]:
    prefix = "" if root.is_file() or root.is_absolute() or str(root) == "." else root.as_posix().rstrip("/") + "/"
    results = []
    for path, items in found.items():
        for item in items:
            line, column = _position(files[path], item.start)
            end_line, end_column = _position(files[path], item.end)
            results.append({
                "ruleId": item.rule,
                "level": SARIF_LEVEL[item.severity],
                "message": {"text": RULES["en"][item.rule].format(**item.data)},
                "locations": [{"physicalLocation": {
                    "artifactLocation": {"uri": prefix + path},
                    "region": {"startLine": line, "startColumn": column, "endLine": end_line, "endColumn": end_column},
                }}],
            })  # fmt: skip
    driver = {"name": "ThesisLock", "version": __version__, "rules": [{"id": r} for r in rules.RULES]}
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": driver}, "results": results, "columnKind": "unicodeCodePoints"}],
    }


def check(args: argparse.Namespace) -> int:
    root = Path(args.path)
    files = collect(root)
    unknown = set(args.disable) - set(rules.RULES)
    if unknown:
        raise UsageError(f"unknown rule: {', '.join(sorted(unknown))}")
    found = rules.check(files, args.disable)
    if root.is_file():
        found = {root.name: found.get(root.name, [])}
    everything = [f for items in found.values() for f in items]
    if args.format == "json":
        rows = [
            {"path": p, "line": _position(files[p], f.start)[0], "column": _position(files[p], f.start)[1], **asdict(f)}
            for p, items in found.items()
            for f in items
        ]
        print(json.dumps({"version": __version__, "findings": rows}, ensure_ascii=False, indent=2))
    elif args.format == "sarif":
        print(json.dumps(_sarif(files, found, root), ensure_ascii=False, indent=2))
    else:
        for path, items in found.items():
            for f in items:
                line, column = _position(files[path], f.start)
                print(f"{path}:{line}:{column}  {f.severity:<7} {f.rule}  {RULES[args.lang][f.rule].format(**f.data)}")
        counts = "  ".join(f"{s} {sum(f.severity == s for f in everything)}" for s in reversed(SEVERITIES))
        print(f"{len(files)} files  {counts}")
    if args.fail_on == "never":
        return 0
    limit = SEVERITIES.index(args.fail_on)
    return int(any(SEVERITIES.index(f.severity) >= limit for f in everything))


def _describe(report: Report, lang: str) -> str:
    words = LOCK[lang]
    lines = [words[report.verdict]]
    lines += [
        f"  {words[c.change]} {words[c.kind]}: {c.value}" + (f" (x{c.count})" if c.count > 1 else "")
        for c in report.changes
    ]
    for risk in report.risks:
        before, after = (
            ", ".join(GROUPS[lang].get(v, v) for v in side) or words["none"] for side in (risk.before, risk.after)
        )
        lines.append(f"  {words[risk.kind]}: {before} -> {after}")
    return "\n".join(lines)


def guard(args: argparse.Namespace) -> int:
    report = compare(_read(Path(args.before)), _read(Path(args.after)))
    if args.format == "json":
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        print(_describe(report, args.lang))
    if report.verdict == "blocked":
        return 1
    return int(report.verdict == "confirm" and args.strict)


def data_file() -> Path:
    home = os.environ.get("THESISLOCK_HOME")
    return (Path(home) if home else Path.home() / ".thesislock") / "thesislock.db"


def serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .api import LOOPBACK, STATIC, create_app
    from .app.demo import load_demo
    from .app.model import Model, ModelConfig
    from .app.service import Service
    from .app.store import Store

    config = ModelConfig.from_env()
    service = Service(Store(":memory:" if args.demo else data_file()), Model(config) if config else None)
    if args.demo:
        load_demo(service)
    if not (STATIC / "index.html").exists():
        print("warning: the web client is not built. Run: cd web && npm ci && npm run build", file=sys.stderr)
    if args.host not in LOOPBACK:
        print("warning: ThesisLock has no login. Anyone who can reach this address can read and edit.", file=sys.stderr)
    print(f"ThesisLock {__version__}  http://{'127.0.0.1' if args.host == '0.0.0.0' else args.host}:{args.port}")  # noqa: S104
    uvicorn.run(
        create_app(service, allowed_hosts=[*LOOPBACK, *args.allow_host], demo=args.demo),
        host=args.host, port=args.port, log_level="warning",
    )  # fmt: skip
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="thesislock", description="Let AI edit your sentences, not your facts.")
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)

    cmd = commands.add_parser("serve", help="open the local editor")
    cmd.add_argument("--demo", action="store_true", help="load a fictional thesis; nothing is stored")
    cmd.add_argument("--host", default="127.0.0.1")
    cmd.add_argument("--port", type=int, default=8765)
    cmd.add_argument("--allow-host", action="append", default=[], help="extra Host header to accept")
    cmd.set_defaults(run=serve)

    cmd = commands.add_parser("check", help="check .md, .tex and .bib files")
    cmd.add_argument("path")
    cmd.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    cmd.add_argument("--fail-on", choices=(*SEVERITIES, "never"), default="error")
    cmd.add_argument("--disable", action="append", default=[], metavar="RULE")
    cmd.add_argument("--lang", choices=("en", "zh"), default="en")
    cmd.set_defaults(run=check)

    cmd = commands.add_parser("guard", help="did a rewrite change facts? exits 1 if so")
    cmd.add_argument("before")
    cmd.add_argument("after")
    cmd.add_argument("--strict", action="store_true", help="also exit 1 when the meaning needs confirmation")
    cmd.add_argument("--format", choices=("text", "json"), default="text")
    cmd.add_argument("--lang", choices=("en", "zh"), default="en")
    cmd.set_defaults(run=guard)
    return root


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parser().parse_args(argv)
    try:
        return int(args.run(args))
    except UsageError as error:
        print(f"thesislock: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
