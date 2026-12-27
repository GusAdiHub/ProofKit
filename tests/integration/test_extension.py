"""Exercise the isolated extension adapters against local, intercepted documents."""

import asyncio
import json
from pathlib import Path

import pytest
from playwright.async_api import Error, Page, Route, expect

from proofkit.automation.browser import BrowserManager, TabRole

from .test_browser_fixtures import FORM_URL, IG_PROFILE, render, serve

pytestmark = pytest.mark.browser
EXTENSION = Path(__file__).parents[2] / "extension"


async def load_adapter(page: Page, filename: str, name: str) -> None:
    code = (EXTENSION / filename).read_text().replace("export ", "")
    await page.evaluate(f"() => {{ {code}\n window.adapter = {name}; }}")


def test_panel_start_shows_validation_and_storage_failure(tmp_path: Path) -> None:
    async def scenario() -> None:
        base = "https://proofkit.test/"
        fields = [
            {"label": label, "text": label, "links": [], "options": [], "kind": "upload"}
            for label in (
                "FOLLOW IG @akun.satu",
                "FOLLOW IG @akun.dua",
                "LIKE 10 POSTINGAN @akun.satu",
            )
        ]
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await browser.context.route(
                base + "panel.html*", lambda route: route.fulfill(path=EXTENSION / "panel.html")
            )
            for name in ("panel.js", "form.js", "targets.js"):
                await browser.context.route(
                    base + name,
                    lambda route: route.fulfill(
                        path=EXTENSION / route.request.url.rsplit("/", 1)[-1],
                        content_type="text/javascript",
                    ),
                )
            page = await browser.page(TabRole.FORM)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.add_init_script("""window.chrome ??= {};
                window.storageChecks = 0;
                window.storageReady = false;
                window.navigation = [];
                chrome.runtime = {
                  getManifest: () => ({ version: 'test' }), onMessage: { addListener() {} }
                };
                chrome.tabs = {
                  getCurrent: async () => ({ id: 9, windowId: 1 }),
                  query: async () => [{ id: 2 }],
                  get: async id => {
                    if (id === 2) return { status: 'complete' };
                    throw new Error('Fixture: tab sosial dihentikan');
                  },
                  create: async () => ({ id: 3 }),
                  update: async (id, change) => { if (change.url) navigation.push(change.url); },
                };
                chrome.scripting = { executeScript: async ({ target }) => {
                  if (target.tabId === 1) return [{ result: window.snapshot }];
                  if (target.tabId !== 2) throw new Error('Tab tidak dikenal');
                  storageChecks++;
                  if (!storageReady) throw new Error('Halaman error browser');
                  return [{ result: true }];
                } };""")
            snapshot = {"fields": fields, "url": FORM_URL, "title": "Fixture"}
            await page.add_init_script(f"window.snapshot = {json.dumps(snapshot)};")
            await page.goto(base + "panel.html#1")
            await expect(page.locator("#title"), str(errors)).to_have_text("Fixture")
            start = page.get_by_role("button", name="Setujui target dan mulai")
            status = page.locator("#progress")
            await start.click()
            await expect(status).to_contain_text("Centang Pilih postingan dari grid profil")
            assert await page.evaluate("storageChecks") == 0

            await page.get_by_role("checkbox", name="Pilih postingan dari grid profil").check()
            await start.click()
            await expect(status).to_contain_text("Penyimpanan VM belum bisa dibuka")
            assert await page.evaluate("navigation") == []

            await page.evaluate("window.storageReady = true")
            await start.click()
            await expect(status).to_contain_text("Fixture: tab sosial dihentikan")
            assert await page.evaluate("navigation") == ["https://www.instagram.com/akun.satu/"]

            await page.get_by_role("checkbox", name="Pilih postingan dari grid profil").uncheck()
            await page.locator("#target-2").fill(
                "\n".join(f"https://www.instagram.com/p/post{i}/" for i in range(10))
            )
            await start.click()
            await expect(status).to_contain_text("Fixture: tab sosial dihentikan")
            assert await page.evaluate("storageChecks") == 3

    asyncio.run(scenario())


