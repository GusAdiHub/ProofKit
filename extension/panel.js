import { formPage } from "./form.js";
import { inspectSocial, suggest, target } from "./targets.js";

const byId = (id) => document.getElementById(id);
const version = chrome.runtime.getManifest().version;
document.querySelector("header strong").textContent = "ProofKit " + version;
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
let waitingUrl;
let attempted = false;
let uploadStartedAt;
let lastCaptureAt = -Infinity;

function message(text) {
  byId("status").textContent = text;
}

function progress(text, error = false) {
  const status = byId("progress");
  status.hidden = false;
  status.toggleAttribute("data-error", error);
  status.textContent = text;
}

function uploadStatus(text) {
  const status = byId("upload-status");
  status.hidden = false;
  status.textContent = text;
}

function logUpload(text, index) {
  const elapsed = ((performance.now() - uploadStartedAt) / 1000).toFixed(1);
  const line = (Number.isInteger(index) ? "Kolom " + (index + 1) + " · " : "") + text;
  const log = byId("upload-log-lines");
  log.append(document.createTextNode("+" + elapsed + " dtk · " + line + "\n"));
  log.scrollTop = log.scrollHeight;
  uploadStatus(line);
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
    count.max = 10;
    count.value = suggestion.count;
    const gridLabel = element(box, "label");
    const fromGrid = element(gridLabel, "input");
    fromGrid.type = "checkbox";
    fromGrid.checked = suggestion.top;
    gridLabel.append(" Pilih postingan dari grid profil");
    gridLabel.hidden = action.value !== "like";
    action.onchange = () => { gridLabel.hidden = action.value !== "like"; };
    Object.assign(row, { action, input, count, fromGrid });
  } else if (field.kind === "checkbox") {
    label.id = "question-" + index;
    const group = element(box, "div");
    group.setAttribute("role", "group");
    group.setAttribute("aria-labelledby", label.id);
    row.checks = field.options.map((value) => {
      const choice = element(group, "label");
      const input = element(choice, "input");
      input.type = "checkbox";
      input.value = value;
      choice.append(" " + value);
      return input;
    });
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
    const urls = row.input.value.trim().split(/\s+/).filter(Boolean).map(target);
    const count = row.count.valueAsNumber;
    const label = row.field.label;
    const kind = row.action.value === "like" ? "URL postingan" : "URL profil";
    if (!row.count.checkValidity() || !Number.isInteger(count)) {
      throw new Error(label + ". Jumlah bukti harus 1–" + row.count.max + ".");
    }
    if (urls.some((url) => !url)) {
      throw new Error(label + ". Periksa tautannya. Masukkan " + kind + " Instagram atau TikTok yang diawali https://.");
    }
    const grid = row.fromGrid.checked && row.action.value === "like" && urls.length === 1 && urls[0].type === "follow";
    if (!grid && (urls.length !== count || urls.some((url) => url.type !== row.action.value))) {
      const valid = urls.filter((url) => url.type === row.action.value).length;
      const profile = row.action.value === "like" && urls.length === 1 && urls[0].type === "follow";
      throw new Error(label + ". Perlu " + count + " " + kind + " (" + valid + " terbaca). " +
        (profile ? "Centang Pilih postingan dari grid profil, atau masukkan URL postingan satu per baris." :
          "Masukkan satu URL per baris."));
    }
    for (const item of urls) {
      const key = item.platform === "instagram" && item.type === "like"
        ? "instagram-post:" + new URL(item.url).pathname.split("/").at(-2)
        : row.action.value + item.url;
      if (seen.has(key)) throw new Error(label + ". Target ini sudah ada di daftar: " + item.url);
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
  if (uploadStartedAt !== undefined && request.trace === session && sender.id === chrome.runtime.id &&
      sender.tab?.id === formId && sender.frameId === 0 && typeof request.text === "string") {
    logUpload(request.text, request.index);
    reply(true);
    return;
  }
  if (sender.id === chrome.runtime.id && active && request.activate === socialId) {
    activation?.();
    reply(true);
    return;
  }
  reply(false);
  if (sender.id === chrome.runtime.id && request.activate === formId && snapshot?.diagnostic) {
    // The user may have closed the picker since this read-only check.
    location.reload();
  }
});

