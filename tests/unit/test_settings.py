from pathlib import Path

import pytest

from proofkit.settings import AppPaths


def test_override_and_permissions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROOFKIT_DATA_DIR", str(tmp_path / "data"))
    paths = AppPaths.default()
    paths.ensure()
    assert paths.database == tmp_path / "data" / "proofkit.db"
    for p in (paths.root, paths.browser_profile, paths.evidence, paths.logs):
        assert p.is_dir()
        assert p.stat().st_mode & 0o777 == 0o700


def test_default_is_outside_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROOFKIT_DATA_DIR", raising=False)
    repo = Path(__file__).resolve().parents[2]
    assert not AppPaths.default().root.resolve().is_relative_to(repo)
