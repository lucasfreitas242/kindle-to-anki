"""Domain models, enums, and deterministic content hashing."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import StrEnum


class HighlightColor(StrEnum):
    YELLOW = "yellow"
    BLUE = "blue"
    PINK = "pink"
    ORANGE = "orange"
    UNKNOWN = "unknown"


class HighlightIntent(StrEnum):
    ANKI_CANDIDATE = "anki_candidate"
    QUOTE = "quote"
    IGNORED = "ignored"


class AnkiSyncStatus(StrEnum):
    PENDING = "pending"
    EXPORTED = "exported"


def normalize_text(value: str) -> str:
    """Collapse consecutive whitespace/newlines and trim outer spaces."""
    return " ".join(value.split())


def count_words(value: str) -> int:
    """Count whitespace-delimited words in normalized text."""
    normalized = normalize_text(value)
    if not normalized:
        return 0
    return len(normalized.split(" "))


def compute_content_hash(
    asin: str,
    text: str,
    *,
    note: str | None = None,
    location: str | None = None,
) -> str:
    """Compute a deterministic SHA-256 deduplication key for a highlight or standalone note."""
    clean_asin = asin.strip().upper()
    clean_text = normalize_text(text)
    if clean_text:
        payload = f"{clean_asin}::{clean_text}"
    else:
        clean_note = normalize_text(note or "")
        clean_loc = normalize_text(location or "")
        payload = f"{clean_asin}::NOTE::{clean_note}::{clean_loc}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class ScrapedHighlight:
    """Raw highlight/annotation extracted by an ingestor."""

    text: str
    color: str = HighlightColor.YELLOW.value
    note: str | None = None
    location: str | None = None


@dataclass(slots=True)
class ScrapedBook:
    """Raw book metadata and its highlights extracted by an ingestor."""

    asin: str
    title: str
    author: str | None = None
    cover_url: str | None = None
    last_annotated_text: str | None = None
    highlights: list[ScrapedHighlight] = field(default_factory=list)


@dataclass(slots=True)
class UpsertStats:
    """Counters summarizing an idempotent database sync operation."""

    books_processed: int = 0
    highlights_seen: int = 0
    highlights_inserted: int = 0
    highlights_updated: int = 0
