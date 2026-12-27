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
  const selector = task.type === "follow" ?
    (ig ? 'header button, header [role=button]' : '[data-e2e=follow-button]') :
    (ig ? 'main section:has(svg:is([aria-label="Comment" i],[aria-label="Komentar" i])) svg[aria-label]' :
      'button[aria-pressed]:has([data-e2e=like-icon])');
  const labels = [...document.querySelectorAll(selector)].filter(visible).map((node) => {
    if (task.type === "follow") return node.innerText.trim().toLowerCase();
    return node.getAttribute(ig ? "aria-label" : "aria-pressed").toLowerCase();
  });
  let positive = ig ? ["unlike", "batal suka", "batal menyukai"] : ["true"];
  let negative = ig ? ["like", "suka"] : ["false"];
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
