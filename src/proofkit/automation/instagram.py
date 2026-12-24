"""Observasi status Instagram (read-only). Tidak ada aksi Follow/Like otomatis."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from playwright.async_api import Page

from proofkit.automation.social import LabelSet, host_matches, labels, observe_state
from proofkit.models import Observation

HOSTS = frozenset({"www.instagram.com", "instagram.com"})

FOLLOW_LABELS = LabelSet(
    positive=labels("Following", "Mengikuti"),
    negative=labels("Follow", "Follow Back", "Ikuti", "Ikuti Balik"),
    pending=labels("Requested", "Diminta"),
)
# Asumsi: tombol Like post utama memakai svg aria-label; label ID belum terverifikasi live.
LIKE_LABELS = LabelSet(
    positive=labels("Unlike", "Batal suka", "Batal Menyukai"),
    negative=labels("Like", "Suka"),
)

_HANDLE = re.compile(r"^/([A-Za-z0-9._]{1,30})/?$")
_POST = re.compile(r"^/(?:[A-Za-z0-9._]{1,30}/)?(p|reel|reels)/([A-Za-z0-9_-]+)/?$")


def profile_handle(url: str) -> str | None:
    if not host_matches(url, HOSTS):
        return None
    match = _HANDLE.match(urlsplit(url).path)
    return match.group(1).lower() if match else None


def post_code(url: str) -> str | None:
    if not host_matches(url, HOSTS):
        return None
    match = _POST.match(urlsplit(url).path)
    return match.group(2) if match else None


async def observe_follow(page: Page, expected_handle: str) -> Observation:
    expected = expected_handle.lstrip("@").lower()
    return await observe_state(
        page,
        target_ok=profile_handle(page.url) == expected,
        target_desc=f"@{expected}",
        candidates=page.locator("header button"),
        label_set=FOLLOW_LABELS,
    )


async def observe_like(page: Page, expected_post_url: str) -> Observation:
    expected = post_code(expected_post_url)
    # Action bar post utama = section yang juga memuat ikon Comment; like komentar diabaikan.
    action_bar = page.locator(
        'main section:has(svg[aria-label="Comment" i]), '
        'main section:has(svg[aria-label="Komentar" i])'
    ).first
    selector = ", ".join(
        f'svg[aria-label="{v}" i]'
        for v in ("Like", "Unlike", "Suka", "Batal suka", "Batal Menyukai")
    )
    return await observe_state(
        page,
        target_ok=expected is not None and post_code(page.url) == expected,
        target_desc=f"post {expected}",
        candidates=action_bar.locator(selector),
        label_set=LIKE_LABELS,
        label_attr="aria-label",
    )