async function openTarget(item) {
  checkActive();
  const current = socialId && await chrome.tabs.get(socialId).catch(() => null);
  const resume = current && waitingUrl === item.url && !current.url;
  if (current && !resume && !target(current.url)) {
    throw new Error("Tab sosial berpindah ke login atau halaman lain. Periksa manual.");
  }
  if (!current) {
    socialId = (await chrome.tabs.create({ url: "about:blank", windowId: panel.windowId })).id;
  }
  if (!resume && target(current?.url)?.url !== item.url) {
    await chrome.tabs.update(socialId, { url: item.url, active: true });
  } else await focus(socialId);
  const deadline = Date.now() + 20000;
  while (Date.now() < deadline) {
    checkActive();
    const tab = await chrome.tabs.get(socialId);
    if (!tab.active) throw new Error("Tab target harus aktif.");
    if (tab.status !== "complete" || tab.pendingUrl || tab.url === "about:blank") {
      await sleep(150);
      continue;
    }
    if (!tab.url) {
      waitingUrl = item.url;
      message("Di tab target, klik ikon P ProofKit dalam 60 detik untuk memberi izin sementara.");
      await chrome.action.setBadgeText({ tabId: socialId, text: "Izin" });
      try {
        await new Promise((resolve, reject) => {
          const timer = setTimeout(() => reject(new Error("Izin belum diterima. Klik Setujui target dan mulai lagi. Di tab target, klik ikon P ProofKit dalam 60 detik.")), 60000);
          activation = () => { clearTimeout(timer); resolve(); };
        });
      } finally {
        activation = null;
        await chrome.action.setBadgeText({ tabId: socialId, text: "" });
      }
      checkActive();
    }
    waitingUrl = null;
    const ready = await chrome.tabs.get(socialId);
    // inspectSocial verifies the exact post code in the loaded document before capture.
    const loaded = target(ready.url);
    if (!ready.active || !loaded || loaded.type !== item.type || loaded.platform !== item.platform) {
      throw new Error("Periksa izin dan alamat tab target. Proses dihentikan.");
    }
    message("Memeriksa tab target. Biarkan tab itu aktif di jendelanya. Kamu bisa bekerja di jendela lain.");
    return;
  }
  throw new Error("Halaman target belum siap.");
}

async function observe(item, grid, count = 1) {
  let previous = "";
  const start = Date.now();
  while (Date.now() - start < 45000) {
    checkActive();
    const result = await inject(socialId, inspectSocial, item, grid, count);
    if (grid && Array.isArray(result)) {
      const key = JSON.stringify(result.slice(0, count));
      const stable = result.length && key === previous;
      if (stable && (result.length >= count || Date.now() - start >= 10000)) return result;
      previous = key;
    } else if (grid) {
      previous = "";
    }
    if (result === "positive") return result;
    if (result === "pending") throw new Error("Requested masih menunggu persetujuan.");
    if (result === "hidden") throw new Error("Tab target tidak terlihat. Kembalikan jendela Brave dan pilih tab target.");
    if (result === "changed") throw new Error("Alamat halaman tidak cocok dengan target yang disetujui. Periksa tab target.");
    if (result === "challenge") throw new Error("Login atau verifikasi terdeteksi. Hentikan dan gunakan jalur manual.");
    if (result === "blocked") throw new Error("Ada dialog di tab target. Periksa sendiri. Jika muncul verifikasi, hentikan proses.");
    if (grid && Date.now() - start > 10000) {
      throw new Error("Grid profil belum terbaca. Pastikan tab profil menampilkan postingan, atau masukkan URL postingan satu per baris.");
    }
    if (!grid && result !== "negative" && Date.now() - start > 5000) break;
    const elapsed = Date.now() - start;
    await sleep(grid ? 900 : elapsed < 2500 ? 250 : 750);
  }
  throw new Error("Status " + (item.type === "like" ? "Like" : "Follow") +
    " belum terverifikasi. Pastikan tombol terlihat atau gunakan bukti manual.");
}