@pytest.mark.parametrize("other_window", [True, False])
def test_panel_capture_checks_tab_activation_in_target_window(
    tmp_path: Path, other_window: bool
) -> None:
    async def scenario() -> None:
        base = "https://proofkit.test/"
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:

            async def serve_panel(route: Route) -> None:
                name = route.request.url.removeprefix(base)
                if name in {"panel.html", "panel.css", "panel.js", "form.js", "targets.js"}:
                    await route.fulfill(path=EXTENSION / name)
                else:
                    await route.abort()

            await browser.context.route("**/*", serve_panel)
            page = await browser.page(TabRole.FORM)
            await page.add_init_script(f"window.activationWindow = {2 if other_window else 1};")
            await page.add_init_script("""window.chrome ??= {};
                const activations = new Set();
                let socialUrl;
                window.capturedWindows = [];
                window.savedFrames = 0;
                chrome.runtime = {
                  getManifest: () => ({ version: 'test' }), onMessage: { addListener() {} }
                };
                chrome.tabs = {
                  getCurrent: async () => ({ id: 9, windowId: 1 }),
                  query: async () => [{ id: 2 }],
                  get: async id => ({ status: 'complete', active: true, windowId: 1,
                    url: id === 3 ? socialUrl : undefined }),
                  create: async () => ({ id: 3 }),
                  update: async (id, change) => {
                    if (id === 3 && change.url) socialUrl = change.url;
                  },
                  onActivated: {
                    addListener: listener => activations.add(listener),
                    removeListener: listener => activations.delete(listener),
                  },
                  onUpdated: { addListener() {}, removeListener() {} },
                  captureVisibleTab: async windowId => {
                    capturedWindows.push(windowId);
                    // The user opens another tab, then returns before the post-capture check.
                    for (const listener of activations) {
                      listener({ windowId: activationWindow, tabId: 7 });
                    }
                    return 'data:image/png;base64,';
                  },
                };
                chrome.scripting = { executeScript: async ({ target, func }) => {
                  if (target.tabId === 1) return [{ result: {
                    title: 'Fixture', url: 'https://docs.google.com/forms/d/e/dummy/viewform',
                    fields: [{ label: 'FOLLOW IG @akun.satu', text: 'Follow',
                      links: [], options: [], kind: 'upload' }],
                  } }];
                  if (target.tabId === 3) return [{ result: 'positive' }];
                  if (func.name === 'storeFrame') savedFrames++;
                  return [{ result: true }];
                } };""")
            await page.goto(base + "panel.html#1")
            await expect(page.locator("#title")).to_have_text("Fixture")
            await page.locator("#target-0").fill("https://www.instagram.com/akun.satu/")
            await page.get_by_role("button", name="Setujui target dan mulai").click()
            await expect(page.locator("#progress")).to_contain_text(
                "Pengambilan selesai" if other_window else "Gambar dibuang"
            )
            assert await page.evaluate("capturedWindows") == [1]
            assert await page.evaluate("savedFrames") == int(other_window)
            await expect(page.locator("#fields img")).to_have_count(int(other_window))

    asyncio.run(scenario())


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


