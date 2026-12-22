import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from thesislock.api import create_app
from thesislock.app.service import Service
from thesislock.app.store import Store

HEADERS = {"X-ThesisLock": "1"}
FILES = {
    "main.md": (
        "# Introduction\n\nThe pump ran for 36 hours [@oak]. It may fail after 40 hours.\n\n"
        "The pump ran.\n\nThe pump ran.\n"
    ),
    "refs.bib": "@article{oak,\n  title = {Quiet Pumps},\n  year = {2015}\n}\n",
}


def make_zip(files: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.fixture
def service():
    store = Store(":memory:")
    yield Service(store)
    store.close()


@pytest.fixture
def project(service):
    return service.store.create_project("Demo", FILES)["id"]


@pytest.fixture
def client(service):
    return TestClient(create_app(service), base_url="http://127.0.0.1:8766", headers=HEADERS)
