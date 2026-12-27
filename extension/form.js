// Runs in the isolated world of the user-selected form tab. No navigation or submit.
export async function formPage(plan) {
  const url = location.origin + location.pathname;
  function note(text, index) {
    const runtime = globalThis.chrome?.runtime;
    if (!plan?.trace || !runtime?.sendMessage) return;
    try {
      runtime.sendMessage({ trace: plan.trace, index, text }).catch(() => {});
    } catch {
      // A closed panel or invalidated extension must not interrupt verification.
    }
  }
  function assertPage() {
    if (location.origin !== "https://docs.google.com" ||
        !/^\/forms\/(?:u\/\d+\/)?d\/e\/[\w-]+\/viewform$/.test(location.pathname) ||
        location.origin + location.pathname !== url || (plan && plan.url !== url)) {
      note("URL form berubah atau tidak sesuai dengan pemetaan.");
      throw new Error("Buka halaman responden Google Form yang dikonfirmasi.");
    }
  }
  function assertForm() {
    assertPage();
    if (blocker(document)) {
      note("Login atau verifikasi terdeteksi. Proses dihentikan.");
      throw new Error("Login atau verifikasi terdeteksi.");
    }
    if (dialogs().length || pickerFrames().length) {
      note("Dialog form atau Picker masih terbuka. Proses dihentikan.");
      throw new Error("Form terhalang login, dialog, atau verifikasi. Hentikan dan periksa sendiri.");
    }
  }
  const visible = (node) => node.getClientRects().length &&
    node.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  const dialogs = () => [...document.querySelectorAll('[role=dialog],dialog[open],[aria-modal=true]')].filter(visible);
  // Picker can label an informational banner with its own text via ARIA.
  // Match the entire notice, never the banner size or just the first sentence.
  const normalize = (s) => s.normalize("NFKC").replace(/[\u200b-\u200f\u2060\ufeff]/g, "")
    .toLowerCase().replace(/[\s.,:]+/g, "");
  const uploadRule = /^upload(?:upto)?(10|[1-5])supportedfiles?imagemax10mb(?:perfile)?$/;
  function pickerNotice(node) {
    const doc = node.ownerDocument;
    if (doc === document || doc.location.origin !== location.origin ||
        !/^\/picker(?:\/|$)/.test(doc.location.pathname)) return "";
    if (node.matches('[aria-modal=true]') ||
        node.querySelector('input,button,a[href],iframe,[role=button],[role=dialog],[role=alertdialog]')) return "";
    const text = normalize(node.innerText);
    const box = node.getBoundingClientRect();
    const labels = [node.getAttribute("aria-label") || ""];
    for (const attr of ["aria-labelledby", "aria-describedby"]) {
      const ids = node.getAttribute(attr)?.trim();
      if (!ids) continue;
      for (const id of ids.split(/\s+/)) {
        const ref = doc.getElementById(id);
        if (!ref) return "";
        labels.push(ref.textContent);
      }
    }
    if (!text && !labels.some(Boolean) && !node.childElementCount && (!box.width || !box.height)) {
      return "wadah kosong";
    }
    const plain = text.replace(/^(?:information|info|ⓘ)/, "");
    if (labels.map(normalize).some((label) => label && !text.includes(label) &&
        !["info", "information", "upload", "uploadinformation"].includes(label))) return "";
    if (uploadRule.test(plain)) return "info batas file";
    const copy = /acopyoftheselectedfiles?willbesentoncesubmittedfilescannotbeeditedorremoved$/;
    const prefix = plain.replace(copy, "");
    if (prefix !== plain && (!prefix || uploadRule.test(prefix))) return "info salinan file";
    return "";
  }
  function blocker(doc) {
    if (doc.querySelector('input[type=password]')) return "Kolom sandi terdeteksi";
    if (doc.querySelector('iframe[src*="captcha" i]')) return "Frame CAPTCHA terdeteksi";
    if (doc.querySelector('[data-sitekey]')) return "Penanda verifikasi terdeteksi";
    if ([...doc.querySelectorAll('[role=alertdialog]')].some((node) => visible(node) && !pickerNotice(node))) return "Dialog peringatan terlihat";
    return "";
  }
  const pause = () => new Promise((resolve) => setTimeout(resolve, 250));
  const pickerFrames = () => [...document.querySelectorAll("iframe[src]")].filter((frame) => {
    if (!frame.src) return false;
    const src = new URL(frame.src);
    return src.origin === location.origin && /^\/picker(?:\/|$)/.test(src.pathname) && visible(frame);
  });
  function uploadArea(doc, limit, maxBytes) {
    // Only use an explicit drop area on the active Upload tab, never Drive or Recent.
    const tabs = [...doc.querySelectorAll('[role=tab][aria-selected=true]')].filter(visible);
    if (tabs.length !== 1 || !/^(upload|unggah)$/i.test(tabs[0].innerText.trim())) return null;
    const text = doc.body.innerText;
    const rules = text.match(/upload(?: up to)?\s+(\d+) supported files?:\s*image\.\s*max (\d+) MB/i);
    if (!rules || Number(rules[1]) !== limit || Number(rules[2]) * 1_000_000 !== maxBytes) return null;
    const browse = [...doc.querySelectorAll('button,[role=button]')].filter((node) =>
      visible(node) && !node.matches(':disabled,[aria-disabled=true]') && /^browse$/i.test(node.innerText.trim()));
    if (browse.length !== 1) return null;
    for (let area = browse[0].parentElement; area && area !== doc.body; area = area.parentElement) {
      const hint = area.innerText.replace(/\s+/g, " ");
      if (/drag (?:a |your )?files? (?:here |to upload)/i.test(hint) &&
          !area.querySelector('[role=tab],input,iframe,a[href]') && visible(area)) return area;
    }
    return null;
  }

  // Return only structural facts. Never return frame URLs, text, file names or form values.
  function describePicker() {
    const frames = [...document.querySelectorAll("iframe")].filter(visible);
    const parts = ["Dialog " + dialogs().length, "iframe " + frames.length];
    for (const frame of frames.slice(0, 3)) {
      const src = new URL(frame.src || "about:blank");
      const host = ["docs.google.com", "drive.google.com", "picker.google.com"].includes(src.hostname)
        ? src.hostname : "lain";
      const path = /^\/picker(?:\/|$)/.test(src.pathname) ? "/picker" :
        /picker/i.test(src.pathname) ? "/…picker…" : "/lain";
      parts.push(host + path);
      const doc = frame.contentDocument;
      if (!doc || !doc.body) {
        parts.push("isi tidak terbaca");
        continue;
      }
      const reason = blocker(doc);
      if (reason && reason !== "Dialog peringatan terlihat") {
        return [...parts, reason, "Hentikan proses."].join(" · ");
      }
      const alerts = [...doc.querySelectorAll('[role=alertdialog]')];
      for (const node of alerts.slice(0, 3)) {
        if (!visible(node)) {
          parts.push("peringatan tersembunyi");
          continue;
        }
        const notice = pickerNotice(node);
        const box = node.getBoundingClientRect();
        parts.push(notice || [
          "peringatan", Math.round(box.width) + "×" + Math.round(box.height),
          node.innerText.trim() ? "berteks" : "tanpa teks",
          "tombol " + node.querySelectorAll('button,[role=button]').length,
          "modal " + Number(node.matches('[aria-modal=true]')),
          "label " + Number(node.matches('[aria-label],[aria-labelledby],[aria-describedby]')),
          "batas " + Number(/upload(?:upto)?(?:10|[1-5])supportedfiles?image/.test(normalize(node.innerText))),
          "salinan " + Number(normalize(node.innerText).includes("acopyoftheselectedfile")),
          "memuat upload " + Number(!!node.querySelector('input[type=file],[role=tab]')),
        ].join(" "));
      }
      if (reason) parts.push(reason, "Hentikan proses.");
      if (host !== "docs.google.com") continue;
      const inputs = [...doc.querySelectorAll("input[type=file]")];
      parts.push("input " + inputs.length, "multi " + Number(inputs.some((node) => node.multiple)),
        "tab aktif " + doc.querySelectorAll('[role=tab][aria-selected=true]').length,
        "Browse " + Number([...doc.querySelectorAll('button,[role=button]')].some((node) =>
          visible(node) && /^browse$/i.test(node.innerText.trim()))),
        "iframe dalam " + doc.querySelectorAll("iframe").length,
        "dialog terpisah " + Number(dialogs().some((node) => !node.contains(frame))));
      if (!reason && pickerFrames().includes(frame)) {
        const drop = !inputs.length && [1, 5, 10].some((n) => uploadArea(doc, n, 10000000));
        parts.push(inputs.length === 1 ? "Input file ditemukan" :
          drop ? "Area seret file ditemukan" : "Kontrol upload belum dikenali");
      }
    }
    return parts.join(" · ");
  }

  async function pickerControl(item, limit, maxBytes) {
    const buttons = [...item.querySelectorAll('div[role=button],span[role=button],button[type=button]')]
      .filter((node) => visible(node) && !node.closest('a,[aria-disabled=true],:disabled') &&
        /^(add file|tambahkan file)$/i.test(node.innerText.trim()));
    if (buttons.length !== 1 || pickerFrames().length) return null;
    buttons[0].click();
    const deadline = Date.now() + 8000;
    while (Date.now() < deadline) {
      await pause();
      if (location.origin + location.pathname !== url || blocker(document)) return null;
      const frames = pickerFrames();
      if (frames.length > 1) return null;
      const frame = frames[0];
      if (!frame) continue;
      if (dialogs().some((node) => !node.contains(frame))) return null;
      const doc = frame.contentDocument;
      if (!doc || doc.URL === "about:blank") continue;
      const loaded = new URL(doc.URL);
      if (loaded.origin !== location.origin || !/^\/picker(?:\/|$)/.test(loaded.pathname) ||
          blocker(doc)) return null;
      for (const banner of [...doc.querySelectorAll('[role=alertdialog]')].filter(visible)) {
        const rules = normalize(banner.innerText).match(/upload(?:upto)?(10|[1-5])supportedfiles?image/);
        if (rules && (Number(rules[1]) !== limit || maxBytes !== 10000000)) return null;
      }
      const inputs = doc.querySelectorAll('input[type=file]');
      if (inputs.length > 1) return null;
      if (inputs.length === 1) return { input: inputs[0] };
      if (doc.readyState === "complete" && doc.body) {
        const area = uploadArea(doc, limit, maxBytes);
        if (area) return { area };
      }
    }
    return null;
  }

  const attached = "Nama lampiran terlihat · tinjau di form";
  async function attach(item, field, entry) {
    const log = (text) => note(text, entry.index);
    const manual = (reason) => {
      log(reason);
      return reason + " Periksa dan lengkapi manual.";
    };
    const limit = field.text.match(/(?:upload(?: up to)?|unggah(?: hingga)?)\s+(\d+)\s+(?:supported\s+)?files?\b/i);
    const size = field.text.match(/(\d+(?:[.,]\d+)?)\s*MB\b/i);
    const maxBytes = size && Number(size[1].replace(",", ".")) * 1_000_000;
    const files = entry.files;
    if (!files?.length) return manual("Belum ada bukti untuk kolom ini.");
    if (!limit || Number(limit[1]) < 1) return manual("Batas jumlah file di kolom tidak terbaca.");
    if (files.length > Number(limit[1])) {
      return manual("Disiapkan " + files.length + " PNG, tetapi kolom mengizinkan maksimal " +
        Number(limit[1]) + " file.");
    }
    if (files.length > 10) return manual("ProofKit mendukung maksimal 10 file per kolom.");
    if (!maxBytes) return manual("Batas ukuran per file di kolom tidak terbaca.");
    if (!/image|gambar|png/i.test(field.text)) return manual("Kolom belum terverifikasi menerima file gambar.");
    if (new Set(files.map((file) => file.name)).size !== files.length ||
        item.querySelector('[aria-label*="remove" i],[aria-label*="hapus" i]')) {
      return manual("Daftar file ganda atau kolom sudah berisi lampiran.");
    }
    const transfer = new DataTransfer();
    for (const file of files) {
      if (!/^[\w-]+\.png$/.test(file.name) || !file.data.startsWith("data:image/png;base64,") ||
          item.innerText.includes(file.name)) return manual("File bukti tidak cocok atau sudah terlihat di kolom.");
      const bytes = Uint8Array.from(atob(file.data.split(",")[1]), (c) => c.charCodeAt(0));
      if (!bytes.length || bytes.length > maxBytes) return manual("File kosong atau melebihi batas ukuran.");
      transfer.items.add(new File([bytes], file.name, { type: "image/png" }));
    }
    const inputs = item.querySelectorAll('input[type=file]');
    if (inputs.length > 1) return manual("Lebih dari satu input file terlihat di kolom.");
    log(inputs.length ? "Memeriksa input file di kolom." : "Membuka Google Picker.");
    const control = inputs[0] ? { input: inputs[0] } : await pickerControl(item, Number(limit[1]), maxBytes);
    if (!control) {
      assertPage();
      if (blocker(document)) return manual(blocker(document) + ". Hentikan proses.");
      return manual("Pemilih file tidak dapat diakses. " + describePicker());
    }
    const { input, area } = control;
    if (!(input || area).isConnected || list()[entry.index] !== item || !sameField(read(item), field) ||
        location.origin + location.pathname !== url || blocker(document)) {
      return manual("Kolom atau halaman berubah sebelum penyerahan file.");
    }
    if (blocker((input || area).ownerDocument)) return manual("Peringatan atau verifikasi terlihat di Picker.");
    log("Menyiapkan " + files.length + " file lewat " + (input ? "input file." : "area seret file."));
    if (input) {
      if (input.matches(":disabled") || input.files.length || (!input.multiple && files.length > 1) ||
          (input.accept && !/(^|,)\s*(image\/png|image\/\*|\.png)\s*(,|$)/i.test(input.accept))) {
        return manual("Input file tidak menerima daftar PNG yang dipilih.");
      }
      input.files = transfer.files;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    } else {
      const doc = area.ownerDocument;
      for (const type of ["dragenter", "dragover", "drop"]) {
        if (!area.isConnected || blocker(doc) || blocker(document) || !visible(area) ||
            doc.defaultView?.frameElement?.contentDocument !== doc || list()[entry.index] !== item ||
            location.origin + location.pathname !== url) return manual("Area seret file berubah sebelum transfer selesai.");
        const event = new DragEvent(type, { dataTransfer: transfer, bubbles: true, cancelable: true });
        area.dispatchEvent(event);
        if (type === "dragover" && !event.defaultPrevented) return manual("Picker tidak menerima seret file.");
      }
    }
    log("File diserahkan ke form. Menunggu nama lampiran di kolom.");
    const waitSeconds = files.length > 5 ? 60 : 30;
    const deadline = Date.now() + waitSeconds * 1000;
    let lastState = "";
    while (Date.now() < deadline) {
      await pause();
      if (location.origin + location.pathname !== url || blocker(document) ||
          list()[entry.index] !== item || read(item).label !== field.label) {
        return manual("Lampiran belum terkonfirmasi karena form, kolom, atau status akses berubah.");
      }
      if (item.matches('[aria-invalid=true]') || item.querySelector('[aria-invalid=true]') ||
          [...item.querySelectorAll('[role=alert]')].some((node) => visible(node) && node.innerText.trim())) {
        return manual("Lampiran belum terkonfirmasi karena kolom menampilkan kesalahan.");
      }
      const found = new Set(item.innerText.split("\n").map((line) => line.trim()));
      const expected = new Set(files.map((file) => file.name));
      // Several attachment chips can appear on one line. Match each chip by exact rendered text.
      for (const node of item.querySelectorAll("a,span,div")) {
        const text = node.textContent.trim();
        if (expected.has(text) && visible(node) && node.innerText.trim() === text) found.add(text);
      }
      const count = files.filter((file) => found.has(file.name)).length;
      const pickerOpen = dialogs().length || pickerFrames().length;
      const uploading = [...item.querySelectorAll('[role=progressbar]')].some(visible);
      if (!pickerOpen && !uploading && count === files.length) {
        log(count + "/" + files.length + " nama lampiran terkonfirmasi.");
        return attached;
      }
      const state = count + "/" + files.length + " nama lampiran terlihat" +
        (pickerOpen ? " · Picker atau dialog masih terbuka" : uploading ? " · indikator upload masih terlihat" : "");
      if (state !== lastState) log(state + ".");
      lastState = state;
    }
    return manual("Lampiran belum terkonfirmasi setelah " + waitSeconds + " detik" +
      (lastState ? " · " + lastState : "") + ".");
  }
  assertPage();
  const reason = blocker(document);
  if (!plan && reason) return { diagnostic: reason + ". Hentikan proses." };
  if (!plan && (dialogs().length || pickerFrames().length ||
      [...document.querySelectorAll("iframe[src]")].some((frame) => visible(frame) &&
        frame.src && /picker/i.test(new URL(frame.src).pathname)))) {
    return { diagnostic: describePicker() };
  }
  assertForm();
  const list = () => [...document.querySelectorAll('[role=list] [role=listitem]')]
    // Google Forms nests individual choices as list items inside the question.
    .filter((item) => item.getClientRects().length && !item.parentElement.closest('[role=listitem]'));
  const items = list();
  const optionLabel = (node) => node.getAttribute("aria-label") || node.innerText.trim();
  const textSelector = 'input[type=text],input[type=email],input[type=number],textarea';
  function read(item) {
    const label = item.querySelector('[role=heading]')?.innerText.trim() || "";
    const text = item.innerText;
    const links = [...item.querySelectorAll("a[href]")].map((a) => a.href);
    const checks = [...item.querySelectorAll('[role=checkbox]')];
    const choices = checks.map(optionLabel);
    let options = [...item.querySelectorAll('[role=radio]')].map(optionLabel);
    let kind = "manual";
    if (item.querySelector("input[type=file]") ||
        /tambahkan file|add file|upload file|unggah file/i.test(text)) kind = "upload";
    else if (options.length && item.querySelectorAll('[role=radiogroup]').length === 1) kind = "radio";
    else if (checks.length) {
      if (label && !options.length && !item.querySelector('[role=grid], [role=row], ' + textSelector) &&
          choices.every(Boolean) && new Set(choices).size === choices.length &&
          checks.every((node) => node.matches('div[role=checkbox],span[role=checkbox]') &&
            !node.closest('a,button,[aria-disabled=true]') && node.getClientRects().length &&
            ["true", "false"].includes(node.ariaChecked))) {
        kind = "checkbox";
        options = choices;
      }
    } else if (item.querySelectorAll(textSelector).length === 1) kind = "text";
    return { label, text, links, options, kind };
  }
  const fields = items.map(read);
  const title = document.querySelector('[role=heading][aria-level="1"]')?.innerText || document.title;
  if (!plan) return { url, title, fields };
  function sameField(a, b) {
    return a.kind === b.kind && a.label === b.label && a.text === b.text &&
      JSON.stringify(a.options) === JSON.stringify(b.options) &&
      JSON.stringify(a.links) === JSON.stringify(b.links);
  }
  if (title !== plan.title || fields.length !== plan.fields.length ||
      fields.some((field, index) => !sameField(field, plan.fields[index]))) {
    note("Struktur form berubah sejak pemetaan disetujui.");
    throw new Error("Struktur form berubah. Periksa ulang pemetaan.");
  }
  const results = [];
  for (const entry of plan.entries) {
    assertForm();
    const item = items[entry.index];
    const field = fields[entry.index];
    if (list()[entry.index] !== item || !sameField(read(item), field)) {
      note("Kolom berubah sejak pemetaan disetujui.", entry.index);
      throw new Error("Kolom berubah. Periksa hasil di form.");
    }
    const fallback = "Periksa dan lengkapi manual";
    let status = fallback;
    if (field.kind === "text") {
      const input = item.querySelector(textSelector);
      if (!input.disabled && !input.readOnly && !input.value) {
        input.value = entry.value;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.dispatchEvent(new Event("change", { bubbles: true }));
      }
      if (input.value === entry.value && input.checkValidity()) status = "Terisi";
    } else if (field.kind === "radio") {
      const radios = [...item.querySelectorAll('[role=radio]')];
      const matches = radios.filter((node) => optionLabel(node) === entry.value);
      const radio = matches[0];
      if (matches.length === 1 && !radios.some((node) => node.ariaChecked === "true") &&
          radio.matches('div[role=radio],span[role=radio],input[type=radio]') &&
          !radio.closest('a,button') && radio.getClientRects().length) radio.click();
      if (matches.length === 1 && radio.ariaChecked === "true") status = "Terpilih";
    } else if (field.kind === "checkbox") {
      const checks = [...item.querySelectorAll('[role=checkbox]')];
      const selected = () => checks.filter((node) => node.ariaChecked === "true").map(optionLabel);
      const wanted = entry.values;
      if (Array.isArray(wanted) && wanted.length && wanted.every((v) => field.options.includes(v))) {
        // Preserve any existing response. Never toggle it off or merge it silently.
        if (!selected().length) {
          for (const node of checks) {
            if (!wanted.includes(optionLabel(node))) continue;
            assertForm();
            if (list()[entry.index] !== item || !node.isConnected || node.ariaChecked !== "false" ||
                !sameField(read(item), field)) break;
            node.click();
            if (node.ariaChecked !== "true") break;
          }
        }
        const actual = selected();
        if (list()[entry.index] === item && checks.every((node) => item.contains(node)) &&
            actual.length === wanted.length && actual.every((v) => wanted.includes(v)) &&
            !item.querySelector('[aria-invalid=true]')) status = "Terpilih";
      }
    } else if (field.kind === "upload") {
      status = await attach(item, field, entry);
      if (status !== attached) {
        results.push({ index: entry.index, status });
        break;
      }
    }
    results.push({ index: entry.index, status });
  }
  return results;
}
