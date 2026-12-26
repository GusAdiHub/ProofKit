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
  const top = /\b(top|teratas)\b/i.test(field.label) && !/terbaru|latest/i.test(field.label);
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
  return { type, urls, top, count: count ? Number(count[1]) : Math.max(urls.length, 1) };
}

// This function is serialized by chrome.scripting. Never interact with social controls.
export function inspectSocial(task, grid) {
  const clean = (value) => value.replace(/\/$/, "");
  if (clean(location.origin + location.pathname) !== clean(task.url) || document.hidden) return "changed";
  const visible = (node) => {
    const rect = node.getBoundingClientRect();
    if (!rect.width || !rect.height || !node.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
    const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
    return hit && node.contains(hit);
  };
  if (document.querySelector('iframe[src*="captcha"], iframe[src*="arkoselabs"], input[type=password], #captcha_container, .captcha_verify_container, [data-e2e=captcha]') ||
      [...document.querySelectorAll('[role=dialog],[aria-modal=true]')].some((node) => node.getClientRects().length)) return "blocked";
  const ig = task.platform === "instagram";
  if (grid || task.type === "follow") {
    const handle = location.pathname.split("/")[1].replace(/^@/, "").toLowerCase();
    const headings = document.querySelectorAll("header h2, header h1, main h1, [data-e2e=user-title]");
    if (![...headings].some((node) => visible(node) && node.innerText.trim().replace(/^@/, "").toLowerCase() === handle)) return "unknown";
  }
  if (grid) {
    const selector = ig ? 'main a[href*="/p/"],main a[href*="/reel/"]' :
      '[data-e2e=user-post-item] a[href],main a[href*="/video/"]';
    return [...document.querySelectorAll(selector)].filter(visible).slice(0, 15).map((a) => a.href);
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
