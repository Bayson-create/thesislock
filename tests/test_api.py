import pytest
from fastapi.testclient import TestClient

from conftest import FILES, HEADERS, make_zip
from thesislock.api import create_app

BASE = "http://127.0.0.1:8766"


def test_full_flow(client):
    created = client.post("/api/import?name=Mine", content=make_zip(FILES))
    assert created.status_code == 201
    base = f"/api/projects/{created.json()['id']}"
    assert client.get("/api/state").json()["projects"][0]["files"] == 2
    assert [f["path"] for f in client.get(base).json()["files"]] == ["main.md", "refs.bib"]
    text = client.get(base + "/file", params={"path": "main.md"}).json()["content"]
    start = text.index("ran for 36")
    body = {"path": "main.md", "start": start, "end": start + 10, "replacement": "ran for 37", "base_version": 1}
    bad = client.post(base + "/suggestions", json=body).json()
    refused = client.post(f"{base}/suggestions/{bad['id']}/accept", json={"confirm": True})
    assert (refused.status_code, refused.json()["error"]) == (409, "facts_changed")
    assert client.post(f"{base}/suggestions/{bad['id']}/dismiss").status_code == 204
    good = client.post(base + "/suggestions", json={**body, "replacement": "worked for 36"}).json()
    assert client.post(f"{base}/suggestions/{good['id']}/accept", json={}).json()["version"] == 2
    assert client.get(base + "/suggestions", params={"path": "main.md"}).json() == []
    assert len(client.get(base + "/versions", params={"path": "main.md"}).json()) == 2
    old = client.get(base + "/version", params={"path": "main.md", "version": 1}).json()
    assert old["content"] == text
    back = client.post(base + "/restore", json={"path": "main.md", "version": 1, "base_version": 2}).json()
    assert (back["version"], back["content"]) == (3, text)
    assert (
        client.put(base + "/file", json={"path": "main.md", "content": "It doesn't.", "base_version": 3}).json()[
            "version"
        ]
        == 4
    )
    found = client.get(base + "/findings", params={"path": "main.md"}).json()["findings"]
    fix = {"path": "main.md", "rule": "STY005", "start": found[0]["start"], "base_version": 4}
    assert client.post(base + "/fix", json=fix).json()["content"] == "It does not."
    assert client.get(base + "/checklist").json()[-1]["status"] == "not_judged"
    exported = client.get(base + "/export")
    assert exported.content[:2] == b"PK"
    assert 'filename="Mine.zip"' in exported.headers["content-disposition"]
    assert client.post(base + "/review", json={"path": "main.md"}).json() == {"error": "model_not_configured"}
    edit = {"path": "main.md", "start": 0, "end": 2, "instruction": "x", "base_version": 5}
    assert client.post(base + "/edit", json=edit).json() == {"error": "model_not_configured"}
    assert client.post(base + "/doi").json() == {"checked": 0, "added": 0, "failed": 0}
    assert client.delete(base).status_code == 204
    assert client.get(base).status_code == 404


def test_guard_endpoint(client):
    assert client.post("/api/guard", json={"before": "5 ms", "after": "6 ms"}).json()["verdict"] == "blocked"


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "", "[::1"])
def test_foreign_host_is_refused(client, host):
    assert client.get("/api/state", headers={"Host": host}).status_code in {400, 403}


@pytest.mark.parametrize("origin", ["http://evil.example", "http://127.0.0.1:9999", "null", "http://["])
def test_foreign_origin_is_refused(client, origin):
    response = client.post("/api/guard", json={"before": "", "after": ""}, headers={"Origin": origin})
    assert response.status_code in {400, 403}


def test_same_origin_is_allowed_and_header_is_required(service):
    plain = TestClient(create_app(service), base_url=BASE)
    body = {"before": "", "after": ""}
    assert plain.post("/api/guard", json=body).status_code == 403
    assert plain.post("/api/guard", json=body, headers={**HEADERS, "Origin": BASE}).status_code == 200


def test_extra_host_can_be_allowed(service):
    app = create_app(service, allowed_hosts=["thesis.internal"])
    assert TestClient(app, base_url="http://thesis.internal").get("/api/state").status_code == 200


def test_security_headers(client):
    headers = client.get("/api/state").headers
    assert "default-src 'self'" in headers["content-security-policy"]
    assert "script-src" not in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in headers


def test_oversized_and_invalid_bodies(client, monkeypatch):
    assert client.post("/api/import", content=b"x", headers={"Content-Length": "99999999"}).status_code == 413
    assert client.get("/api/state", headers={"Content-Length": "abc"}).status_code == 413
    invalid = client.post("/api/guard", json={"before": 5, "secret": "hunter2"})
    assert invalid.status_code == 422
    assert "hunter2" not in invalid.text
    monkeypatch.setattr("thesislock.api.MAX_ARCHIVE_BYTES", 10)
    assert client.post("/api/import", content=make_zip(FILES)).status_code == 413


def test_export_name_cannot_break_the_header(client, service):
    project = service.store.create_project('论文"\r\nX: 1', FILES)["id"]
    header = client.get(f"/api/projects/{project}/export").headers
    assert "x" not in header
    assert 'filename="X-1.zip"' in header["content-disposition"]
