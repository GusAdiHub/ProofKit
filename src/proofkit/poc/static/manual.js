const byId = (id) => document.getElementById(id);
const live = byId("live");
const preview = byId("preview");
const statusText = byId("status");
let screenshot = null;

function displayControls(state) {
  byId("share").hidden = state !== "idle";
  byId("stop").hidden = state !== "live";
  byId("capture").hidden = state !== "live";
  live.hidden = state !== "live";
  preview.hidden = !screenshot;
  byId("save").hidden = state !== "review";
  byId("discard").hidden = state !== "review";
}

function stopSharing() {
  live.srcObject?.getTracks().forEach((track) => track.stop());
  live.srcObject = null;
}

function reset(message) {
  stopSharing();
  if (screenshot) URL.revokeObjectURL(preview.src);
  preview.removeAttribute("src");
  screenshot = null;
  displayControls("idle");
  statusText.textContent = message;
}

byId("share").onclick = async () => {
  if (!navigator.mediaDevices?.getDisplayMedia) {
    statusText.textContent = "Buka ProofKit di Brave atau Chrome desktop melalui localhost atau HTTPS.";
    return;
  }
  displayControls("waiting");
  statusText.textContent = "Pilih satu tab Instagram di dialog browser.";
  try {
    const stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: "browser" },
      audio: false,
      selfBrowserSurface: "exclude",
      surfaceSwitching: "exclude",
      monitorTypeSurfaces: "exclude",
    });
    live.srcObject = stream;
    const track = stream.getVideoTracks()[0];
    if (track.getSettings().displaySurface !== "browser") {
      reset("Pilih satu tab saja. Berbagi jendela atau layar penuh dihentikan.");
      return;
    }
    track.onended = () => reset("Berbagi tab dihentikan.");
    await live.play();
    if (live.srcObject !== stream) return;
    displayControls("live");
    statusText.textContent = "Pastikan ini tab Instagram yang benar dan informasi pribadi tidak terlihat.";
  } catch {
    reset("Tab belum terhubung. Periksa izin berbagi tab di browser atau pilih tab lagi.");
  }
};

byId("stop").onclick = () => reset("Berbagi tab dihentikan.");
byId("discard").onclick = () => reset("Screenshot dibuang.");
window.addEventListener("pagehide", () => reset("Pilih tab untuk mengambil bukti."));

byId("capture").onclick = async () => {
  const track = live.srcObject?.getVideoTracks()[0];
  if (track?.readyState !== "live" || track.muted || live.readyState < 2) {
    reset("Gambar tab tidak tersedia. Hubungkan tab kembali.");
    return;
  }
  const canvas = document.createElement("canvas");
  canvas.width = live.videoWidth;
  canvas.height = live.videoHeight;
  canvas.getContext("2d").drawImage(live, 0, 0);
  stopSharing();
  displayControls("waiting");
  screenshot = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!screenshot || screenshot.size > 10 * 1024 * 1024) {
    reset("Screenshot gagal dibuat atau melebihi 10 MB. Coba dengan ukuran tab lebih kecil.");
    return;
  }
  preview.src = URL.createObjectURL(screenshot);
  displayControls("review");
  statusText.textContent = "Berbagi selesai. Periksa gambar sebelum menyimpan ke server ProofKit.";
};

async function listFiles() {
  const list = byId("files");
  try {
    const response = await fetch("/api/evidence", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const files = (await response.json()).filter(
      (item) => item.platform === "instagram" && item.name.startsWith("manual_"),
    );
    list.replaceChildren();
    if (!files.length) list.textContent = "Belum ada bukti manual.";
    for (const file of files) {
      const link = document.createElement("a");
      link.href = "/api/evidence/instagram/" + encodeURIComponent(file.name);
      link.download = file.name;
      link.textContent = "Unduh " + file.name;
      const item = document.createElement("li");
      item.append(link);
      list.append(item);
    }
  } catch {
    list.textContent = "Daftar bukti gagal dimuat.";
  }
}

byId("save").onclick = async () => {
  if (!screenshot) return;
  displayControls("waiting");
  statusText.textContent = "Menyimpan…";
  try {
    const response = await fetch("/api/evidence/manual", {
      method: "POST",
      headers: { "Content-Type": "image/png" },
      body: screenshot,
    });
    if (response.status !== 201 || (await response.json()).mode !== "manual") throw new Error();
    reset("Bukti manual tersimpan di ProofKit.");
  } catch {
    displayControls("review");
    statusText.textContent = "Penyimpanan belum terkonfirmasi. Cek daftar bukti sebelum mencoba lagi.";
  }
  await listFiles();
};

listFiles();
