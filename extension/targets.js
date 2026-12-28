// Compare loaded TikTok posts without rewriting the origin (as target() does).
export function sameTikTokPost(actual, expected) {
  try {
    const url = new URL(actual);
    const approved = new URL(expected);
    const path = url.pathname.replace(/\/$/, "");
    return url.protocol === "https:" && approved.protocol === "https:" && url.origin === approved.origin &&
      !url.username && !url.password && !approved.username && !approved.password &&
      /^\/@[\w.]{2,24}\/(?:video|photo)\/\d+$/.test(path) &&
      path === approved.pathname.replace(/\/$/, "");
  } catch {
    return false;
  }
}

export function target(raw) {
  let url;
  try {
    url = new URL(raw);
    if (url.hostname === "www.google.com" && url.pathname === "/url") {
      url = new URL(url.searchParams.get("q"));
    }
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.port || url.username || url.password) return null;
  const site = url.hostname.replace(/^www\./, "");
  const path = url.pathname.replace(/\/$/, "");
  let type;
  if (site === "instagram.com") {
    if (/^\/(?:[\w.]{1,30}\/)?(?:p|reels?)\/[\w-]+$/.test(path)) type = "like";
    else if (/^\/[\w.]{1,30}$/.test(path) &&
             !/^\/(accounts|explore|direct|reels?|login|challenge|stories|p)$/i.test(path)) type = "follow";
  } else if (site === "tiktok.com") {
    if (/^\/@[\w.]{2,24}\/(?:video|photo)\/\d+$/.test(path)) type = "like";
    else if (/^\/@[\w.]{2,24}$/.test(path)) type = "follow";
  }
  if (!type) return null;
  return { type, platform: site.split(".")[0], url: "https://www." + site + path + "/" };
}

export function suggest(field, profiles) {
  const action = field.label.match(/\b(follow|ikuti|like|sukai)\b/i)?.[1];
  const type = !action ? "" : /follow|ikuti/i.test(action) ? "follow" : "like";
  const count = field.label.match(/\b(\d+)\s*(postingan|posts?|reels?|videos?)\b/i);
  const instructions = (field.label + "\n" + field.text).replace(/https?:\/\/[^\s<>]+|@[\w.]+/gi, "");
  const chronological =
    /\b(terbaru|terlama|latest|newest|oldest|most\s+recent|paling\s+baru|kronologis|chronological)\b/i.test(instructions) ||
    /\b(berdasarkan\s+tanggal|sesuai\s+tanggal|urut(?:kan)?\s+tanggal|(?:sort|order)\s+by\s+date)\b/i.test(instructions);
  const urls = [...new Set([...field.links, ...(field.text.match(/https:\/\/[^\s<>]+/g) || [])]
    .map(target).filter(Boolean).map((item) => item.url))];
  const handle = field.text.match(/@([\w.]+)/)?.[1];
  if (!urls.length && handle) {
    const ig = /\b(ig|instagram)\b/i.test(field.text);
    const tt = /\btiktok\b/i.test(field.text);
    const guessed = ig === tt ? profiles.get(handle.toLowerCase()) :
      ig ? "https://www.instagram.com/" + handle : "https://www.tiktok.com/@" + handle;
    const profile = target(guessed);
    if (profile) urls.push(profile.url);
  }
  return { type, urls, chronological, count: count ? Number(count[1]) : Math.max(urls.length, 1) };
}