async function choosePosts(row, profile) {
  const count = row.count.valueAsNumber;
  row.status.textContent = "Membaca " + count + " postingan teratas dari profil…";
  const links = await observe(profile, true, count);
  const urls = new Set();
  for (const link of links) {
    const post = target(link);
    if (post?.platform === profile.platform && post.type === "like") urls.add(post.url);
  }
  checkActive();
  if (!urls.size) throw new Error("Tidak ada tautan postingan yang cocok di profil.");
  row.status.textContent = Math.min(count, urls.size) + " dari " + count +
    " tautan terbaca. Periksa urutan termasuk postingan yang disematkan." +
    (urls.size < count ? " Tambahkan URL postingan yang kurang, satu per baris, sebelum menyetujui." : "");
  row.input.value = [...urls].slice(0, count).join("\n");
  row.input.rows = row.count.valueAsNumber;
  row.input.disabled = false;
  row.box.append(byId("approval"));
  byId("approval").hidden = false;
  await focus(panel.id);
  row.input.focus();
  byId("approval").scrollIntoView({ block: "center" });
  await new Promise((resolve) => { approval = resolve; });
  approval = null;
  checkActive();
  row.input.disabled = true;
  byId("approval").hidden = true;
  const posts = buildPlan().filter((step) => step.row === row);
  if (posts.some((step) => step.grid || step.item.platform !== profile.platform)) {
    throw new Error("Periksa daftar postingan.");
  }
  row.status.textContent = "Daftar disetujui.";
  return posts;
}

async function capture(item) {
  await observe(item, false);
  // Keep rapid captures spaced even if the next post loads from cache.
  await sleep(Math.max(300, 550 - (performance.now() - lastCaptureAt)));
  checkActive();
  const windowId = panel.windowId;
  let changed = false;
  const onActivate = (info) => {
    if (info.windowId === windowId) changed = true;
  };
  const onUpdate = (id, fields) => {
    if (id === socialId && (fields.url || fields.status === "loading")) changed = true;
  };
  chrome.tabs.onActivated.addListener(onActivate);
  chrome.tabs.onUpdated.addListener(onUpdate);
  try {
    const tab = await chrome.tabs.get(socialId);
    if (!tab.active || tab.windowId !== windowId || tab.pendingUrl ||
        await inject(socialId, inspectSocial, item, false) !== "positive" || changed) {
      throw new Error("Status belum stabil. Pastikan tab target aktif di jendelanya.");
    }
    checkActive();
    lastCaptureAt = performance.now();
    const data = await chrome.tabs.captureVisibleTab(windowId, { format: "png" });
    const after = await chrome.tabs.get(socialId);
    if (await inject(socialId, inspectSocial, item, false) !== "positive" ||
        changed || !after.active || after.windowId !== windowId || after.pendingUrl || tab.url !== after.url) {
      throw new Error("Tab berubah saat pengambilan. Gambar dibuang.");
    }
    return data;
  } finally {
    chrome.tabs.onActivated.removeListener(onActivate);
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
    for (const field of [row.input, row.action, row.count, row.fromGrid, row.value, ...(row.checks || [])]) {
      if (field) field.disabled = busy || attempted || (row.files.length > 0 && field !== row.value);
    }
  }
}

async function run() {
  progress("Memeriksa daftar target…");
  const queue = buildPlan();
  if (!queue.length) throw new Error("Pilih minimal satu target.");
  active = true;
  controls(true);
  try {
    const url = "http://127.0.0.1:8086/manual.html";
    progress("Memeriksa koneksi ke penyimpanan VM…");
    const [storage] = await chrome.tabs.query({ url, windowId: panel.windowId });
    storageTab = storage?.id ?? (await chrome.tabs.create({ url, active: false, windowId: panel.windowId })).id;
    const deadline = Date.now() + 10000;
    while ((await chrome.tabs.get(storageTab)).status !== "complete" && Date.now() < deadline) {
      checkActive();
      await sleep(300);
    }
    if (!await inject(storageTab, () => location.href === "http://127.0.0.1:8086/manual.html" &&
        !!document.getElementById("share")).catch(() => false)) {
      throw new Error("Penyimpanan VM belum bisa dibuka. Aktifkan tunnel SSH, lalu cek " + url + " di Brave.");
    }
    while (queue.length) {
      const { row, item, grid } = queue.shift();
      if (row.files.some((file) => file.url === item.url)) continue;
      progress("Membuka target " + row.field.label + " · " + item.url);
      try {
        await openTarget(item);
        if (grid) queue.unshift(...await choosePosts(row, item));
        else {
          await collect(row, item);
          row.status.textContent = row.files.length + " dari " + row.count.valueAsNumber + " bukti diambil.";
        }
      } catch (error) {
        row.status.textContent = error.message;
        row.status.scrollIntoView({ block: "center" });
        throw error;
      }
    }
    progress("Pengambilan selesai. Periksa hasil per kolom sebelum melanjutkan.");
  } finally {
    active = false;
    byId("approval").hidden = true;
    controls(false);
    await focus(panel.id);
  }
}