def test_nested_choices_keep_upload_index_and_preserve_answers(tmp_path: Path) -> None:
    async def scenario() -> None:
        html = """
        <div role=list>
          <div role=listitem>
            <div role=heading>JABATAN</div>
            <div role=list>
              <div role=listitem><div role=checkbox aria-checked=false aria-label="INTI"
                onclick="this.ariaChecked='true'">INTI</div></div>
              <div role=listitem><div role=checkbox aria-checked=false aria-label="WK"
                onclick="this.ariaChecked='true'">WK</div></div>
            </div>
          </div>
          <div role=listitem><div role=heading>SIE</div>
            <div role=listitem><div role=checkbox aria-checked=true>ACARA</div></div>
            <div role=listitem><div role=checkbox aria-checked=false
                onclick="this.ariaChecked='true'">HUMAS</div></div>
          </div>
          <div role=listitem><div role=heading>FOLLOW IG</div>Add file</div>
        </div>
        """
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {FORM_URL: html})
            page = await browser.goto(TabRole.FORM, FORM_URL)
            await load_adapter(page, "form.js", "formPage")
            plan = await page.evaluate("adapter()")
            assert [f["kind"] for f in plan["fields"]] == ["checkbox", "checkbox", "upload"]
            assert plan["fields"][0]["options"] == ["INTI", "WK"]
            assert await page.locator("[aria-checked=true]").all_text_contents() == ["ACARA"]
            plan["entries"] = [{"index": 0, "values": ["WK"]}, {"index": 1, "values": ["HUMAS"]}]
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert results[0]["status"] == "Terpilih"
            assert "manual" in results[1]["status"]
            assert await page.locator("[aria-checked=true]").all_text_contents() == ["WK", "ACARA"]

    asyncio.run(scenario())


def test_instagram_profile_grid_below_fold(tmp_path: Path) -> None:
    async def scenario() -> None:
        html = """
        <style>
          section { display: grid; grid-template-columns: repeat(3, 100px); margin-top: 120vh }
          a { height: 100px }
        </style>
        <main><header><h2>contoh.akun</h2><a href="/p/header/">link</a></header>
        <section>
          <a href="/p/hidden/" hidden></a>
          <a href="/other/p/wrong/"></a>
          <a href="https://example.org/p/external/"></a>
          <a href="/p/two/"></a>
          <a style="order:-1" href="/contoh.akun/reel/pinned/?x=1"></a>
          <a href="/p/pinned/"></a>
          <a href="/reels/three/"></a>
          <a href="/p/four/" style="display:contents"><img width="100" height="100" alt=""></a>
          <a href="/p/five/" style="display:contents"><svg width="100" height="100"></svg></a>
          <a href="/p/invisible/" style="display:contents;opacity:0;order:-2">
            <img width="100" height="100" alt="">
          </a>
          <a href="/p/six/"></a>
          <a href="/p/seven/"></a>
          <a href="/p/eight/"></a>
          <a href="/p/nine/"></a>
          <a href="/p/ten/"></a>
          <a href="/p/eleven/"></a>
        </section></main>
        """
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {IG_PROFILE: html})
            page = await browser.goto(TabRole.SOCIAL, IG_PROFILE)
            await load_adapter(page, "targets.js", "inspectSocial")
            task = {"platform": "instagram", "type": "follow", "url": IG_PROFILE}
            links = await page.evaluate("task => adapter(task, true)", task)
            paths = ["contoh.akun/reel/pinned", "p/two", "reels/three", "p/four", "p/five"]
            assert links == [f"https://www.instagram.com/{path}/" for path in paths]
            links = await page.evaluate("task => adapter(task, true, 10)", task)
            paths += ["p/six", "p/seven", "p/eight", "p/nine", "p/ten"]
            assert links == [f"https://www.instagram.com/{path}/" for path in paths]
            assert await page.evaluate("scrollY") == 0
            await page.locator("h2").evaluate("node => node.textContent='other'")
            assert await page.evaluate("task => adapter(task, true)", task) == "unknown"

    asyncio.run(scenario())


