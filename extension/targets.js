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
export function inspectSocial(task, grid, count = 5, permissionCheck = false) {
  const clean = (value) => value.replace(/\/$/, "");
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
  if (!matchesTarget(location)) return "changed";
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

    const clippedBox = (node) => {
      if (!node.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return null;
      let { left, top, right, bottom } = node.getBoundingClientRect();
      left = Math.max(left, 0);
      top = Math.max(top, 0);
      right = Math.min(right, innerWidth);
      bottom = Math.min(bottom, innerHeight);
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
      return right > left && bottom > top ? { left, top, right, bottom } : null;
    };
    const inViewport = [...controls.keys()].filter((node) => {
      const rect = node.getBoundingClientRect();
      return rect.width && rect.height && rect.right > 0 && rect.bottom > 0 &&
        rect.left < innerWidth && rect.top < innerHeight &&
        node.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    });
    if (inViewport.length > 1) return "like-multiple";
    const [control] = inViewport;
    if (!control) return "like-not-visible";
    if (control.closest('[aria-hidden="true" i], [inert]')) return "like-inaccessible";

    const markers = controls.get(control);
    const innerMarkers = markers.filter((marker) => marker !== control);
    const markerRegions = innerMarkers.length ? innerMarkers : [control];
    const graphics = new Set(markerRegions.flatMap((marker) =>
      marker.matches("svg, img") ? [marker] :
        [...marker.querySelectorAll("svg, img")].filter((icon) => icon.closest(button) === control)));
    const regions = graphics.size ? [...graphics] : markerRegions;
    const rendered = regions.map((node) => ({ node, box: clippedBox(node) }))
      .filter(({ box }) => box);
    if (!rendered.length) return "like-not-visible";
    const sampleAxis = (start, end) => {
      const inset = Math.min(2, (end - start) / 4);
      return [(start + end) / 2, start + inset, end - inset];
    };
    const exposed = rendered.some(({ node, box }) => {
      const passesPointer = getComputedStyle(node).pointerEvents === "none";
      return sampleAxis(box.left, box.right).some((x) => sampleAxis(box.top, box.bottom).some((y) => {
        const hit = document.elementFromPoint(x, y);
        // A decorative icon can pass the hit through to its own button or wrapper.
        return hit && control.contains(hit) &&
          (node.contains(hit) || (passesPointer && hit.contains(node)));
      }));
    });
    if (!exposed) return "like-hit-blocked";

    // The original native toggle can be on a page without a main landmark.
    const nativeToggle = control.matches("button[aria-pressed]") && innerMarkers.length;
    const main = control.closest('main, [role="main"]');
    if (control.parentElement?.closest(button) || control.closest("header")) return "like-context";

    const secondary = /\b(comments?|repl(?:y|ies)|recommend(?:ed|ations?)?|related|you may (?:also )?like|komentar|balasan|rekomendasi|terkait)\b/i;
    const isSecondary = (node) => {
      if (node.matches('aside, nav, footer, [role="complementary"], [role="navigation"]')) return true;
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
        return isOtherPost(node) ? "like-post-conflict" : "like-no-local-linkage";
      }
      ancestors.push(node);
    }
    if (!nativeToggle && !main) return "like-no-local-linkage";

    const collection = 'ul, ol, [role="list"], [role="feed"]';
    const item = 'li, [role="listitem"]';
    const entry = 'article, [role="article"], ' + item;

    // Look for the smallest shared container of the control and one visible
    // primary video within this page branch. Keep photo and legacy checks when
    // that local relationship cannot be established.
    const pageBranch = ancestors.at(-1);
    const videos = location.pathname.includes("/video/") ?
      [...pageBranch.querySelectorAll("video")] : [];
    const primaryVideos = videos.filter((video) => !secondaryRegion(video) && visible(video));
    if (primaryVideos.length > 1) return "like-context";
    const [video] = primaryVideos;
    const player = video && ancestors.find((node) => node.contains(video));
    const controlEntry = control.closest(entry);
    const controlCollection = control.closest(collection);
    if (player && (video.closest(entry) !== controlEntry ||
        video.closest(collection) !== controlCollection)) return "like-context";
    const localPlayer = player && player !== main && player !== pageBranch &&
      !player.contains(controlCollection);
    const authorPath = "/" + location.pathname.split("/")[1];
    const linkedPlayer = localPlayer && [...player.querySelectorAll("a[href]")].some((link) =>
      link.origin === location.origin && !link.username && !link.password &&
      (matchesTarget(link) || clean(link.pathname) === authorPath) &&
      link.closest(entry) === controlEntry && link.closest(collection) === controlCollection &&
      !secondaryRegion(link) && visible(link));

    const scoped = 'article, section, [role="article"], [role="group"], [role="region"]';
    // Video layouts also need conflict checks in ordinary divs. A conflicting
    // link inside the local player is always ambiguous.
    const scopes = videos.length ? [pageBranch] : ancestors.filter((node) => node.matches(scoped));
    let needsLocalLinkage = Boolean(controlCollection || control.closest(item));
    for (const scope of scopes) {
      for (const link of scope.querySelectorAll("a[href]")) {
        if (!isOtherPost(link)) continue;
        const region = secondaryRegion(link.parentElement);
        if (!region || player?.contains(region) || region.contains(player || control)) {
          return "like-post-conflict";
        }
        needsLocalLinkage = true;
      }
    }
    if (needsLocalLinkage && !linkedPlayer) return "like-no-local-linkage";
    if ((control.hasAttribute("role") && control.getAttribute("role") !== "button") ||
        control.matches(':disabled, [aria-disabled="true"]')) return "like-state-unknown";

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
