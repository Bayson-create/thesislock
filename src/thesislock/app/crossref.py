"""DOI lookup at Crossref. Only an exact normalised title with a matching year is accepted."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

import httpx

from ..core.bib import Entry, title_key

URL = "https://api.crossref.org/works"
CONCURRENCY = 3
MAX_LOOKUPS = 60


def _year(item: dict[str, object]) -> str:
    issued = item.get("issued")
    parts = issued.get("date-parts") if isinstance(issued, dict) else None
    return str(parts[0][0]) if parts and parts[0] and parts[0][0] else ""


def match(entry: Entry, items: Iterable[dict[str, object]]) -> str | None:
    """The DOI of the record that is certainly this entry, or None. Two different DOIs mean uncertain."""
    title, year = title_key(entry.plain("title")), entry.plain("year")
    if not title or not year:
        return None
    dois = set()
    for item in items:
        titles = item.get("title")
        candidate = titles[0] if isinstance(titles, list) and titles else ""
        if title_key(str(candidate)) == title and _year(item) == year and item.get("DOI"):
            dois.add(str(item["DOI"]).lower())
    return dois.pop() if len(dois) == 1 else None


async def find_dois(
    entries: list[Entry], transport: httpx.AsyncBaseTransport | None = None
) -> tuple[dict[str, str], int]:
    """Look up entries without a DOI. Returns the certain matches and the number of failed requests."""
    gate = asyncio.Semaphore(CONCURRENCY)
    found: dict[str, str] = {}
    failures = 0

    async with httpx.AsyncClient(
        timeout=20, transport=transport, headers={"User-Agent": "thesislock/0.1 (DOI check)"}
    ) as client:

        async def one(entry: Entry) -> None:
            nonlocal failures
            async with gate:
                try:
                    response = await client.get(URL, params={"query.bibliographic": entry.plain("title"), "rows": 5})
                    response.raise_for_status()
                    items = response.json()["message"]["items"]
                except (httpx.HTTPError, KeyError, TypeError, ValueError):
                    failures += 1
                    return
            if doi := match(entry, items):
                found[entry.key] = doi

        await asyncio.gather(*(one(e) for e in entries[:MAX_LOOKUPS]))
    return found, failures