def test_instagram_like_permalink_and_blockers(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = "https://www.instagram.com/p/AbC123/"
        task = {"platform": "instagram", "type": "like", "url": IG_PROFILE + "p/AbC123/"}
        html = render("social/instagram_post.html", like='<svg aria-label="Unlike"></svg>')
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: html})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")

            async def inspect() -> str:
                return await page.evaluate("task => adapter(task, false)", task)

            assert await inspect() == "positive"
            await page.evaluate("history.replaceState({}, '', '/p/abc123/')")
            assert await inspect() == "changed"
            await page.evaluate("history.replaceState({}, '', '/other/p/AbC123/')")
            assert await inspect() == "changed"
            await page.evaluate("history.replaceState({}, '', '/contoh.akun/p/AbC123/')")
            await page.evaluate(
                "document.body.insertAdjacentHTML('beforeend', '<dialog open>Hi</dialog>')"
            )
            assert await inspect() == "blocked"
            await page.evaluate("document.querySelector('dialog').close()")
            await page.evaluate(
                "document.body.insertAdjacentHTML('beforeend', '<input type=password>')"
            )
            assert await inspect() == "challenge"

    asyncio.run(scenario())


@pytest.mark.parametrize("drop_area", [False, True])
@pytest.mark.parametrize("like_count", [5, 10])
def test_picker_follow_then_likes_and_no_submit(
    tmp_path: Path, drop_area: bool, like_count: int
) -> None:
    async def scenario() -> None:
        picker_url = "https://docs.google.com/picker?dummy=1"
        picker = """
        <input type=file multiple accept="image/*" onchange="
          for (const file of this.files) {
            const name = parent.document.createElement('div');
            name.textContent = file.name;
            parent.current.append(name);
          }
          frameElement.parentElement.remove()">
        """
        if drop_area:
            picker = """
            <div role=tab aria-selected=true>Upload</div>
            <div role=tab>My Drive</div><div role=tab>Recent</div>
            <p role=alertdialog></p>
            <script>
              document.querySelector("p").textContent = parent.calls === 1
                ? "Upload 1 supported file: image. Max 10 MB."
                : "Upload up to LIKE_COUNT supported files: image. Max 10 MB per file.";
              document.querySelector("p").textContent +=
                " A copy of the selected file will be sent."
                + " Once submitted, files cannot be edited or removed.";
            </script>
            <div ondragover="event.preventDefault()" ondrop="
              event.preventDefault();
              for (const file of event.dataTransfer.files) {
                const name = parent.document.createElement('div');
                name.textContent = file.name;
                parent.current.append(name);
              }
              frameElement.parentElement.remove()">
              <button onclick="parent.browsed=true">Browse</button>
              <span>or drag a file to upload to My Drive and select</span>
            </div>
            """
        html = """
        <form onsubmit="window.submitted=true;return false">
          <div role=list>
            <div role=listitem><h2 role=heading>Follow</h2>
              Upload 1 supported file: image. Max 10 MB.
              <div role=button onclick="pick(this)">Add file</div>
            </div>
            <div role=listitem><h2 role=heading>Like</h2>
              Upload up to LIKE_COUNT supported files: image. Max 10 MB per file.
              <div role=button onclick="pick(this)">Add file</div>
            </div>
          </div>
          <button>Kirim</button>
        </form>
        <script>
          window.calls = 0;
          function pick(button) {
            window.calls++;
            window.current = button.parentElement;
            document.body.insertAdjacentHTML("beforeend",
              '<div role=dialog><iframe src="/picker?dummy=1"></iframe></div>');
          }
        </script>
        """
        picker += '<div hidden role="alertdialog">Inactive warning</div>'
        if not drop_area:
            picker += """
            <div role=alertdialog aria-labelledby=rules aria-describedby=copy
                 style="width:1016px;height:48px">
              <span aria-hidden=true>info</span>
              <span id=rules></span>
              <span id=copy>A copy of the selected file will be sent.
              Once submitted, files cannot be edited or removed.</span>
            </div>
            <script>
              document.querySelector("#rules").textContent = parent.calls === 1
                ? "Upload 1 supported file: image. Max 10 MB."
                : "Upload up to LIKE_COUNT supported files: image. Max 10 MB per file.";
              document.querySelector("input").multiple = parent.calls !== 1;
            </script>
            """
        html = html.replace("LIKE_COUNT", str(like_count))
        picker = picker.replace("LIKE_COUNT", str(like_count))
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {FORM_URL: html, picker_url: picker})
            page = await browser.goto(TabRole.FORM, FORM_URL)
            await load_adapter(page, "form.js", "formPage")
            plan = await page.evaluate("adapter()")
            image = await page.evaluate("document.createElement('canvas').toDataURL()")
            files = [{"name": f"dummy_{i}.png", "data": image} for i in range(like_count + 1)]
            plan["entries"] = [{"index": 0, "files": files[:2]}, {"index": 1, "files": files[1:]}]
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert len(results) == 1 and "manual" in results[0]["status"]
            assert await page.evaluate("calls") == 0
            plan["entries"][0]["files"] = files[:1]
            plan["entries"][1]["files"] = files
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert "manual" in results[1]["status"]
            assert await page.evaluate("calls") == 1
            await page.reload()
            await load_adapter(page, "form.js", "formPage")
            plan["entries"][1]["files"] = files[1:]
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert len(results) == 2 and all("Nama lampiran" in r["status"] for r in results)
            assert await page.evaluate("calls") == 2
            assert not await page.evaluate("window.browsed")
            assert not await page.evaluate("window.submitted")

            await page.reload()
            await load_adapter(page, "form.js", "formPage")
            await page.route(
                picker_url,
                lambda route: route.fulfill(
                    content_type="text/html",
                    body="<div role=alertdialog>Verify</div><input type=file>",
                ),
            )
            stopped = await page.evaluate("plan => adapter(plan)", plan)
            assert len(stopped) == 1 and "Dialog peringatan terlihat" in stopped[0]["status"]
            assert await page.frames[1].locator("input").evaluate("node => node.files.length") == 0
            assert await page.evaluate("calls") == 1
            assert not await page.evaluate("window.submitted")

            await page.reload()
            await load_adapter(page, "form.js", "formPage")
            await page.evaluate("""() => { window.pick = (button) => {
              window.calls++;
              const input = document.createElement("input");
              input.type = "file";
              input.onchange = () => button.parentElement.setAttribute("aria-invalid", "true");
              button.parentElement.append(input);
            }; }""")
            # Direct input signals failure. No second transfer or submit.
            await page.evaluate("pick(document.querySelector('[role=button]')); window.calls = 0")
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert len(results) == 1 and "belum terkonfirmasi" in results[0]["status"]
            assert await page.evaluate("calls") == 0
            assert not await page.evaluate("window.submitted")

    asyncio.run(scenario())


