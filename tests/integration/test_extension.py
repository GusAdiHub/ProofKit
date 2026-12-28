"""Exercise the isolated extension adapters against local, intercepted documents."""

import asyncio
import json
from pathlib import Path

import pytest
from playwright.async_api import Error, Page, Route, expect

from proofkit.automation.browser import BrowserManager, TabRole

from .test_browser_fixtures import FORM_URL, IG_PROFILE, TT_PROFILE, render, serve

pytestmark = pytest.mark.browser
EXTENSION = Path(__file__).parents[2] / "extension"


async def load_adapter(page: Page, filename: str, name: str) -> None:
    code = (EXTENSION / filename).read_text().replace("export ", "")
    await page.evaluate(f"() => {{ {code}\n window.adapter = {name}; }}")


@pytest.mark.parametrize("chronological", ["", "label", "latest_description", "date_order"])
def test_panel_start_shows_validation_and_storage_failure(
    tmp_path: Path, chronological: str
) -> None:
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
        if chronological == "label":
            fields[-1]["label"] += " LATEST"
        if chronological == "latest_description":
            fields[-1]["text"] += "\nGunakan postingan terbaru."
        if chronological == "date_order":
            fields[-1]["text"] += "\nUrutkan berdasarkan tanggal unggah."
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
            like = page.locator("#target-2")
            follow = page.locator("#target-0")
            profile = "https://www.instagram.com/akun.satu/"
            post = "https://www.instagram.com/p/post0/"
            await expect(
                page.get_by_role("checkbox", name="Pilih postingan dari grid profil")
            ).to_have_count(0)
            await expect(like).to_have_value(profile)
            if chronological:
                await start.click()
                await expect(status).to_contain_text(
                    "Urutan tanggal tidak bisa dipastikan dari grid. Masukkan 10 URL postingan"
                )
                assert await page.evaluate("storageChecks") == 0
            else:
                for value, error in (
                    (profile + "\n" + post, "Masukkan satu URL profil atau URL postingan saja"),
                    (profile + "\nhttps://www.instagram.com/akun.dua/", "Masukkan satu URL profil"),
                    ("https://example.test/p/post0/", "Periksa tautannya"),
                    (post, "Perlu 10 URL postingan (1 terbaca)"),
                ):
                    await like.fill(value)
                    await start.click()
                    await expect(status).to_contain_text(error)
                await like.fill(profile)
                count = page.get_by_role("spinbutton", name="Jumlah bukti").nth(2)
                await count.fill("11")
                await start.click()
                await expect(status).to_contain_text("Jumlah bukti harus 1\N{EN DASH}10")
                await count.fill("10")
                await follow.fill(post)
                await start.click()
                await expect(status).to_contain_text("Masukkan URL profil saja")
                await follow.fill(profile)
                assert await page.evaluate("storageChecks") == 0

                await start.click()
                await expect(status).to_contain_text("Penyimpanan VM belum bisa dibuka")
                assert await page.evaluate("navigation") == []

            await like.fill("\n".join(f"https://www.instagram.com/p/post{i}/" for i in range(10)))
            await start.click()
            await expect(status).to_contain_text("Penyimpanan VM belum bisa dibuka")
            assert await page.evaluate("navigation") == []

            await page.evaluate("window.storageReady = true")
            await start.click()
            await expect(status).to_contain_text("Fixture: tab sosial dihentikan")
            assert await page.evaluate("navigation") == [profile]
            assert await page.evaluate("storageChecks") == (2 if chronological else 3)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "event",
    [
        "other_window",
        "target_window",
        "hidden",
        "hidden_at_capture",
        "resume_on_focus",
        "resume_on_activation",
        "grid",
        "tiktok_delayed_like",
        "tiktok_unknown_timeout",
        "tiktok_context_timeout",
        "tiktok_post_conflict_timeout",
        "tiktok_no_local_linkage_timeout",
        "tiktok_negative_then_manual_like",
        "tiktok_capture_failed",
        "tiktok_state_changed",
    ],
)
def test_panel_capture_requires_stable_visible_positive(tmp_path: Path, event: str) -> None:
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
            await page.add_init_script(f"window.windowEvent = {json.dumps(event)};")
            await page.add_init_script("""window.chrome ??= {};
                const activations = new Set();
                const focuses = new Set();
                window.resumeVisibility = () => {
                  window.targetHidden = false;
                  if (windowEvent === 'resume_on_focus') {
                    for (const listener of focuses) listener(1);
                  } else {
                    for (const listener of activations) listener({ tabId: 3, windowId: 1 });
                  }
                };
                window.listenerCount = () => activations.size + focuses.size;
                chrome.windows = { onFocusChanged: {
                  addListener: listener => focuses.add(listener),
                  removeListener: listener => focuses.delete(listener),
                } };
                let socialUrl;
                let observations = 0;
                const label = windowEvent.startsWith('tiktok_') ? 'LIKE TIKTOK' :
                  windowEvent === 'grid' ? 'LIKE 2 POSTINGAN IG @akun.satu' :
                  'FOLLOW IG @akun.satu';
                window.capturedWindows = [];
                window.capturedUrls = [];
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
                    capturedUrls.push(socialUrl);
                    // The user opens another tab, then returns before the post-capture check.
                    if (windowEvent === 'target_window' || windowEvent === 'other_window') {
                      for (const listener of activations) {
                        listener({ windowId: windowEvent === 'other_window' ? 2 : 1, tabId: 7 });
                      }
                    }
                    if (windowEvent === 'tiktok_capture_failed') {
                      throw new Error('API detail: https://example.test/private-value');
                    }
                    if (windowEvent === 'tiktok_state_changed') window.likeStatus = 'like-multiple';
                    return 'data:image/png;base64,';
                  },
                };
                chrome.scripting = { executeScript: async ({ target, func, args }) => {
                  if (target.tabId === 1) return [{ result: {
                    title: 'Fixture', url: 'https://docs.google.com/forms/d/e/dummy/viewform',
                    fields: [{ label, text: label, links: [], options: [], kind: 'upload' }],
                  } }];
                  if (target.tabId === 3) {
                    if (args[1] === true) return [{ result: [
                      'https://www.instagram.com/p/pinned/', 'https://www.instagram.com/p/second/',
                    ] }];
                    observations++;
                    if (windowEvent.startsWith('tiktok_')) return [{ result: window.likeStatus }];
                    const hidden = window.targetHidden ||
                      (windowEvent === 'hidden' && observations === 1) ||
                      (windowEvent === 'hidden_at_capture' && [3, 4].includes(observations));
                    return [{ result: hidden ? 'hidden' : 'positive' }];
                  }
                  if (func.name === 'storeFrame') savedFrames++;
                  return [{ result: true }];
                } };""")
            tiktok = event.startswith("tiktok_")
            resume = event.startswith("resume_")
            if tiktok or resume:
                await page.clock.install(time=0)
            await page.goto(base + "panel.html#1")
            await expect(page.locator("#title")).to_have_text("Fixture")
            if tiktok:
                await page.locator("#target-0").fill("https://www.tiktok.com/@akun.satu/video/123/")
                await page.evaluate(
                    "status => { window.likeStatus = status; }",
                    {
                        "tiktok_negative_then_manual_like": "negative",
                        "tiktok_unknown_timeout": "like-state-unknown",
                        "tiktok_context_timeout": "like-context",
                        "tiktok_post_conflict_timeout": "like-post-conflict",
                        "tiktok_no_local_linkage_timeout": "like-no-local-linkage",
                    }.get(event, "like-not-found"),
                )
            elif event == "grid":
                await expect(page.locator("#target-0")).to_have_value(
                    "https://www.instagram.com/akun.satu/"
                )
                await expect(page.get_by_role("spinbutton", name="Jumlah bukti")).to_have_value("2")
            else:
                await page.locator("#target-0").fill("https://www.instagram.com/akun.satu/")
            start = page.get_by_role("button", name="Setujui target dan mulai")
            if resume:
                await page.evaluate("window.targetHidden = true")
            if tiktok or resume:
                await page.clock.pause_at(60)
                await start.dispatch_event("click")
            else:
                await start.click()
            if tiktok:
                progress = page.locator("#progress")
                status = page.locator("#status")
                await expect(status).to_contain_text("Memeriksa tab target")
                if event == "tiktok_negative_then_manual_like":
                    await page.clock.run_for(16000)
                    await expect(page.locator("#stop")).to_be_visible()
                else:
                    await page.clock.run_for(5700)
                    await expect(progress).to_have_text(
                        "Menunggu tombol Like TikTok siap diperiksa…"
                    )
                assert await page.evaluate("capturedUrls") == []
                assert await page.evaluate("savedFrames") == 0

                if event.endswith("_timeout"):
                    await page.clock.run_for(8000)
                    await expect(page.locator("#stop")).to_be_visible()
                    await page.clock.run_for(2500)
                    diagnostic = {
                        "tiktok_unknown_timeout": (
                            "Status Like TikTok tidak terbaca atau bertentangan."
                        ),
                        "tiktok_context_timeout": (
                            "Tombol Like TikTok berada di area sekunder "
                            "atau konteks pemutarnya ambigu."
                        ),
                        "tiktok_post_conflict_timeout": (
                            "Ada tautan postingan TikTok yang bertentangan dengan target."
                        ),
                        "tiktok_no_local_linkage_timeout": (
                            "Kaitan tombol Like TikTok dengan pemutar "
                            "dan postingan target belum terverifikasi."
                        ),
                    }[event]
                    await expect(progress).to_have_text(diagnostic + " Gunakan bukti manual.")
                    await expect(page.locator("#fields")).to_contain_text(diagnostic)
                    await expect(page.locator("#stop")).to_be_hidden()
                    assert await page.evaluate("capturedUrls") == []
                    assert await page.evaluate("savedFrames") == 0
                    await expect(page.locator("#fields img")).to_have_count(0)
                    return

                if event == "tiktok_delayed_like":
                    await page.evaluate("window.likeStatus = 'hidden'")
                    await page.clock.run_for(12000)
                    await expect(status).to_contain_text("Menunggu tab target terlihat")
                    await page.evaluate("window.likeStatus = 'unknown'")
                    await page.clock.run_for(2000)
                    await expect(status).to_contain_text("Pemeriksaan dilanjutkan")
                    await expect(page.locator("#stop")).to_be_visible()
                    assert await page.evaluate("capturedUrls") == []

                await page.evaluate("window.likeStatus = 'positive'")
                await page.clock.run_for(1500)
                assert await page.evaluate("capturedUrls") == [
                    "https://www.tiktok.com/@akun.satu/video/123/"
                ]

            if event in {"tiktok_capture_failed", "tiktok_state_changed"}:
                diagnostic = (
                    "Brave gagal mengambil screenshot."
                    if event == "tiktok_capture_failed"
                    else "Ada lebih dari satu tombol Like TikTok yang terlihat. Gambar dibuang."
                )
                await expect(page.locator("#progress")).to_have_text(
                    diagnostic + " Gunakan bukti manual."
                )
                await expect(page.locator("#fields")).to_contain_text(diagnostic)
                assert await page.evaluate("savedFrames") == 0
                await expect(page.locator("#fields img")).to_have_count(0)
                return

            if resume:
                await expect(page.locator("#status")).to_contain_text(
                    "Menunggu tab target terlihat"
                )
                assert await page.evaluate("listenerCount()") == 2
                assert await page.evaluate("capturedUrls") == []
                await page.evaluate("resumeVisibility()")
                await page.clock.run_for(400)
                assert await page.evaluate("listenerCount()") == 0
                assert await page.evaluate("capturedWindows") == [1]

            saved = event != "target_window"
            if event.startswith("hidden"):
                await expect(page.locator("#status")).to_contain_text(
                    "Menunggu tab target terlihat"
                )
            await expect(page.locator("#progress")).to_contain_text(
                "Pengambilan selesai" if saved else "Gambar dibuang"
            )
            capture_count = 2 if event in {"hidden_at_capture", "grid"} else 1
            assert await page.evaluate("capturedWindows") == [1] * capture_count
            saved_count = 2 if event == "grid" else int(saved)
            assert await page.evaluate("savedFrames") == saved_count
            await expect(page.locator("#fields img")).to_have_count(saved_count)
            if event == "grid":
                assert await page.evaluate("capturedUrls") == [
                    "https://www.instagram.com/p/pinned/",
                    "https://www.instagram.com/p/second/",
                ]

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "outcome", ["complete", "stop", "timeout", "changed", "fallback", "mute_rejected"]
)
def test_panel_permission_popup_and_origin_queue(tmp_path: Path, outcome: str) -> None:
    async def scenario() -> None:
        base = "https://proofkit.test/"
        urls = [
            "https://www.instagram.com/akun.satu/",
            "https://www.tiktok.com/@akun.satu/",
            "https://www.instagram.com/p/explicit/",
        ]
        fields = [
            {"label": label, "text": label, "links": [url], "options": [], "kind": "upload"}
            for label, url in zip(("FOLLOW IG", "FOLLOW TIKTOK", "LIKE IG"), urls, strict=True)
        ]
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:

            async def serve_panel(route: Route) -> None:
                name = route.request.url.removeprefix(base).split("#")[0]
                if name in {
                    "panel.html",
                    "panel.css",
                    "panel.js",
                    "form.js",
                    "targets.js",
                    "permission.html",
                    "permission.js",
                }:
                    await route.fulfill(path=EXTENSION / name)
                else:
                    await route.abort()

            await browser.context.route("**/*", serve_panel)
            page = await browser.page(TabRole.FORM)
            snapshot = {"fields": fields, "url": FORM_URL, "title": "Fixture"}
            await page.add_init_script(f"window.snapshot = {json.dumps(snapshot)};")
            await page.add_init_script(f"window.outcome = {json.dumps(outcome)};")
            await page.add_init_script("""window.chrome ??= {};
                let socialUrl;
                let grantedOrigin;
                let onMessage;
                const approved = () => grantedOrigin === new URL(socialUrl).origin;
                const removals = new Set();
                window.permissionListeners = () => removals.size;
                window.actionState = { popup: '', title: 'Default', badge: '' };
                window.tabCalls = [];
                window.captures = [];
                window.socialActive = true;
                window.approveOrigin = () => { grantedOrigin = new URL(socialUrl).origin; };
                window.changeTarget = () => { socialUrl = new URL('/other/', socialUrl).href; };
                window.send = (request, fromPopup = true) => new Promise(resolve =>
                  onMessage(request, {
                    id: 'proofkit', url: chrome.runtime.getURL(
                      fromPopup ? actionState.popup : 'worker.js'),
                  }, resolve));
                chrome.runtime = {
                  id: 'proofkit',
                  getManifest: () => ({ version: 'test', action: { default_title: 'Default' } }),
                  getURL: name => location.origin + '/' + name,
                  onMessage: { addListener: listener => { onMessage = listener; } },
                };
                chrome.action = {
                  setPopup: async ({tabId, popup}) => {
                    if (tabId !== 3) throw new Error('Wrong tab for popup');
                    if (outcome === 'fallback' && popup) throw new Error('Unsupported');
                    actionState.popup = popup;
                  },
                  setTitle: async ({tabId, title}) => {
                    if (tabId !== 3) throw new Error('Wrong tab for title');
                    actionState.title = title;
                  },
                  setBadgeText: async ({tabId, text}) => {
                    if (tabId !== 3) throw new Error('Wrong tab for badge');
                    actionState.badge = text;
                  },
                };
                const events = { addListener() {}, removeListener() {} };
                chrome.tabs = {
                  getCurrent: async () => ({ id: 9, windowId: 1 }),
                  query: async () => [{ id: 2 }],
                  create: async ({url}) => {
                    tabCalls.push({ created: url, id: 3 });
                    return { id: 3 };
                  },
                  get: async id => ({ status: 'complete', active: socialActive, windowId: 1,
                    url: id === 3 && approved() ? socialUrl : undefined }),
                  update: async (id, change) => {
                    tabCalls.push({ id, ...change });
                    if (id !== 3 || change.active) throw new Error('Unexpected tab activation');
                    if ('muted' in change) {
                      if (outcome === 'mute_rejected') throw new Error('Mute rejected');
                      if (outcome === 'complete') {
                        await new Promise(resolve => { window.finishMute = resolve; });
                      }
                      return;
                    }
                    socialUrl = change.url;
                  },
                  onActivated: events,
                  onUpdated: events,
                  onRemoved: {
                    addListener: listener => removals.add(listener),
                    removeListener: listener => removals.delete(listener),
                  },
                  captureVisibleTab: async () => {
                    captures.push(socialUrl);
                    return 'data:image/png;base64,';
                  },
                };
                chrome.scripting = { executeScript: async ({ target, func, args }) => {
                  if (target.tabId === 1) return [{ result: snapshot }];
                  if (target.tabId !== 3) return [{ result: true }];
                  if (!approved()) throw new Error('No activeTab access');
                  if (args[3]) {
                    return [{ result: args[0].url === socialUrl ? socialUrl : 'changed' }];
                  }
                  return [{ result: 'positive' }];
                } };""")
            if outcome == "timeout":
                await page.clock.install(time=0)
            await page.goto(base + "panel.html#1")
            await expect(page.locator("#queue-order li")).to_have_text(
                ["www.instagram.com · 2 bukti", "www.tiktok.com · 1 bukti"]
            )
            await page.locator("#start").click()
            initial_calls = [{"created": "about:blank", "id": 3}, {"id": 3, "muted": True}]
            if outcome == "mute_rejected":
                await expect(page.locator("#progress")).to_contain_text(
                    "Tab sosial gagal dibisukan. Tutup tab kosong lalu coba lagi"
                )
                await expect(page.locator("#start")).to_be_enabled()
                assert await page.evaluate("tabCalls") == initial_calls
                assert await page.evaluate("captures") == []
                assert await page.evaluate("actionState.badge") == ""
                return
            if outcome == "complete":
                await page.wait_for_function("typeof finishMute === 'function'")
                assert await page.evaluate("tabCalls") == initial_calls
                await page.evaluate("finishMute()")
            await page.wait_for_function("actionState.badge === 'Izin'")
            assert await page.evaluate("tabCalls") == [*initial_calls, {"id": 3, "url": urls[0]}]
            assert await page.evaluate("captures") == []

            if outcome == "fallback":
                await expect(page.locator("#status")).to_contain_text("Popup tidak tersedia")
                await page.evaluate("approveOrigin()")
                assert await page.evaluate("send({ activate: 3 }, false)")
                await page.wait_for_function(
                    "captures.length === 2 && actionState.badge === 'Izin'"
                )
                await page.locator("#stop").click()
            else:
                popup_path = await page.evaluate("actionState.popup")
                assert popup_path.startswith("permission.html#")
                token = popup_path.split("#")[1]
                request = {"permissionToken": token, "tabId": 3}
                if outcome == "stop":
                    await page.locator("#stop").click()
                elif outcome == "timeout":
                    await page.clock.fast_forward(60001)
                elif outcome == "changed":
                    await page.evaluate("changeTarget(); approveOrigin()")
                    assert not await page.evaluate("request => send(request)", request)
                else:
                    assert not await page.evaluate("request => send(request)", request)
                    await page.evaluate("approveOrigin(); window.socialActive = false")
                    assert not await page.evaluate("request => send(request)", request)
                    await page.evaluate("window.socialActive = true")
                    assert not await page.evaluate("request => send(request, false)", request)
                    assert not await page.evaluate(
                        "request => send({...request, tabId: 2})", request
                    )
                    assert not await page.evaluate(
                        "request => send({...request, permissionToken: 'stale'})", request
                    )
                    assert await page.evaluate("captures") == []

                    popup = await browser.context.new_page()
                    await popup.expose_function(
                        "forwardPermission",
                        lambda request: page.evaluate("request => send(request)", request),
                    )
                    await popup.add_init_script("""window.chrome ??= {};
                        chrome.tabs = { query: async () => [{ id: 3 }] };
                        chrome.runtime = { sendMessage: forwardPermission };
                        window.close = () => { window.closeRequested = true; };
                    """)
                    await popup.goto(base + popup_path)
                    await popup.get_by_role("button", name="Lanjutkan").click()
                    await popup.wait_for_function("window.closeRequested", timeout=3000)
                    await popup.close()
                    await page.wait_for_function(
                        "actionState.popup && actionState.popup !== " + json.dumps(popup_path)
                    )
                    assert await page.evaluate("captures") == [urls[0], urls[2]]
                    assert not await page.evaluate("request => send(request)", request)
                    assert await page.evaluate("""() => {
                        approveOrigin();
                        return send({ permissionToken: actionState.popup.split('#')[1], tabId: 3 });
                    }""")

            await expect(page.locator("#progress")).to_contain_text(
                {
                    "complete": "Pengambilan selesai",
                    "stop": "Proses dihentikan",
                    "timeout": "Izin belum diterima dalam 60 detik",
                    "changed": "Alamat tab berbeda",
                    "fallback": "Proses dihentikan",
                }[outcome]
            )
            assert await page.evaluate("actionState") == {
                "popup": "",
                "title": "Default",
                "badge": "",
            }
            assert await page.evaluate("permissionListeners()") == 0
            if outcome == "complete":
                assert await page.evaluate("tabCalls") == [
                    *initial_calls,
                    *({"id": 3, "url": url} for url in (urls[0], urls[2], urls[1])),
                ]
                assert await page.evaluate("captures") == [urls[0], urls[2], urls[1]]
                for index, url in enumerate(urls):
                    await expect(
                        page.locator("#fields article").nth(index).locator("img")
                    ).to_have_attribute("alt", url)
            elif outcome != "fallback":
                assert await page.evaluate("captures") == []

    asyncio.run(scenario())


