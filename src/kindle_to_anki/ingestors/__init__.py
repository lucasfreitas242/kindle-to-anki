"""Highlight ingestion adapters."""

from kindle_to_anki.ingestors.amazon_notebook import (
    AmazonNotebookIngestor,
    authenticate_interactively,
)
from kindle_to_anki.ingestors.base import (
    AuthenticationRequiredError,
    HighlightIngestor,
    IngestorError,
)

__all__ = [
    "AmazonNotebookIngestor",
    "AuthenticationRequiredError",
    "HighlightIngestor",
    "IngestorError",
    "authenticate_interactively",
]
