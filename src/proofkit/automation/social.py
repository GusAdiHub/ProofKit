"""Observasi status sosial read-only yang dipakai adapter Instagram/TikTok.

Tidak ada fungsi di sini yang mengklik, mengetik, atau memanggil endpoint internal.
Status hanya dibaca dari label tombol yang terlihat, dicek dua kali agar stabil.
Label/selector live belum terverifikasi; hasil di luar label yang dikenal = UNKNOWN.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.async_api import Locator, Page

from proofkit.automation.browser import detect_gate
from proofkit.models import Observation, ObservationStatus, PageGate

STABLE_RECHECK_S = 0.6


@dataclass(frozen=True)
class LabelSet:
    positive: frozenset[str]
    negative: frozenset[str]
    pending: frozenset[str] = frozenset()

    def classify(self, label: str) -> ObservationStatus:
        key = normalize_label(label)
        if key in self.positive:
            return ObservationStatus.POSITIVE
        if key in self.pending:
            return ObservationStatus.PENDING
        if key in self.negative:
            return ObservationStatus.NEGATIVE
        return ObservationStatus.UNKNOWN


def normalize_label(label: str) -> str:
    return re.sub(r"\s+", " ", label).strip().casefold()


def labels(*values: str) -> frozenset[str]:
    return frozenset(normalize_label(v) for v in values)


def host_matches(url: str, allowed_hosts: frozenset[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host in allowed_hosts


async def _visible_dialog(page: Page) -> bool:
    dialogs = page.locator('[role="dialog"]:visible, [aria-modal="true"]:visible')
    return await dialogs.count() > 0


async def _read_labels(candidates: Locator, attr: str | None) -> list[str]:
    values: list[str] = []
    for i in range(await candidates.count()):
        item = candidates.nth(i)
        if not await item.is_visible():
            continue
        value = await item.get_attribute(attr) if attr else await item.inner_text()
        if value and value.strip():
            values.append(value.strip())
    return values


async def observe_state(
    page: Page,
    *,
    target_ok: bool,
    target_desc: str,
    candidates: Locator,
    label_set: LabelSet,
    label_attr: str | None = None,
) -> Observation:
    """Tentukan status dari satu label tombol yang terlihat dan stabil.

    Urutan pengecekan: gate login/challenge → identitas target → overlay → label.
    Beberapa label berbeda atau label tak dikenal selalu menghasilkan UNKNOWN.
    """
    gate = await detect_gate(page)
    if gate is PageGate.REJECTED:
        return Observation(
            status=ObservationStatus.REJECTED,
            reason="Situs menolak browser otomatis; gunakan jalur manual",
        )
    if gate is PageGate.CHALLENGE:
        return Observation(
            status=ObservationStatus.CHALLENGE,
            reason="Halaman menampilkan challenge; hentikan otomatisasi",
        )
    if gate is PageGate.LOGIN_REQUIRED:
        return Observation(
            status=ObservationStatus.LOGIN_REQUIRED, reason="Perlu login manual di situs resmi"
        )
    if not target_ok:
        return Observation(
            status=ObservationStatus.TARGET_MISMATCH, reason=f"Halaman bukan target {target_desc}"
        )
    if await _visible_dialog(page):
        return Observation(
            status=ObservationStatus.UNKNOWN, reason="Ada dialog/overlay menutupi halaman"
        )

    first = await _read_labels(candidates, label_attr)
    await asyncio.sleep(STABLE_RECHECK_S)
    second = await _read_labels(candidates, label_attr)
    if not first:
        return Observation(status=ObservationStatus.UNKNOWN, reason="Tombol status tidak ditemukan")
    if first != second:
        return Observation(status=ObservationStatus.UNKNOWN, reason="Status belum stabil")
    statuses = {label_set.classify(v) for v in first} - {ObservationStatus.UNKNOWN}
    if len(statuses) != 1:
        reason = "Label status tidak dikenali" if not statuses else "Label status bertentangan"
        return Observation(
            status=ObservationStatus.UNKNOWN, reason=reason, observed_label=" | ".join(first)
        )
    status = statuses.pop()
    label = next(v for v in first if label_set.classify(v) is status)
    return Observation(status=status, reason=f"Label terlihat: {label}", observed_label=label)