@pytest.mark.parametrize("stop", [False, True])
def test_panel_storage_overlaps_navigation_and_drains(tmp_path: Path, stop: bool) -> None:
    async def scenario() -> None:
        base = "https://proofkit.test/"
        urls = ["https://www.instagram.com/akun.satu/", "https://www.instagram.com/p/post2/"]
        fields = [
            {"label": label, "text": label, "links": [url], "options": [], "kind": "upload"}
            for label, url in zip(("FOLLOW IG @akun.satu", "LIKE 1 POSTINGAN"), urls, strict=True)
        ]
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:

            async def serve_panel(route: Route) -> None:
                name = route.request.url.removeprefix(base)
                if name in {"panel.html", "panel.css", "panel.js", "form.js", "targets.js"}:
                    await route.fulfill(path=EXTENSION / name)
                else:
                    await route.abort()

            await browser.context.route("**/*", serve_panel)
            page = await browser.page(TabRole.FORM)
            snapshot = {"fields": fields, "url": FORM_URL, "title": "Fixture"}
            await page.add_init_script(f"window.snapshot = {json.dumps(snapshot)};")
            await page.add_init_script("""window.chrome ??= {};
                let socialUrl;
                window.navigation = [];
                window.captures = [];
                window.saves = [];
                window.settle = [];
                chrome.runtime = {
                  getManifest: () => ({ version: 'test' }), onMessage: { addListener() {} },
                };
                const events = { addListener() {}, removeListener() {} };
                chrome.tabs = {
                  getCurrent: async () => ({ id: 9, windowId: 1 }),
                  query: async () => [{ id: 2 }],
                  create: async () => ({ id: 3 }),
                  get: async id => ({ status: 'complete', active: true, windowId: 1,
                    url: id === 3 ? socialUrl : undefined }),
                  update: async (id, change) => {
                    if (id !== 3 || !change.url) return;
                    socialUrl = change.url;
                    navigation.push(socialUrl);
                  },
                  onActivated: events,
                  onUpdated: events,
                  captureVisibleTab: async () => {
                    captures.push(socialUrl);
                    return 'data:image/png;base64,' + btoa(socialUrl);
                  },
                };
                chrome.scripting = { executeScript: async ({ target, func, args }) => {
                  if (target.tabId === 1) {
                    if (!args.length) return [{ result: snapshot }];
                    window.formEntries = args[0].entries;
                    return [{ result: [] }];
                  }
                  if (target.tabId === 3) return [{ result: 'positive' }];
                  if (func.name !== 'storeFrame') return [{ result: true }];
                  saves.push(args);
                  return new Promise((resolve, reject) => settle.push(
                    saved => saved ? resolve([{ result: true }]) : reject(new Error('VM offline'))
                  ));
                } };""")
            await page.goto(base + "panel.html#1")
            await expect(page.locator("#title")).to_have_text("Fixture")
            await page.get_by_role("combobox", name="Jenis tugas").nth(1).select_option("like")
            await page.locator("#target-1").fill(urls[1])
            start = page.locator("#start")
            progress = page.locator("#progress")
            fill = page.locator("#fill")
            rows = page.locator("#fields article")
            await start.click()

            await page.wait_for_function("navigation.length === 2")
            assert await page.evaluate("navigation") == urls
            assert await page.evaluate("captures") == urls[:1]
            assert await page.evaluate("saves.length") == 1
            await expect(rows.nth(0)).to_contain_text("Menyimpan ke VM")
            await page.evaluate("settle[0](false)")

            await expect(rows.nth(0)).to_contain_text("Penyimpanan VM gagal")
            await expect(rows.nth(1)).to_contain_text("Menyimpan ke VM")
            assert await page.evaluate("captures") == urls
            if stop:
                await page.locator("#stop").click()
            await expect(start).to_be_disabled()
            await expect(page.locator("#dummy")).to_be_disabled()
            await expect(fill).to_be_disabled()
            await expect(progress).to_contain_text("Menunggu hasil penyimpanan VM")
            await page.evaluate("settle[1](true)")

            await expect(rows.nth(1)).to_contain_text("Tersimpan di VM")
            await expect(progress).to_contain_text(
                "Proses dihentikan" if stop else "Pengambilan selesai"
            )
            if stop:
                await start.click()
                await expect(progress).to_contain_text("Pengambilan selesai")

            saves = await page.evaluate("saves")
            assert len(saves) == 2
            for index, (data, platform, group) in enumerate(saves):
                assert platform == "instagram"
                assert group.endswith(("_follow_0_1", "_like_1_1")[index])
                link = rows.nth(index).get_by_role("link")
                await expect(link).to_have_attribute("download", group + ".png")
                await expect(link).to_have_attribute("href", data)
                await expect(rows.nth(index).locator("img")).to_have_attribute("src", data)
            assert saves[0][0] != saves[1][0]

            await page.locator("#dummy").check()
            await fill.click()
            assert await page.evaluate("formEntries") == [
                {"index": i, "files": [{"name": group + ".png", "data": data, "url": urls[i]}]}
                for i, (data, _, group) in enumerate(saves)
            ]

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


