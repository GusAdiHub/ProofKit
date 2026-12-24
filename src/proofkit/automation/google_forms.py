"""Adapter read-only untuk halaman responder Google Forms.

Fase 1: validasi URL dan ekstraksi struktur halaman yang sedang terlihat. Modul ini tidak
mengisi, mengunggah, berpindah section, atau menekan Submit. Selector berbasis role ARIA
yang lazim di UI responder; kecocokannya dengan form live harus diverifikasi (lihat TASKS).
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page

from proofkit.automation.browser import CancelToken, detect_gate, run_bounded
from proofkit.models import FormSnapshot, PageGate

SHORT_LINK_HOSTS = frozenset({"forms.gle"})
RESPONDER_HOST = "docs.google.com"
_RESPONDER_PATH = re.compile(r"^/forms(?:/u/\d+)?/d/e/[A-Za-z0-9_-]+/(viewform|formResponse)$")
_SHORT_PATH = re.compile(r"^/[A-Za-z0-9]+$")


class FormUrlError(ValueError):
    pass


class SignInRejectedError(RuntimeError):
    """Google menolak login di browser otomatis; jangan dicoba ulang, pakai jalur manual."""


def validate_input_url(url: str) -> str:
    """Terima hanya HTTPS `forms.gle/<id>` atau URL responder `.../d/e/<id>/viewform`."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        raise FormUrlError("URL harus HTTPS")
    host = (parts.hostname or "").lower()
    if host in SHORT_LINK_HOSTS:
        if not _SHORT_PATH.match(parts.path):
            raise FormUrlError("Link forms.gle tidak valid")
        return urlunsplit(("https", host, parts.path, "", ""))
    return canonical_responder_url(url)


def canonical_responder_url(url: str) -> str:
    """Validasi URL akhir (setelah redirect) dan kembalikan bentuk kanonik viewform."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or host != RESPONDER_HOST:
        raise FormUrlError("Bukan URL responder Google Forms")
    match = _RESPONDER_PATH.match(parts.path)
    if not match:
        if "/edit" in parts.path:
            raise FormUrlError("URL edit form ditolak; gunakan link responder")
        raise FormUrlError("Bukan URL responder Google Forms (/d/e/.../viewform)")
    path = re.sub(r"/u/\d+", "", parts.path).rsplit("/", 1)[0] + "/viewform"
    return urlunsplit(("https", host, path, "", ""))


def is_responder_url(url: str) -> bool:
    try:
        canonical_responder_url(url)
    except FormUrlError:
        return False
    return True


async def wait_for_responder(
    page: Page,
    *,
    timeout_s: float,
    on_gate: Callable[[PageGate], None] | None = None,
    cancel: CancelToken | None = None,
    interval_s: float = 0.5,
) -> str:
    """Tunggu sampai tab tiba di halaman responder; kembalikan URL kanonik.

    `forms.gle` mengembalikan 200 lalu redirect via JavaScript, dan form yang mewajibkan
    login melewati accounts.google.com. Login/challenge diselesaikan pengguna sendiri;
    `on_gate` dipanggil sekali per perubahan gate agar UI/CLI bisa memberi tahu pengguna.
    """
    last_gate = PageGate.OK

    async def loop() -> str:
        nonlocal last_gate
        while True:
            if is_responder_url(page.url):
                return canonical_responder_url(page.url)
            try:
                gate = await detect_gate(page)
            except PlaywrightError:  # halaman sedang berpindah
                gate = last_gate
            if gate is PageGate.REJECTED:
                raise SignInRejectedError("Google menolak login di browser otomatis")
            if gate is not last_gate:
                last_gate = gate
                if on_gate is not None:
                    on_gate(gate)
            await asyncio.sleep(interval_s)

    return await run_bounded(loop(), timeout_s=timeout_s, cancel=cancel)


_EXTRACT_JS = Path(__file__).with_name("google_forms_extract.js").read_text(encoding="utf-8")


async def extract_visible_form(page: Page) -> FormSnapshot:
    """Baca struktur section yang sedang terlihat. Tidak berinteraksi dengan form."""
    raw = await page.evaluate(_EXTRACT_JS)
    snapshot = FormSnapshot.model_validate(raw)
    if not snapshot.fields:
        snapshot.warnings.append("Tidak ada pertanyaan terbaca; selector mungkin tidak cocok")
    if snapshot.has_next_section:
        snapshot.warnings.append(
            "Form memiliki section berikutnya; perpindahan section harus dipilih pengguna"
        )
    if any(f.type == "unknown" for f in snapshot.fields):
        snapshot.warnings.append("Ada field dengan tipe tidak dikenali; perlu koreksi manual")
    return snapshot
