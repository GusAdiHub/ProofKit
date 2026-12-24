import pytest

from proofkit.automation.google_forms import (
    FormUrlError,
    canonical_responder_url,
    validate_input_url,
)

FORM_ID = "1FAIpQLSdummyFormId_-123"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://forms.gle/AbC123", "https://forms.gle/AbC123"),
        ("  https://forms.gle/AbC123?x=1 ", "https://forms.gle/AbC123"),
        (
            f"https://docs.google.com/forms/d/e/{FORM_ID}/viewform?usp=send_form",
            f"https://docs.google.com/forms/d/e/{FORM_ID}/viewform",
        ),
        (
            f"https://docs.google.com/forms/u/1/d/e/{FORM_ID}/formResponse",
            f"https://docs.google.com/forms/d/e/{FORM_ID}/viewform",
        ),
    ],
)
def test_accepts_responder_urls(url: str, expected: str) -> None:
    assert validate_input_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://forms.gle/AbC123",
        "https://forms.gle/",
        "https://forms.gle/a/b",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://docs.google.com/forms/d/1abc/edit",
        f"https://docs.google.com.evil.test/forms/d/e/{FORM_ID}/viewform",
        "https://example.com/forms/d/e/x/viewform",
    ],
)
def test_rejects_unsafe_or_edit_urls(url: str) -> None:
    with pytest.raises(FormUrlError):
        validate_input_url(url)


def test_signin_redirect_is_not_responder() -> None:
    with pytest.raises(FormUrlError):
        canonical_responder_url("https://accounts.google.com/v3/signin/identifier?continue=x")