def test_tiktok_like_controls_and_diagnostics(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        positive = "<button data-e2e=like-icon aria-pressed=true>Heart</button>"
        html = render("social/tiktok_video.html", like="", overlay="")
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: html})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")
            await page.evaluate("() => { window.clicks = 0; document.onclick = () => clicks++; }")
            cases = [
                (positive, "positive"),
                (
                    "<button aria-pressed=true aria-label=Like>"
                    "<span data-e2e=like-icon>Heart</span>"
                    "<span data-e2e=like-icon>♥</span></button>",
                    "positive",
                ),
                (
                    "<div role=button data-e2e=like-icon aria-pressed=false>Heart</div>",
                    "negative",
                ),
                (
                    '<div role=button aria-label="Unlike"><span data-e2e=like-icon>♥</span></div>',
                    "positive",
                ),
                ('<button data-e2e=like-icon aria-label="Batal menyukai">♥</button>', "positive"),
                ('<button data-e2e=like-icon aria-label="Sukai">♥</button>', "negative"),
                ('<button data-e2e=like-icon aria-label="Like">♥</button>', "negative"),
                ("<button aria-label=Unlike>Heart</button>", "like-not-found"),
                ("<span data-e2e=like-icon aria-label=Unlike>♥</span>", "like-not-found"),
                (positive.replace("<button", "<button hidden"), "like-not-visible"),
                (positive.replace("<button", "<button aria-hidden=true"), "like-inaccessible"),
                ("<section inert>" + positive + "</section>", "like-inaccessible"),
                (
                    positive + '<div style="position:fixed;inset:0"></div>',
                    "like-hit-blocked",
                ),
                (positive * 2, "like-multiple"),
                (positive + "<button data-e2e=like-icon>♥</button>", "like-multiple"),
                (positive + positive.replace("<button", "<button hidden"), "positive"),
                ("<button data-e2e=like-icon>❤️ 10</button>", "like-state-unknown"),
                (
                    "<button data-e2e=like-icon aria-pressed=mixed aria-label=Unlike>♥</button>",
                    "like-state-unknown",
                ),
                (
                    positive.replace("=true", "=false aria-label=Unlike"),
                    "like-state-unknown",
                ),
                (
                    '<button data-e2e=like-icon aria-label="Unlike 10">♥</button>',
                    "like-state-unknown",
                ),
                (
                    "<button data-e2e=like-icon aria-labelledby=action aria-label=Unlike>♥</button>"
                    "<span id=action>Like</span>",
                    "like-state-unknown",
                ),
                ("<section aria-label=Comments>" + positive + "</section>", "like-context"),
                (
                    "<section aria-labelledby=zone><h2 id=zone>Replies</h2>"
                    + positive
                    + "</section>",
                    "like-context",
                ),
                ("<aside>" + positive + "</aside>", "like-context"),
                (
                    '<article><a href="/@other/video/456">Video</a>' + positive + "</article>",
                    "like-post-conflict",
                ),
                (positive + "<input type=password>", "challenge"),
                (positive + "<dialog open>Dialog</dialog>", "blocked"),
            ]
            for markup, expected in cases:
                await page.locator("main").evaluate("(node, html) => node.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", task) == expected, markup

            legacy = "<button aria-pressed=true><span data-e2e=like-icon>♥</span></button>"
            for markup, expected in [
                (legacy, "positive"),
                (legacy.replace("pressed=true", "pressed=false"), "negative"),
                (
                    legacy.replace("pressed=true", "pressed=false aria-label=Unlike"),
                    "like-state-unknown",
                ),
                ("<aside>" + legacy + "</aside>", "like-context"),
                (legacy * 2, "like-multiple"),
                (positive, "like-no-local-linkage"),
            ]:
                await page.evaluate("html => document.body.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", task) == expected, markup

            await page.evaluate("html => document.body.innerHTML = html", legacy)
            await page.evaluate("history.replaceState({}, '', '/@contoh.akun/video/456')")
            assert await page.evaluate("task => adapter(task, false)", task) == "changed"
            assert await page.evaluate("[window.clicks, scrollY]") == [0, 0]

    asyncio.run(scenario())


