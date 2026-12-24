"""Model data bersama. Fase 1 hanya memuat model untuk spike browser."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class PageGate(StrEnum):
    """Kondisi halaman sebelum observasi apa pun dilakukan."""

    OK = "ok"
    LOGIN_REQUIRED = "login_required"
    CHALLENGE = "challenge"
    REJECTED = "rejected"  # situs menolak browser otomatis (mis. Google signin/rejected)


class ObservationStatus(StrEnum):
    """Hasil observasi read-only. Hanya POSITIVE yang boleh menjadi `verified`."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    PENDING = "pending"  # contoh: "Requested" pada akun privat; bukan Following
    UNKNOWN = "unknown"
    LOGIN_REQUIRED = "login_required"
    CHALLENGE = "challenge"
    REJECTED = "rejected"
    TARGET_MISMATCH = "target_mismatch"
    UNAVAILABLE = "unavailable"


class Observation(BaseModel):
    status: ObservationStatus
    reason: str
    observed_label: str | None = None

    @property
    def is_verified(self) -> bool:
        return self.status is ObservationStatus.POSITIVE


class FormFieldType(StrEnum):
    SHORT_TEXT = "short_text"
    PARAGRAPH = "paragraph"
    MULTIPLE_CHOICE = "multiple_choice"
    CHECKBOXES = "checkboxes"
    DROPDOWN = "dropdown"
    FILE_UPLOAD = "file_upload"
    DATE = "date"
    TIME = "time"
    SCALE_OR_GRID = "scale_or_grid"
    TEXT_ONLY = "text_only"  # judul/deskripsi tanpa input
    UNKNOWN = "unknown"


class FormLink(BaseModel):
    text: str
    href: str


class FormField(BaseModel):
    index: int
    label: str
    description: str = ""
    type: FormFieldType
    required: bool = False
    options: list[str] = Field(default_factory=list)
    links: list[FormLink] = Field(default_factory=list)
    upload_hint: str | None = None  # teks batas file yang terlihat, apa adanya


class FormSnapshot(BaseModel):
    """Struktur halaman responder yang sedang terlihat; bukan seluruh form bercabang."""

    url: str
    title: str
    description: str = ""
    links: list[FormLink] = Field(default_factory=list)
    fields: list[FormField] = Field(default_factory=list)
    has_next_section: bool = False
    has_submit: bool = False
    requires_sign_in_notice: str | None = None
    warnings: list[str] = Field(default_factory=list)
