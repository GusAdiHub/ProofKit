"""API proof-of-concept remote browser untuk Gate 1 (T06/T07/T07a).

Halaman minimal + endpoint untuk menyalakan Chromium di display Xvfb, membuka target yang
diizinkan, membaca status Follow/Like secara read-only, menyimpan screenshot setelah status
terverifikasi, dan membaca struktur form yang sedang terbuka. Tidak ada klik engagement,
pengisian, upload, atau submit. Diganti API lengkap di T12.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from proofkit.automation import instagram, tiktok
from proofkit.automation.browser import BrowserError, BrowserManager, TabRole, detect_gate
from proofkit.automation.google_forms import (
    FormUrlError,
    extract_visible_form,
    is_responder_url,
    validate_input_url,
)
from proofkit.automation.social import host_matches
from proofkit.evidence.capture import capture_viewport, save_manual_png
from proofkit.models import Observation
from proofkit.settings import AppPaths, env_flag, screen_size

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).with_name("static")
GOOGLE_LOGIN_HOST = "accounts.google.com"
_SAFE_PART = re.compile(r"[^A-Za-z0-9._-]+")
_EVIDENCE_NAME = re.compile(r"^[A-Za-z0-9._-]+\.png$")
PLATFORMS = {"instagram": instagram, "tiktok": tiktok}


class TargetUrlError(ValueError):
    pass


def classify_target(url: str) -> TabRole:
    """Hanya HTTPS ke Instagram/TikTok, login Google, atau responder Google Forms."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        raise TargetUrlError("URL harus HTTPS")
    host = (parts.hostname or "").lower()
    if host in instagram.HOSTS or host in tiktok.HOSTS:
        return TabRole.SOCIAL
    if host == GOOGLE_LOGIN_HOST:
        return TabRole.FORM
    try:
        validate_input_url(url)
    except FormUrlError as exc:
        raise TargetUrlError(f"Host tidak diizinkan: {host or '-'}") from exc
    return TabRole.FORM


def platform_of(url: str) -> str:
    for name, module in PLATFORMS.items():
        if host_matches(url, module.HOSTS):
            return name
    raise TargetUrlError("URL bukan Instagram/TikTok")


def safe_part(value: str) -> str:
    return _SAFE_PART.sub("_", value).strip("._")[:60] or "target"


class BrowserService:
    """Satu BrowserManager per proses; operasi browser diserialkan dengan satu lock."""

    def __init__(self, paths: AppPaths, *, headless: bool) -> None:
        self.paths = paths
        self.headless = headless
        self.lock = asyncio.Lock()
        self.manager: BrowserManager | None = None

    def _new_manager(self) -> BrowserManager:
        return BrowserManager(
            self.paths.browser_profile, headless=self.headless, window_size=screen_size()
        )

    async def start(self) -> None:
        if self.manager is None:
            self.manager = self._new_manager()
        await self.manager.start()

    async def stop(self) -> None:
        if self.manager is not None:
            await self.manager.stop()

    async def clear_session(self) -> None:
        if self.manager is None:
            self.manager = self._new_manager()
        await self.manager.clear_session()

    def require(self) -> BrowserManager:
        if self.manager is None or not self.manager.running:
            raise HTTPException(status_code=409, detail="Browser belum berjalan")
        return self.manager

    async def status(self) -> dict[str, object]:
        manager = self.manager
        if manager is None or not manager.running:
            return {"running": False, "tabs": {}}
        tabs: dict[str, object] = {}
        for role in (TabRole.FORM, TabRole.SOCIAL):
            page = manager.peek(role)
            if page is None:
                continue
            parts = urlsplit(page.url)
            try:
                gate = (await detect_gate(page)).value
            except Exception:
                gate = "unknown"
            tabs[role.value] = {"host": parts.hostname, "path": parts.path, "gate": gate}
        return {"running": True, "tabs": tabs}


class OpenRequest(BaseModel):
    url: str


class ObserveRequest(BaseModel):
    action: Literal["follow", "like"]
    url: str
    capture: bool = False


class ConfirmRequest(BaseModel):
    confirm: bool = False


