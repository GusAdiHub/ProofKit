import pytest

from proofkit.automation import instagram, tiktok
from proofkit.automation.browser import classify_url_gate
from proofkit.models import ObservationStatus, PageGate


@pytest.mark.parametrize(
    ("label", "status"),
    [
        ("Following", ObservationStatus.POSITIVE),
        ("  mengikuti ", ObservationStatus.POSITIVE),
        ("Follow", ObservationStatus.NEGATIVE),
        ("Ikuti Balik", ObservationStatus.NEGATIVE),
        ("Requested", ObservationStatus.PENDING),
        ("Diminta", ObservationStatus.PENDING),
        ("Message", ObservationStatus.UNKNOWN),
    ],
)
def test_instagram_follow_labels(label: str, status: ObservationStatus) -> None:
    assert instagram.FOLLOW_LABELS.classify(label) is status


def test_requested_is_never_following() -> None:
    for module in (instagram, tiktok):
        assert module.FOLLOW_LABELS.classify("Requested") is not ObservationStatus.POSITIVE


@pytest.mark.parametrize(
    ("url", "handle"),
    [
        ("https://www.instagram.com/contoh.akun/", "contoh.akun"),
        ("https://instagram.com/Contoh.Akun", "contoh.akun"),
        ("https://www.instagram.com/p/AbC123/", None),
        ("https://evil.test/contoh.akun/", None),
    ],
)
def test_instagram_profile_handle(url: str, handle: str | None) -> None:
    assert instagram.profile_handle(url) == handle


def test_instagram_post_code() -> None:
    assert instagram.post_code("https://www.instagram.com/p/AbC_1-2/?img_index=1") == "AbC_1-2"
    assert instagram.post_code("https://www.instagram.com/reel/XyZ/") == "XyZ"
    assert instagram.post_code("https://www.instagram.com/contoh.akun/") is None


def test_tiktok_urls() -> None:
    assert tiktok.profile_handle("https://www.tiktok.com/@contoh.akun") == "contoh.akun"
    assert tiktok.video_id("https://www.tiktok.com/@contoh.akun/video/7312345678901234567") == (
        "7312345678901234567"
    )
    assert tiktok.video_id("https://www.tiktok.com/@contoh.akun") is None
    assert tiktok.profile_handle("https://tiktok.com.evil.test/@a") is None


@pytest.mark.parametrize(
    ("url", "gate"),
    [
        ("https://accounts.google.com/v3/signin/identifier", PageGate.LOGIN_REQUIRED),
        ("https://www.instagram.com/accounts/login/?next=/x/", PageGate.LOGIN_REQUIRED),
        ("https://www.instagram.com/challenge/abc/", PageGate.CHALLENGE),
        ("https://accounts.google.com/v3/signin/rejected?continue=x", PageGate.REJECTED),
        ("https://www.tiktok.com/login", PageGate.LOGIN_REQUIRED),
        ("https://www.instagram.com/contoh.akun/", PageGate.OK),
    ],
)
def test_url_gate(url: str, gate: PageGate) -> None:
    assert classify_url_gate(url) is gate
