"""Exercise the isolated extension adapters against local, intercepted documents."""

import asyncio
import json
from pathlib import Path
from shutil import copytree

import pytest
from playwright.async_api import Error, Page, Route, async_playwright, expect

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
        "tiktok_retry_recovers",
        "tiktok_retry_stop",
        "tiktok_retry_close",
        "tiktok_retry_changed",
        "tiktok_retry_same_post",
        "tiktok_retry_loading",
        "tiktok_same_post_before_capture",
        "tiktok_same_post_after_capture",
        "tiktok_other_video_before_capture",
        "tiktok_other_author_after_capture",
        "tiktok_other_origin_after_capture",
        "tiktok_reload_after_capture",
        "tiktok_reload_recovers",
        "tiktok_reload_timeout",
        "tiktok_reload_stalled_read",
        "tiktok_reload_again",
        "tiktok_reload_wrong_url",
        "tiktok_reload_pending_out_and_back",
        "tiktok_reload_switch",
        "tiktok_reload_removed",
        "tiktok_reload_stop",
        "tiktok_reload_permission",
        "tiktok_reload_challenge",
        "tiktok_reload_challenge_during_inspection",
        "tiktok_reload_failed_capture",
        "tiktok_new_document_after_capture",
        "tiktok_closed_after_capture",
        "tiktok_missing_id_stable_marker",
        "tiktok_missing_id_changed_marker",
        "tiktok_missing_id_lost_marker",
        "tiktok_missing_id_and_marker",
        "tiktok_id_lost_after_capture",
        "tiktok_id_changed_stable_marker",
        "tiktok_open_wrong_url",
        "tiktok_inspector_wrong_url",
        "tiktok_switched_after_capture",
        "tiktok_retry_removed",
        "tiktok_retry_no_permission",
        "tiktok_retry_before_capture",
        "tiktok_retry_after_capture",
        "tiktok_capture_failed_with_outside_hit",
        "tiktok_context_timeout",
        "tiktok_post_conflict_player_timeout",
        "tiktok_post_conflict_metadata_timeout",
        "tiktok_post_conflict_outside_timeout",
        "tiktok_author_conflict_timeout",
        "tiktok_mixed_author_timeout",
        "tiktok_link_ancestor_conflict_timeout",
        "tiktok_no_main_timeout",
        "tiktok_no_primary_video_timeout",
        "tiktok_no_post_container_timeout",
        "tiktok_no_local_anchor_timeout",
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
                const updates = new Set();
                const removals = new Set();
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
                let socialStatus = 'complete';
                let pendingUrl;
                window.startReload = () => {
                  socialStatus = 'loading';
                  changeTarget(socialUrl, { status: 'loading' });
                };
                window.completeReload = () => {
                  documentId = 'reloaded-document';
                  marker = 'reloaded-marker';
                  socialStatus = 'complete';
                  changeTarget(socialUrl, { status: 'complete' });
                };
                window.pendingTarget = url => {
                  pendingUrl = url;
                  for (const listener of updates) listener(3, {}, {
                    url: socialUrl, pendingUrl, status: socialStatus, active: true, windowId: 1,
                  });
                };
                window.switchTarget = () => {
                  for (const tabId of [7, 3]) {
                    for (const listener of activations) listener({ tabId, windowId: 1 });
                  }
                };
                window.inspectedDocuments = [];
                window.observations = 0;
                window.tabReads = 0;
                window.focuses = 0;
                window.navigations = [];
                window.dropPermission = false;
                let documentId = windowEvent.startsWith('tiktok_missing_id_')
                  ? undefined : 'social-document';
                let marker = windowEvent === 'tiktok_missing_id_and_marker'
                  ? null : 'isolated-marker';
                let positiveChecks = 0;
                window.changeTarget = (url, fields) => {
                  socialUrl = url;
                  if (fields) for (const listener of updates) listener(3, fields);
                };
                window.removeTarget = () => {
                  for (const listener of removals) listener(3);
                };
                window.retryListeners = () => updates.size + removals.size;
                const label = windowEvent === 'tiktok_retry_recovers' ? 'LIKE 3 VIDEO TIKTOK' :
                   windowEvent.startsWith('tiktok_') ? 'LIKE TIKTOK' :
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
                  get: async id => {
                    tabReads++;
                    if (id === 3 && window.stallTabRead) return new Promise(() => {});
                    return { status: id === 3 ? socialStatus : 'complete',
                      active: true, windowId: 1,
                      url: id === 3 && !dropPermission ? socialUrl : undefined,
                      pendingUrl: id === 3 ? pendingUrl : undefined };
                  },
                  create: async () => ({ id: 3 }),
                  update: async (id, change) => {
                    if (id === 3 && change.url) {
                      socialUrl = change.url;
                      navigations.push(socialUrl);
                      if (windowEvent === 'tiktok_open_wrong_url') {
                        socialUrl = socialUrl.replace('/123/', '/456/');
                      }
                    }
                    if (id === 3 && change.active) window.focuses++;
                  },
                  onActivated: {
                    addListener: listener => activations.add(listener),
                    removeListener: listener => activations.delete(listener),
                  },
                  onUpdated: {
                    addListener: listener => updates.add(listener),
                    removeListener: listener => updates.delete(listener),
                  },
                  onRemoved: {
                    addListener: listener => removals.add(listener),
                    removeListener: listener => removals.delete(listener),
                  },
                  captureVisibleTab: async windowId => {
                    capturedWindows.push(windowId);
                    capturedUrls.push(socialUrl);
                    // The user opens another tab, then returns before the post-capture check.
                    if (['target_window', 'other_window', 'tiktok_switched_after_capture']
                        .includes(windowEvent)) {
                      for (const listener of activations) {
                        listener({ windowId: windowEvent === 'other_window' ? 2 : 1, tabId: 7 });
                      }
                    }
                    if (['tiktok_retry_after_capture', 'tiktok_capture_failed_with_outside_hit']
                        .includes(windowEvent) && capturedUrls.length === 1) {
                      window.likeStatus = 'like-hit-outside-media';
                    }
                    if (windowEvent.startsWith('tiktok_capture_failed')) {
                      throw new Error('API detail: https://example.test/private-value');
                    }
                    if (windowEvent === 'tiktok_same_post_after_capture') {
                      changeTarget(socialUrl.slice(0, -1) + '?ref=fixture#after',
                        { url: socialUrl.slice(0, -1) + '?ref=fixture#after' });
                    }
                    if (windowEvent === 'tiktok_other_author_after_capture') {
                      changeTarget(socialUrl.replace('akun.satu', 'akun.dua'),
                        { url: socialUrl.replace('akun.satu', 'akun.dua') });
                    }
                    if (windowEvent === 'tiktok_other_origin_after_capture') {
                      changeTarget(socialUrl.replace('www.tiktok', 'tiktok'));
                    }
                    if (['tiktok_reload_after_capture', 'tiktok_reload_failed_capture']
                        .includes(windowEvent)) startReload();
                    if (windowEvent === 'tiktok_reload_failed_capture') throw new Error('fixture');
                    if (['tiktok_new_document_after_capture', 'tiktok_id_changed_stable_marker']
                        .includes(windowEvent)) {
                      documentId = 'new-document';
                      if (windowEvent === 'tiktok_new_document_after_capture') {
                        marker = 'new-marker';
                      }
                    }
                    if (windowEvent === 'tiktok_missing_id_changed_marker') marker = 'new-marker';
                    if (windowEvent === 'tiktok_missing_id_lost_marker') marker = null;
                    if (windowEvent === 'tiktok_id_lost_after_capture') documentId = undefined;
                    if (windowEvent === 'tiktok_closed_after_capture') removeTarget();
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
                    if (windowEvent.startsWith('tiktok_')) {
                      if (window.likeStatus === 'positive') positiveChecks++;
                      if (positiveChecks === 2 &&
                          windowEvent === 'tiktok_same_post_before_capture') {
                        const next = socialUrl + '?ref=fixture#before';
                        changeTarget(next, { url: next });
                      }
                      if (positiveChecks === 2 &&
                          windowEvent === 'tiktok_other_video_before_capture') {
                        const next = socialUrl.replace('/123/', '/456/');
                        changeTarget(next, { url: next });
                      }
                      inspectedDocuments.push([documentId, window.likeStatus]);
                      if (windowEvent === 'tiktok_reload_challenge_during_inspection') {
                        startReload();
                      }
                      let observation = window.likeStatus;
                      if (windowEvent === 'tiktok_retry_recovers' && !socialUrl.includes('/123/')) {
                        observation = 'positive';
                      }
                      if (windowEvent === 'tiktok_retry_before_capture' && observations === 2) {
                        observation = 'like-hit-outside-media';
                      }
                      if (windowEvent === 'tiktok_inspector_wrong_url') observation = 'changed';
                      if (args[7] !== true) throw new Error('Missing document marker option');
                      return [{ result: { observation, marker }, documentId }];
                    }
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
                url = "https://www.tiktok.com/@akun.satu/video/123/"
                urls = [url.replace("/123/", "/111/"), url, url.replace("/123/", "/222/")]
                await page.locator("#target-0").fill(
                    "\n".join(urls) if event == "tiktok_retry_recovers" else url
                )
                await page.evaluate(
                    "status => { window.likeStatus = status; }",
                    {
                        "tiktok_negative_then_manual_like": "negative",
                        "tiktok_reload_challenge_during_inspection": "challenge",
                        "tiktok_retry_recovers": "like-hit-outside-media",
                        "tiktok_retry_before_capture": "positive",
                        "tiktok_retry_after_capture": "positive",
                        "tiktok_unknown_timeout": "like-state-unknown",
                        "tiktok_context_timeout": "like-context",
                        "tiktok_post_conflict_player_timeout": "like-post-conflict-player",
                        "tiktok_post_conflict_metadata_timeout": "like-post-conflict-metadata",
                        "tiktok_post_conflict_outside_timeout": {
                            "status": "like-post-conflict-outside",
                            "diagnostic": {
                                "branch": "no-eligible-anchor",
                                "primaryVisible": True,
                                "nativeToggle": "fixture-account",
                                "url": url,
                                "localVideos": "one",
                                "localIdentityMatch": True,
                                "wrapperExpectedSiblings": False,
                                "spacedWrapper": True,
                                "spacedMetadataBranch": False,
                                "branchHasPointerTransparentVideo": True,
                                "browserVisibilitySupported": True,
                                "browserVisibility": "unverified",
                            },
                        },
                        "tiktok_author_conflict_timeout": "like-author-conflict",
                        "tiktok_mixed_author_timeout": "like-author-conflict-with-target",
                        "tiktok_link_ancestor_conflict_timeout": "like-link-ancestor-conflict",
                        "tiktok_no_main_timeout": "like-no-main",
                        "tiktok_no_primary_video_timeout": "like-no-primary-video",
                        "tiktok_no_post_container_timeout": "like-no-post-container",
                        "tiktok_no_local_anchor_timeout": "like-no-local-anchor",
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
                if event != "tiktok_open_wrong_url":
                    await expect(status).to_contain_text("Memeriksa tab target")
                recheck = page.get_by_role("button", name="Periksa lagi")
                if event.startswith("tiktok_reload_") and event not in {
                    "tiktok_reload_after_capture",
                    "tiktok_reload_failed_capture",
                }:
                    if event == "tiktok_reload_challenge_during_inspection":
                        await expect(progress).to_contain_text("Login atau verifikasi terdeteksi")
                        assert await page.evaluate("[capturedUrls, savedFrames, observations]") == [
                            [],
                            0,
                            1,
                        ]
                        return
                    await page.evaluate("window.likeStatus = 'positive'")
                    await page.clock.run_for(260)
                    assert (await page.evaluate("inspectedDocuments"))[-1:] == [
                        ["social-document", "positive"]
                    ]
                    await page.evaluate("startReload()")
                    await page.clock.run_for(600)
                    await expect(progress).to_contain_text("Tab TikTok memuat ulang")
                    before = await page.evaluate("observations")
                    await page.clock.run_for(900)
                    assert await page.evaluate("[capturedUrls, savedFrames, observations]") == [
                        [],
                        0,
                        before,
                    ]
                    wrong = url.replace("/123/", "/456/")
                    if event == "tiktok_reload_wrong_url":
                        await page.evaluate("url => changeTarget(url, {url})", wrong)
                    elif event == "tiktok_reload_pending_out_and_back":
                        await page.evaluate(
                            "url => { pendingTarget(url); pendingTarget(); }", wrong
                        )
                    elif event == "tiktok_reload_switch":
                        await page.evaluate("switchTarget()")
                    elif event == "tiktok_reload_removed":
                        await page.evaluate("removeTarget()")
                    elif event == "tiktok_reload_stop":
                        await page.locator("#stop").dispatch_event("click")
                    elif event == "tiktok_reload_permission":
                        await page.evaluate("window.dropPermission = true")
                    elif event in {"tiktok_reload_timeout", "tiktok_reload_stalled_read"}:
                        if event == "tiktok_reload_stalled_read":
                            await page.evaluate("window.stallTabRead = true")
                        await page.clock.run_for(15000)
                    else:
                        state = {
                            "tiktok_reload_recovers": "negative",
                            "tiktok_reload_again": "positive",
                            "tiktok_reload_challenge": "challenge",
                        }[event]
                        await page.evaluate(
                            "state => { likeStatus = state; completeReload(); }", state
                        )
                        await page.clock.run_for(200)
                        if event == "tiktok_reload_again":
                            await page.evaluate("startReload()")
                        if event == "tiktok_reload_recovers":
                            await expect(progress).to_contain_text("Memeriksa ulang Like")
                            await page.clock.run_for(1100)
                            history = await page.evaluate("inspectedDocuments")
                            assert history[before:] and all(
                                entry == ["reloaded-document", "negative"]
                                for entry in history[before:]
                            )
                            assert await page.evaluate("[capturedUrls, savedFrames]") == [[], 0]
                            await page.evaluate("window.likeStatus = 'positive'")

                    await page.clock.run_for(1800)
                    assert await page.evaluate("[focuses, navigations]") == [0, [url]]
                    if event == "tiktok_reload_recovers":
                        await expect(progress).to_contain_text("Pengambilan selesai")
                        assert await page.evaluate("[capturedUrls, savedFrames]") == [[url], 1]
                        assert (
                            await page.evaluate("inspectedDocuments.slice(-3)")
                            == [["reloaded-document", "positive"]] * 3
                        )
                    else:
                        diagnostic = {
                            "tiktok_reload_again": "Tab target mulai memuat",
                            "tiktok_reload_timeout": "Tab target mulai memuat",
                            "tiktok_reload_stalled_read": "Tab target mulai memuat",
                            "tiktok_reload_wrong_url": "Alamat halaman tidak cocok",
                            "tiktok_reload_pending_out_and_back": "Alamat halaman tidak cocok",
                            "tiktok_reload_switch": "Tab target berganti",
                            "tiktok_reload_removed": "Tab target ditutup",
                            "tiktok_reload_stop": "Proses dihentikan",
                            "tiktok_reload_permission": "Alamat tab target tidak tersedia",
                            "tiktok_reload_challenge": "Login atau verifikasi terdeteksi",
                        }[event]
                        await expect(progress).to_contain_text(diagnostic)
                        assert await page.evaluate("[capturedUrls, savedFrames]") == [[], 0]
                        if event not in {"tiktok_reload_again", "tiktok_reload_challenge"}:
                            assert await page.evaluate("observations") == before
                        await page.evaluate("removeTarget()")
                    await expect(page.locator("#stop")).to_be_hidden()
                    assert await page.evaluate("[listenerCount(), retryListeners()]") == [0, 0]
                    return

                if event.startswith("tiktok_retry_"):
                    await page.clock.run_for(18000)
                    await expect(recheck).to_be_visible()
                    await expect(page.locator("#stop")).to_be_visible()
                    if event in {
                        "tiktok_retry_recovers",
                        "tiktok_retry_before_capture",
                        "tiktok_retry_after_capture",
                    }:
                        await expect(progress).to_contain_text("mengenai elemen media")
                    if event == "tiktok_retry_after_capture":
                        await expect(progress).to_contain_text("Gambar dibuang")
                    captures = (
                        urls[:1]
                        if event == "tiktok_retry_recovers"
                        else [url]
                        if event == "tiktok_retry_after_capture"
                        else []
                    )
                    saved = int(event == "tiktok_retry_recovers")
                    await expect(page.locator("#fields img")).to_have_count(saved)
                    await expect(page.locator("#start")).to_be_disabled()
                    before = await page.evaluate("[observations, tabReads, navigations]")
                    await page.evaluate("window.likeStatus = 'positive'")
                    await page.clock.run_for(180000)
                    assert await page.evaluate("[observations, tabReads, navigations]") == before
                    assert await page.evaluate("capturedUrls") == captures
                    assert await page.evaluate("savedFrames") == saved
                    if event == "tiktok_retry_stop":
                        await page.locator("#stop").dispatch_event("click")
                    elif event == "tiktok_retry_close":
                        await page.evaluate("dispatchEvent(new Event('pagehide'))")
                    elif event == "tiktok_retry_removed":
                        await page.evaluate("removeTarget()")
                    else:
                        if event == "tiktok_retry_changed":
                            await page.evaluate(
                                "url => changeTarget(url)", url.replace("/123/", "/456/")
                            )
                        if event == "tiktok_retry_same_post":
                            next_url = url.removesuffix("/") + "?ref=fixture#retry"
                            await page.evaluate("url => changeTarget(url, {url})", next_url)
                        if event == "tiktok_retry_loading":
                            await page.evaluate(
                                "url => changeTarget(url, {status: 'loading'})", url
                            )
                        if event == "tiktok_retry_no_permission":
                            await page.evaluate("window.dropPermission = true")
                        if event != "tiktok_retry_loading":
                            await recheck.dispatch_event("click")
                    await page.clock.run_for(2500)
                    await expect(recheck).to_be_hidden()
                    await expect(page.locator("#stop")).to_be_hidden()
                    if event in {
                        "tiktok_retry_changed",
                        "tiktok_retry_loading",
                        "tiktok_retry_no_permission",
                        "tiktok_retry_removed",
                    }:
                        await expect(page.locator("#copy-tiktok-diagnosis")).to_be_visible()
                        await page.evaluate("removeTarget()")
                    assert await page.evaluate("retryListeners()") == 0
                    if event in {
                        "tiktok_retry_recovers",
                        "tiktok_retry_before_capture",
                        "tiktok_retry_after_capture",
                        "tiktok_retry_same_post",
                    }:
                        await expect(progress).to_contain_text("Pengambilan selesai")
                        assert await page.evaluate("focuses") == 1
                        assert await page.evaluate("capturedUrls") == (
                            urls
                            if saved
                            else [*captures, next_url if event == "tiktok_retry_same_post" else url]
                        )
                        assert await page.evaluate("navigations") == (urls if saved else [url])
                        assert await page.evaluate("savedFrames") == (3 if saved else 1)
                    else:
                        diagnostic = {
                            "tiktok_retry_stop": "Proses dihentikan",
                            "tiktok_retry_close": "Proses dihentikan",
                            "tiktok_retry_removed": "Tab target ditutup",
                            "tiktok_retry_loading": "Tab target mulai memuat",
                            "tiktok_retry_changed": "Alamat halaman tidak cocok",
                            "tiktok_retry_no_permission": "Alamat tab target tidak tersedia",
                        }[event]
                        await expect(progress).to_contain_text(diagnostic)
                        assert await page.evaluate("observations") == before[0]
                        assert await page.evaluate("[focuses, capturedUrls, savedFrames]") == [
                            0,
                            [],
                            0,
                        ]
                        assert await page.evaluate("navigations") == [url]
                    return

                if event in {
                    "tiktok_open_wrong_url",
                    "tiktok_inspector_wrong_url",
                    "tiktok_missing_id_and_marker",
                }:
                    await page.clock.run_for(1500)
                    missing_identity = event == "tiktok_missing_id_and_marker"
                    await expect(progress).to_contain_text(
                        "Identitas dokumen TikTok tidak dapat dipastikan"
                        if missing_identity
                        else "Alamat halaman tidak cocok"
                    )
                    await page.evaluate(
                        """() => Object.defineProperty(navigator, "clipboard", {
                          value: { writeText: async () => { throw new Error("fixture"); } }
                        })"""
                    )
                    await page.locator("#copy-tiktok-diagnosis").click()
                    await expect(page.locator("#tiktok-diagnosis-text")).to_have_value(
                        "ProofKit test · TikTok\nbranch="
                        + ("document-unverified" if missing_identity else "url-mismatch")
                    )
                    assert await page.evaluate("[capturedUrls, savedFrames]") == [[], 0]
                    return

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
                        "tiktok_post_conflict_player_timeout": (
                            "Ada tautan ke postingan TikTok lain di dalam pemutar."
                        ),
                        "tiktok_post_conflict_metadata_timeout": (
                            "Ada tautan ke postingan TikTok lain di metadata postingan."
                        ),
                        "tiktok_post_conflict_outside_timeout": (
                            "Ada tautan ke postingan TikTok lain di luar area postingan yang "
                            "dapat dikaitkan dengan pemutar. "
                            "Tautan itu tidak dikenali sebagai bagian panel terpisah."
                        ),
                        "tiktok_author_conflict_timeout": (
                            "Ada tautan ke profil TikTok lain di area pemutar atau postingan."
                        ),
                        "tiktok_mixed_author_timeout": (
                            "Ada tautan ke profil TikTok lain di area pemutar atau postingan, "
                            "meski tautan ke penulis atau postingan target juga "
                            "ditemukan di area itu."
                        ),
                        "tiktok_link_ancestor_conflict_timeout": (
                            "Tombol Like TikTok berada di dalam tautan yang berbeda dari target."
                        ),
                        "tiktok_no_main_timeout": (
                            "Area utama untuk tombol Like TikTok tidak ditemukan."
                        ),
                        "tiktok_no_primary_video_timeout": (
                            "Video utama TikTok tidak terlihat di tab target."
                        ),
                        "tiktok_no_post_container_timeout": (
                            "Video dan tombol Like TikTok tidak bisa "
                            "dikaitkan dalam satu postingan."
                        ),
                        "tiktok_no_local_anchor_timeout": (
                            "Tautan ke postingan atau penulis target belum terverifikasi "
                            "di area pemutar TikTok."
                        ),
                    }[event]
                    await expect(progress).to_have_text(diagnostic + " Gunakan bukti manual.")
                    await expect(page.locator("#fields")).to_contain_text(diagnostic)
                    await expect(page.locator("#stop")).to_be_hidden()
                    await expect(recheck).to_be_hidden()
                    assert await page.evaluate("capturedUrls") == []
                    assert await page.evaluate("savedFrames") == 0
                    await expect(page.locator("#fields img")).to_have_count(0)
                    copy = page.get_by_role("button", name="Salin diagnosis TikTok")
                    if event == "tiktok_post_conflict_outside_timeout":
                        report = (
                            "ProofKit test · like-post-conflict-outside\n"
                            "branch=no-eligible-anchor\n"
                            "primaryVisible=true\n"
                            "localIdentityMatch=true\n"
                            "wrapperExpectedSiblings=false\n"
                            "spacedWrapper=true\n"
                            "spacedMetadataBranch=false\n"
                            "branchHasPointerTransparentVideo=true\n"
                            "browserVisibilitySupported=true\n"
                            "localVideos=one\n"
                            "browserVisibility=unverified"
                        )
                        await expect(copy).to_be_visible()
                        await page.evaluate("""() => {
                          Object.defineProperty(navigator, 'clipboard', { value: {
                            writeText: async text => { window.copied = text; }
                          }, configurable: true });
                        }""")
                        observations = await page.evaluate("observations")
                        await copy.click()
                        assert await page.evaluate("copied") == report
                        await page.evaluate("""() => {
                          navigator.clipboard.writeText = async () => {
                            throw new Error('blocked');
                          };
                        }""")
                        await page.locator("#copy-tiktok-diagnosis").click()
                        output = page.get_by_role("textbox", name="Diagnosis TikTok")
                        await expect(output).to_have_value(report)
                        assert (
                            await output.evaluate(
                                "el => el.value.slice(el.selectionStart, el.selectionEnd)"
                            )
                            == report
                        )
                        assert await page.evaluate("observations") == observations
                        assert await page.evaluate("[capturedUrls, savedFrames]") == [[], 0]
                        await page.locator("#target-0").fill(url.replace("/123/", "/456/"))
                        await expect(page.locator("#tiktok-diagnosis")).to_be_hidden()
                        await expect(page.locator("#tiktok-diagnosis-text")).to_have_value("")
                    else:
                        await expect(copy).to_be_hidden()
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
                if event == "tiktok_other_video_before_capture":
                    await expect(progress).to_contain_text("Alamat halaman tidak cocok")
                    assert await page.evaluate("[capturedUrls, savedFrames]") == [[], 0]
                    return
                assert await page.evaluate("capturedUrls") == [
                    url
                    + ("?ref=fixture#before" if event == "tiktok_same_post_before_capture" else "")
                ]
                discarded_causes = {
                    "tiktok_other_author_after_capture": "Alamat halaman tidak cocok",
                    "tiktok_other_origin_after_capture": "Alamat halaman tidak cocok",
                    "tiktok_reload_after_capture": "Tab target mulai memuat",
                    "tiktok_reload_failed_capture": "Tab target mulai memuat",
                    "tiktok_new_document_after_capture": "Dokumen TikTok berganti",
                    "tiktok_closed_after_capture": "Tab target ditutup",
                    "tiktok_switched_after_capture": "Tab target berganti",
                    "tiktok_missing_id_changed_marker": "Dokumen TikTok berganti",
                    "tiktok_missing_id_lost_marker": "Identitas dokumen TikTok tidak dapat",
                    "tiktok_id_changed_stable_marker": "Dokumen TikTok berganti",
                }
                if event in discarded_causes:
                    await expect(progress).to_contain_text(discarded_causes[event])
                    if event != "tiktok_reload_failed_capture":
                        await expect(progress).to_contain_text("Gambar dibuang")
                    await page.clock.run_for(16000)
                    assert await page.evaluate("capturedUrls.length") == 1
                    assert await page.evaluate("savedFrames") == 0
                    await expect(page.locator("#fields img")).to_have_count(0)
                    return

            if event.startswith("tiktok_capture_failed") or event == "tiktok_state_changed":
                diagnostic = (
                    "Brave gagal mengambil screenshot."
                    if event.startswith("tiktok_capture_failed")
                    else "Ada lebih dari satu tombol Like TikTok yang terlihat. Gambar dibuang."
                )
                await expect(page.locator("#progress")).to_have_text(
                    diagnostic + " Gunakan bukti manual."
                )
                await expect(page.locator("#fields")).to_contain_text(diagnostic)
                assert await page.evaluate("savedFrames") == 0
                await expect(page.locator("#fields img")).to_have_count(0)
                await expect(page.locator("#recheck")).to_be_hidden()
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
                    "like-hit-outside-layout",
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
                    "like-post-conflict-outside",
                ),
                (f'<a href="/@other/video/456">{positive}</a>', "like-link-ancestor-conflict"),
                (f'<a href="https://other.test/">{positive}</a>', "like-link-ancestor-conflict"),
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
                (positive, "like-no-primary-video"),
            ]:
                await page.evaluate("html => document.body.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", task) == expected, markup

            await page.evaluate("html => document.body.innerHTML = html", legacy)
            loaded_url = page.url
            await page.evaluate("history.replaceState({}, '', '?changed#same')")
            assert await page.evaluate("task => adapter(task, false)", task) == "positive"
            assert (
                await page.evaluate(
                    "([task, url]) => adapter(task, false, 1, false, url)", [task, loaded_url]
                )
                == "positive"
            )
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
        # The unpainted rect sets the nested SVG bounds around the small, painted heart.
        sparse_heart = (
            '<svg width="24" height="24" style="position:absolute;left:8px;top:8px;'
            'pointer-events:none;overflow:visible" aria-hidden="true">'
            '<svg data-e2e="like-icon" width="24" height="24" style="pointer-events:auto">'
            '<path transform="translate(4 4) scale(.25)" '
            'd="M12 21L3 12C-3 4 7 -1 12 6C17 -1 27 4 21 12Z"/>'
            '<rect width="24" height="24" fill="none"/></svg></svg>'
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
        count_cover = '<span style="position:absolute;inset:0 124px 0 0">10</span>'
        clipped = '<div style="position:relative;overflow:hidden;width:12px;height:40px">'
        cases = [
            (button.format(marker="", content=marked_heart + count) + center_cover, "positive"),
            (button.format(marker=marker, content=heart + count) + center_cover, "positive"),
            (
                button.format(marker=marker, content=heart + count) + heart_cover,
                "like-hit-outside-layout",
            ),
            (
                button.format(marker="", content=marked_heart + count) + heart_cover,
                "like-hit-outside-layout",
            ),
            (
                button.format(marker="", content=sparse_heart + heart_cover + count),
                "like-hit-other-child",
            ),
            (
                button.format(marker="", content=sparse_heart + count_cover),
                "like-hit-other-child",
            ),
            (
                button.format(marker="", content=sparse_heart + count)
                + heart_cover.replace("<div", "<button").replace("</div>", "</button>"),
                "like-hit-outside-control",
            ),
            (
                button.format(marker="", content=marked_heart + count)
                + heart_cover.replace("<div", "<video").replace("</div>", "</video>"),
                "like-hit-outside-media",
            ),
            (
                button.format(marker="", content=marked_heart + count)
                + heart_cover
                + heart_cover.replace("<div", "<button")
                .replace("</div>", "</button>")
                .replace("width:36px", "width:20px"),
                "like-hit-outside-mixed",
            ),
            (
                '<aside style="position:relative;height:50px">'
                + button.format(marker="", content=marked_heart + count)
                + heart_cover
                + "</aside>",
                "like-context",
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
            for content in [
                sparse_heart,
                '<span style="position:absolute;inset:0">' + sparse_heart + "</span>",
            ]:
                markup = button.format(marker="", content=content + count)
                await page.locator("main").evaluate("(node, html) => node.innerHTML = html", markup)
                assert await page.locator("[data-e2e=like-icon]").evaluate(
                    """node => {
                        const {left, right, top, bottom} = node.getBoundingClientRect();
                        const owner = node.closest('span, button');
                        const xs = [(left + right) / 2, left + 2, right - 2];
                        const ys = [(top + bottom) / 2, top + 2, bottom - 2];
                        const painted = document.elementFromPoint(left + 7, top + 7);
                        const hitsOwner = (x, y) => document.elementFromPoint(x, y) === owner;
                        return getComputedStyle(node).pointerEvents === 'auto'
                            && painted === node.firstElementChild
                            && xs.every(x => ys.every(y => hitsOwner(x, y)));
                    }"""
                )
                assert await page.evaluate("task => adapter(task, false)", task) == "positive"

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

        def post(metadata: str, action: str = button, media: str = video) -> str:
            return f"<article>{player('', action, media)}<header>{metadata}</header></article>"

        cases = [
            ("single video without links", player("", button), "positive"),
            ("single video in an article without links", post(""), "positive"),
            ("same entry author metadata", layout(post(author), sidebar), "positive"),
            ("same entry permalink metadata", layout(post(target), sidebar), "positive"),
            (
                "same entry with unpressed Like",
                layout(post(author, button.replace("=true", "=false")), sidebar),
                "negative",
            ),
            (
                "same entry without a verified Like state",
                layout(post(author, button.replace("=true", "=mixed")), sidebar),
                "like-state-unknown",
            ),
            (
                "same entry with hidden icon",
                layout(post(author, button.replace("<span", "<span hidden")), sidebar),
                "like-not-visible",
            ),
            (
                "same list entry metadata",
                "<ul><li>" + player("", button) + f"<header>{author}</header></li></ul>",
                "positive",
            ),
            (
                "unbounded sibling metadata",
                layout(player("", button) + f"<header>{author}</header>", sidebar),
                "like-no-local-anchor",
            ),
            (
                "whole collection as shared wrapper",
                f'<div role="feed">{video}{button}{author}</div>',
                "like-no-post-container",
            ),
            (
                "same author only in the sidebar",
                layout(post(""), sidebar + f"<aside>{author}</aside>"),
                "like-no-local-anchor",
            ),
            (
                "same permalink only in a sibling entry",
                layout(post("") + f"<article>{target}</article>", sidebar),
                "like-no-local-anchor",
            ),
            (
                "same author only in a sibling list item",
                "<ul><li>" + player("", button) + f"</li><li>{author}</li></ul>",
                "like-no-local-anchor",
            ),
            (
                "nested duplicate entry",
                layout(post(author + f"<article>{target}</article>"), sidebar),
                "like-no-post-container",
            ),
            (
                "secondary panel inside the proposed entry",
                layout(post(author + "<aside>Secondary panel</aside>"), sidebar),
                "like-no-post-container",
            ),
            (
                "different author linked in same metadata",
                layout(post(author + '<a href="/@other">Penulis lain</a>'), sidebar),
                "like-author-conflict-with-target",
            ),
            (
                "different post by same author linked in same metadata",
                layout(post(target + target.replace("/123", "/456")), sidebar),
                "like-post-conflict-metadata",
            ),
            (
                "foreign permalink in same entry",
                layout(post(target.replace('href="/', 'href="https://other.test/')), sidebar),
                "like-no-local-anchor",
            ),
            (
                "same entry with no rendered video",
                layout(post(author, media="<video hidden></video>"), sidebar),
                "like-no-primary-video",
            ),
            (
                "same entry with two visible videos",
                layout(post(author, media=video * 2), sidebar),
                "like-context",
            ),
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
                "positive",
            ),
            (
                "hidden tab label",
                layout(
                    player(target, button),
                    tabbed_sidebar(tabs.replace('role="tab">You', 'role="tab" hidden>You'), other),
                ),
                "positive",
            ),
            (
                "tabs nested away from the panel boundary",
                layout(player(target, button), tabbed_sidebar(f"<div>{tabs}</div>", other)),
                "positive",
            ),
            (
                "tabs inside shared player",
                layout(player(target, button + tabbed_sidebar(tabs, other)), ""),
                "like-post-conflict-player",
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
                "like-post-conflict-player",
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
                "like-post-conflict-player",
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
                "positive",
            ),
            (
                "CSS-hidden link in an unlabelled sibling",
                layout(player(target, button), f'<section style="display:none">{other}</section>'),
                "positive",
            ),
            (
                "unlabelled sibling without local identity",
                layout(player("", button), f"<section>{target}{other}</section>"),
                "like-post-conflict-outside",
            ),
            (
                "unlabelled sibling with verified post entry metadata",
                layout(post(author), f"<div>{other}</div>"),
                "positive",
            ),
            (
                "unlabelled sibling with two video nodes in the post entry",
                layout(post(author + "<video hidden></video>"), f"<div>{other}</div>"),
                "like-post-conflict-outside",
            ),
            (
                "earlier external conflict cannot hide a hidden link in the exact post entry",
                layout(
                    f"<div>{other}</div>"
                    + post(target + other.replace("<a ", '<a style="display:none" ')),
                    "",
                ),
                "like-post-conflict-metadata",
            ),
            ("no local identity", layout(player("", button), sidebar), "like-no-local-anchor"),
            (
                "hidden media",
                layout(player(target, button, "<video hidden></video>"), sidebar),
                "like-no-primary-video",
            ),
            (
                "control in separate entry",
                layout(f"<div>{video}{target}<article>{button}</article></div>", sidebar),
                "like-context",
            ),
            (
                "identity in a separate entry",
                layout(player(f"<article>{target}</article>", button), sidebar),
                "like-no-local-anchor",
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
                "like-no-local-anchor",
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
                (layout(player(target, button), sidebar), "like-post-conflict-outside"),
                (
                    layout(player(target.replace("/video/", "/photo/"), button), sidebar),
                    "like-no-post-container",
                ),
            ]:
                await page.locator("main").evaluate("(node, html) => node.innerHTML = html", markup)
                assert await page.evaluate("task => adapter(task, false)", photo_task) == expected

    asyncio.run(scenario())


def test_tiktok_like_scopes_video_without_main(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        action = '<div role="button" aria-label="Unlike"><span data-e2e="like-icon">♥</span></div>'
        video = '<video width="200" height="150"></video>'
        author = '<a href="/@contoh.akun">Penulis</a>'
        permalink = '<a href="/@contoh.akun/video/123">Postingan</a>'
        other_post = '<a href="/@other/video/456">Video lain</a>'
        sidebar = (
            '<div><div role="tablist"><button role="tab">Comments</button>'
            '<button role="tab">You may like</button></div>'
            f'<div role="tabpanel">{other_post}</div></div>'
        )

        def player(button: str = action, identity: str = "", media: str = video) -> str:
            return f'<div style="display:flex">{media}<div>{button}{identity}</div></div>'

        def post(metadata: str = author, primary: str = player()) -> str:
            return f"<div>{primary}<div>{metadata}</div></div>"

        def layout(primary: str, secondary: str = sidebar) -> str:
            return f'<div style="display:flex;gap:16px">{primary}{secondary}</div>'

        generic_sidebar = f"<div>{other_post}</div>"

        def spaced_post(
            metadata: str = author, trailing: str = "", primary: str = player(), tag: str = "div"
        ) -> str:
            return (
                f"<{tag}>{primary}<div></div><div>{metadata}</div>"
                f"<div><button>Bagikan</button>{trailing}</div></{tag}>"
            )

        cases = [
            (
                "post metadata between neutral siblings with an outside recommendation",
                layout(spaced_post(), generic_sidebar),
                "positive",
            ),
            (
                "exact permalink in spaced metadata under a main landmark",
                layout(f"<main>{spaced_post(permalink)}</main>", generic_sidebar),
                "positive",
            ),
            (
                "hidden competing post in a local control wrapper",
                layout(
                    spaced_post(
                        trailing=permalink.replace("/123", "/456").replace("<a ", "<a hidden ")
                    ),
                    generic_sidebar,
                ),
                "like-post-conflict-metadata",
            ),
            (
                "hidden competing author in a local control wrapper",
                layout(
                    spaced_post(trailing='<a href="/@other" hidden>Penulis lain</a>'),
                    generic_sidebar,
                ),
                "like-author-conflict-with-target",
            ),
            (
                "foreign metadata",
                layout(spaced_post('<a href="/@other">Penulis lain</a>'), generic_sidebar),
                "like-author-conflict",
            ),
            (
                "author only in an adjacent generic sidebar",
                layout(spaced_post(""), f"<div>{author}</div>{generic_sidebar}"),
                "like-post-conflict-outside",
            ),
            (
                "author only in a secondary region within the wrapper",
                layout(spaced_post(f"<aside>{author}</aside>"), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "two sibling branches offering local identity",
                layout(spaced_post(trailing=permalink), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "spaced wrapper without identity",
                layout(spaced_post(""), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "spaced wrapper enclosing another post",
                layout(spaced_post(trailing="<article>Postingan lain</article>"), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "main itself as the spaced wrapper",
                layout(spaced_post(tag="main"), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "spaced wrapper enclosing an embed",
                layout(spaced_post(trailing="<iframe hidden></iframe>"), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "hidden competing post despite an exact permalink inside the player",
                layout(
                    spaced_post(
                        "",
                        other_post.replace("<a ", "<a hidden "),
                        primary=player(identity=permalink),
                    ),
                    generic_sidebar,
                ),
                "like-post-conflict-metadata",
            ),
            ("author below the player", layout(post()), "positive"),
            ("permalink below the player", layout(post(permalink)), "positive"),
            (
                "generic recommendation next to validated metadata",
                layout(post(), generic_sidebar),
                "positive",
            ),
            (
                "generic recommendation hidden while the post is visible",
                layout(post(), generic_sidebar.replace("<div>", '<div style="display:none">')),
                "positive",
            ),
            (
                "generic recommendation next to an exact permalink inside the player",
                layout(player(identity=permalink), generic_sidebar),
                "positive",
            ),
            (
                "matching permalink inside the external branch only",
                layout(post(""), generic_sidebar.replace(other_post, permalink + other_post)),
                "like-post-conflict-outside",
            ),
            (
                "hidden target anchor in the post metadata",
                layout(post(author.replace("<a ", "<a hidden ")), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "external link without a target anchor in the player or metadata",
                layout(post(""), generic_sidebar),
                "like-post-conflict-outside",
            ),
            (
                "hidden external link without a target anchor",
                layout(post(""), generic_sidebar.replace("<div>", '<div style="display:none">')),
                "like-post-conflict-outside",
            ),
            (
                "local unpressed control with generic recommendation",
                layout(
                    post(primary=player(button=action.replace("Unlike", "Like"))), generic_sidebar
                ),
                "negative",
            ),
            (
                "local author conflict after an external post conflict",
                layout(
                    generic_sidebar + post(author + '<a href="/@other" hidden>Penulis lain</a>'), ""
                ),
                "like-author-conflict-with-target",
            ),
            (
                "local hidden competing post inside the player after an external conflict",
                layout(
                    generic_sidebar
                    + player(identity=permalink + other_post.replace("<a ", "<a hidden ")),
                    "",
                ),
                "like-post-conflict-player",
            ),
            (
                "local hidden competing post after an external conflict",
                layout(
                    generic_sidebar + post(author + other_post.replace("<a ", "<a hidden ")), ""
                ),
                "like-post-conflict-metadata",
            ),
            (
                "second video in a disjoint root branch despite verified local identity",
                layout(post(), generic_sidebar) + video,
                "like-post-conflict-outside",
            ),
            ("identity inside the player", layout(player(identity=permalink)), "positive"),
            (
                "unpressed control",
                layout(post(primary=player(button=action.replace("Unlike", "Like")))),
                "negative",
            ),
            (
                "unknown state despite heart",
                layout(post(primary=player(button=action.replace(' aria-label="Unlike"', "")))),
                "like-state-unknown",
            ),
            (
                "hidden icon",
                layout(post(primary=player(button=action.replace("<span", "<span hidden")))),
                "like-not-visible",
            ),
            ("address alone", layout(post("")), "like-no-local-anchor"),
            (
                "author outside the post",
                layout(post("") + f"<div>{author}</div>"),
                "like-no-local-anchor",
            ),
            (
                "author only in the sidebar",
                layout(post(""), sidebar.replace(other_post, other_post + author)),
                "like-no-local-anchor",
            ),
            ("page root as wrapper", post(), "like-no-post-container"),
            (
                "collection as wrapper",
                layout(post().replace("<div>", '<div role="feed">', 1)),
                "like-no-post-container",
            ),
            (
                "sidebar inside the candidate wrapper",
                layout(post(author + sidebar)),
                "like-no-post-container",
            ),
            (
                "another post entry inside the candidate wrapper",
                layout(post(author + "<article>Postingan lain</article>")),
                "like-no-post-container",
            ),
            (
                "conflicting author with matching author in the metadata",
                layout(post(author + '<a href="/@other">Penulis lain</a>')),
                "like-author-conflict-with-target",
            ),
            (
                "conflicting author without a matching local link",
                layout(post('<a href="/@other">Penulis lain</a>')),
                "like-author-conflict",
            ),
            (
                "conflicting author with matching permalink in the player",
                layout(player(identity=permalink + '<a href="/@other">Penulis lain</a>')),
                "like-author-conflict-with-target",
            ),
            (
                "competing photo in the metadata",
                layout(post(author + other_post.replace("/video/", "/photo/"))),
                "like-post-conflict-metadata",
            ),
            (
                "conflicting permalink inside the player",
                layout(player(identity=permalink + permalink.replace("/123", "/456"))),
                "like-post-conflict-player",
            ),
            (
                "wrong origin",
                layout(post(author.replace('href="/', 'href="https://other.test/'))),
                "like-no-local-anchor",
            ),
            (
                "hidden author",
                layout(post(author.replace("<a ", "<a hidden "))),
                "like-no-local-anchor",
            ),
            ("two players", layout(post() + post("", player(button=""))), "like-context"),
            ("two players in separate root branches", layout(post()) + video, "like-context"),
            (
                "another player hidden inside the candidate wrapper",
                layout(post(author + "<video hidden></video>")),
                "like-no-post-container",
            ),
            ("two Like controls", layout(post(primary=player(button=action * 2))), "like-multiple"),
            (
                "Like control only in the sidebar",
                layout(player(button="", identity=permalink), sidebar.replace(other_post, action)),
                "like-context",
            ),
        ]
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            photo_url = url.replace("/video/", "/photo/")
            await serve(browser.context, {url: layout(post()), photo_url: layout(post())})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")
            for label, markup, expected in cases:
                await page.evaluate("markup => document.body.innerHTML = markup", markup)
                assert await page.evaluate("task => adapter(task, false)", task) == expected, label

            for markup, branch, facts in [
                (
                    layout(player(media="<video hidden></video>"), generic_sidebar),
                    "no-local-player",
                    {"primaryVisible": False, "playerExists": False},
                ),
                (
                    post(author + other_post),
                    "no-eligible-anchor",
                    {
                        "wrapperIsBranchRoot": True,
                        "metadataExists": True,
                        "validWrapper": False,
                        "wrapperExpectedSiblings": True,
                        "localIdentityMatch": False,
                    },
                ),
                (
                    layout(player(), generic_sidebar),
                    "no-eligible-anchor",
                    {
                        "boundedPlayer": True,
                        "metadataExists": True,
                        "localLinksPresent": False,
                        "localIdentityMatch": False,
                    },
                ),
                (
                    layout(post(author.replace("<a ", "<a hidden ")), generic_sidebar),
                    "no-eligible-anchor",
                    {"localIdentityMatch": True, "validWrapper": True},
                ),
                (
                    layout(spaced_post(author.replace("<a ", "<a hidden ")), generic_sidebar),
                    "no-eligible-anchor",
                    {
                        "spacedWrapper": True,
                        "spacedMetadataBranch": True,
                        "localIdentityMatch": True,
                    },
                ),
                (
                    layout(post(), generic_sidebar) + video,
                    "other-visible-video",
                    {"primaryVisible": True, "playerExists": True},
                ),
            ]:
                await page.evaluate("markup => document.body.innerHTML = markup", markup)
                result = await page.evaluate(
                    "task => adapter(task, false, 1, false, null, true)", task
                )
                assert result["status"] == "like-post-conflict-outside"
                assert result["diagnostic"]["branch"] == branch
                assert {key: result["diagnostic"][key] for key in facts} == facts
                assert url not in json.dumps(result)
                assert await page.evaluate("task => adapter(task, false)", task) == result["status"]

            await page.evaluate("markup => document.body.innerHTML = markup", layout(post()))
            assert (
                await page.evaluate("task => adapter(task, false, 1, false, null, true)", task)
                == "positive"
            )
            await page.evaluate("history.replaceState({}, '', '/@contoh.akun/video/456')")
            assert await page.evaluate("task => adapter(task, false)", task) == "changed"

            await browser.goto(TabRole.SOCIAL, photo_url)
            await load_adapter(page, "targets.js", "inspectSocial")
            photo_task = {**task, "url": photo_url}
            assert await page.evaluate("task => adapter(task, false)", photo_task) == "like-no-main"

    asyncio.run(scenario())


def test_tiktok_like_requires_exposed_primary_video(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        video = '<video width="200" height="150"></video>'
        escaped_video = (
            '<div style="height:0;overflow:hidden">'
            '<video width="200" height="150" style="position:fixed;top:200px;left:250px">'
            "</video></div>"
        )
        scaled_video = (
            '<div style="position:fixed;top:200px;left:250px;width:100px;height:150px;'
            'overflow:hidden;transform:scale(2);transform-origin:top left">'
            '<video width="200" height="150" style="margin-left:35px"></video>'
            '<div style="position:absolute;inset:0 auto 0 35px;width:15px"></div></div>'
        )
        overlay = '<button id="overlay" style="position:absolute;inset:40% 35%">Jeda</button>'
        player = (
            '<div id="media" style="position:relative;width:200px;height:150px">'
            f"{video}{overlay}</div>"
            '<div role="button" aria-label="Unlike"><span data-e2e="like-icon">♥</span></div>'
            '<a href="/@contoh.akun/video/123">Postingan</a>'
        )
        markup = (
            '<section style="display:flex;gap:16px">'
            '<div><a href="/@other/video/456">Rekomendasi</a></div>'
            f"<div>{player}</div></section>"
        )
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: markup})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")
            inspect = "task => adapter(task, false, 1, false, null, true)"
            assert (
                await page.locator("video").evaluate("""video => {
                const { x, y, width, height } = video.getBoundingClientRect();
                return document.elementFromPoint(x + width / 2, y + height / 2).id;
            }""")
                == "overlay"
            )
            assert await page.evaluate(inspect, task) == "positive"

            # A fixed descendant can escape the overflow of its DOM ancestor.
            await page.evaluate(
                "html => document.body.innerHTML = html", markup.replace(video, escaped_video)
            )
            assert await page.locator("video").evaluate("""video => {
                const { left, top, width, height } = video.getBoundingClientRect();
                return video.parentElement.clientHeight === 0 &&
                    document.elementFromPoint(left + width / 2, top + height / 2) === video;
            }""")
            assert await page.evaluate(inspect, task) == "positive"

            cases = [
                (
                    "video clipped across its original center",
                    markup.replace("height:150px", "height:65px;overflow:hidden"),
                    "positive",
                    {},
                ),
                (
                    "all ancestor samples covered, but viewport samples hit the scaled video",
                    markup.replace(video, scaled_video),
                    "positive",
                    {},
                ),
                (
                    "no verified local link even with exposed video",
                    markup.replace('<a href="/@contoh.akun/video/123">Postingan</a>', ""),
                    "like-post-conflict-outside",
                    {},
                ),
                (
                    "second exposed primary video",
                    markup.replace("</section>", escaped_video + "</section>"),
                    "like-context",
                    {},
                ),
                (
                    "second exposed primary video outside the post branch",
                    markup + escaped_video,
                    "like-post-conflict-outside",
                    {"branch": "other-visible-video", "primaryVisible": True},
                ),
                (
                    "other rendered video even without a direct browser hit",
                    markup + video.replace("<video ", '<video style="pointer-events:none" '),
                    "like-post-conflict-outside",
                    {"branch": "other-visible-video", "primaryVisible": True},
                ),
                (
                    "unrelated recommendation video",
                    markup.replace(
                        "Rekomendasi</a></div>", f"Rekomendasi</a></div><aside>{video}</aside>"
                    ),
                    "positive",
                    {},
                ),
                (
                    "no video in this branch",
                    markup.replace(video, ""),
                    "like-post-conflict-outside",
                    {"branchHasVideos": False, "externalVideoExposed": False},
                ),
                (
                    "exposed video in another root branch",
                    markup.replace(video, "") + escaped_video,
                    "like-post-conflict-outside",
                    {"branchHasVideos": False, "externalVideoExposed": True},
                ),
                (
                    "fully covered video",
                    markup.replace("inset:40% 35%", "inset:0"),
                    "like-post-conflict-outside",
                    {"branchHasVideos": True, "branchHasVideoWithoutHit": True},
                ),
                (
                    "pointer-transparent video partly covered by playback control",
                    markup.replace("<video ", '<video style="pointer-events:none" '),
                    "like-post-conflict-outside",
                    {"branchHasVideos": True, "branchHasVideoWithoutHit": True},
                ),
                (
                    "CSS-hidden video",
                    markup.replace("<video ", '<video style="opacity:0" '),
                    "like-post-conflict-outside",
                    {
                        "branchHasVideoUnrendered": True,
                        "branchHasVideoWithoutViewportBox": False,
                        "branchHasVideoWithoutAncestorBox": False,
                        "branchHasVideoWithoutHit": False,
                    },
                ),
                (
                    "video outside the viewport",
                    markup.replace(video, escaped_video.replace("top:200px", "top:-200px")),
                    "like-post-conflict-outside",
                    {
                        "branchHasVideoUnrendered": False,
                        "branchHasVideoWithoutViewportBox": True,
                        "branchHasVideoWithoutAncestorBox": False,
                        "branchHasVideoWithoutHit": False,
                    },
                ),
                (
                    "video clipped out",
                    markup.replace("height:150px", "height:0;overflow:hidden"),
                    "like-post-conflict-outside",
                    {"branchHasVideoWithoutAncestorBox": True, "branchHasVideoWithoutHit": True},
                ),
                (
                    "fixed video fully covered by an unrelated overlay",
                    markup.replace(video, escaped_video)
                    + '<div style="position:fixed;top:200px;left:250px;width:200px;height:150px">'
                    "Overlay</div>",
                    "like-post-conflict-outside",
                    {"branchHasVideoWithoutAncestorBox": True, "branchHasVideoWithoutHit": True},
                ),
                (
                    "only a secondary video",
                    markup.replace(video, escaped_video)
                    .replace('<div id="media"', '<aside id="media"')
                    .replace("</button></div>", "</button></aside>"),
                    "like-post-conflict-outside",
                    {"branchHasVideos": True, "branchHasSecondaryVideo": True},
                ),
            ]
            for label, html, status, facts in cases:
                await page.evaluate("html => document.body.innerHTML = html", html)
                assert await page.evaluate("task => adapter(task, false)", task) == status, label
                if facts:
                    result = await page.evaluate(inspect, task)
                    assert result["status"] == status, label
                    diagnosis = result["diagnostic"]
                    expected = {"branch": "no-local-player", "primaryVisible": False, **facts}
                    assert {key: diagnosis[key] for key in expected} == expected, label
                    assert "contoh.akun" not in json.dumps(result)

    asyncio.run(scenario())


def test_tiktok_document_marker_is_stable_and_isolated_in_extension(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        extension = tmp_path / "extension"
        copytree(EXTENSION, extension)
        manifest = extension / "manifest.json"
        config = json.loads(manifest.read_text())
        config["host_permissions"].append("https://www.tiktok.com/*")
        manifest.write_text(json.dumps(config))

        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                tmp_path / "profile",
                channel="chromium",
                args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}"],
            )
            try:
                await context.route(
                    "**/*",
                    lambda route: route.fulfill(
                        body=render(
                            "social/tiktok_video.html",
                            like="<button data-e2e=like-icon aria-pressed=true>Heart</button>",
                            overlay="",
                        ),
                        content_type="text/html",
                    ),
                )
                page = context.pages[0]
                await page.goto(url)
                worker = (
                    context.service_workers[0]
                    if context.service_workers
                    else await context.wait_for_event("serviceworker", timeout=5000)
                )
                code = (EXTENSION / "targets.js").read_text().replace("export ", "")
                inject = f"""async (task) => {{
                  {code}
                  const [tab] = await chrome.tabs.query({{ active: true, currentWindow: true }});
                  const [entry] = await chrome.scripting.executeScript({{
                    target: {{ tabId: tab.id }}, func: inspectSocial,
                    args: [task, false, 1, false, task.url, true, null, true],
                  }});
                  return entry;
                }}"""
                first = await worker.evaluate(inject, task)
                assert first["result"]["observation"] == "positive"
                assert first["result"]["marker"]
                assert first["documentId"]

                await page.evaluate("history.replaceState(null, '', '?fixture#same')")
                assert await worker.evaluate(inject, task) == first
                assert await page.evaluate(
                    '() => globalThis[Symbol.for("ProofKit.documentMarker")] === undefined'
                )
                assert first["result"]["marker"] not in await page.content()

                await page.reload()
                replacement = await worker.evaluate(inject, task)
                assert replacement["result"]["observation"] == "positive"
                assert replacement["result"]["marker"]
                assert replacement["result"]["marker"] != first["result"]["marker"]
                assert replacement["documentId"] != first["documentId"]
            finally:
                await context.close()

    asyncio.run(scenario())


def test_tiktok_like_loaded_url_preserves_post_and_origin(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/photo/123"
        html = render("social/tiktok_video.html", like="true", overlay="")
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: html})
            page = await browser.goto(TabRole.SOCIAL, url)
            await page.evaluate(
                "history.replaceState(null, '', location.pathname + '/?ref=test#same')"
            )
            await load_adapter(page, "targets.js", "sameTikTokPost")
            await page.evaluate("() => { window.compare = adapter; }")
            await load_adapter(page, "targets.js", "inspectSocial")
            await page.evaluate(
                "() => { window.inspect = (0, eval)('(' + adapter.toString() + ')'); }"
            )

            for expected, matches in (
                (url + "?old=1#old", True),
                (url.replace("/123", "/456"), False),
                (url.replace("/photo/", "/video/"), False),
                (url.replace("/@contoh.akun/", "/@Contoh.akun/"), False),
                (url.replace("www.tiktok", "tiktok"), False),
                (url.replace(".com/", ".com:8443/"), False),
                (url.replace("https:", "http:"), False),
                (url.replace("://", "://user:pass@"), False),
                (TT_PROFILE + "/login", False),
                (url + "//", False),
            ):
                assert (
                    await page.evaluate("expected => compare(location.href, expected)", expected)
                    is matches
                )
                task = {"platform": "tiktok", "type": "like", "url": url}
                result = await page.evaluate(
                    "([task, expected]) => inspect(task, false, 1, true, expected)",
                    [task, expected],
                )
                assert (result != "changed") is matches
                if not matches:
                    assert (
                        await page.evaluate(
                            "task => inspect(task, false, 1, true)", {**task, "url": expected}
                        )
                        == "changed"
                    )

    asyncio.run(scenario())


def test_tiktok_pointer_transparent_video_requires_browser_visibility(tmp_path: Path) -> None:
    async def scenario() -> None:
        url = TT_PROFILE + "/video/123"
        task = {"platform": "tiktok", "type": "like", "url": url}
        video = (
            '<video style="position:fixed;top:180px;left:250px;'
            'width:200px;height:150px;background:red;pointer-events:none"></video>'
        )
        hidden = "<video hidden></video>"
        link = '<a href="/@contoh.akun/video/123">Postingan</a>'
        heart = '<div role="button" aria-label="Unlike"><span data-e2e="like-icon">♥</span></div>'
        outside = '<a href="/@other/video/456">Rekomendasi</a>'
        html = (
            '<section style="display:flex;gap:16px">'
            f"<div>{outside}{hidden}</div>"
            f'<div><div style="height:0;overflow:hidden">{video}</div>'
            f"{heart}{link}</div></section>"
        )
        cover = (
            '<div style="position:fixed;top:180px;left:250px;width:200px;height:150px;'
            'background:black;pointer-events:none"></div>'
        )
        async with BrowserManager(tmp_path / "profile", headless=True) as browser:
            await serve(browser.context, {url: html})
            page = await browser.goto(TabRole.SOCIAL, url)
            await load_adapter(page, "targets.js", "inspectSocial")
            inspect = "task => adapter(task, false, 1, false, null, true)"
            assert await page.locator("video").last.evaluate("""video => {
                const { x, y, width, height } = video.getBoundingClientRect();
                return video.parentElement.clientHeight === 0 &&
                    document.elementFromPoint(x + width / 2, y + height / 2) !== video &&
                    video.checkVisibility();
            }""")
            assert await page.evaluate(inspect, task) == "positive"
            await page.evaluate("html => document.body.innerHTML = html", html.replace(outside, ""))
            assert await page.evaluate(inspect, task) == "positive"

            async def rejection(markup: str, branch: str, reason: str | None = None) -> dict:
                await page.evaluate("html => document.body.innerHTML = html", markup)
                result = await page.evaluate(inspect, task)
                assert result["status"] == "like-post-conflict-outside"
                facts = result["diagnostic"]
                assert facts["branch"] == branch
                assert facts.get("browserVisibility") == reason
                assert not any(value in json.dumps(result) for value in (TT_PROFILE, "contoh.akun"))
                return facts

            for overlay in (cover, cover.replace("pointer-events:none", "pointer-events:auto")):
                facts = await rejection(html + overlay, "no-local-player", "unverified")
                assert facts["branchHasVideoUnrendered"] is True
                assert facts["branchHasVideoWithoutAncestorBox"] is True
                assert facts["branchHasPointerTransparentVideo"] is True
                assert facts["browserVisibilitySupported"] is True
            await rejection(html.replace("background:red", "opacity:0"), "no-local-player")
            await rejection(html.replace("position:fixed;", ""), "no-local-player", "unverified")
            await rejection(html.replace(link, ""), "no-eligible-anchor")
            local_conflict = '<a href="/@other/video/789" hidden>Konflik</a>'
            await page.evaluate(
                "html => document.body.innerHTML = html", html.replace(link, link + local_conflict)
            )
            assert await page.evaluate(inspect, task) == "like-post-conflict-player"

            second = video.replace("left:250px", "left:510px")
            await rejection(html.replace(hidden, second), "no-local-player", "ambiguous")
            await rejection(html + second, "no-local-player", "ambiguous")
            direct = html.replace(";pointer-events:none", "")
            await rejection(direct + second, "other-visible-video")
            await page.evaluate(
                "html => document.body.innerHTML = html", direct.replace(hidden, second)
            )
            assert await page.evaluate(inspect, task) == "like-context"

            await page.evaluate("""() => {
                window.originalObserver = IntersectionObserver;
                window.IntersectionObserver = undefined;
            }""")
            facts = await rejection(html, "no-local-player", "unsupported")
            assert facts["browserVisibilitySupported"] is False
            await page.evaluate("html => document.body.innerHTML = html", direct)
            assert await page.evaluate(inspect, task) == "positive"

            # Ignore entries for a different video, and clean up when no entry
            # for the observed target arrives inside the time budget.
            await page.evaluate("""() => {
                window.observedVideos = 0;
                window.disconnected = 0;
                window.IntersectionObserver = class extends originalObserver {
                    constructor(callback, options) {
                        super(() => {}, options);
                        this.callback = callback;
                    }
                    observe() {
                        observedVideos++;
                        queueMicrotask(() => this.callback([{
                            target: document.querySelector("video[hidden]"),
                            isVisible: true, isIntersecting: true,
                            intersectionRect: { width: 200, height: 150 },
                        }]));
                    }
                    disconnect() { disconnected++; super.disconnect(); }
                };
            }""")
            await rejection(html, "no-local-player", "timeout")
            assert await page.evaluate("[observedVideos, disconnected]") == [1, 1]

            # Let the real Chromium observer deliver, then check fresh page state.
            await page.evaluate("() => { window.IntersectionObserver = originalObserver; }")
            for change, status in (
                (
                    "history.replaceState(null, '', location.pathname + '/?fixture=1#same')",
                    "positive",
                ),
                ("history.replaceState(null, '', '/@contoh.akun/video/456')", "changed"),
                ("history.replaceState(null, '', '/@other/video/123')", "changed"),
                ("history.replaceState(null, '', '/login')", "changed"),
                (
                    "const video = document.querySelector('video:not([hidden])');"
                    "video.replaceWith(video.cloneNode());",
                    None,
                ),
                (
                    "document.body.insertAdjacentHTML('beforeend', '<div data-e2e=captcha></div>')",
                    "challenge",
                ),
                (
                    "document.body.insertAdjacentHTML('beforeend', '<dialog open>x</dialog>')",
                    "blocked",
                ),
                (
                    "Object.defineProperty(document, 'hidden', {configurable: true, value: true});"
                    "document.dispatchEvent(new Event('visibilitychange'))",
                    "hidden",
                ),
            ):
                await page.evaluate("html => document.body.innerHTML = html", html)
                await page.evaluate("url => history.replaceState(null, '', url)", url)
                result = await page.evaluate(
                    """([task, change]) => {
                    const pending = adapter(task, false);
                    if (!(pending instanceof Promise)) throw new Error("Observer was not started");
                    new Function(change)();
                    return pending;
                }""",
                    [task, change],
                )
                if status is None:
                    assert result != "positive"
                else:
                    assert result == status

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
