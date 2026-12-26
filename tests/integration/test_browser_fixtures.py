"""Uji Chromium headless terhadap fixture lokal. Semua request di-route; tidak ada jaringan."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from playwright.async_api import BrowserContext, Route

from proofkit.automation import instagram, tiktok
from proofkit.automation.browser import (
    BrowserManager,
    OperationTimeoutError,
    ProfileLockedError,
    TabRole,
)
from proofkit.automation.google_forms import (
    SignInRejectedError,
    extract_visible_form,
    wait_for_responder,
)
from proofkit.evidence.capture import CaptureRefusedError, capture_viewport
from proofkit.models import FormFieldType, ObservationStatus, PageGate

pytestmark = pytest.mark.browser

FIXTURES = Path(__file__).parents[1] / "fixtures"
FORM_URL = "https://docs.google.com/forms/d/e/1FAIpQLSdummy/viewform"
IG_PROFILE = "https://www.instagram.com/contoh.akun/"
IG_POST = "https://www.instagram.com/p/AbC123/"
TT_PROFILE = "https://www.tiktok.com/@contoh.akun"
TT_VIDEO = "https://www.tiktok.com/@contoh.akun/video/7312345678901234567"
OVERLAY = '<div role="dialog">Masuk untuk melanjutkan</div>'
COUNT_CLICKS = (
    "window.__clicks = 0; document.addEventListener('click', () => window.__clicks++, true);"
)


def render(name: str, **slots: str) -> str:
    html = (FIXTURES / name).read_text()
    for key in ("BUTTONS", "LIKE", "OVERLAY"):
        html = html.replace("{{" + key + "}}", slots.get(key.lower(), ""))
    return html


async def serve(context: BrowserContext, pages: dict[str, str]) -> None:
    """Penuhi URL yang dikenal dari fixture; batalkan semua request lain."""

    async def handler(route: Route) -> None:
        url = route.request.url
        if url in pages:
            await route.fulfill(status=200, content_type="text/html", body=pages[url])
        else:
            await route.abort()

    await context.route("**/*", handler)


def run_with_browser(tmp_path: Path, scenario: Callable[[BrowserManager], Awaitable[None]]) -> None:
    async def main() -> None:
        async with BrowserManager(tmp_path / "profile", headless=True, timeout_ms=10_000) as b:
            await scenario(b)

    asyncio.run(main())


def test_session_persists_across_restart_and_clear_session(tmp_path: Path) -> None:
    async def main() -> None:
        profile = tmp_path / "profile"
        cookie = {
            "name": "fixture_session",
            "value": "dummy",
            "domain": "proofkit.test",
            "path": "/",
            "expires": 4102444800,
        }
        async with BrowserManager(profile, headless=True) as browser:
            await browser.context.add_cookies([cookie])
        async with BrowserManager(profile, headless=True) as browser:
            names = [c["name"] for c in await browser.context.cookies("https://proofkit.test")]
            assert names == ["fixture_session"]
            await browser.clear_session()
            assert browser.running
            assert await browser.context.cookies("https://proofkit.test") == []

    asyncio.run(main())


def test_second_instance_is_locked(tmp_path: Path) -> None:
    async def scenario(browser: BrowserManager) -> None:
        with pytest.raises(ProfileLockedError):
            await BrowserManager(tmp_path / "profile", headless=True).start()

    run_with_browser(tmp_path, scenario)


def test_tab_reuse_and_transient_cleanup(tmp_path: Path) -> None:
    async def scenario(browser: BrowserManager) -> None:
        form = await browser.page(TabRole.FORM)
        assert await browser.page(TabRole.FORM) is form
        social = await browser.page(TabRole.SOCIAL)
        await browser.page(TabRole.LOGIN)
        await browser.context.new_page()  # tab yang dibuka di luar manager
        assert len(browser.context.pages) == 4
        assert await browser.close_transient_tabs() == 2
        assert set(browser.context.pages) == {form, social}
        await social.close()
        assert await browser.page(TabRole.SOCIAL) is not social
        assert len(browser.context.pages) == 2

    run_with_browser(tmp_path, scenario)


def test_extract_form_fixture_read_only(tmp_path: Path) -> None:
    async def scenario(browser: BrowserManager) -> None:
        await serve(browser.context, {FORM_URL: render("google_form_responder.html")})
        await browser.context.add_init_script(COUNT_CLICKS)
        page = await browser.goto(TabRole.FORM, FORM_URL)
        snap = await extract_visible_form(page)
        assert snap.title == "Form Dummy Media Partner"
        assert snap.has_next_section and not snap.has_submit
        assert snap.requires_sign_in_notice
        types = [f.type for f in snap.fields]
        assert types == [
            FormFieldType.SHORT_TEXT,
            FormFieldType.MULTIPLE_CHOICE,
            FormFieldType.CHECKBOXES,
            FormFieldType.PARAGRAPH,
            FormFieldType.DROPDOWN,
            FormFieldType.FILE_UPLOAD,
            FormFieldType.TEXT_ONLY,
        ]
        nama, org, *_ = snap.fields
        assert nama.label == "Nama Lengkap" and nama.required
        assert org.options == ["Himpunan A", "Himpunan B"] and not org.required
        upload = snap.fields[5]
        assert (
            upload.required
            and upload.upload_hint == "Upload 1 file yang didukung: image. Maks 10 MB."
        )
        assert [link.href for link in upload.links] == [IG_PROFILE]
        assert any("section berikutnya" in w for w in snap.warnings)
        assert await page.evaluate("window.__clicks") == 0

    run_with_browser(tmp_path, scenario)


SHORT_URL = "https://forms.gle/Dummy123"
SIGNIN_URL = "https://accounts.google.com/v3/signin/identifier?continue=x"


def js_redirect(target: str, delay_ms: int = 0) -> str:
    return f"<script>setTimeout(() => location.href = {target!r}, {delay_ms})</script>"


def test_wait_for_responder_follows_js_redirect_and_login(tmp_path: Path) -> None:
    """forms.gle -> 200 + redirect JS -> login Google -> (pengguna login) -> responder."""

    async def scenario(browser: BrowserManager) -> None:
        pages = {
            SHORT_URL: js_redirect(SIGNIN_URL),
            SIGNIN_URL: js_redirect(FORM_URL + "?usp=send_form", delay_ms=1500),
            FORM_URL + "?usp=send_form": render("google_form_responder.html"),
        }
        await serve(browser.context, pages)
        page = await browser.goto(TabRole.FORM, SHORT_URL)
        gates: list[PageGate] = []
        canonical = await wait_for_responder(page, timeout_s=10, on_gate=gates.append)
        assert canonical == FORM_URL
        assert gates[0] is PageGate.LOGIN_REQUIRED

    run_with_browser(tmp_path, scenario)


def test_wait_for_responder_times_out_on_login(tmp_path: Path) -> None:
    async def scenario(browser: BrowserManager) -> None:
        await serve(browser.context, {SHORT_URL: js_redirect(SIGNIN_URL), SIGNIN_URL: "Login"})
        page = await browser.goto(TabRole.FORM, SHORT_URL)
        with pytest.raises(OperationTimeoutError):
            await wait_for_responder(page, timeout_s=1.5)

    run_with_browser(tmp_path, scenario)


def test_wait_for_responder_stops_on_rejected_signin(tmp_path: Path) -> None:
    rejected = "https://accounts.google.com/v3/signin/rejected?continue=x"

    async def scenario(browser: BrowserManager) -> None:
        await serve(browser.context, {SHORT_URL: js_redirect(rejected), rejected: "Ditolak"})
        page = await browser.goto(TabRole.FORM, SHORT_URL)
        with pytest.raises(SignInRejectedError):
            await wait_for_responder(page, timeout_s=10)

    run_with_browser(tmp_path, scenario)


FOLLOW_CASES = [
    ("<button>Following</button><button>Message</button>", "", ObservationStatus.POSITIVE),
    ("<button>Follow</button>", "", ObservationStatus.NEGATIVE),
    ("<button>Requested</button>", "", ObservationStatus.PENDING),
    ("<button>Diikuti oleh teman</button>", "", ObservationStatus.UNKNOWN),
    ("", "", ObservationStatus.UNKNOWN),
    ("<button>Following</button>", OVERLAY, ObservationStatus.UNKNOWN),
    (
        "<button>Following</button>",
        '<iframe src="about:blank#recaptcha"></iframe>',
        ObservationStatus.CHALLENGE,
    ),
]


@pytest.mark.parametrize(("buttons", "overlay", "expected"), FOLLOW_CASES)
def test_instagram_follow_states(
    tmp_path: Path, buttons: str, overlay: str, expected: ObservationStatus
) -> None:
    async def scenario(browser: BrowserManager) -> None:
        html = render("social/instagram_profile.html", buttons=buttons, overlay=overlay)
        await serve(browser.context, {IG_PROFILE: html})
        await browser.context.add_init_script(COUNT_CLICKS)
        page = await browser.goto(TabRole.SOCIAL, IG_PROFILE)
        obs = await instagram.observe_follow(page, "@contoh.akun")
        assert obs.status is expected, obs.reason
        assert await page.evaluate("window.__clicks") == 0

    run_with_browser(tmp_path, scenario)


def test_instagram_follow_wrong_target(tmp_path: Path) -> None:
    async def scenario(browser: BrowserManager) -> None:
        html = render("social/instagram_profile.html", buttons="<button>Following</button>")
        await serve(browser.context, {IG_PROFILE: html})
        page = await browser.goto(TabRole.SOCIAL, IG_PROFILE)
        obs = await instagram.observe_follow(page, "akun.lain")
        assert obs.status is ObservationStatus.TARGET_MISMATCH

    run_with_browser(tmp_path, scenario)


def test_login_redirect_is_login_required(tmp_path: Path) -> None:
    login_url = "https://www.instagram.com/accounts/login/?next=/contoh.akun/"

    async def scenario(browser: BrowserManager) -> None:
        await serve(browser.context, {login_url: "<html><body>Login</body></html>"})
        page = await browser.goto(TabRole.SOCIAL, login_url)
        obs = await instagram.observe_follow(page, "contoh.akun")
        assert obs.status is ObservationStatus.LOGIN_REQUIRED

    run_with_browser(tmp_path, scenario)


@pytest.mark.parametrize(
    ("like", "expected"),
    [
        ('<svg aria-label="Unlike"></svg>', ObservationStatus.POSITIVE),
        ('<svg aria-label="Like"></svg>', ObservationStatus.NEGATIVE),
        ("", ObservationStatus.UNKNOWN),  # like komentar tidak boleh terbaca sebagai post
        ('<svg aria-label="Like"></svg><svg aria-label="Unlike"></svg>', ObservationStatus.UNKNOWN),
    ],
)
def test_instagram_like_states(tmp_path: Path, like: str, expected: ObservationStatus) -> None:
    async def scenario(browser: BrowserManager) -> None:
        await serve(browser.context, {IG_POST: render("social/instagram_post.html", like=like)})
        page = await browser.goto(TabRole.SOCIAL, IG_POST)
        obs = await instagram.observe_like(page, IG_POST)
        assert obs.status is expected, obs.reason

    run_with_browser(tmp_path, scenario)


@pytest.mark.parametrize(
    ("buttons", "expected"),
    [
        ('<button data-e2e="follow-button">Following</button>', ObservationStatus.POSITIVE),
        ('<button data-e2e="follow-button">Friends</button>', ObservationStatus.POSITIVE),
        ('<button data-e2e="follow-button">Follow</button>', ObservationStatus.NEGATIVE),
        ('<button data-e2e="follow-button">Requested</button>', ObservationStatus.PENDING),
        ("<button>Following</button>", ObservationStatus.UNKNOWN),
    ],
)
def test_tiktok_follow_states(tmp_path: Path, buttons: str, expected: ObservationStatus) -> None:
    async def scenario(browser: BrowserManager) -> None:
        html = render("social/tiktok_profile.html", buttons=buttons)
        await serve(browser.context, {TT_PROFILE: html})
        page = await browser.goto(TabRole.SOCIAL, TT_PROFILE)
        obs = await tiktok.observe_follow(page, "contoh.akun")
        assert obs.status is expected, obs.reason

    run_with_browser(tmp_path, scenario)


@pytest.mark.parametrize(
    ("like", "expected"),
    [
        (
            '<button aria-pressed="true"><span data-e2e="like-icon"></span></button>',
            ObservationStatus.POSITIVE,
        ),
        (
            '<button aria-pressed="false"><span data-e2e="like-icon"></span></button>',
            ObservationStatus.NEGATIVE,
        ),
        # Hanya warna (tanpa aria-pressed) tidak dianggap bukti.
        (
            '<button style="color:red"><span data-e2e="like-icon"></span></button>',
            ObservationStatus.UNKNOWN,
        ),
    ],
)
def test_tiktok_like_states(tmp_path: Path, like: str, expected: ObservationStatus) -> None:
    async def scenario(browser: BrowserManager) -> None:
        await serve(browser.context, {TT_VIDEO: render("social/tiktok_video.html", like=like)})
        page = await browser.goto(TabRole.SOCIAL, TT_VIDEO)
        obs = await tiktok.observe_like(page, TT_VIDEO)
        assert obs.status is expected, obs.reason

    run_with_browser(tmp_path, scenario)


def test_capture_only_after_positive(tmp_path: Path) -> None:
    async def scenario(browser: BrowserManager) -> None:
        for buttons, should_capture in (
            ("<button>Requested</button>", False),
            ("<button>Following</button>", True),
        ):
            html = render("social/instagram_profile.html", buttons=buttons)
            await browser.context.unroute("**/*")
            await serve(browser.context, {IG_PROFILE: html})
            page = await browser.goto(TabRole.SOCIAL, IG_PROFILE)
            obs = await instagram.observe_follow(page, "contoh.akun")
            dest = tmp_path / "evidence" / f"{obs.status.value}.png"
            if should_capture:
                evidence = await capture_viewport(page, dest, obs)
                data = dest.read_bytes()
                assert data.startswith(b"\x89PNG\r\n\x1a\n")
                assert len(evidence.sha256) == 64 and not evidence.manual
            else:
                with pytest.raises(CaptureRefusedError):
                    await capture_viewport(page, dest, obs)
                assert not dest.exists()

    run_with_browser(tmp_path, scenario)


def test_manual_form_copy_stays_in_tab(tmp_path: Path) -> None:
    static = Path(__file__).parents[2] / "src/proofkit/poc/static"

    async def scenario(browser: BrowserManager) -> None:
        page = await browser.page(TabRole.FORM)
        await page.set_content((static / "manual.html").read_text())
        await page.add_script_tag(path=static / "requirements.js", type="module")
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        source = page.locator("#form-copy")
        result = page.locator("#requirements-result")
        read = page.get_by_role("button", name="Baca persyaratan")
        await source.fill((FIXTURES / "forms/contoh_gform_copy.txt").read_text())
        await read.click()
        assert "NAMA · NIM · JABATAN · SIE" in await result.inner_text()
        assert await result.locator("strong").all_text_contents() == [
            "Follow · Instagram · @instiki.developer.club",
            "Like · Periksa platform · @instiki.developer.club · 5 postingan teratas",
        ]
        assert "Max 10 MB per file" in await result.inner_text()
        await source.fill("Sukai 3 postingan terbaru TikTok @contoh\n<img src=x>\nLike 3/5 @a")
        assert await result.inner_text() == ""
        await read.click()
        assert "3 postingan terbaru" in await result.inner_text()
        assert "Periksa target" in await result.inner_text()
        assert await result.locator("img").count() == 0
        await page.get_by_role("button", name="Bersihkan").click()
        assert await result.inner_text() == ""
        assert not requests

    run_with_browser(tmp_path, scenario)
