"""SQLite engine setup and idempotent repository operations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, func, select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from kindle_to_anki.config import Settings
from kindle_to_anki.db.models import Base, Book, Highlight, SyncRun, utc_now
from kindle_to_anki.domain import (
    HighlightIntent,
    ScrapedBook,
    UpsertStats,
    compute_content_hash,
    count_words,
    normalize_text,
)


@dataclass(slots=True)
class BookSummary:
    id: int
    asin: str
    title: str
    author: str | None
    total_highlights: int
    anki_candidates: int
    quotes: int
    last_annotated_text: str | None


def create_db_engine(db_path: Path) -> Engine:
    """Create a SQLite engine, ensure parent directory exists, and initialize tables."""
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{db_path}"
    else:
        url = "sqlite:///:memory:"

    engine = create_engine(url, future=True)

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


class KindleRepository:
    """Persistence facade encapsulating idempotent upserts and queries."""

    def __init__(self, engine: Engine) -> None:
        self._session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def start_sync_run(self, source: str = "amazon_notebook") -> int:
        with self._session_factory.begin() as session:
            run = SyncRun(source=source, status="running", started_at=utc_now())
            session.add(run)
            session.flush()
            return run.id

    def finish_sync_run(self, run_id: int, stats: UpsertStats) -> None:
        with self._session_factory.begin() as session:
            run = session.get(SyncRun, run_id)
            if run is None:
                return
            run.status = "success"
            run.finished_at = utc_now()
            run.books_processed = stats.books_processed
            run.highlights_seen = stats.highlights_seen
            run.highlights_inserted = stats.highlights_inserted
            run.highlights_updated = stats.highlights_updated

    def fail_sync_run(self, run_id: int, error_message: str) -> None:
        with self._session_factory.begin() as session:
            run = session.get(SyncRun, run_id)
            if run is None:
                return
            run.status = "failed"
            run.finished_at = utc_now()
            run.error_message = error_message

    def upsert_books(
        self,
        scraped_books: Sequence[ScrapedBook],
        settings: Settings,
        *,
        source: str = "amazon_notebook",
    ) -> UpsertStats:
        stats = UpsertStats()
        with self._session_factory.begin() as session:
            for scraped_book in scraped_books:
                book = self._upsert_single_book(session, scraped_book)
                stats.books_processed += 1

                # Deduplicate identical highlights within the same scrape batch
                seen_hashes_in_batch: set[str] = set()
                for item in scraped_book.highlights:
                    clean_text = normalize_text(item.text)
                    clean_note = normalize_text(item.note) if item.note else None
                    if not clean_text and not clean_note:
                        continue

                    content_hash = compute_content_hash(
                        scraped_book.asin,
                        clean_text,
                        note=clean_note,
                        location=item.location,
                    )
                    if content_hash in seen_hashes_in_batch:
                        continue
                    seen_hashes_in_batch.add(content_hash)
                    stats.highlights_seen += 1

                    inserted, updated = self._upsert_single_highlight(
                        session=session,
                        book_id=book.id,
                        content_hash=content_hash,
                        clean_text=clean_text,
                        clean_note=clean_note,
                        color=(item.color or "yellow").strip().lower(),
                        location=normalize_text(item.location) if item.location else None,
                        settings=settings,
                        source=source,
                    )
                    if inserted:
                        stats.highlights_inserted += 1
                    elif updated:
                        stats.highlights_updated += 1

        return stats

    def _upsert_single_book(self, session: Session, scraped: ScrapedBook) -> Book:
        clean_asin = scraped.asin.strip().upper()
        stmt = select(Book).where(Book.asin == clean_asin)
        book = session.scalar(stmt)
        now = utc_now()

        if book is None:
            book = Book(
                asin=clean_asin,
                title=normalize_text(scraped.title) or clean_asin,
                author=normalize_text(scraped.author) if scraped.author else None,
                cover_url=scraped.cover_url,
                last_annotated_text=(
                    normalize_text(scraped.last_annotated_text)
                    if scraped.last_annotated_text
                    else None
                ),
                last_synced_at=now,
            )
            session.add(book)
            session.flush()
            return book

        if scraped.title:
            book.title = normalize_text(scraped.title)
        if scraped.author:
            book.author = normalize_text(scraped.author)
        if scraped.cover_url:
            book.cover_url = scraped.cover_url
        if scraped.last_annotated_text:
            book.last_annotated_text = normalize_text(scraped.last_annotated_text)
        book.last_synced_at = now
        book.updated_at = now
        return book

    def _upsert_single_highlight(
        self,
        *,
        session: Session,
        book_id: int,
        content_hash: str,
        clean_text: str,
        clean_note: str | None,
        color: str,
        location: str | None,
        settings: Settings,
        source: str,
    ) -> tuple[bool, bool]:
        stmt = select(Highlight).where(Highlight.content_hash == content_hash)
        existing = session.scalar(stmt)
        derived_intent = settings.classify_intent(color, clean_note).value

        if existing is None:
            highlight = Highlight(
                book_id=book_id,
                content_hash=content_hash,
                text=clean_text,
                color=color,
                note=clean_note,
                location=location,
                word_count=count_words(clean_text),
                intent=derived_intent,
                intent_locked=False,
                source=source,
            )
            session.add(highlight)
            return True, False

        changed = False
        if existing.color != color:
            existing.color = color
            changed = True
        if existing.note != clean_note:
            existing.note = clean_note
            changed = True
        if location and existing.location != location:
            existing.location = location
            changed = True
        if not existing.intent_locked and existing.intent != derived_intent:
            existing.intent = derived_intent
            changed = True
        if changed:
            existing.updated_at = utc_now()

        return False, changed

    def list_books(self) -> list[BookSummary]:
        with self._session_factory() as session:
            books = session.scalars(select(Book).order_by(Book.updated_at.desc(), Book.id.desc())).all()
            counts_stmt = (
                select(
                    Highlight.book_id,
                    Highlight.intent,
                    func.count(Highlight.id),
                )
                .group_by(Highlight.book_id, Highlight.intent)
            )
            counts_by_book: dict[int, dict[str, int]] = {}
            for book_id, intent, count in session.execute(counts_stmt).all():
                counts_by_book.setdefault(book_id, {})[intent] = int(count)

            summaries: list[BookSummary] = []
            for book in books:
                intent_counts = counts_by_book.get(book.id, {})
                total = sum(intent_counts.values())
                summaries.append(
                    BookSummary(
                        id=book.id,
                        asin=book.asin,
                        title=book.title,
                        author=book.author,
                        total_highlights=total,
                        anki_candidates=intent_counts.get(HighlightIntent.ANKI_CANDIDATE.value, 0),
                        quotes=intent_counts.get(HighlightIntent.QUOTE.value, 0),
                        last_annotated_text=book.last_annotated_text,
                    )
                )
            return summaries

    def list_highlights(
        self,
        *,
        book_asin: str | None = None,
        intent: str | None = None,
        color: str | None = None,
        limit: int = 50,
    ) -> list[Highlight]:
        with self._session_factory() as session:
            stmt = (
                select(Highlight)
                .options(joinedload(Highlight.book))
                .join(Book, Highlight.book_id == Book.id)
                .order_by(Highlight.id.desc())
                .limit(limit)
            )
            if book_asin:
                stmt = stmt.where(Book.asin == book_asin.strip().upper())
            if intent:
                stmt = stmt.where(Highlight.intent == intent.strip().lower())
            if color:
                stmt = stmt.where(Highlight.color == color.strip().lower())
            return list(session.scalars(stmt).all())

    def set_highlight_intent(self, highlight_id: int, intent: HighlightIntent) -> bool:
        """Manually override and lock a highlight's intent so future syncs preserve it."""
        with self._session_factory.begin() as session:
            highlight = session.get(Highlight, highlight_id)
            if highlight is None:
                return False
            highlight.intent = intent.value
            highlight.intent_locked = True
            highlight.updated_at = utc_now()
            return True

    def list_sync_runs(self, limit: int = 10) -> list[SyncRun]:
        with self._session_factory() as session:
            stmt = select(SyncRun).order_by(SyncRun.id.desc()).limit(limit)
            return list(session.scalars(stmt).all())