// This function is serialized by chrome.scripting. Never interact with social controls.
export function inspectSocial(task, grid, count = 5, permissionCheck = false, expectedUrl, diagnose = false, visibilityCheck, includeDocumentMarker = false) {
  if (includeDocumentMarker) {
    // executeScript runs in the extension's isolated world by default.
    const key = Symbol.for("ProofKit.documentMarker");
    let marker = null;
    try {
      if (globalThis[key]?.document !== document) {
        globalThis[key] = { document, marker: crypto.randomUUID() };
      }
      marker = globalThis[key].marker;
    } catch {
      // The caller can still verify identity with the browser's documentId.
    }
    const status = inspectSocial(task, grid, count, permissionCheck, expectedUrl, diagnose, visibilityCheck);
    return Promise.resolve(status).then((observation) => ({ observation, marker }));
  }
  const clean = (value) => value.replace(/\/$/, "");
  const ttPost = task.platform === "tiktok" && task.type === "like" && !grid;
  // chrome.scripting serializes this function without its module scope.
  const matchesTikTokPost = (expected) => {
    const approved = new URL(expected);
    const url = new URL(location.href);
    const path = clean(url.pathname);
    return url.protocol === "https:" && approved.protocol === "https:" && url.origin === approved.origin &&
      !url.username && !url.password && !approved.username && !approved.password &&
      /^\/@[\w.]{2,24}\/(?:video|photo)\/\d+$/.test(path) && path === clean(approved.pathname);
  };
  if (ttPost ? !matchesTikTokPost(task.url) || (expectedUrl && !matchesTikTokPost(expectedUrl)) :
      expectedUrl && location.href !== expectedUrl) return "changed";
  if (!permissionCheck && document.hidden) return "hidden";
  const ig = task.platform === "instagram";
  const igPost = ig && task.type === "like" && !grid;
  const matchesTarget = (url) => {
    if (!igPost) return clean(url.origin + url.pathname) === clean(task.url);
    // Instagram can drop the profile prefix after loading a permalink.
    const parse = (u) => u.origin === "https://www.instagram.com" &&
      u.pathname.match(/^\/(?:([\w.]{1,30})\/)?(?:p|reels?)\/([\w-]+)\/?$/);
    const expected = parse(new URL(task.url));
    const actual = parse(url);
    return expected && actual && expected[2] === actual[2] &&
      (!expected[1] || !actual[1] || expected[1].toLowerCase() === actual[1].toLowerCase());
  };
  if (!ttPost && !matchesTarget(location)) return "changed";
  if (permissionCheck) return location.href;
  const visible = (node) => {
    const rect = node.getBoundingClientRect();
    if (!rect.width || !rect.height || !node.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
    const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
    return hit && node.contains(hit);
  };
  if (document.querySelector('iframe[src*="captcha"], iframe[src*="arkoselabs"], input[type=password], #captcha_container, .captcha_verify_container, [data-e2e=captcha]')) return "challenge";
  const dialogs = [...document.querySelectorAll('[role=dialog],[aria-modal=true],dialog[open]')]
    .filter((node) => node.getClientRects().length && node.checkVisibility({ visibilityProperty: true, opacityProperty: true }));
  if (dialogs.length) return "blocked";
  if (grid || task.type === "follow") {
    const handle = location.pathname.split("/")[1].replace(/^@/, "").toLowerCase();
    const headings = document.querySelectorAll("header h2, header h1, main h1, [data-e2e=user-title]");
    if (![...headings].some((node) =>
        (grid && ig ? node.checkVisibility({ opacityProperty: true, visibilityProperty: true }) : visible(node)) &&
        node.innerText.trim().replace(/^@/, "").toLowerCase() === handle)) return "unknown";
  }
  if (grid) {
    if (ig) {
      // Only read laid-out tiles already on the profile. The second row can be
      // below the fold even when the profile header is in view.
      const tiles = [];
      for (const a of document.querySelectorAll('main a[href], [role=main] a[href]')) {
        if (a.origin !== location.origin || a.closest('header,nav,aside,footer,[hidden],[aria-hidden=true]')) continue;
        const match = a.pathname.match(/^\/(?:([\w.]+)\/)?(?:p|reels?)\/([\w-]+)\/?$/);
        if (!match || (match[1] && match[1].toLowerCase() !== location.pathname.split("/")[1].toLowerCase())) continue;
        const style = getComputedStyle(a);
        // A display:contents link has no box, but can wrap a rendered post tile.
        if (style.visibility !== "visible" || style.opacity === "0") continue;
        const tile = style.display === "contents" ? a.querySelector("img, video, svg") : a;
        if (!tile?.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
        const rect = tile.getBoundingClientRect();
        if (!rect.width || !rect.height) continue;
        tiles.push({ code: match[2], url: a.origin + a.pathname, top: rect.top, left: rect.left });
      }
      tiles.sort((a, b) => a.top - b.top || a.left - b.left);
      const posts = new Map();
      for (const tile of tiles) {
        if (!posts.has(tile.code)) posts.set(tile.code, tile.url);
        if (posts.size === count) break;
      }
      return [...posts.values()];
    }
    const posts = new Set();
    const profile = clean(location.pathname).toLowerCase();
    for (const a of document.querySelectorAll('[data-e2e=user-post-item] a[href], main a[href*="/video/"], main a[href*="/photo/"]')) {
      const post = a.pathname.match(/^(\/@[\w.]{2,24})\/(video|photo)\/\d+\/?$/);
      if (a.origin !== location.origin || post?.[1].toLowerCase() !== profile || !visible(a)) continue;
      posts.add(a.origin + clean(a.pathname));
      if (posts.size === count) break;
    }
    return [...posts];
  }
  if (!ig && task.type === "like") {
    // Keep the marker elements as well as their controls so a count or the
    // center of a wide button cannot stand in for a known icon.
    const button = 'button, [role="button"]';
    const controls = new Map();
    for (const marker of document.querySelectorAll('[data-e2e="like-icon"]')) {
      const control = marker.closest(button);
      if (!control) continue;
      if (!controls.has(control)) controls.set(control, []);
      controls.get(control).push(marker);
    }
    if (!controls.size) return "like-not-found";

    const cssRendered = (node) =>
      node.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    const viewportBox = (node) => {
      const rect = node.getBoundingClientRect();
      const left = Math.max(rect.left, 0);
      const top = Math.max(rect.top, 0);
      const right = Math.min(rect.right, innerWidth);
      const bottom = Math.min(rect.bottom, innerHeight);
      return right > left && bottom > top ? { left, top, right, bottom } : null;
    };
    const clipToAncestors = (node, box) => {
      let { left, top, right, bottom } = box;
      for (let parent = node.parentElement; parent && right > left && bottom > top;
        parent = parent.parentElement) {
        const { overflowX, overflowY } = getComputedStyle(parent);
        if (overflowX === "visible" && overflowY === "visible") continue;
        const rect = parent.getBoundingClientRect();
        if (overflowX !== "visible") {
          const clipLeft = rect.left + parent.clientLeft;
          left = Math.max(left, clipLeft);
          right = Math.min(right, clipLeft + parent.clientWidth);
        }
        if (overflowY !== "visible") {
          const clipTop = rect.top + parent.clientTop;
          top = Math.max(top, clipTop);
          bottom = Math.min(bottom, clipTop + parent.clientHeight);
        }
      }
      if (!(right > left && bottom > top)) return null;
      if (left === box.left && top === box.top && right === box.right && bottom === box.bottom) {
        return box;
      }
      return { left, top, right, bottom };
    };
    const clippedBox = (node) => {
      const box = cssRendered(node) && viewportBox(node);
      return box ? clipToAncestors(node, box) : null;
    };
    const inViewport = [...controls.keys()].filter((node) => {
      const rect = node.getBoundingClientRect();
      return rect.width && rect.height && rect.right > 0 && rect.bottom > 0 &&
        rect.left < innerWidth && rect.top < innerHeight &&
        node.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    });
    if (inViewport.length > 1) return "like-multiple";
    if (!inViewport.length && controls.size > 1) return "like-context";
    const control = inViewport[0] ?? controls.keys().next().value;
    if (control.closest('[aria-hidden="true" i], [inert]')) return "like-inaccessible";

    const innerMarkers = controls.get(control).filter((marker) => marker !== control);
    // The original native toggle can be on a page without a main landmark.
    const nativeToggle = control.matches("button[aria-pressed]") && innerMarkers.length;
    const main = control.closest('main, [role="main"]');
    if (control.parentElement?.closest(button) || control.closest("header")) return "like-context";

    const secondaryLandmark = 'aside, nav, footer, [role="complementary"], [role="navigation"]';
    const secondary = /\b(comments?|repl(?:y|ies)|recommend(?:ed|ations?)?|related|you may (?:also )?like|komentar|balasan|rekomendasi|terkait)\b/i;
    const isSecondary = (node) => {
      if (node.matches(secondaryLandmark)) return true;
      const labels = (node.getAttribute("aria-labelledby") || "").trim().split(/\s+/)
        .map((id) => document.getElementById(id)?.textContent || "");
      if (secondary.test([node.getAttribute("aria-label"), ...labels].join(" "))) return true;
      const boundary = node.firstElementChild;
      if (node.matches('section, [role="region"]') && boundary?.matches("h2, h3, [role=heading]") &&
          /^(comments?|you may (?:also )?like|recommendations|related videos|komentar|rekomendasi)$/i
            .test(boundary.textContent.trim())) return true;
      // A tab strip identifies its own panel when it is at the container boundary.
      const tablist = boundary?.matches("header") ? boundary.firstElementChild : boundary;
      if (!boundary?.nextElementSibling || !tablist?.matches('[role="tablist"]')) return false;
      const tabs = [...tablist.querySelectorAll('[role="tab"]')]
        .filter((tab) => tab.closest('[role="tablist"]') === tablist &&
          !tab.closest('[aria-hidden="true" i], [inert]') && visible(tab))
        .map((tab) => tab.innerText?.trim().toLowerCase());
      return tabs.includes("comments") && tabs.includes("you may like");
    };
    const secondaryRegion = (node) => {
      for (let parent = node; parent && parent !== document.body; parent = parent.parentElement) {
        if (isSecondary(parent)) return parent;
      }
      return null;
    };

    const postPath = /^\/@[\w.]{2,24}\/(?:video|photo)\/\d+\/?$/;
    const isOtherPost = (link) => link.origin === location.origin &&
      postPath.test(link.pathname) && !matchesTarget(link);

    const ancestors = [];
    for (let node = control; node && node !== document.body; node = node.parentElement) {
      if (isSecondary(node)) return "like-context";
      if (node.matches("a[href]") && (node.origin !== location.origin || !matchesTarget(node))) {
        return "like-link-ancestor-conflict";
      }
      ancestors.push(node);
    }
    const videoPost = location.pathname.includes("/video/");
    if (!nativeToggle && !main && !videoPost) return "like-no-main";

    const collection = 'ul, ol, [role="list"], [role="feed"]';
    const item = 'li, [role="listitem"]';
    const entry = 'article, [role="article"], ' + item;

    // Look for one visible primary video before attributing the control.
    const pageBranch = ancestors.at(-1);
    const videos = videoPost && pageBranch ? [...pageBranch.querySelectorAll("video")] : [];
    const inaccessible = '[aria-hidden="true" i], [inert]';
    // A centered playback control can cover one point while the video is exposed.
    const samples = [0.5, 0.25, 0.75];
    const hitsVideo = (video, box) =>
      samples.some((column) => samples.some((row) =>
        document.elementFromPoint(
          box.left + column * (box.right - box.left),
          box.top + row * (box.bottom - box.top),
        ) === video));
    const videoVisibility = (video) => {
      if (secondaryRegion(video)) return "secondary";
      if (!cssRendered(video)) return "unrendered";
      const viewport = viewportBox(video);
      if (!viewport) return "no-viewport-box";
      const clipped = clipToAncestors(video, viewport);
      if (clipped && hitsVideo(video, clipped)) return "exposed";
      // Positioned or transformed layouts can invalidate the ancestor estimate.
      // Let the browser account for actual clipping and overlays at these points.
      if (clipped !== viewport && hitsVideo(video, viewport)) return "exposed";
      return clipped ? "no-video-hit" : "no-ancestor-box";
    };
    const branchVideoStates = videos.map(videoVisibility);
    const primaryVideos = videos.filter((_, index) => branchVideoStates[index] === "exposed");
    const pointerTransparent = (candidate) => getComputedStyle(candidate).pointerEvents === "none";
    const pointerCandidates = videos.filter((candidate, index) =>
      ["no-video-hit", "no-ancestor-box"].includes(branchVideoStates[index]) &&
      pointerTransparent(candidate));
    const browserVisibilitySupported = typeof IntersectionObserver === "function" &&
      typeof IntersectionObserverEntry === "function" &&
      "trackVisibility" in IntersectionObserver.prototype &&
      "isVisible" in IntersectionObserverEntry.prototype;
    const visibleVideoCandidates = () => [...document.querySelectorAll("video")].filter((candidate) =>
      cssRendered(candidate) && viewportBox(candidate) && !secondaryRegion(candidate));
    const sameBounds = (candidate, bounds) => {
      const current = candidate.getBoundingClientRect();
      return ["x", "y", "width", "height"].every((key) => current[key] === bounds[key]);
    };
    const observedVideo = visibilityCheck?.video;
    if (observedVideo) {
      // Rerun the DOM checks after waiting. The proof belongs to this element
      // in this layout and cannot be transferred to a different primary video.
      const candidates = visibleVideoCandidates();
      if (candidates.length > 1) return "like-context";
      if (candidates[0] === observedVideo && videos.includes(observedVideo) &&
          !observedVideo.closest(inaccessible) && pointerTransparent(observedVideo) &&
          sameBounds(observedVideo, visibilityCheck.bounds)) {
        if (!primaryVideos.includes(observedVideo)) primaryVideos.push(observedVideo);
      }
    }
    if (primaryVideos.length > 1 || (primaryVideos.length === 1 &&
        pointerCandidates.some((candidate) => candidate !== primaryVideos[0]))) return "like-context";

    const withBrowserVisibility = (reject) => {
      if (visibilityCheck || !videoPost || !postPath.test(location.pathname) || !inViewport.length) {
        return reject();
      }
      const withoutHit = pointerCandidates.filter((candidate) => !candidate.closest(inaccessible));
      if (!withoutHit.length) return reject();
      if (!browserVisibilitySupported) return reject("unsupported");
      const candidates = visibleVideoCandidates();
      const [candidate] = candidates;
      if (candidates.length !== 1 || !withoutHit.includes(candidate)) return reject("ambiguous");
      const url = location.href;
      return new Promise((resolve) => {
        const budget = 250;
        const deadline = performance.now() + budget;
        let observer;
        let timer;
        let finished = false;
        const finish = (check) => {
          if (finished) return;
          finished = true;
          observer?.disconnect();
          clearTimeout(timer);
          document.removeEventListener("visibilitychange", onVisibility);
          resolve(check);
        };
        const onVisibility = () => {
          if (document.hidden) finish({ result: "unverified" });
        };
        try {
          observer = new IntersectionObserver((entries) => {
            const entry = entries.find((entry) => entry.target === candidate);
            if (!entry) return;
            if (performance.now() >= deadline) {
              finish({ result: "timeout" });
              return;
            }
            const { width, height } = entry.intersectionRect;
            const verified = entry.isVisible === true && entry.isIntersecting === true &&
              width >= 1 && height >= 1 && !document.hidden;
            finish(verified ? { result: "verified", video: candidate, bounds: entry.boundingClientRect } :
              { result: "unverified" });
          }, { trackVisibility: true, delay: 100 });
          if (observer.trackVisibility !== true) {
            finish({ result: "unsupported" });
            return;
          }
          document.addEventListener("visibilitychange", onVisibility);
          timer = setTimeout(() => finish({ result: "timeout" }), budget);
          observer.observe(candidate);
        } catch {
          finish({ result: "unsupported" });
        }
      }).then((check) => inspectSocial(task, grid, count, permissionCheck, url, diagnose, check));
    };
    const [video] = primaryVideos;
    const player = video && ancestors.find((node) => node.contains(video));
    const controlEntry = control.closest(entry);
    const controlCollection = control.closest(collection);
    if (player && (video.closest(entry) !== controlEntry ||
        video.closest(collection) !== controlCollection)) return "like-context";
    const localPlayer = player && player !== main && player !== pageBranch &&
      !player.contains(controlCollection);
    const authorPath = "/" + location.pathname.split("/")[1];
    const matchesLocalIdentity = (link) =>
      link.origin === location.origin && !link.username && !link.password &&
      (matchesTarget(link) || clean(link.pathname) === authorPath);
    const isLocalAnchor = (link) =>
      matchesLocalIdentity(link) &&
      link.closest(entry) === controlEntry && link.closest(collection) === controlCollection &&
      !link.closest(inaccessible) && !secondaryRegion(link) && visible(link);

    const regionCandidates = secondaryLandmark +
      ', [aria-label], [aria-labelledby], section, [role="region"], ' +
      ':has(> [role="tablist"]), :has(> header > [role="tablist"])';
    const hasNestedRegion = (scope) =>
      [...scope.querySelectorAll(regionCandidates)].some(isSecondary);
    const hasPostEntryBoundary = (scope) =>
      !scope.querySelector(entry + ", " + collection) && !hasNestedRegion(scope);
    const bounded = (scope) => scope && scope !== pageBranch && scope !== document.body &&
      !scope.matches(collection) && scope.querySelectorAll("video").length === 1 &&
      hasPostEntryBoundary(scope);
    const exactPostEntry = player && controlEntry?.contains(player) ? controlEntry : null;
    const semanticPostEntry = main && exactPostEntry && exactPostEntry !== main &&
      main.contains(exactPostEntry) && !exactPostEntry.contains(controlCollection) ?
      exactPostEntry : null;
    // Keep the original two-child shape for the regular attribution path.
    const wrapper = player?.parentElement;
    const metadata = player?.nextElementSibling;
    const expectedWrapperSiblings = () => Boolean(metadata && wrapper.firstElementChild === player &&
      wrapper.lastElementChild === metadata);
    const hasPostWrapper = () => metadata && bounded(wrapper) && expectedWrapperSiblings();

    // Use the same post boundaries to describe a conflict already rejected by the scan.
    const postConflict = (link, localScope) => {
      if (localPlayer && player.contains(link)) return "like-post-conflict-player";
      if (localScope?.contains(link) || exactPostEntry?.contains(link) ||
          (!main && localPlayer && metadata?.contains(link) && bounded(player) && hasPostWrapper())) {
        return "like-post-conflict-metadata";
      }
      return "like-post-conflict-outside";
    };

    const scoped = 'article, section, [role="article"], [role="group"], [role="region"]';
    // Video layouts also need conflict checks in ordinary divs. A conflicting
    // link inside the local player is always ambiguous.
    const scopes = videos.length ? [pageBranch] : ancestors.filter((node) => node.matches(scoped));
    let needsLocalLinkage = Boolean(controlCollection || control.closest(item));
    let outsideConflict = false;
    for (const scope of scopes) {
      for (const link of scope.querySelectorAll("a[href]")) {
        if (!isOtherPost(link)) continue;
        const finding = postConflict(link);
        if (finding !== "like-post-conflict-outside") return finding;
        const region = secondaryRegion(link.parentElement);
        if (!region || player?.contains(region) || region.contains(player || control)) {
          outsideConflict = true;
        } else {
          needsLocalLinkage = true;
        }
      }
    }
    const needsEntryLink = needsLocalLinkage &&
      !(localPlayer && [...player.querySelectorAll("a[href]")].some(isLocalAnchor));
    const profilePath = /^\/@[\w.]{2,24}\/?$/;
    const isOtherAuthor = (link) => link.origin === location.origin &&
      profilePath.test(link.pathname) && clean(link.pathname) !== authorPath;

    const authorConflict = (links) => links.some(isLocalAnchor) ?
      "like-author-conflict-with-target" : "like-author-conflict";

    const localIdentityConflict = (links, localScope) => {
      const conflict = links.find((link) => isOtherAuthor(link) ||
        (postPath.test(link.pathname) && !matchesTarget(link)));
      if (!conflict) return null;
      return isOtherAuthor(conflict) ? authorConflict(links) : postConflict(conflict, localScope);
    };
    const hasOtherVisibleVideo = (candidates) => [...candidates].some((candidate) =>
      candidate !== video && !secondaryRegion(candidate) &&
      (clippedBox(candidate) || videoVisibility(candidate) === "exposed" ||
        (pointerTransparent(candidate) && cssRendered(candidate) && viewportBox(candidate))));

    if (outsideConflict) {
      const rejectOutside = (branch, predicates = {}) => {
        const status = "like-post-conflict-outside";
        if (!diagnose) return status;
        return { status, diagnostic: {
          branch,
          candidateVisible: Boolean(inViewport.length),
          nativeToggle: Boolean(nativeToggle),
          main: Boolean(main),
          exactEntry: Boolean(exactPostEntry),
          semanticEntry: Boolean(semanticPostEntry),
          primaryVisible: Boolean(video),
          playerExists: Boolean(player),
          playerIsMain: Boolean(player && player === main),
          playerIsBranchRoot: Boolean(player && player === pageBranch),
          wrapperIsBranchRoot: Boolean(wrapper && wrapper === pageBranch),
          metadataExists: Boolean(metadata),
          ...predicates,
        } };
      };
      // A surrounding link can be ignored only when local evidence establishes
      // the post independently. Scan the entire candidate post, including hidden links.
      if (!localPlayer) {
        const visibilityFacts = diagnose && videoPost && !video ? {
          branchHasVideos: videos.length > 0,
          branchHasSecondaryVideo: branchVideoStates.includes("secondary"),
          branchHasVideoUnrendered: branchVideoStates.includes("unrendered"),
          branchHasVideoWithoutViewportBox: branchVideoStates.includes("no-viewport-box"),
          branchHasVideoWithoutAncestorBox: branchVideoStates.includes("no-ancestor-box"),
          branchHasVideoWithoutHit: branchVideoStates.includes("no-video-hit") ||
            branchVideoStates.includes("no-ancestor-box"),
          externalVideoExposed: [...document.querySelectorAll("video")].some((candidate) =>
            !pageBranch.contains(candidate) && videoVisibility(candidate) === "exposed"),
        } : undefined;
        const reject = (browserVisibility = observedVideo ? "stale" : visibilityCheck?.result) => rejectOutside("no-local-player",
          visibilityFacts && {
            ...visibilityFacts,
            branchHasPointerTransparentVideo: pointerCandidates.length > 0,
            browserVisibilitySupported,
            ...(browserVisibility ? { browserVisibility } : {}),
          });
        return video ? reject() : withBrowserVisibility(reject);
      }
      if (video.closest(inaccessible)) return rejectOutside("primary-inaccessible");
      if (hasOtherVisibleVideo(document.querySelectorAll("video"))) {
        return rejectOutside("other-visible-video");
      }
      const boundedPlayer = bounded(player);
      const validWrapper = !main && boundedPlayer && hasPostWrapper();
      // Stay at the player's immediate parent. Extra siblings can be spacers or
      // controls, but only one sibling branch may supply links for attribution.
      const spacedWrapper = !exactPostEntry && boundedPlayer && wrapper !== main &&
        wrapper.firstElementChild === player && wrapper.childElementCount >= 3 &&
        wrapper.childElementCount <= 6 && bounded(wrapper) &&
        !wrapper.querySelector('iframe, main, [role="main"]');
      const localScope = exactPostEntry || (validWrapper || spacedWrapper ? wrapper : player);
      const localLinks = [...localScope.querySelectorAll("a[href]")];
      // Check all links before deciding whether any sibling can supply identity.
      const conflict = localIdentityConflict(localLinks, localScope);
      if (conflict) return conflict;
      const videoCount = localScope.querySelectorAll("video").length;
      if (videoCount !== 1) {
        return rejectOutside("local-video-count", {
          boundedPlayer: Boolean(boundedPlayer), validWrapper: Boolean(validWrapper),
          localVideos: videoCount > 1 ? "multiple" : "none",
          localLinksPresent: localLinks.length > 0,
        });
      }

      const validEntry = semanticPostEntry && hasPostEntryBoundary(semanticPostEntry);
      const playerAnchor = boundedPlayer && [...player.querySelectorAll("a[href]")].some(isLocalAnchor);
      const spacedBranches = spacedWrapper ? [...wrapper.children].slice(1).filter((branch) =>
        localLinks.some((link) => branch.contains(link))) : [];
      const [spacedMetadata] = spacedBranches;
      const metadataAnchor = (validWrapper && [...metadata.querySelectorAll("a[href]")].some(isLocalAnchor)) ||
        (spacedBranches.length === 1 && localLinks.some((link) =>
          spacedMetadata.contains(link) && isLocalAnchor(link))) ||
        (validEntry && [...semanticPostEntry.querySelectorAll("a[href]")].some((link) =>
          !link.contains(player) && isLocalAnchor(link)));
      if (!playerAnchor && !metadataAnchor) {
        return rejectOutside("no-eligible-anchor", diagnose ? {
          boundedPlayer: Boolean(boundedPlayer), validWrapper: Boolean(validWrapper),
          validEntry: Boolean(validEntry), localVideos: "one",
          spacedWrapper: Boolean(spacedWrapper),
          spacedMetadataBranch: spacedBranches.length === 1,
          localLinksPresent: localLinks.length > 0,
          localIdentityMatch: localLinks.some(matchesLocalIdentity),
          ...(validWrapper ? {} : { wrapperExpectedSiblings: expectedWrapperSiblings() }),
        } : undefined);
      }
    } else if (!main && videoPost && (!nativeToggle || needsEntryLink)) {
      if (!video) return withBrowserVisibility(() => "like-no-primary-video");
      if (video.closest(inaccessible)) return "like-no-primary-video";
      if (!localPlayer) return "like-no-post-container";
      if (hasOtherVisibleVideo(document.querySelectorAll("video"))) {
        return "like-context";
      }

      const localIdentity = (scope, identityArea) => {
        const links = [...scope.querySelectorAll("a[href]")];
        const conflict = localIdentityConflict(links);
        if (conflict) return conflict;
        return links.some((link) => identityArea.contains(link) && isLocalAnchor(link)) ?
          null : "like-no-local-anchor";
      };

      if (!bounded(player)) return "like-no-post-container";
      const playerFinding = localIdentity(player, player);
      if (playerFinding && playerFinding !== "like-no-local-anchor") return playerFinding;
      if (playerFinding) {
        if (!metadata) return playerFinding;
        if (!hasPostWrapper()) return "like-no-post-container";
        const finding = localIdentity(wrapper, metadata);
        if (finding) return finding;
      }
    } else if (needsEntryLink) {
      if (!videoPost) return "like-no-post-container";
      if (!video) return withBrowserVisibility(() => "like-no-primary-video");
      if (video.closest(inaccessible)) return "like-no-primary-video";
      // Sibling metadata can establish identity only within the nearest post
      // entry. Main, a whole collection, and generic wrappers cannot own it.
      const postEntry = semanticPostEntry;
      if (!postEntry) return localPlayer ? "like-no-local-anchor" : "like-no-post-container";
      if (!hasPostEntryBoundary(postEntry)) {
        return "like-no-post-container";
      }
      if (hasOtherVisibleVideo(videos)) {
        return "like-context";
      }
      const links = [...postEntry.querySelectorAll("a[href]")];
      if (links.some(isOtherAuthor)) {
        return authorConflict(links);
      }
      if (!links.some((link) => !link.contains(player) && isLocalAnchor(link))) {
        return "like-no-local-anchor";
      }
    }
    if ((control.hasAttribute("role") && control.getAttribute("role") !== "button") ||
        control.matches(':disabled, [aria-disabled="true"]')) return "like-state-unknown";

    const markerRegions = innerMarkers.length ? innerMarkers : [control];
    const graphics = new Set(markerRegions.flatMap((marker) =>
      marker.matches("svg, img") ? [marker] :
        [...marker.querySelectorAll("svg, img")].filter((icon) => icon.closest(button) === control)));
    const regions = graphics.size ? [...graphics] : markerRegions;
    const rendered = regions.map((node) => ({ node, box: clippedBox(node) }))
      .filter(({ box }) => box);
    if (!inViewport.length || !rendered.length) return "like-not-visible";
    const sampleAxis = (start, end) => {
      const inset = Math.min(2, (end - start) / 4);
      return [(start + end) / 2, start + inset, end - inset];
    };
    const outsideKinds = new Set();
    const interactive = 'button, a[href], input, select, textarea, summary, [role="button"], [role="link"], [role="tab"], [role="slider"]';
    let hitOtherChild = false;
    const exposed = rendered.some(({ node, box }) =>
      sampleAxis(box.left, box.right).some((x) => sampleAxis(box.top, box.bottom).some((y) => {
        const hit = document.elementFromPoint(x, y);
        if (!hit) return false;
        if (!control.contains(hit)) {
          const kind = hit.closest(interactive) ? "control" :
            hit.closest("video, audio") ? "media" : "layout";
          outsideKinds.add(kind);
          return false;
        }
        // Unpainted SVG areas can hit the icon's own button or wrapper.
        if (node.contains(hit) || hit.contains(node)) return true;
        hitOtherChild = true;
        return false;
      })));
    if (!exposed) {
      if (outsideKinds.size) {
        return "like-hit-outside-" + (outsideKinds.size === 1 ? [...outsideKinds][0] : "mixed");
      }
      if (hitOtherChild) return "like-hit-other-child";
      return "like-hit-missing";
    }

    const pressed = control.getAttribute("aria-pressed");
    const label = control.getAttribute("aria-label")?.trim().toLowerCase();
    const unlike = ["unlike", "batal suka", "batal menyukai"].includes(label);
    if (pressed !== null) {
      // A toggle can keep the static label "Like" when pressed.
      if (pressed === "true") return "positive";
      if (pressed === "false" && !unlike) return "negative";
      return "like-state-unknown";
    }
    // A referenced accessible name takes precedence over aria-label.
    if (control.hasAttribute("aria-labelledby")) return "like-state-unknown";
    if (unlike) return "positive";
    return ["like", "suka", "sukai"].includes(label) ? "negative" : "like-state-unknown";
  }
  const selector = task.type === "follow" ?
    (ig ? 'header button, header [role=button]' : '[data-e2e=follow-button]') :
    'main section:has(svg:is([aria-label="Comment" i],[aria-label="Komentar" i])) svg[aria-label]';
  const labels = [...document.querySelectorAll(selector)].filter(visible).map((node) => {
    if (task.type === "follow") return node.innerText.trim().toLowerCase();
    return node.getAttribute("aria-label").toLowerCase();
  });
  let positive = ["unlike", "batal suka", "batal menyukai"];
  let negative = ["like", "suka"];
  if (task.type === "follow") {
    positive = ["following", "mengikuti"];
    if (!ig) positive.push("friends", "teman");
    negative = ["follow", "follow back", "ikuti", "ikuti balik"];
    if (labels.some((v) => ["requested", "diminta"].includes(v))) return "pending";
  }
  const known = labels.filter((v) => positive.includes(v) || negative.includes(v));
  if (known.length !== 1) return "unknown";
  return positive.includes(known[0]) ? "positive" : "negative";
}
