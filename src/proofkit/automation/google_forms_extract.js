// Dijalankan di halaman responder: hanya membaca DOM, tidak memicu event apa pun.
() => {
  const text = (el) => (el ? el.innerText.replace(/\s+\n/g, "\n").trim() : "");
  const links = (root) => Array.from(root.querySelectorAll("a[href]")).map((a) => ({
    text: a.innerText.trim(), href: a.href,
  }));
  const headings = Array.from(document.querySelectorAll('[role="heading"]'));
  const titleEl = document.querySelector('[role="heading"][aria-level="1"]') || headings[0];
  const items = Array.from(document.querySelectorAll('[role="list"] [role="listitem"]'));
  const firstItem = items[0];
  let header = null;
  if (titleEl) {
    header = titleEl.closest('[data-form-header], .form-header') || titleEl.parentElement;
  }
  const descEl = document.querySelector("[data-form-description]");
  const buttons = Array.from(document.querySelectorAll('[role="button"], button'));
  const btnText = (b) => (b.innerText || b.getAttribute("aria-label") || "").trim().toLowerCase();
  const fields = items.map((item, index) => {
    const heading = item.querySelector('[role="heading"]');
    const labelRaw = text(heading);
    const required = !!item.querySelector('[aria-label*="wajib" i], [aria-label*="required" i]')
      || /\*\s*$/.test(labelRaw);
    const label = labelRaw.replace(/\s*\*\s*$/, "");
    const descNode = item.querySelector("[data-field-description]");
    let type = "unknown";
    let options = [];
    const radios = item.querySelectorAll('[role="radio"]');
    const checks = item.querySelectorAll('[role="checkbox"]');
    const uploadBtn = Array.from(item.querySelectorAll('[role="button"], button')).find((b) =>
      /tambahkan file|add file|upload file|unggah file/i.test(btnText(b)));
    if (uploadBtn) type = "file_upload";
    else if (item.querySelector('input[type="date"]')) type = "date";
    else if (item.querySelector('input[type="time"]')) type = "time";
    else if (item.querySelector('[role="radiogroup"] [role="radio"]') && item.querySelectorAll('[role="radiogroup"]').length > 1) type = "scale_or_grid";
    else if (radios.length) type = "multiple_choice";
    else if (checks.length) type = "checkboxes";
    else if (item.querySelector('[role="listbox"]')) type = "dropdown";
    else if (item.querySelector("textarea")) type = "paragraph";
    else if (item.querySelector('input[type="text"], input[type="email"], input[type="url"], input[type="number"], input:not([type])')) type = "short_text";
    else type = "text_only";
    if (type === "multiple_choice") options = Array.from(radios).map((r) => (r.getAttribute("aria-label") || r.getAttribute("data-value") || text(r)).trim());
    if (type === "checkboxes") options = Array.from(checks).map((c) => (c.getAttribute("aria-label") || c.getAttribute("data-answer-value") || text(c)).trim());
    let uploadHint = null;
    if (type === "file_upload") {
      const m = item.innerText.split("\n").find((l) => /(maks|max|file yang didukung|supported file|ukuran)/i.test(l));
      uploadHint = m ? m.trim() : null;
    }
    return {
      index, label, required, type, options, upload_hint: uploadHint,
      description: text(descNode), links: links(item),
    };
  });
  const formLinks = header && !header.contains(firstItem || null) ? links(header) : [];
  const signIn = Array.from(document.querySelectorAll("div, span")).map((e) => e.childElementCount === 0 ? e.innerText : "")
    .find((t) => /(login ke google untuk|sign in to google to|email .* akan dicatat|will be recorded)/i.test(t || ""));
  return {
    url: location.href,
    title: text(titleEl),
    description: text(descEl),
    links: formLinks,
    fields,
    has_next_section: buttons.some((b) => /^(berikutnya|next)$/.test(btnText(b))),
    has_submit: buttons.some((b) => /^(kirim|submit)$/.test(btnText(b))),
    requires_sign_in_notice: signIn ? signIn.trim() : null,
  };
}
