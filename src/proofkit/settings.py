"""Lokasi data runtime (di luar repositori) berbasis platformdirs."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "ProofKit"


def env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def chromium_sandbox_enabled() -> bool:
    """`PROOFKIT_CHROMIUM_SANDBOX=false` hanya untuk host yang tidak mendukung sandbox."""
    return env_flag("PROOFKIT_CHROMIUM_SANDBOX", True)


def screen_size() -> tuple[int, int] | None:
    """Ukuran layar Xvfb dari `PROOFKIT_SCREEN` (mis. `1280x960x24`); None di luar container."""
    raw = os.environ.get("PROOFKIT_SCREEN", "").strip()
    if not raw:
        return None
    parts = raw.lower().split("x")
    if len(parts) < 2 or not all(p.isdigit() for p in parts[:2]):
        raise ValueError(f"PROOFKIT_SCREEN tidak valid: {raw!r}")
    return int(parts[0]), int(parts[1])


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @classmethod
    def default(cls) -> AppPaths:
        override = os.environ.get("PROOFKIT_DATA_DIR")
        root = Path(override) if override else Path(user_data_dir(APP_NAME, appauthor=False))
        return cls(root=root)

    @property
    def database(self) -> Path:
        return self.root / "proofkit.db"

    @property
    def browser_profile(self) -> Path:
        return self.root / "browser-profile"

    def browser_profile_for(self, browser: str) -> Path:
        """Profil terpisah per browser; profil Chromium, Chrome, dan Brave tidak dibagi."""
        return (
            self.browser_profile
            if browser == "chromium"
            else self.root / f"browser-profile-{browser}"
        )

    @property
    def evidence(self) -> Path:
        return self.root / "evidence"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    def ensure(self) -> None:
        """Buat direktori dengan izin hanya untuk akun lokal (0700)."""
        for path in (self.root, self.browser_profile, self.evidence, self.logs):
            path.mkdir(parents=True, exist_ok=True)
            path.chmod(0o700)
