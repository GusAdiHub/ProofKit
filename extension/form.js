// Runs in the isolated world of the user-selected form tab. No navigation or submit.
export async function formPage(plan) {
  const url = location.origin + location.pathname;
  function assertForm() {
    if (location.origin !== "https://docs.google.com" ||
        !/^\/forms\/(?:u\/\d+\/)?d\/e\/[\w-]+\/viewform$/.test(location.pathname) ||
        location.origin + location.pathname !== url || (plan && plan.url !== url)) {
      throw new Error("Buka halaman responden Google Form yang dikonfirmasi.");
    }
    if (document.querySelector('iframe[src*="captcha"], [role=dialog], input[type=password]')) {
      throw new Error("Form terhalang login, dialog, atau verifikasi. Hentikan dan periksa sendiri.");
    }
  }
  assertForm();
  const list = () => [...document.querySelectorAll('[role=list] [role=listitem]')]
    .filter((item) => item.getClientRects().length);
  const items = list();
  const radioLabel = (node) => node.getAttribute("aria-label") || node.innerText.trim();
  const textSelector = 'input[type=text],input[type=email],input[type=number],textarea';
  function read(item) {
    const label = item.querySelector('[role=heading]')?.innerText.trim() || "";
    const text = item.innerText;
    const links = [...item.querySelectorAll("a[href]")].map((a) => a.href);
    const options = [...item.querySelectorAll('[role=radio]')].map(radioLabel);
    let kind = "manual";
    if (item.querySelector("input[type=file]") ||
        /tambahkan file|add file|upload file|unggah file/i.test(text)) kind = "upload";
    else if (options.length && item.querySelectorAll('[role=radiogroup]').length === 1) kind = "radio";
    else if (item.querySelectorAll(textSelector).length === 1) kind = "text";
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
    throw new Error("Struktur form berubah. Periksa ulang pemetaan.");
  }
  const results = [];
  for (const entry of plan.entries) {
    assertForm();
    const item = items[entry.index];
    const field = fields[entry.index];
    if (list()[entry.index] !== item || !sameField(read(item), field)) {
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
      const matches = radios.filter((node) => radioLabel(node) === entry.value);
      const radio = matches[0];
      if (matches.length === 1 && !radios.some((node) => node.ariaChecked === "true") &&
          radio.matches('div[role=radio],span[role=radio],input[type=radio]') &&
          !radio.closest('a,button') && radio.getClientRects().length) radio.click();
      if (matches.length === 1 && radio.ariaChecked === "true") status = "Terpilih";
    } else if (field.kind === "upload") {
      const inputs = item.querySelectorAll("input[type=file]");
      const input = inputs[0];
      const limit = field.text.match(/(\d+)\s+(?:supported\s+)?files?\b/i);
      const size = field.text.match(/(\d+(?:[.,]\d+)?)\s*MB\b/i);
      const maxBytes = size && Number(size[1].replace(",", ".")) * 1_000_000;
      if (inputs.length === 1 && !input.disabled && !input.files.length &&
          !item.querySelector('[aria-label*="remove" i],[aria-label*="hapus" i]') &&
          limit && entry.files.length <= Number(limit[1]) && maxBytes &&
          (input.multiple || entry.files.length === 1) &&
          /image|gambar|png/i.test(field.text) &&
          (!input.accept || /(^|,)\s*(image\/png|image\/\*|\.png)\s*(,|$)/i.test(input.accept))) {
        const transfer = new DataTransfer();
        for (const file of entry.files) {
          const bytes = Uint8Array.from(atob(file.data.split(",")[1]), (c) => c.charCodeAt(0));
          transfer.items.add(new File([bytes], file.name, { type: "image/png" }));
        }
        if ([...transfer.files].every((file) => file.size <= maxBytes)) {
          input.files = transfer.files;
          input.dispatchEvent(new Event("change", { bubbles: true }));
          await new Promise((resolve) => setTimeout(resolve, 1000));
          assertForm();
          if (list()[entry.index] === item && !item.querySelector('[role=alert],[aria-invalid=true],[role=progressbar]') &&
              entry.files.every((file) => item.innerText.split("\n").some((line) => line.trim() === file.name))) {
            status = "Nama lampiran terlihat · tinjau di form";
          }
        }
      }
    }
    results.push({ index: entry.index, status });
  }
  return results;
}
