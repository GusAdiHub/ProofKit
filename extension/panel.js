import { formPage } from "./form.js";
import { inspectSocial, suggest, target } from "./targets.js";

const byId = (id) => document.getElementById(id);
const formId = Number(location.hash.slice(1));
const panel = await chrome.tabs.getCurrent();
const session = crypto.randomUUID().replaceAll("-", "");
const rows = [];
let snapshot;
let socialId;
let storageTab;
let active = false;
let approval;
let activation;
let attempted = false;

function message(text) {
  byId("status").textContent = text;
}

function element(parent, tag, text = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

async function inject(tabId, func, ...args) {
  const [response] = await chrome.scripting.executeScript({ target: { tabId }, func, args });
  if (response?.result == null) throw new Error("Halaman berubah, diblokir, atau tidak kompatibel. Periksa secara manual.");
  return response.result;
}

async function focus(id) {
  await chrome.tabs.update(id, { active: true });
}

function drawRow(field, index, profiles) {
  const box = element(byId("fields"), "article");
  const label = element(box, "label", field.label || "Kolom tanpa judul");
  const row = { index, box, files: [], field };
  rows.push(row);
  if (field.kind === "upload") {
    const suggestion = suggest(field, profiles);
    element(box, "small", field.text);
    const action = element(box, "select");
    action.setAttribute("aria-label", "Jenis tugas");
    action.add(new Option("Tangani manual", ""));
    action.add(new Option("Follow", "follow"));
    action.add(new Option("Like", "like"));
    action.value = suggestion.type;
    const input = element(box, "textarea");
    input.rows = 2;
    input.placeholder = "URL Instagram atau TikTok";
    input.value = suggestion.urls.join("\n");
    input.id = "target-" + index;
    label.htmlFor = input.id;
    const countLabel = element(box, "label", "Jumlah bukti ");
    const count = element(countLabel, "input");
    count.type = "number";
    count.min = 1;
    count.max = 5;
    count.value = suggestion.count;
    Object.assign(row, { action, input, count, top: suggestion.top });
  } else if (field.kind === "text" || field.kind === "radio") {
    const input = element(label, field.kind === "text" ? "input" : "select");
    if (field.kind === "radio") {
      input.add(new Option("Isi sendiri", ""));
      field.options.forEach((value) => input.add(new Option(value, value)));
    } else {
      input.type = "text";
      input.placeholder = "Kosongkan jika ingin mengisi sendiri";
      input.autocomplete = "off";
    }
    row.value = input;
  } else {
    element(box, "small", "Periksa sendiri di formulir");
  }
  row.status = element(box, "small");
}

function buildPlan() {
  const planned = [];
  const seen = new Set();
  for (const row of rows) {
    if (!row.action?.value) continue;
    const urls = row.input.value.trim().split(/\s+/).map(target);
    const count = row.count.valueAsNumber;
    if (urls.some((url) => !url) || !row.count.checkValidity() || !Number.isInteger(count)) {
      throw new Error("Periksa URL dan jumlah bukti untuk " + row.field.label);
    }
    const grid = row.top && row.action.value === "like" && urls.length === 1 && urls[0].type === "follow";
    if (!grid && (urls.length !== count || urls.some((url) => url.type !== row.action.value))) {
      throw new Error("Masukkan satu URL per target sesuai jumlah dan jenis bukti untuk " + row.field.label);
    }
    for (const item of urls) {
      const key = row.action.value + item.url;
      if (seen.has(key)) throw new Error("Periksa URL ganda di daftar target.");
      seen.add(key);
      planned.push({ row, item, grid });
    }
  }
  return planned;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
function checkActive() {
  if (!active) throw new Error("Proses dihentikan.");
}

chrome.runtime.onMessage.addListener((request, sender, reply) => {
  if (sender.id === chrome.runtime.id && active && request.activate === socialId) {
    activation?.();
    reply(true);
  } else reply(false);
});

async function openTarget(item) {
  checkActive();
  const current = socialId && await chrome.tabs.get(socialId).catch(() => null);
  if (current && !target(current.url)) {
    throw new Error("Tab sosial berpindah ke login atau halaman lain. Periksa manual.");
  }
  if (!current) {
    socialId = (await chrome.tabs.create({ url: "about:blank", windowId: panel.windowId })).id;
  }
  if (target(current?.url)?.url !== item.url) {
    await chrome.tabs.update(socialId, { url: item.url, active: true });
  } else await focus(socialId);
  const deadline = Date.now() + 20000;
  while (Date.now() < deadline) {
    await sleep(350);
    checkActive();
    const tab = await chrome.tabs.get(socialId);
    if (!tab.active) throw new Error("Tab target harus aktif.");
    if (tab.status !== "complete" || tab.pendingUrl || tab.url === "about:blank") continue;
    if (!tab.url) {
      await chrome.action.setBadgeText({ tabId: socialId, text: "Izin" });
      try {
        await new Promise((resolve, reject) => {
          const timer = setTimeout(() => reject(new Error("Waktu izin habis.")), 60000);
          activation = () => { clearTimeout(timer); resolve(); };
        });
      } finally {
        activation = null;
        await chrome.action.setBadgeText({ tabId: socialId, text: "" });
      }
      checkActive();
    }
    return;
  }
  throw new Error("Halaman target belum siap.");
}

async function observe(item, grid) {
  const start = Date.now();
  while (Date.now() - start < 45000) {
    checkActive();
    const result = await inject(socialId, inspectSocial, item, grid);
    if (Array.isArray(result) && result.length) return result;
    if (result === "positive") return result;
    if (result === "pending") throw new Error("Requested masih menunggu persetujuan.");
    if (result === "blocked" || result === "changed") {
      throw new Error("Target berubah atau muncul dialog, login, atau challenge. Proses dihentikan.");
    }
    if (result !== "negative" && Date.now() - start > 5000) break;
    await sleep(900);
  }
  throw new Error("Status atau grid belum pasti. Gunakan bukti manual.");
}

async function choosePosts(row, profile) {
  const links = await observe(profile, true);
  const urls = new Set();
  for (const link of links) {
    const post = target(link);
    if (post?.platform === profile.platform && post.type === "like") urls.add(post.url);
  }
  checkActive();
  row.input.value = [...urls].slice(0, row.count.valueAsNumber).join("\n");
  row.input.rows = row.count.valueAsNumber;
  row.input.disabled = false;
  byId("approval").hidden = false;
  await focus(panel.id);
  row.input.focus();
  await new Promise((resolve) => { approval = resolve; });
  approval = null;
  checkActive();
  row.input.disabled = true;
  byId("approval").hidden = true;
  const posts = buildPlan().filter((step) => step.row === row);
  if (posts.some((step) => step.grid || step.item.platform !== profile.platform)) {
    throw new Error("Periksa daftar postingan.");
  }
  return posts;
}

async function capture(item) {
  await observe(item, false);
  await sleep(650);
  checkActive();
  const tab = await chrome.tabs.get(socialId);
  if (!tab.active || tab.windowId !== panel.windowId || tab.pendingUrl ||
      await inject(socialId, inspectSocial, item, false) !== "positive") {
    throw new Error("Status belum stabil.");
  }
  let changed = false;
  const invalidate = () => { changed = true; };
  const onUpdate = (id, fields) => {
    if (id === socialId && (fields.url || fields.status === "loading")) invalidate();
  };
  chrome.tabs.onActivated.addListener(invalidate);
  chrome.tabs.onUpdated.addListener(onUpdate);
  try {
    checkActive();
    const data = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
    const after = await chrome.tabs.get(socialId);
    if (await inject(socialId, inspectSocial, item, false) !== "positive" ||
        changed || !after.active || after.pendingUrl || tab.url !== after.url) {
      throw new Error("Tab berubah saat pengambilan. Gambar dibuang.");
    }
    return data;
  } finally {
    chrome.tabs.onActivated.removeListener(invalidate);
    chrome.tabs.onUpdated.removeListener(onUpdate);
  }
}

async function storeFrame(data, platform, group) {
  if (location.href !== "http://127.0.0.1:8086/manual.html") return false;
  const blob = await (await fetch(data)).blob();
  const response = await fetch("/api/evidence/extension/" + platform + "?group=" + group, {
    method: "POST", body: blob, redirect: "error", signal: AbortSignal.timeout(15000),
  });
  return response.status === 201 && (await response.json()).mode === "extension";
}

async function collect(row, item) {
  const data = await capture(item);
  checkActive();
  const group = [session, item.type, row.index, row.files.length + 1].join("_");
  const name = group + ".png";
  row.files.push({ name, data, url: item.url });
  const image = element(row.box, "img");
  image.src = data;
  image.alt = item.url;
  const link = element(row.box, "a", "Unduh " + name + " · " + item.url);
  link.href = data;
  link.download = name;
  const saved = await inject(storageTab, storeFrame, data, item.platform, group).catch(() => false);
  element(row.box, "small", saved ? "Tersimpan di VM" : "Penyimpanan VM gagal. Unduh sebelum menutup tab.");
}

function controls(busy) {
  byId("start").disabled = busy || attempted;
  byId("stop").hidden = !active;
  byId("return").disabled = busy;
  byId("dummy").disabled = busy || attempted;
  byId("dummy").checked = false;
  byId("fill").disabled = true;
  for (const row of rows) {
    for (const field of [row.input, row.action, row.count, row.value]) {
      if (field) field.disabled = busy || attempted || (row.files.length > 0 && field !== row.value);
    }
  }
}

async function run() {
  const queue = buildPlan();
  if (!queue.length) throw new Error("Pilih minimal satu target.");
  active = true;
  controls(true);
  try {
    const url = "http://127.0.0.1:8086/manual.html";
    const [storage] = await chrome.tabs.query({ url, windowId: panel.windowId });
    storageTab = storage?.id ?? (await chrome.tabs.create({ url, active: false, windowId: panel.windowId })).id;
    const deadline = Date.now() + 10000;
    while ((await chrome.tabs.get(storageTab)).status !== "complete" && Date.now() < deadline) {
      checkActive();
      await sleep(300);
    }
    if (!await inject(storageTab, () => location.href === "http://127.0.0.1:8086/manual.html" &&
        !!document.getElementById("share"))) {
      throw new Error("Periksa tunnel SSH ProofKit.");
    }
    while (queue.length) {
      const { row, item, grid } = queue.shift();
      if (row.files.some((file) => file.url === item.url)) continue;
      byId("progress").textContent = row.field.label + " · " + item.url;
      await openTarget(item);
      if (grid) queue.unshift(...await choosePosts(row, item));
      else await collect(row, item);
    }
    message("Periksa hasil per kolom sebelum melanjutkan.");
  } finally {
    active = false;
    byId("approval").hidden = true;
    controls(false);
    await focus(panel.id);
  }
}

byId("start").onclick = () => run().catch((error) => message(error.message));
byId("stop").onclick = () => {
  active = false;
  activation?.();
  approval?.();
};
byId("confirm").onclick = () => approval?.();
byId("return").onclick = () => focus(formId).catch(() => message("Tab form sudah ditutup."));
byId("fields").oninput = () => {
  byId("dummy").checked = false;
  byId("fill").disabled = true;
};
byId("dummy").onchange = () => { byId("fill").disabled = !byId("dummy").checked; };
byId("fill").onclick = async () => {
  if (active || attempted || !byId("dummy").checked) return;
  const entries = [];
  for (const row of rows) {
    if (row.value?.value) entries.push({ index: row.index, value: row.value.value });
    if (row.files.length && row.files.length === row.count.valueAsNumber) {
      entries.push({ index: row.index, files: row.files });
    }
  }
  if (!entries.length) return message("Isi nilai atau siapkan bukti lengkap dahulu.");
  attempted = true;
  controls(true);
  try {
    const results = await inject(formId, formPage, { ...snapshot, entries });
    for (const result of results) rows[result.index].status.textContent = result.status;
    message("Tinjau hasil di form. Lengkapi kolom yang belum terisi secara manual.");
  } catch {
    message("Hasil belum pasti. Periksa tab form dan lanjutkan manual.");
  } finally {
    controls(false);
  }
};

try {
  snapshot = await inject(formId, formPage);
  if (!snapshot.fields.length) throw new Error("Tidak ada pertanyaan terbaca.");
  byId("title").textContent = snapshot.title;
  byId("url").textContent = snapshot.url;
  const profiles = new Map();
  for (const field of snapshot.fields.filter((field) => field.kind === "upload")) {
    const suggestion = suggest(field, new Map());
    if (suggestion.type !== "follow" || suggestion.urls.length !== 1) continue;
    const url = suggestion.urls[0];
    const handle = new URL(url).pathname.split("/")[1].replace(/^@/, "").toLowerCase();
    profiles.set(handle, profiles.has(handle) ? null : url);
  }
  snapshot.fields.forEach((field, index) => drawRow(field, index, profiles));
  byId("review").hidden = false;
  message("Saat dimulai, ProofKit membuka penyimpanan VM lewat SSH dan menyimpan gambar terverifikasi di sana. Klik ikon ProofKit saat muncul badge Izin di tab sosial. Biarkan tab target aktif hingga 45 detik.");
} catch {
  message("Tutup panel ini. Buka halaman responden Google Form, lalu klik ikon ProofKit. Jika ada challenge atau login ditolak, gunakan jalur manual.");
}
