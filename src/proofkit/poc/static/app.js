// Kontrol halaman uji Gate 1. Semua aksi aplikasi bersifat read-only terhadap media sosial.
import { connectScreen } from "/vnc.js";

const $ = (id) => document.getElementById(id);
const result = $("result");

function show(data) {
  result.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    method: options.body ? "POST" : options.method || "GET",
    headers: options.body ? { "Content-Type": "application/json" } : {},
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
  return data;
}

async function run(button, task) {
  button.disabled = true;
  try {
    show(await task());
  } catch (error) {
    show(`Gagal: ${error.message}`);
  } finally {
    button.disabled = false;
    refresh();
  }
}

function renderStatus(status) {
  if (!status.running) {
    $("browser-status").textContent = "Tidak berjalan";
    return;
  }
  const tabs = Object.entries(status.tabs)
    .map(([role, tab]) => `${role}: ${tab.host || "-"}${tab.path || ""} (${tab.gate})`)
    .join(" · ");
  $("browser-status").textContent = `Berjalan${tabs ? " — " + tabs : ""}`;
}

async function renderEvidence() {
  const items = await api("/api/evidence");
  const list = $("evidence");
  list.replaceChildren(
    ...items.map(({ platform, name }) => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = `/api/evidence/${platform}/${name}`;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = `${platform}/${name}`;
      li.append(a);
      return li;
    }),
  );
  if (!items.length) list.innerHTML = '<li class="muted">Belum ada</li>';
}

async function refresh() {
  try {
    renderStatus(await api("/api/browser"));
    await renderEvidence();
  } catch (error) {
    $("browser-status").textContent = `API tidak tersedia: ${error.message}`;
  }
}

$("start").addEventListener("click", (e) => run(e.currentTarget, () => api("/api/browser/start", { body: {} })));
$("stop").addEventListener("click", (e) => run(e.currentTarget, () => api("/api/browser/stop", { body: {} })));
$("clear").addEventListener("click", (e) => {
  if (!confirm("Hapus seluruh sesi login (Google/IG/TikTok) di profil browser server?")) return;
  run(e.currentTarget, () => api("/api/browser/clear-session", { body: { confirm: true } }));
});
$("open-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const url = $("open-url").value;
  $("observe-url").value ||= url;
  run(e.submitter, () => api("/api/browser/open", { body: { url } }));
});
$("observe-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const body = { action: $("observe-action").value, url: $("observe-url").value, capture: $("observe-capture").checked };
  run(e.submitter, () => api("/api/observe", { body }));
});
$("form-read").addEventListener("click", (e) => run(e.currentTarget, () => api("/api/form")));

const screen = connectScreen($("screen"), (text, ok) => {
  $("vnc-status").textContent = `VNC: ${text}`;
  $("vnc-status").classList.toggle("ok", ok);
});
$("vnc-reconnect").addEventListener("click", () => screen.reconnect());

refresh();
