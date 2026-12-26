"""API PoC dengan Chromium headless lokal. Tidak membuka situs eksternal."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from proofkit.poc.app import create_app
from proofkit.settings import AppPaths

pytestmark = pytest.mark.browser

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = create_app(AppPaths(root=tmp_path / "data"), headless=True)
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_static_page(client: TestClient) -> None:
    assert client.get("/api/health").json()["ok"] is True
    page = client.get("/")
    assert page.status_code == 200 and "Uji remote browser" in page.text


def test_writes_require_same_origin(client: TestClient) -> None:
    assert client.post("/api/browser/start").status_code == 403
    assert (
        client.post("/api/browser/start", headers={"origin": "https://evil.test"}).status_code
        == 403
    )


def test_browser_lifecycle_and_password_prefs(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/api/browser").json() == {"running": False, "tabs": {}}
    assert client.get("/api/form").status_code == 409
    started = client.post("/api/browser/start", headers=ORIGIN).json()
    assert started["running"] is True
    assert client.post("/api/browser/stop", headers=ORIGIN).json()["running"] is False
    prefs = json.loads(
        (tmp_path / "data" / "browser-profile" / "Default" / "Preferences").read_text()
    )
    assert prefs["credentials_enable_service"] is False
    assert prefs["profile"]["password_manager_enabled"] is False


def test_open_rejects_disallowed_url(client: TestClient) -> None:
    response = client.post(
        "/api/browser/open", json={"url": "https://example.com/"}, headers=ORIGIN
    )
    assert response.status_code == 400


def test_observe_validates_target_before_browser(client: TestClient) -> None:
    bad = {"action": "follow", "url": "https://www.instagram.com/p/AbC/", "capture": True}
    assert client.post("/api/observe", json=bad, headers=ORIGIN).status_code == 400
    ok = {"action": "follow", "url": "https://www.instagram.com/akun/", "capture": True}
    assert client.post("/api/observe", json=ok, headers=ORIGIN).status_code == 409


def test_clear_session_requires_confirm(client: TestClient) -> None:
    assert client.post("/api/browser/clear-session", json={}, headers=ORIGIN).status_code == 400


def test_evidence_listing_and_traversal(client: TestClient, tmp_path: Path) -> None:
    folder = tmp_path / "data" / "evidence" / "poc" / "instagram"
    folder.mkdir(parents=True)
    (folder / "follow_akun_1.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    assert client.get("/api/evidence").json() == [
        {"platform": "instagram", "name": "follow_akun_1.png"}
    ]
    assert client.get("/api/evidence/instagram/follow_akun_1.png").status_code == 200
    assert client.get("/api/evidence/instagram/..%2Fsecret.png").status_code == 404
    assert client.get("/api/evidence/other/follow_akun_1.png").status_code == 404


def test_manual_evidence(client: TestClient) -> None:
    from io import BytesIO

    from PIL import Image

    path = "/api/evidence/manual"
    headers = {**ORIGIN, "content-type": "image/png"}
    buffer = BytesIO()
    Image.new("RGB", (640, 480), "green").save(buffer, format="PNG")
    png = buffer.getvalue()
    assert client.post(path, content=png).status_code == 403
    assert client.post(path, headers=ORIGIN, content=png).status_code == 415
    assert client.post(path, headers=headers, content=png[:40]).status_code == 422
    assert client.get("/api/evidence").json() == []
    result = client.post(path, headers=headers, content=png)
    assert result.status_code == 201
    assert result.json()["mode"] == "manual"
    name = result.json()["name"]
    assert name.startswith("manual_")
    assert client.get(f"/api/evidence/instagram/{name}").content == png
    assert client.get("/api/browser").json()["running"] is False


def test_extension_png_scoped_to_platform_and_group(client: TestClient) -> None:
    from io import BytesIO

    from PIL import Image

    endpoint = "/api/evidence/extension/tiktok"
    group = "a" * 32 + "_like_2_1"
    headers = {**ORIGIN, "content-type": "image/png"}
    buffer = BytesIO()
    Image.new("RGB", (320, 240), "blue").save(buffer, format="PNG")
    png = buffer.getvalue()
    url = f"{endpoint}?group={group}"
    assert client.post(url, content=png).status_code == 403
    invalid = client.post(f"{endpoint}?group=../bad", headers=headers, content=png)
    assert invalid.status_code == 400
    assert client.post(url, headers=headers, content=b"invalid").status_code == 422
    result = client.post(url, headers=headers, content=png)
    assert result.status_code == 201
    name = result.json()["name"]
    assert name.startswith(f"extension_{group}_")
    assert result.json()["mode"] == "extension"
    assert client.get(f"/api/evidence/tiktok/{name}").content == png
    assert client.get(f"/api/evidence/instagram/{name}").status_code == 404