def create_app(paths: AppPaths | None = None, *, headless: bool | None = None) -> FastAPI:
    paths = paths or AppPaths.default()
    service = BrowserService(
        paths, headless=env_flag("PROOFKIT_HEADLESS", False) if headless is None else headless
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        paths.ensure()
        if env_flag("PROOFKIT_AUTOSTART_BROWSER", False):
            try:
                await service.start()
            except Exception:
                log.exception("Browser gagal dijalankan saat startup")
        yield
        await service.stop()

    app = FastAPI(title="ProofKit PoC", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.service = service

    @app.middleware("http")
    async def same_origin_writes(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Tolak request pengubah state dari origin lain (CSRF ke API lokal)."""
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            host = request.headers.get("host")
            if not origin or urlsplit(origin).netloc != host:
                return JSONResponse({"detail": "Origin tidak diizinkan"}, status_code=403)
        return await call_next(request)

    @app.exception_handler(TargetUrlError)
    async def target_error(_: Request, exc: TargetUrlError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(BrowserError)
    async def browser_error(_: Request, exc: BrowserError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.get("/api/health")
    async def health() -> dict[str, object]:
        display = os.environ.get("DISPLAY", "")
        x_socket = Path(f"/tmp/.X11-unix/X{display.lstrip(':').split('.')[0]}") if display else None
        return {"ok": True, "display": bool(x_socket and x_socket.exists())}

    @app.get("/api/browser")
    async def browser_status() -> dict[str, object]:
        return await service.status()

    @app.post("/api/browser/start")
    async def browser_start() -> dict[str, object]:
        async with service.lock:
            await service.start()
        return await service.status()

    @app.post("/api/browser/stop")
    async def browser_stop() -> dict[str, object]:
        async with service.lock:
            await service.stop()
        return await service.status()

    @app.post("/api/browser/clear-session")
    async def browser_clear(body: ConfirmRequest) -> dict[str, object]:
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Konfirmasi diperlukan")
        async with service.lock:
            await service.clear_session()
        return await service.status()

    @app.post("/api/browser/open")
    async def browser_open(body: OpenRequest) -> dict[str, object]:
        role = classify_target(body.url)
        async with service.lock:
            manager = service.require()
            await manager.goto(role, body.url.strip())
            page = await manager.page(role)
            await page.bring_to_front()
        return await service.status()

    @app.post("/api/observe")
    async def observe(body: ObserveRequest) -> dict[str, object]:
        url = body.url.strip()
        platform = platform_of(url)
        module = PLATFORMS[platform]
        if body.action == "follow":
            ident = module.profile_handle(url)
            if ident is None:
                raise HTTPException(status_code=400, detail="URL bukan profil")
        else:
            ident = instagram.post_code(url) if platform == "instagram" else tiktok.video_id(url)
            if ident is None:
                raise HTTPException(status_code=400, detail="URL bukan post/video")
        async with service.lock:
            manager = service.require()
            page = await manager.page(TabRole.SOCIAL)
            obs: Observation
            if body.action == "follow":
                obs = await module.observe_follow(page, ident)
            else:
                obs = await module.observe_like(page, url)
            evidence = None
            if body.capture and obs.is_verified:
                stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
                name = f"{body.action}_{safe_part(ident)}_{stamp}.png"
                dest = paths.evidence / "poc" / platform / name
                captured = await capture_viewport(page, dest, obs)
                evidence = {"url": f"/api/evidence/{platform}/{name}", "sha256": captured.sha256}
        return {"observation": obs.model_dump(mode="json"), "evidence": evidence}

    @app.get("/api/form")
    async def form_snapshot() -> dict[str, object]:
        async with service.lock:
            manager = service.require()
            page = manager.peek(TabRole.FORM)
            if page is None or not is_responder_url(page.url):
                gate = (await detect_gate(page)).value if page else "no_tab"
                return {"ready": False, "gate": gate}
            snapshot = await extract_visible_form(page)
        return {"ready": True, "snapshot": snapshot.model_dump(mode="json")}

    async def receive_png(request: Request, platform: str, name: str, mode: str) -> dict[str, str]:
        if request.headers.get("content-type") != "image/png":
            raise HTTPException(415, "Bukti harus berupa PNG")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > 10 * 1024 * 1024:
                raise HTTPException(413, "Screenshot melebihi 10 MB")
            data.extend(chunk)
        dest = paths.evidence / "poc" / platform / name
        try:
            digest = await asyncio.to_thread(save_manual_png, dest, bytes(data))
        except ValueError as exc:
            raise HTTPException(422, "Screenshot PNG tidak valid") from exc
        except OSError as exc:
            raise HTTPException(500, "Bukti gagal disimpan") from exc
        return {"name": name, "platform": platform, "mode": mode, "sha256": digest}

    @app.post("/api/evidence/manual", status_code=201)
    async def manual_evidence(request: Request) -> dict[str, str]:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        name = f"manual_{stamp}_{uuid4().hex}.png"
        return await receive_png(request, "instagram", name, "manual")

    @app.post("/api/evidence/extension/{platform}", status_code=201)
    async def extension_evidence(
        request: Request, platform: Literal["instagram", "tiktok"], group: str
    ) -> dict[str, str]:
        if not re.fullmatch(r"[a-f0-9]{32}_(follow|like)_\d{1,4}_\d{1,2}", group):
            raise HTTPException(400, "Grup bukti tidak valid")
        name = f"extension_{group}_{uuid4().hex}.png"
        return await receive_png(request, platform, name, "extension")

    @app.get("/api/evidence")
    async def evidence_list() -> list[dict[str, str]]:
        root = paths.evidence / "poc"
        items = []
        for platform in PLATFORMS:
            folder = root / platform
            if folder.is_dir():
                for file in sorted(folder.glob("*.png"), reverse=True):
                    items.append({"platform": platform, "name": file.name})
        return items

    @app.get("/api/evidence/{platform}/{name}")
    async def evidence_file(platform: str, name: str) -> FileResponse:
        if platform not in PLATFORMS or not _EVIDENCE_NAME.match(name):
            raise HTTPException(status_code=404)
        path = paths.evidence / "poc" / platform / name
        if not path.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(path, media_type="image/png")

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
