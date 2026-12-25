"""Capture viewport nyata setelah observasi positif. Tidak mengubah DOM halaman."""

from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import Page

from proofkit.models import Observation


class CaptureRefusedError(RuntimeError):
    pass


@dataclass(frozen=True)
class CapturedEvidence:
    path: Path
    sha256: str
    manual: bool


def write_atomic(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".tmp-", suffix=dest.suffix)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


async def capture_viewport(
    page: Page, dest: Path, observation: Observation | None, *, manual_review: bool = False
) -> CapturedEvidence:
    """Simpan PNG viewport. Tanpa observasi positif hanya boleh lewat jalur manual berlabel."""
    if not manual_review and (observation is None or not observation.is_verified):
        raise CaptureRefusedError("Status belum terverifikasi; gunakan jalur bukti manual")
    if dest.suffix.lower() != ".png":
        raise ValueError("Bukti harus disimpan sebagai .png")
    data = await page.screenshot(type="png", full_page=False, animations="disabled")
    write_atomic(dest, data)
    if not dest.is_file() or dest.stat().st_size != len(data):
        raise OSError(f"File bukti tidak tersimpan utuh: {dest}")
    return CapturedEvidence(
        path=dest, sha256=hashlib.sha256(data).hexdigest(), manual=manual_review
    )
