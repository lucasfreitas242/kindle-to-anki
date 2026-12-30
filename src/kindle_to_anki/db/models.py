"""SQLAlchemy ORM tables for books, highlights, and sync run audit logs."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from kindle_to_anki.domain import AnkiSyncStatus, HighlightColor, HighlightIntent


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    asin: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    author: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cover_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_annotated_text: Mapped[str | None] = mapped_column(String(256), nullable=True)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    highlights: Mapped[list[Highlight]] = relationship(
        back_populates="book", cascade="all, delete-orphan"
    )


class Highlight(Base):
    __tablename__ = "highlights"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    book_id: Mapped[int] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), index=True, nullable=False
    )
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    color: Mapped[str] = mapped_column(
        String(32), default=HighlightColor.YELLOW.value, nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    intent: Mapped[str] = mapped_column(
        String(32), default=HighlightIntent.ANKI_CANDIDATE.value, index=True, nullable=False
    )
    intent_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    anki_status: Mapped[str] = mapped_column(
        String(32), default=AnkiSyncStatus.PENDING.value, index=True, nullable=False
    )
    source: Mapped[str] = mapped_column(String(64), default="amazon_notebook", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )

    book: Mapped[Book] = relationship(back_populates="highlights")


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(64), default="amazon_notebook", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="running", nullable=False)
    books_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    highlights_seen: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    highlights_inserted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    highlights_updated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