def test_tiktok_like_hit_tests_the_clipped_heart_area(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        heart = (
            '<svg width="24" height="24" style="position:absolute;left:8px;top:8px;'
            'pointer-events:none" aria-hidden="true"><path '
            'd="M12 21L3 12C-3 4 7 -1 12 6C17 -1 27 4 21 12Z"/></svg>'
        )
        count = '<span style="position:absolute;right:8px;top:12px">10</span>'
        button = (
            '<button aria-pressed="true" style="position:absolute;top:0;left:0;'
            'width:160px;height:40px" {marker}>{content}</button>'
        )
        marker = 'data-e2e="like-icon"'
        marked_heart = heart.replace("<svg ", f"<svg {marker} ")
        center_cover = (
            '<div style="position:absolute;top:0;left:65px;width:30px;height:40px;'
            'background:black"></div>'
        )
        heart_cover = (
            '<div style="position:absolute;top:0;left:0;width:36px;height:40px;'
            'background:black"></div>'
        )
        clipped = '<div style="position:relative;overflow:hidden;width:12px;height:40px">'
        cases = [
            (button.format(marker="", content=marked_heart + count) + center_cover, "positive"),
            (button.format(marker=marker, content=heart + count) + center_cover, "positive"),
            (button.format(marker=marker, content=heart + count) + heart_cover, "like-hit-blocked"),
            (
                button.format(marker="", content=marked_heart + count) + heart_cover,
                "like-hit-blocked",
            ),
            (
                button.format(marker=marker, content=heart + heart_cover + count),
                "like-hit-blocked",
            ),
            (
                button.format(
                    marker=marker,
                    content=heart.replace("pointer-events:none", "visibility:hidden") + count,
                ),
                "like-not-visible",
            ),
            (
                clipped + button.format(marker="", content=marked_heart + count) + "</div>",
                "positive",
            ),
            (
                clipped.replace("width:12px", "width:6px")
                + button.format(marker=marker, content=heart + count)
                + "</div>",
                "like-not-visible",
            ),
            (clipped + button.format(marker=marker, content="♥") + "</div>", "positive"),
            (
                button.format(marker=marker, content=heart + count).replace("top:0", "top:-50px"),
                "like-not-visible",
            ),
        ]
        html = render("social/tiktok_video.html", like="", overlay="")
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: html})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")
            for markup, expected in cases:
                await page.locator("main").evaluate("(node, html) => node.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", task) == expected, markup

    asyncio.run(scenario())