def test_picker_continues_after_inline_attachments_and_logs_each_column(tmp_path: Path) -> None:
    async def scenario() -> None:
        picker_url = "https://docs.google.com/picker?dummy=1"
        picker = """
        <input type=file multiple accept="image/*" onchange="
          for (const file of this.files) {
            const chip = parent.document.createElement('span');
            chip.textContent = file.name;
            parent.current.append(chip);
          }
          frameElement.parentElement.remove()">
        """
        html = """
        <div role=list>
          <div role=listitem><h2 role=heading>Like</h2>
            Upload up to 5 supported files: image. Max 10 MB per file.
            <div role=button onclick="pick(this)">Add file</div>
            <div role=progressbar hidden></div><div class=chips></div>
          </div>
          <div role=listitem><h2 role=heading>Follow</h2>
            Upload 1 supported file: image. Max 10 MB.
            <div role=button onclick="pick(this)">Add file</div><div class=chips></div>
          </div>
        </div>
        <script>
          function pick(button) {
            window.current = button.parentElement.querySelector('.chips');
            document.body.insertAdjacentHTML('beforeend',
              '<div role=dialog><iframe src="/picker?dummy=1"></iframe></div>');
          }
        </script>
        """
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {FORM_URL: html, picker_url: picker})
            page = await browser.goto(TabRole.FORM, FORM_URL)
            await load_adapter(page, "form.js", "formPage")
            await page.evaluate("""() => {
                window.messages = [];
                window.chrome ??= {};
                chrome.runtime = { sendMessage: async message => messages.push(message) };
            }""")
            plan = await page.evaluate("adapter()")
            image = await page.evaluate("document.createElement('canvas').toDataURL()")
            files = [{"name": f"dummy_{i}.png", "data": image} for i in range(6)]
            plan["entries"] = [{"index": 0, "files": files[:5]}, {"index": 1, "files": files[5:]}]
            plan["trace"] = "dummy-trace"
            results = await page.evaluate("plan => adapter(plan)", plan)
            assert len(results) == 2 and all("Nama lampiran" in r["status"] for r in results)
            assert await page.locator(".chips").first.inner_text() == "".join(
                file["name"] for file in files[:5]
            )
            messages = await page.evaluate("messages")
            confirmed = [
                (msg["index"], msg["text"]) for msg in messages if "terkonfirmasi" in msg["text"]
            ]
            assert confirmed == [
                (0, "5/5 nama lampiran terkonfirmasi."),
                (1, "1/1 nama lampiran terkonfirmasi."),
            ]
            assert all("dummy_" not in msg["text"] for msg in messages)

    asyncio.run(scenario())


