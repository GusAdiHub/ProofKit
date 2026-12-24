"""CLI spike Fase 1 untuk uji live manual. UI desktop dibangun pada Fase 3.

Semua perintah membuka Chromium headed dengan profil khusus ProofKit. Pengguna sendiri yang
login, Follow, dan Like. Tidak ada perintah yang mengisi, mengunggah, atau mengirim form.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError

from proofkit.automation import instagram, tiktok
from proofkit.automation.browser import (
    BrowserError,
    BrowserManager,
    OperationTimeoutError,
    TabRole,
)
from proofkit.automation.google_forms import (
    FormUrlError,
    SignInRejectedError,
    extract_visible_form,
    validate_input_url,
    wait_for_responder,
)
from proofkit.automation.social import host_matches
from proofkit.evidence.capture import capture_viewport
from proofkit.models import PageGate
from proofkit.settings import AppPaths

LOGIN_WAIT_S = 300
LOGIN_HOSTS = frozenset(
    {"accounts.google.com", "www.instagram.com", "instagram.com", "www.tiktok.com", "tiktok.com"}
)


BRAVE_PATH = Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")


def open_browser(paths: AppPaths, browser_name: str) -> BrowserManager:
    profile = paths.browser_profile_for(browser_name)
    if browser_name == "chrome":
        return BrowserManager(profile, channel="chrome")
    if browser_name == "brave":
        return BrowserManager(profile, executable_path=BRAVE_PATH)
    return BrowserManager(profile)


async def _prompt(message: str) -> str:
    return await asyncio.to_thread(input, message)


async def cmd_login(paths: AppPaths, url: str, browser_name: str) -> int:
    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in LOGIN_HOSTS:
        print("Login hanya untuk situs resmi Google/Instagram/TikTok (HTTPS)", file=sys.stderr)
        return 2
    async with open_browser(paths, browser_name) as browser:
        await browser.goto(TabRole.LOGIN, url)
        await _prompt("Login manual di jendela browser, lalu tekan Enter untuk menutup... ")
    return 0


async def cmd_inspect_form(paths: AppPaths, url: str, browser_name: str) -> int:
    try:
        start_url = validate_input_url(url)
    except FormUrlError as exc:
        print(f"URL ditolak: {exc}", file=sys.stderr)
        return 2
    async with open_browser(paths, browser_name) as browser:
        page = await browser.goto(TabRole.FORM, start_url)

        def notify(gate: PageGate) -> None:
            if gate is not PageGate.OK:
                print(
                    f"Login/verifikasi Google manual di jendela browser (maks {LOGIN_WAIT_S} dtk)"
                )

        try:
            canonical = await wait_for_responder(page, timeout_s=LOGIN_WAIT_S, on_gate=notify)
        except SignInRejectedError as exc:
            print(f"{exc}. Buka form di browser biasa (jalur manual).", file=sys.stderr)
            return 3
        except OperationTimeoutError:
            last = urlsplit(page.url)
            print(
                f"Halaman responder tidak tercapai dalam {LOGIN_WAIT_S} detik "
                f"(terakhir: {last.hostname}{last.path})",
                file=sys.stderr,
            )
            return 2
        await page.wait_for_load_state("load")
        snapshot = await extract_visible_form(page)
        result = snapshot.model_dump(mode="json") | {"canonical_url": canonical}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        await _prompt("Periksa form di browser (jangan Submit). Tekan Enter untuk menutup... ")
    return 0


async def cmd_observe(
    paths: AppPaths,
    platform: str,
    action: str,
    url: str,
    handle: str | None,
    capture: bool,
    browser_name: str,
) -> int:
    module = instagram if platform == "instagram" else tiktok
    if urlsplit(url).scheme != "https" or not host_matches(url, module.HOSTS):
        print(f"URL bukan halaman {platform} yang didukung", file=sys.stderr)
        return 2
    if action == "follow" and not handle:
        print("--handle wajib untuk follow", file=sys.stderr)
        return 2
    async with open_browser(paths, browser_name) as browser:
        page = await browser.goto(TabRole.SOCIAL, url)
        while True:
            if action == "follow":
                obs = await module.observe_follow(page, handle or "")
            else:
                obs = await module.observe_like(page, url)
            print(f"Status: {obs.status.value} — {obs.reason}")
            if obs.is_verified:
                break
            answer = await _prompt(
                "Lakukan tindakan manual jika perlu. Enter=cek ulang, q=keluar: "
            )
            if answer.strip().lower() == "q":
                return 1
        if capture:
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            dest = paths.evidence / "spike" / platform / f"{action}_{stamp}.png"
            evidence = await capture_viewport(page, dest, obs)
            print(f"Bukti: {evidence.path} sha256={evidence.sha256}")
    return 0


async def cmd_clear_session(paths: AppPaths, browser_name: str) -> int:
    answer = await _prompt("Hapus seluruh sesi login di profil ProofKit? ketik 'ya': ")
    if answer.strip().lower() != "ya":
        print("Dibatalkan")
        return 1
    await open_browser(paths, browser_name).clear_session()
    print("Sesi dihapus")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="proofkit", description="ProofKit spike Fase 1")
    parser.add_argument(
        "--browser",
        choices=["chromium", "chrome", "brave"],
        default="chromium",
        help="browser untuk spike: Chromium bawaan Playwright (default), Chrome, atau Brave",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    login = sub.add_parser("login", help="buka situs resmi untuk login manual")
    login.add_argument("url")
    inspect = sub.add_parser("inspect-form", help="baca struktur form secara read-only")
    inspect.add_argument("url")
    observe = sub.add_parser("observe", help="cek status follow/like secara read-only")
    observe.add_argument("platform", choices=["instagram", "tiktok"])
    observe.add_argument("action", choices=["follow", "like"])
    observe.add_argument("url")
    observe.add_argument("--handle")
    observe.add_argument("--capture", action="store_true", help="simpan screenshot jika positif")
    sub.add_parser("clear-session", help="hapus profil browser ProofKit")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)
    paths = AppPaths.default()
    paths.ensure()
    match args.command:
        case "login":
            coro = cmd_login(paths, args.url, args.browser)
        case "inspect-form":
            coro = cmd_inspect_form(paths, args.url, args.browser)
        case "observe":
            coro = cmd_observe(
                paths, args.platform, args.action, args.url, args.handle, args.capture
            )
        case _:
            coro = cmd_clear_session(paths, args.browser)
    try:
        return asyncio.run(coro)
    except BrowserError as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1
    except PlaywrightError as exc:
        print(f"Browser gagal dijalankan: {exc.message.splitlines()[0]}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Dihentikan", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