def test_tiktok_like_attributes_the_main_video_separately_from_sidebar(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        button = "<button aria-pressed=true><span data-e2e=like-icon>♥</span></button>"
        target = '<a href="/@contoh.akun/video/123">Postingan ini</a>'
        author = '<a href="/@contoh.akun">Penulis</a>'
        other = '<a href="/@other/video/456">Video lain</a>'
        video = '<video width="200" height="150"></video>'
        html = render("social/tiktok_video.html", like="", overlay="")

        def player(identity: str, action: str, media: str = video) -> str:
            return f'<div class="player">{media}<div>{action}{identity}</div></div>'

        def layout(primary: str, sidebar: str) -> str:
            return f'<section style="display:flex">{primary}{sidebar}</section>'

        sidebar = (
            '<section aria-labelledby="recommendations"><h2 id="recommendations">'
            f'You may like</h2>{other}</section><aside aria-label="Comments">{other}</aside>'
        )
        tabs = (
            '<div role="tablist"><button role="tab">Comments</button>'
            '<button role="tab">You may like</button></div>'
        )

        def tabbed_sidebar(tablist: str, content: str) -> str:
            return f'<div>{tablist}<div role="tabpanel">{content}</div></div>'

        cases = [
            (
                "sibling tabbed sidebar",
                layout(player(target, button), tabbed_sidebar(tabs, other)),
                "positive",
            ),
            (
                "liked item in tabbed sidebar",
                layout(player(target, ""), tabbed_sidebar(tabs, other + button)),
                "like-context",
            ),
            (
                "inexact tab label",
                layout(
                    player(target, button),
                    tabbed_sidebar(tabs.replace("You may like", "You may like these"), other),
                ),
                "like-post-conflict",
            ),
            (
                "hidden tab label",
                layout(
                    player(target, button),
                    tabbed_sidebar(tabs.replace('role="tab">You', 'role="tab" hidden>You'), other),
                ),
                "like-post-conflict",
            ),
            (
                "tabs nested away from the panel boundary",
                layout(player(target, button), tabbed_sidebar(f"<div>{tabs}</div>", other)),
                "like-post-conflict",
            ),
            (
                "tabs inside shared player",
                layout(player(target, button + tabbed_sidebar(tabs, other)), ""),
                "like-post-conflict",
            ),
            ("main with sidebar", layout(player(target, button), sidebar), "positive"),
            (
                "sidebar with direct heading",
                layout(player(target, button), f"<section><h2>You may like</h2>{other}</section>"),
                "positive",
            ),
            (
                "conflict inside player under a secondary label",
                layout(player(target + f'<aside aria-label="Related">{other}</aside>', button), ""),
                "like-post-conflict",
            ),
            (
                "single player in feed",
                '<div role="feed">'
                + layout(player(author, button.replace("=true", "=false")), sidebar)
                + "</div>",
                "negative",
            ),
            (
                "liked sidebar",
                layout(player(target, ""), sidebar + f"<aside>{button}</aside>"),
                "like-context",
            ),
            (
                "wrong local post",
                layout(player(target + other, button), sidebar),
                "like-post-conflict",
            ),
            (
                "mixed players",
                layout(player(target, button), player(other, "")),
                "like-context",
            ),
            (
                "liked standalone recommendation",
                layout(player(target, ""), player(other, button)),
                "like-context",
            ),
            (
                "unlabelled sibling",
                layout(player(target, button), f"<section>{other}</section>"),
                "like-post-conflict",
            ),
            ("no local identity", layout(player("", button), sidebar), "like-no-local-linkage"),
            (
                "hidden media",
                layout(player(target, button, "<video hidden></video>"), sidebar),
                "like-no-local-linkage",
            ),
            (
                "control in separate entry",
                layout(f"<div>{video}{target}<article>{button}</article></div>", sidebar),
                "like-context",
            ),
            (
                "identity in a separate entry",
                layout(player(f"<article>{target}</article>", button), sidebar),
                "like-no-local-linkage",
            ),
            (
                "video in a separate feed",
                layout(player(target, button, f'<div role="feed">{video}</div>'), sidebar),
                "like-context",
            ),
            (
                "foreign identity",
                layout(
                    player(target.replace('href="/', 'href="https://other.test/'), button), sidebar
                ),
                "like-no-local-linkage",
            ),
            (
                "two visible candidates",
                layout(player(target, button), f'<aside aria-label="Comments">{button}</aside>'),
                "like-multiple",
            ),
        ]
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: html})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")
            for label, markup, expected in cases:
                await page.locator("main").evaluate("(node, html) => node.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", task) == expected, label

            photo_url = TT_PROFILE + "/photo/123"
            await serve(browser.context, {photo_url: html})
            await browser.goto(TabRole.SOCIAL, photo_url)
            await load_adapter(page, "targets.js", "inspectSocial")
            photo_task = {**task, "url": photo_url}
            for markup, expected in [
                (button, "positive"),
                (layout(player(target, button), sidebar), "like-post-conflict"),
                (
                    layout(player(target.replace("/video/", "/photo/"), button), sidebar),
                    "like-no-local-linkage",
                ),
            ]:
                await page.locator("main").evaluate("(node, html) => node.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", photo_task) == expected

    asyncio.run(scenario())


