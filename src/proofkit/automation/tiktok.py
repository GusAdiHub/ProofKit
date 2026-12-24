"""Observasi status TikTok (read-only). Tidak ada aksi Follow/Like otomatis."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.async_api import Page

from proofkit.automation.social import LabelSet, host_matches, labels, observe_state
from proofkit.models import Observation

HOSTS = frozenset({"www.tiktok.com", "tiktok.com"})

FOLLOW_LABELS = LabelSet(
    positive=labels("Following", "Mengikuti", "Friends", "Teman"),
    negative=labels("Follow", "Follow back", "Ikuti", "Ikuti balik"),
    pending=labels("Requested", "Diminta"),
)
# Status Like hanya diterima dari aria-pressed; warna ikon tidak dipakai sebagai bukti.
LIKE_LABELS = LabelSet(positive=labels("true"), negative=labels("false"))

_HANDLE = re.compile(r"^/@([A-Za-z0-9._]{2,24})/?$")
_VIDEO = re.compile(r"^/@([A-Za-z0-9._]{2,24})/(video|photo)/(\d+)/?$")


def profile_handle(url: str) -> str | None:
    if not host_matches(url, HOSTS):
        return None
    match = _HANDLE.match(urlsplit(url).path)
    return match.group(1).lower() if match else None


def video_id(url: str) -> str | None:
    if not host_matches(url, HOSTS):
        return None
    match = _VIDEO.match(urlsplit(url).path)
    return match.group(3) if match else None


async def observe_follow(page: Page, expected_handle: str) -> Observation:
    expected = expected_handle.lstrip("@").lower()
    return await observe_state(
        page,
        target_ok=profile_handle(page.url) == expected,
        target_desc=f"@{expected}",
        candidates=page.locator('[data-e2e="follow-button"]'),
        label_set=FOLLOW_LABELS,
    )


async def observe_like(page: Page, expected_video_url: str) -> Observation:
    expected = video_id(expected_video_url)
    return await observe_state(
        page,
        target_ok=expected is not None and video_id(page.url) == expected,
        target_desc=f"video {expected}",
        candidates=page.locator('button[aria-pressed]:has([data-e2e="like-icon"])'),
        label_set=LIKE_LABELS,
        label_attr="aria-pressed",
    )