@pytest.mark.parametrize("host", ["docs.google.com", "drive.google.com"])
def test_open_picker_is_read_only(tmp_path: Path, host: str) -> None:
    async def scenario() -> None:
        frame_url = f"https://{host}/picker?secret=private-value"
        html = f"""
          <div role=dialog><iframe src="{frame_url}"></iframe></div>
          <input type=text value="private-value">
          <script>window.clicks = 0; document.onclick = () => window.clicks++;</script>
        """
        picker = """
          <div role=tab aria-selected=true>Upload</div><button>Browse</button>
          <input type=file multiple><p>private-value</p>
        """
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {FORM_URL: html, frame_url: picker})
            page = await browser.goto(TabRole.FORM, FORM_URL)
            await page.wait_for_load_state("load")
            await load_adapter(page, "form.js", "formPage")
            report = await page.evaluate("adapter()")
            assert list(report) == ["diagnostic"]
            info = report["diagnostic"]
            assert host in info and "private-value" not in info
            if host == "docs.google.com":
                assert "input 1" in info and "Browse 1" in info
                frame = page.frames[1]
                for markup, expected in [
                    ("<div hidden role=alertdialog>private-value</div>", "peringatan tersembunyi"),
                    ("<div role=alertdialog>private-value</div>", "Dialog peringatan terlihat"),
                    ("<div role=alertdialog></div>", "wadah kosong"),
                    (
                        "<div role=alertdialog>Upload 1 supported file: image. Max 10 MB.</div>",
                        "info batas file",
                    ),
                    (
                        "<div role=alertdialog>Upload 1 supported file: image. Max 10 MB."
                        " Verify your identity</div>",
                        "Hentikan proses",
                    ),
                    (
                        "<div role=alertdialog aria-modal=true>Upload 1 supported file: image."
                        " Max 10 MB.</div>",
                        "Hentikan proses",
                    ),
                    (
                        "<div role=alertdialog aria-label='Verify your identity' "
                        "style='width:1016px;height:48px'>Upload 1 supported file: image."
                        " Max 10 MB.</div>",
                        "Hentikan proses",
                    ),
                    (
                        "<div role=alertdialog aria-describedby=warning>Upload 1 supported file:"
                        " image. Max 10 MB.</div><span id=warning>Verify</span>",
                        "Hentikan proses",
                    ),
                    ("<input type=password>", "Kolom sandi"),
                    ("<div data-sitekey=private-value></div>", "Penanda verifikasi"),
                    ("<iframe src='about:blank#captcha'></iframe>", "Frame CAPTCHA"),
                ]:
                    await frame.set_content(markup)
                    result = await page.evaluate("adapter()")
                    assert expected in result["diagnostic"]
                    assert "private-value" not in result["diagnostic"]
            else:
                assert "isi tidak terbaca" in info
            assert await page.evaluate("window.clicks") == 0

    asyncio.run(scenario())