def test_tiktok_grid_keeps_visible_posts_from_selected_profile(tmp_path: Path) -> None:
    async def scenario() -> None:
        html = """
        <main><h1>contoh.akun</h1>
          <p><a href="/@other/video/1">Post lain</a></p>
          <p><a href="/@contoh.akun/video/2" hidden>Post tersembunyi</a></p>
          <p><a href="/@contoh.akun/video/3?tab=1">Pertama</a></p>
          <p><a href="/@contoh.akun/video/3?tab=2">Duplikat</a></p>
          <p><a href="/@contoh.akun/photo/4">Kedua</a></p>
          <p><a href="/@contoh.akun/video/5">Ketiga</a></p>
        </main>
        """
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {TT_PROFILE: html})
            page = await browser.goto(TabRole.SOCIAL, TT_PROFILE)
            await load_adapter(page, "targets.js", "inspectSocial")
            task = {"platform": "tiktok", "type": "follow", "url": TT_PROFILE}
            links = await page.evaluate("task => adapter(task, true, 2)", task)
            assert links == [f"{TT_PROFILE}/video/3", f"{TT_PROFILE}/photo/4"]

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
            assert f"maksimal {like_count} file" in results[1]["status"]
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


@pytest.mark.parametrize("like_count", [5, 10])
def test_picker_continues_after_inline_attachments_and_logs_each_column(
    tmp_path: Path, like_count: int
) -> None:
    async def scenario() -> None:
        picker_url = "https://docs.google.com/picker?dummy=1"
        picker = """
        <input type=file multiple accept="image/*" onchange="
          const names = Array.from(this.files, file => file.name);
          const form = parent;
          const chips = form.current;
          const dialog = frameElement.parentElement;
          const add = (batch) => {
            for (const name of batch) {
              const chip = form.document.createElement('span');
              chip.textContent = name;
              chips.append(chip);
            }
          };
          if (names.length === 10) {
            add(names.slice(0, 2));
            form.setTimeout(() => add(names.slice(2, 6)), 20000);
            form.setTimeout(() => { add(names.slice(6)); dialog.remove(); }, 40000);
          } else {
            add(names);
            dialog.remove();
          }
          ">
        """
        html = """
        <div role=list>
          <div role=listitem><h2 role=heading>Like</h2>
            Upload up to LIKE_COUNT supported files: image. Max 10 MB per file.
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
        html = html.replace("LIKE_COUNT", str(like_count))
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
            files = [{"name": f"dummy_{i}.png", "data": image} for i in range(like_count + 1)]
            plan["entries"] = [
                {"index": 0, "files": files[:like_count]},
                {"index": 1, "files": files[like_count:]},
            ]
            plan["trace"] = "dummy-trace"
            if like_count == 10:
                await page.clock.install()
                pending = asyncio.create_task(page.evaluate("plan => adapter(plan)", plan))
                await expect(page.locator(".chips").first.locator("span")).to_have_count(2)
                await page.clock.run_for(42000)
                results = await asyncio.wait_for(pending, timeout=5)
            else:
                results = await page.evaluate("plan => adapter(plan)", plan)
            assert len(results) == 2 and all("Nama lampiran" in r["status"] for r in results)
            assert await page.locator(".chips").first.inner_text() == "".join(
                file["name"] for file in files[:like_count]
            )
            messages = await page.evaluate("messages")
            confirmed = [
                (msg["index"], msg["text"]) for msg in messages if "terkonfirmasi" in msg["text"]
            ]
            assert confirmed == [
                (0, f"{like_count}/{like_count} nama lampiran terkonfirmasi."),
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
