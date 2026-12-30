"""Base interfaces and exceptions for highlight ingestors."""

from __future__ import annotations

from typing import Protocol

from kindle_to_anki.domain import ScrapedBook


class IngestorError(RuntimeError):
    """Base error raised when an ingestion source fails."""


class AuthenticationRequiredError(IngestorError):
    """Raised when the Amazon session is missing, expired, or blocked by a sign-in gate."""


class HighlightIngestor(Protocol):
    """Common interface for pluggable highlight sources (Playwright, Email CSV, USB Clippings)."""

    source_name: str

    def fetch_books(
        self,
        *,
        asin_filter: str | None = None,
        limit_books: int | None = None,
    ) -> list[ScrapedBook]: ...
