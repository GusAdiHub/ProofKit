// The clipboard text stays in this tab. Only explicit instructions are summarized.
const identity = /^(nama(?: lengkap)?|full name|name|nim|student id|jabatan|position|sie|divisi|division|organisasi|organization|e-?mail|whatsapp|nomor whatsapp|username (?:ig|instagram|tiktok))$/i;
const action = /^(?:bukti\s+|screenshot\s+|wajib\s+|please\s+)*(follow|ikuti|like|sukai)\b\s*(.*)$/i;
const upload = /^(?:upload|unggah|tambahkan file|add file)\b.*\b(?:files?|gambar|images?|mb|kb)\b/i;
const countPattern = /^(?:top\s+|latest\s+)?(\d{1,3})\s*(?:postingan|posts?|videos?|reels?)\b/i;

function describeTask(verb, instruction) {
  const follow = /^(follow|ikuti)$/i.test(verb);
  const label = follow ? "Follow" : "Like";
  const handles = instruction.match(/@[a-z0-9._]+/gi) || [];
  const platforms = new Set();
  const description = instruction.replace(/@[a-z0-9._]+/gi, "");
  if (/\b(?:ig|instagram)\b/i.test(description)) platforms.add("Instagram");
  if (/\btiktok\b/i.test(description)) platforms.add("TikTok");
  const platform = platforms.size === 1 ? [...platforms][0] : null;
  const count = follow ? 1 : Number(instruction.match(countPattern)?.[1]);
  const top = /\b(?:top|teratas)\b/i.test(description);
  const latest = /\b(?:latest|terbaru)\b/i.test(description);
  const ambiguous = /\b(?:atau|or|and|dan|follow|like|ikuti|sukai)\b/i.test(instruction)
    || /\d\s*[-/]\s*\d/.test(instruction) || (top && latest) || platforms.size > 1;
  if (ambiguous || handles.length !== 1 || !count || (follow && !platform)) {
    return label + " · Periksa target dan jumlah pada instruksi asli";
  }
  const parts = [label, platform || "Periksa platform", handles[0]];
  if (!follow) {
    const order = top ? "teratas" : latest ? "terbaru" : "· periksa urutan";
    parts.push(count + " postingan " + order);
  }
  return parts.join(" · ");
}

function parseCopy(text) {
  const fields = [];
  const tasks = [];
  const other = [];
  let previousTask = null;
  for (const raw of text.split(/\r\n?|\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const label = line.replace(/^(?:\d{1,3}[.)]|[-•])\s*/, "").replace(/[*:]+$/, "").trim();
    const match = label.match(action);
    if (previousTask && upload.test(line)) {
      previousTask.hint = line;
    } else if (identity.test(label)) {
      fields.push(line);
    } else if (match) {
      previousTask = { summary: describeTask(match[1], match[2]), source: line };
      tasks.push(previousTask);
      continue;
    } else {
      other.push(line);
    }
    previousTask = null;
  }
  return { fields, tasks, other };
}

function appendText(parent, tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

const form = document.getElementById("read-copy");
const input = document.getElementById("form-copy");
const result = document.getElementById("requirements-result");
form.addEventListener("input", () => result.replaceChildren());
form.addEventListener("reset", () => result.replaceChildren());
form.addEventListener("submit", (event) => {
  event.preventDefault();
  result.replaceChildren();
  const { fields, tasks, other } = parseCopy(input.value);
  if (fields.length) {
    appendText(result, "h2", "Identitas");
    appendText(result, "p", fields.join(" · "));
  }
  if (tasks.length) {
    appendText(result, "h2", "Bukti yang diminta");
    const list = document.createElement("ul");
    for (const task of tasks) {
      const item = document.createElement("li");
      appendText(item, "strong", task.summary);
      appendText(item, "small", task.source);
      appendText(item, "small", task.hint || "Periksa batas upload di formulir.");
      list.append(item);
    }
    result.append(list);
    appendText(result, "p", "Cocokkan target, urutan postingan, dan batas file dengan formulir sebelum mengambil bukti.");
  } else {
    appendText(result, "p", "Instruksi Follow atau Like belum terbaca. Tempel setiap instruksi pada baris tersendiri.");
  }
  if (other.length) {
    const details = document.createElement("details");
    appendText(details, "summary", "Periksa pilihan dan teks lainnya (" + other.length + ")");
    const list = document.createElement("ul");
    for (const line of other) appendText(list, "li", line);
    details.append(list);
    result.append(details);
  }
});
