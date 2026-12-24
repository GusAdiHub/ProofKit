"""Browser manager: satu persistent context Chromium, lock profil, timeout dan cancel.

Semua objek Playwright hanya dipakai di event loop pemiliknya (satu worker thread).
Modul ini tidak pernah melakukan klik engagement, login otomatis, atau bypass challenge.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import logging
import os
import shutil
from collections.abc import Awaitable, Callable
from enum import StrEnum
from pathlib import Path
from types import TracebackType
from typing import IO, Self
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from proofkit.models import PageGate
from proofkit.settings import chromium_sandbox_enabled

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT_MS = 20_000
LOCK_FILENAME = "browser-profile.lock"
DEFAULT_VIEWPORT = {"width": 1280, "height": 900}
# Ditulis ke profil sebelum peluncuran: Chromium tidak menawarkan/menyimpan password.
PROFILE_PREFS = {
    "credentials_enable_service": False,
    "profile": {"password_manager_enabled": False},
    "autofill": {"profile_enabled": False, "credit_card_enabled": False},
}


class TabRole(StrEnum):
    FORM = "form"
    SOCIAL = "social"
    LOGIN = "login"  # transient


class BrowserError(RuntimeError):
    pass


class ProfileLockedError(BrowserError):
    """Profil sedang dipakai instance ProofKit lain."""


class OperationCancelledError(BrowserError):
    pass


class OperationTimeoutError(BrowserError):
    pass


class ProfileLock:
    """Lock eksklusif non-blocking (flock) agar satu profil hanya dipakai satu instance."""

    def __init__(self, lock_path: Path) -> None:
        self._path = lock_path
        self._handle: IO[str] | None = None

    def acquire(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        handle = self._path.open("a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            handle.close()
            raise ProfileLockedError(f"Profil browser sedang dipakai: {self._path}") from exc
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        self._handle = handle

    def release(self) -> None:
        if self._handle is None:
            return
        fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        self._handle.close()
        self._handle = None

    @property
    def held(self) -> bool:
        return self._handle is not None


class CancelToken:
    """Token pembatalan kooperatif untuk operasi browser yang menunggu pengguna."""

    def __init__(self) -> None:
        self._event = asyncio.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    async def wait(self) -> None:
        await self._event.wait()


async def run_bounded[T](
    operation: Awaitable[T], *, timeout_s: float, cancel: CancelToken | None = None
) -> T:
    """Jalankan operasi dengan batas waktu; batalkan segera jika token dibatalkan."""
    task = asyncio.ensure_future(operation)
    waiters: set[asyncio.Future[object]] = {task}
    cancel_task: asyncio.Task[None] | None = None
    if cancel is not None:
        cancel_task = asyncio.create_task(cancel.wait())
        waiters.add(cancel_task)
    try:
        done, _ = await asyncio.wait(
            waiters, timeout=timeout_s, return_when=asyncio.FIRST_COMPLETED
        )
    finally:
        if cancel_task is not None:
            cancel_task.cancel()
    if task in done:
        return task.result()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
    if cancel is not None and cancel.cancelled:
        raise OperationCancelledError("Operasi dibatalkan pengguna")
    raise OperationTimeoutError(f"Operasi melewati batas waktu {timeout_s:.0f} detik")


_LOGIN_PATH_MARKERS = ("/accounts/login", "/signin", "/login")
_REJECTED_PATH_MARKERS = ("/signin/rejected",)
_CHALLENGE_PATH_MARKERS = ("/challenge", "/checkpoint", "/captcha", "/suspended")
_CHALLENGE_SELECTORS = (
    'iframe[src*="recaptcha"]',
    'iframe[src*="hcaptcha"]',
    'iframe[src*="arkoselabs"]',
    "#captcha_container",
    ".captcha_verify_container",
    '[data-e2e="captcha"]',
)


def classify_url_gate(url: str) -> PageGate:
    parts = urlsplit(url)
    path = parts.path.lower()
    if any(marker in path for marker in _REJECTED_PATH_MARKERS):
        return PageGate.REJECTED
    if any(marker in path for marker in _CHALLENGE_PATH_MARKERS):
        return PageGate.CHALLENGE
    if parts.hostname == "accounts.google.com" or any(m in path for m in _LOGIN_PATH_MARKERS):
        return PageGate.LOGIN_REQUIRED
    return PageGate.OK


async def detect_gate(page: Page) -> PageGate:
    """Deteksi login/challenge secara read-only. Tidak pernah mencoba menyelesaikannya."""
    gate = classify_url_gate(page.url)
    if gate is not PageGate.OK:
        return gate
    for selector in _CHALLENGE_SELECTORS:
        if await page.locator(selector).count() > 0:
            return PageGate.CHALLENGE
    return PageGate.OK


def write_profile_prefs(profile_dir: Path) -> None:
    """Gabungkan PROFILE_PREFS ke `Default/Preferences` saat browser belum berjalan."""
    prefs_path = profile_dir / "Default" / "Preferences"
    prefs_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(prefs_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        current = {}
    for key, value in PROFILE_PREFS.items():
        if isinstance(value, dict):
            section = current.get(key)
            current[key] = {**(section if isinstance(section, dict) else {}), **value}
        else:
            current[key] = value
    prefs_path.write_text(json.dumps(current), encoding="utf-8")


class BrowserManager:
    """Satu persistent context headed di profil khusus ProofKit, satu tab per peran."""

    def __init__(
        self,
        profile_dir: Path,
        *,
        headless: bool = False,
        channel: str | None = None,
        executable_path: Path | None = None,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        lock_path: Path | None = None,
        chromium_sandbox: bool | None = None,
        window_size: tuple[int, int] | None = None,
    ) -> None:
        self._profile_dir = profile_dir
        # Default Playwright memakai --no-sandbox; ProofKit menyalakan sandbox kecuali
        # lingkungan (mis. container tanpa user namespace) tidak mendukung dan dicatat.
        self._chromium_sandbox = (
            chromium_sandbox_enabled() if chromium_sandbox is None else chromium_sandbox
        )
        # Remote browser (Xvfb): jendela memenuhi layar dan halaman mengikuti ukuran jendela,
        # sehingga screenshot sama dengan yang dilihat pengguna lewat noVNC.
        self._window_size = window_size
        self._headless = headless
        # None = Chromium bawaan Playwright; "chrome" = Google Chrome resmi yang terinstal.
        self._channel = channel
        # Browser berbasis Chromium lain (mis. Brave) lewat path biner; tidak resmi didukung
        # Playwright, dipakai hanya untuk spike kompatibilitas login.
        self._executable_path = executable_path
        self._timeout_ms = timeout_ms
        self._lock = ProfileLock(lock_path or profile_dir.parent / LOCK_FILENAME)
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._tabs: dict[TabRole, Page] = {}
        self._closed_externally = False

    async def __aenter__(self) -> Self:
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.stop()

    @property
    def context(self) -> BrowserContext:
        if self._context is None:
            raise BrowserError("Browser belum dijalankan")
        return self._context

    @property
    def running(self) -> bool:
        return self._context is not None and not self._closed_externally

    async def start(self) -> None:
        if self.running:
            return
        if self._context is not None:  # ditutup dari luar (mis. crash); bersihkan dulu
            await self._teardown()
        self._lock.acquire()
        try:
            self._profile_dir.mkdir(parents=True, exist_ok=True)
            self._profile_dir.chmod(0o700)
            write_profile_prefs(self._profile_dir)
            args: list[str] = []
            if self._window_size is not None:
                width, height = self._window_size
                args = [f"--window-size={width},{height}", "--window-position=0,0"]
            self._playwright = await async_playwright().start()
            self._context = await self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self._profile_dir),
                headless=self._headless,
                chromium_sandbox=self._chromium_sandbox,
                channel=self._channel,
                executable_path=self._executable_path,
                args=args,
                viewport=None if self._window_size else DEFAULT_VIEWPORT,
                no_viewport=self._window_size is not None,
                locale="id-ID",
            )
        except BaseException:
            await self._teardown()
            raise
        self._context.set_default_timeout(self._timeout_ms)
        self._context.set_default_navigation_timeout(self._timeout_ms)
        self._closed_externally = False
        self._context.on("close", lambda _: self._on_context_closed())
        # Persistent context membuka satu tab kosong; jadikan tab form agar tidak bertambah.
        if self._context.pages:
            self._tabs[TabRole.FORM] = self._context.pages[0]
        log.info(
            "Browser dimulai (channel=%s, headless=%s)", self._channel or "chromium", self._headless
        )

    def _on_context_closed(self) -> None:
        self._tabs.clear()
        self._closed_externally = True

    async def stop(self) -> None:
        await self._teardown()

    async def _teardown(self) -> None:
        self._tabs.clear()
        if self._context is not None:
            try:
                await self._context.close()
            except Exception:  # browser bisa sudah ditutup pengguna
                log.debug("Context sudah tertutup", exc_info=True)
            self._context = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
        self._lock.release()

    def peek(self, role: TabRole) -> Page | None:
        """Tab untuk peran ini jika ada dan masih terbuka; tidak membuat tab baru."""
        page = self._tabs.get(role)
        return page if page is not None and not page.is_closed() else None

    async def page(self, role: TabRole) -> Page:
        """Kembalikan tab untuk peran ini; buat jika belum ada atau sudah ditutup."""
        existing = self._tabs.get(role)
        if existing is not None and not existing.is_closed():
            return existing
        page = await self.context.new_page()
        self._tabs[role] = page
        return page

    async def goto(self, role: TabRole, url: str, *, cancel: CancelToken | None = None) -> Page:
        page = await self.page(role)
        await run_bounded(
            page.goto(url, wait_until="domcontentloaded"),
            timeout_s=self._timeout_ms / 1000,
            cancel=cancel,
        )
        return page

    async def close_transient_tabs(self) -> int:
        """Tutup tab di luar peran utama (popup, tab baru dari pengguna, tab login)."""
        keep = {page for role, page in self._tabs.items() if role in (TabRole.FORM, TabRole.SOCIAL)}
        closed = 0
        for page in list(self.context.pages):
            if page not in keep and not page.is_closed():
                await page.close()
                closed += 1
        self._tabs.pop(TabRole.LOGIN, None)
        return closed

    async def wait_until(
        self,
        predicate: Callable[[], Awaitable[bool]],
        *,
        timeout_s: float,
        interval_s: float = 1.0,
        cancel: CancelToken | None = None,
    ) -> None:
        """Tunggu tindakan manual pengguna (mis. login) dengan batas waktu dan cancel.

        Hanya membaca kondisi pada tab yang sudah terbuka; tidak ada polling latar setelah
        fungsi ini selesai.
        """

        async def loop() -> None:
            while not await predicate():
                await asyncio.sleep(interval_s)

        await run_bounded(loop(), timeout_s=timeout_s, cancel=cancel)

    async def clear_session(self) -> None:
        """Logout lokal: hentikan browser lalu hapus seluruh profil (cookie, storage)."""
        was_running = self.running
        if was_running:
            await self._teardown()
        self._lock.acquire()
        try:
            if self._profile_dir.exists():
                shutil.rmtree(self._profile_dir)
        finally:
            self._lock.release()
        log.info("Sesi browser lokal dihapus")
        if was_running:
            await self.start()
