"""Exercise the isolated extension adapters against local, intercepted documents."""

import asyncio
from pathlib import Path

import pytest
from playwright.async_api import Error, Page

from proofkit.automation.browser import BrowserManager, TabRole

from .test_browser_fixtures import FORM_URL, IG_PROFILE, render, serve

pytestmark = pytest.mark.browser
EXTENSION = Path(__file__).parents[2] / "extension"


async def load_adapter(page: Page, filename: str, name: str) -> None:
    code = (EXTENSION / filename).read_text().replace("export ", "")
    await page.evaluate(f"() => {{ {code}\n window.adapter = {name}; }}")


@pytest.mark.parametrize(
    ("label", "expected"),
    [("Following", "positive"), ("Follow", "negative"), ("Requested", "pending")],
)
def test_extension_observation(tmp_path: Path, label: str, expected: str) -> None:
    async def scenario() -> None:
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            html = render("social/instagram_profile.html", buttons=f"<button>{label}</button>")
            await serve(browser.context, {IG_PROFILE: html})
            page = await browser.goto(TabRole.SOCIAL, IG_PROFILE)
            await load_adapter(page, "targets.js", "inspectSocial")
            await page.evaluate(
                "window.clicks = 0; document.addEventListener('click', () => window.clicks++)"
            )
            task = {"platform": "instagram", "type": "follow", "url": IG_PROFILE}
            assert await page.evaluate("task => adapter(task, false)", task) == expected
            await page.evaluate(
                "document.body.insertAdjacentHTML('beforeend',"
                "'<dialog open role=dialog>Login</dialog>')"
            )
            assert await page.evaluate("task => adapter(task, false)", task) == "blocked"
            assert await page.evaluate("window.clicks") == 0

    asyncio.run(scenario())


def test_extension_form_changes_and_picker_fallback(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {FORM_URL: render("google_form_responder.html")})
            page = await browser.goto(TabRole.FORM, FORM_URL)
            await load_adapter(page, "form.js", "formPage")
            plan = await page.evaluate("adapter()")
            plan["entries"] = [{"index": 0, "value": "Dummy"}, {"index": 5, "files": []}]
            wrong = {**plan, "url": FORM_URL.replace("dummy", "other")}
            with pytest.raises(Error, match="responden"):
                await page.evaluate("plan => adapter(plan)", wrong)
            assert await page.locator("input[type=text]").input_value() == ""
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert results[0]["status"] == "Terisi"
            assert "manual" in results[1]["status"]
            assert page.url == FORM_URL

    asyncio.run(scenario())


def test_extension_attachment_review_without_submit(tmp_path: Path) -> None:
    async def scenario() -> None:
        html = """
        <form onsubmit="window.submitted=true;return false">
          <div role=list>
            <div role=listitem>
              <h2 role=heading>JABATAN</h2>
              <div role=radiogroup>
                <div role=radio aria-checked=false
                     onclick="this.ariaChecked='true'">INTI</div>
              </div>
            </div>
            <div role=listitem>
              <h2 role=heading>Follow IG @contoh.akun</h2>
              Upload 1 supported file: image. Max 10 MB.
              <input type=file accept="image/png"
                     onchange="this.nextElementSibling.innerText=this.files[0].name">
              <div></div>
            </div>
          </div>
          <button>Kirim</button>
        </form>
        """
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {FORM_URL: html})
            page = await browser.goto(TabRole.FORM, FORM_URL)
            await load_adapter(page, "form.js", "formPage")
            plan = await page.evaluate("adapter()")
            image = await page.evaluate("document.createElement('canvas').toDataURL()")
            plan["entries"] = [
                {"index": 0, "value": "INTI"},
                {"index": 1, "files": [{"name": "dummy.png", "data": image}]},
            ]
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert results[0]["status"] == "Terpilih"
            assert "Nama lampiran terlihat" in results[1]["status"]
            assert not await page.evaluate("window.submitted")
            with pytest.raises(Error, match="Struktur form berubah"):
                await page.evaluate("plan => adapter(plan)", plan)

    asyncio.run(scenario())
