"""HTTP interface. Thin: validation, security headers and error mapping only."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .app.archive import MAX_ARCHIVE_BYTES, MAX_FILE_BYTES
from .app.errors import AppError
from .app.service import Service
from .core.lock import compare

STATIC = Path(__file__).parent / "static"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
CLIENT_HEADER = "x-thesislock"
SAFE_METHODS = {"GET", "HEAD"}
MAX_BODY = MAX_ARCHIVE_BYTES + 1024
SECURITY_HEADERS = {
    # CodeMirror injects its styles at run time, which needs 'unsafe-inline' for styles. Scripts stay strict.
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}

Text = Annotated[str, Field(max_length=MAX_FILE_BYTES)]
Passage = Annotated[str, Field(max_length=20_000)]
PathQuery = Annotated[str, Query(max_length=240)]


class SaveBody(BaseModel):
    path: str
    content: Text
    base_version: int


class RestoreBody(BaseModel):
    path: str
    version: int
    base_version: int


class FixBody(BaseModel):
    path: str
    rule: str
    start: int
    base_version: int


class ProposeBody(BaseModel):
    path: str
    start: int
    end: int
    replacement: Passage
    base_version: int
    parent: str = Field("", max_length=64)


class EditBody(BaseModel):
    path: str
    start: int
    end: int
    instruction: Annotated[str, Field(min_length=1, max_length=500)]
    base_version: int


class PathBody(BaseModel):
    path: str


class AcceptBody(BaseModel):
    confirm: bool = False


class GuardBody(BaseModel):
    before: Text
    after: Text


def _hostname(netloc: str) -> str:
    return (urlsplit(f"//{netloc}").hostname or "").lower()


def create_app(service: Service, *, allowed_hosts: Iterable[str] = LOOPBACK, demo: bool = False) -> FastAPI:
    app = FastAPI(
        title="ThesisLock", version=__version__, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json"
    )
    hosts = {h.lower() for h in allowed_hosts}
    store = service.store

    def refuse(code: str, status: int) -> JSONResponse:
        return JSONResponse({"error": code}, status, headers=SECURITY_HEADERS)

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Stop DNS rebinding (Host) and requests forged by other sites (Origin and a custom header)."""
        try:
            host = request.headers.get("host", "")
            origin = request.headers.get("origin")
            known = _hostname(host) in hosts
            foreign = origin is not None and urlsplit(origin).netloc.lower() != host.lower()
        except ValueError:
            known, foreign = False, True
        if not known:
            return refuse("host_not_allowed", 400)
        if request.method not in SAFE_METHODS and (foreign or request.headers.get(CLIENT_HEADER) != "1"):
            return refuse("origin_not_allowed", 403)
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY:
            return refuse("body_too_large", 413)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, error: AppError) -> JSONResponse:
        return JSONResponse({"error": error.code, **error.data}, error.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = [".".join(map(str, e["loc"])) for e in error.errors()]
        return JSONResponse({"error": "invalid_request", "fields": fields}, 422)

    @app.get("/api/state")
    def state() -> dict[str, Any]:
        return {
            "version": __version__,
            "demo": demo,
            "model": service.model.config.name if service.model else None,
            "projects": store.projects(),
        }

    @app.post("/api/import", status_code=201)
    async def import_archive(request: Request, name: Annotated[str, Query(max_length=120)] = "") -> dict[str, Any]:
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_ARCHIVE_BYTES:
                raise AppError("archive_too_large", 413)
        return service.import_archive(name, bytes(data))

    @app.get("/api/projects/{project}")
    def overview(project: str) -> dict[str, Any]:
        return service.overview(project)

    @app.delete("/api/projects/{project}", status_code=204)
    def delete(project: str) -> Response:
        store.delete_project(project)
        return Response(status_code=204)

    @app.get("/api/projects/{project}/export")
    def export(project: str) -> Response:
        name = store.project(project)["name"]
        ascii_name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "thesis"
        disposition = f"attachment; filename=\"{ascii_name}.zip\"; filename*=UTF-8''{quote(name, safe='')}.zip"
        return Response(service.export_archive(project), media_type="application/zip",
                        headers={"Content-Disposition": disposition})  # fmt: skip

    @app.get("/api/projects/{project}/file")
    def file(project: str, path: PathQuery) -> dict[str, Any]:
        return store.file(project, path)

    @app.put("/api/projects/{project}/file")
    def save(project: str, body: SaveBody) -> dict[str, Any]:
        return store.save(project, body.path, body.content, body.base_version, "edit")

    @app.get("/api/projects/{project}/versions")
    def versions(project: str, path: PathQuery) -> list[dict[str, Any]]:
        return service.versions(project, path)

    @app.get("/api/projects/{project}/version")
    def version(project: str, path: PathQuery, version: int) -> dict[str, Any]:
        return store.version(project, path, version)

    @app.post("/api/projects/{project}/restore")
    def restore(project: str, body: RestoreBody) -> dict[str, Any]:
        return service.restore(project, body.path, body.version, body.base_version)

    @app.get("/api/projects/{project}/findings")
    def findings(project: str, path: PathQuery) -> dict[str, Any]:
        return service.findings(project, path)

    @app.post("/api/projects/{project}/fix")
    def fix(project: str, body: FixBody) -> dict[str, Any]:
        return service.fix(project, body.path, body.rule, body.start, body.base_version)

    @app.get("/api/projects/{project}/checklist")
    def checklist(project: str) -> list[dict[str, Any]]:
        return service.checklist(project)

    @app.get("/api/projects/{project}/suggestions")
    def suggestions(project: str, path: PathQuery) -> list[dict[str, Any]]:
        return service.suggestions(project, path)

    @app.post("/api/projects/{project}/suggestions", status_code=201)
    def propose(project: str, body: ProposeBody) -> dict[str, Any]:
        return service.propose(
            project, body.path, body.start, body.end, body.replacement, body.base_version, body.parent
        )

    @app.post("/api/projects/{project}/suggestions/{suggestion}/accept")
    def accept(project: str, suggestion: str, body: AcceptBody) -> dict[str, Any]:
        return service.accept(project, suggestion, confirm=body.confirm)

    @app.post("/api/projects/{project}/suggestions/{suggestion}/dismiss", status_code=204)
    def dismiss(project: str, suggestion: str) -> Response:
        service.dismiss(project, suggestion)
        return Response(status_code=204)

    @app.post("/api/projects/{project}/suggestions/{suggestion}/reopen", status_code=204)
    def reopen(project: str, suggestion: str) -> Response:
        service.reopen(project, suggestion)
        return Response(status_code=204)

    @app.get("/api/projects/{project}/closed")
    def closed(project: str, path: PathQuery) -> list[dict[str, Any]]:
        return service.closed(project, path)

    @app.post("/api/projects/{project}/suggestions/{suggestion}/withdraw")
    def withdraw(project: str, suggestion: str) -> dict[str, Any]:
        return service.withdraw(project, suggestion)

    @app.post("/api/projects/{project}/edit", status_code=201)
    async def edit(project: str, body: EditBody) -> dict[str, Any]:
        return await service.edit(project, body.path, body.start, body.end, body.instruction, body.base_version)

    @app.post("/api/projects/{project}/review")
    async def review(project: str, body: PathBody) -> dict[str, int]:
        return await service.review(project, body.path)

    @app.post("/api/projects/{project}/doi")
    async def doi(project: str) -> dict[str, int]:
        return await service.find_dois(project)

    @app.post("/api/guard")
    def guard_texts(body: GuardBody) -> dict[str, Any]:
        return asdict(compare(body.before, body.after))

    if (STATIC / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/favicon.svg", include_in_schema=False)
        def favicon() -> FileResponse:
            return FileResponse(STATIC / "favicon.svg")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    return app
