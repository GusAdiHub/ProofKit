import pytest

from proofkit.automation.browser import TabRole
from proofkit.poc.app import TargetUrlError, classify_target, platform_of, safe_part
from proofkit.settings import screen_size


@pytest.mark.parametrize(
    ("url", "role"),
    [
        ("https://www.instagram.com/instiki.developer.club/", TabRole.SOCIAL),
        ("https://www.tiktok.com/@contoh.akun", TabRole.SOCIAL),
        ("https://accounts.google.com/ServiceLogin", TabRole.FORM),
        ("https://forms.gle/s1Qut4tuQiAkYxCg8", TabRole.FORM),
        ("https://docs.google.com/forms/d/e/1FAIpQLSdummy/viewform", TabRole.FORM),
    ],
)
def test_allowed_targets(url: str, role: TabRole) -> None:
    assert classify_target(url) is role


@pytest.mark.parametrize(
    "url",
    [
        "http://www.instagram.com/x/",
        "https://example.com/",
        "https://docs.google.com/forms/d/abc/edit",
        "https://instagram.com.evil.test/x/",
        "chrome://settings",
        "file:///etc/passwd",
    ],
)
def test_rejected_targets(url: str) -> None:
    with pytest.raises(TargetUrlError):
        classify_target(url)


def test_platform_and_safe_part() -> None:
    assert platform_of("https://www.tiktok.com/@a.b/video/1") == "tiktok"
    with pytest.raises(TargetUrlError):
        platform_of("https://docs.google.com/forms/d/e/x/viewform")
    assert safe_part("../../etc/passwd") == "etc_passwd"


def test_screen_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PROOFKIT_SCREEN", raising=False)
    assert screen_size() is None
    monkeypatch.setenv("PROOFKIT_SCREEN", "1280x960x24")
    assert screen_size() == (1280, 960)
    monkeypatch.setenv("PROOFKIT_SCREEN", "big")
    with pytest.raises(ValueError):
        screen_size()