byId("start").onclick = () => run().catch((error) => progress(error.message, true));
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
byId("copy-upload-log").onclick = async () => {
  const log = byId("upload-log-lines");
  try {
    await navigator.clipboard.writeText(log.textContent);
    byId("copy-upload-log").textContent = "Log tersalin";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(log);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    byId("copy-upload-log").textContent = "Tekan Cmd+C atau Ctrl+C";
  }
};
byId("fill").onclick = async () => {
  if (active || attempted || !byId("dummy").checked) return;
  const entries = [];
  const incomplete = [];
  for (const row of rows) {
    const values = row.checks?.filter((node) => node.checked).map((node) => node.value);
    if (values?.length) entries.push({ index: row.index, values });
    if (row.value?.value) entries.push({ index: row.index, value: row.value.value });
    if (row.files.length && row.files.length === row.count.valueAsNumber) {
      entries.push({ index: row.index, files: row.files });
    } else if (row.action?.value) {
      incomplete.push(row);
    }
  }
  if (!entries.length) return uploadStatus("Isi nilai atau siapkan bukti lengkap dahulu.");
  attempted = true;
  controls(true);
  uploadStartedAt = performance.now();
  byId("upload-log").hidden = false;
  byId("upload-log").open = true;
  const uploads = entries.filter((entry) => entry.files);
  logUpload(uploads.length + " kolom upload siap diproses.");
  for (const row of incomplete) {
    const text = "Dilewati karena bukti belum lengkap (" + row.files.length + "/" + row.count.valueAsNumber + ").";
    logUpload(text, row.index);
    row.status.textContent = text;
  }
  try {
    for (const entry of uploads) rows[entry.index].status.textContent = "Belum diproses. Periksa kolom ini di form.";
    if (uploads.length) {
      message("Tunggu proses upload di tab form. Jangan ubah kolom atau kirim formulir selama proses berjalan.");
      await focus(formId);
    }
    const results = await inject(formId, formPage, { ...snapshot, entries, trace: session });
    for (const result of results) rows[result.index].status.textContent = result.status;
    const finished = new Set(results.map((result) => result.index));
    for (const entry of uploads.filter((entry) => !finished.has(entry.index))) {
      const text = "Belum diproses karena antrean berhenti di kolom sebelumnya.";
      rows[entry.index].status.textContent = text;
      logUpload(text, entry.index);
    }
    logUpload("Tinjau hasil di Google Form sebelum melengkapi kolom yang masih kurang.");
    message("Tinjau hasil di form. Lengkapi kolom yang belum terisi secara manual.");
  } catch {
    logUpload("Respons form terputus atau hasil belum pasti. Periksa lampiran yang sudah muncul sebelum unggah manual.");
    message("Hasil belum pasti. Periksa tab form dan lanjutkan manual.");
  } finally {
    uploadStartedAt = undefined;
    controls(false);
  }
};

async function readForm() {
  snapshot = await inject(formId, formPage);
  if (snapshot.diagnostic) {
    byId("title").textContent = "Cek dialog upload";
    const report = "ProofKit " + version + " · " + snapshot.diagnostic;
    message(snapshot.diagnostic);
    const copy = element(byId("fields"), "button", "Salin hasil pemeriksaan");
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(report);
        copy.textContent = "Tersalin";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(byId("status"));
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copy.textContent = "Tekan Cmd+C atau Ctrl+C";
      }
    };
    element(byId("fields"), "p", "Untuk membuka panel isi link, klik Kembali ke form, tutup dialog Insert file, lalu klik ikon ProofKit di tab Google Form.");
    return;
  }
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
}

readForm().catch(() => {
  message("Tutup panel ini. Buka halaman responden Google Form, lalu klik ikon ProofKit. Jika ada challenge atau login ditolak, gunakan jalur manual.");
});
