"""Tests for SQLite idempotent repository upserts and CLI commands."""

from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from kindle_to_anki.cli import app
from kindle_to_anki.config import Settings
from kindle_to_anki.db.repository import KindleRepository, create_db_engine
from kindle_to_anki.domain import HighlightIntent, ScrapedBook, ScrapedHighlight
from kindle_to_anki.ingestors.base import AuthenticationRequiredError

runner = CliRunner()


def test_idempotent_weekly_upserts_and_intent_locking(tmp_path: Path) -> None:
    db_path = tmp_path / "test_kindle.db"
    settings = Settings(db_path=db_path)
    repo = KindleRepository(create_db_engine(db_path))

    week_1_payload = [
        ScrapedBook(
            asin="B073PGQG54",
            title="Atomic Habits",
            author="James Clear",
            highlights=[
                ScrapedHighlight(text="ubiquitous", color="yellow", location="Page: 12"),
                ScrapedHighlight(
                    text="Goals are good for setting a direction, systems are best for making progress.",
                    color="yellow",
                    location="Page: 27",
                ),
                ScrapedHighlight(
                    text="Habits are the compound interest of self-improvement.",
                    color="blue",
                    location="Page: 16",
                ),
            ],
        )
    ]

    # Week 1: initial insert
    stats_w1 = repo.upsert_books(week_1_payload, settings)
    assert stats_w1.books_processed == 1
    assert stats_w1.highlights_inserted == 3
    assert stats_w1.highlights_updated == 0

    summaries = repo.list_books()
    assert len(summaries) == 1
    assert summaries[0].total_highlights == 3
    assert summaries[0].anki_candidates == 2
    assert summaries[0].quotes == 1

    # Week 2: exact same data -> 0 inserts, 0 updates
    stats_w2 = repo.upsert_books(week_1_payload, settings)
    assert stats_w2.highlights_inserted == 0
    assert stats_w2.highlights_updated == 0

    # User manually overrides the old yellow quote (#2) to 'quote' via CLI/repo (locks intent)
    all_highlights = repo.list_highlights()
    old_yellow_quote = next(h for h in all_highlights if h.text.startswith("Goals are good"))
    vocab_item = next(h for h in all_highlights if h.text == "ubiquitous")

    assert repo.set_highlight_intent(old_yellow_quote.id, HighlightIntent.QUOTE) is True

    # Week 3:
    # - 'ubiquitous' gets changed to blue on Kindle -> auto-reclassified to 'quote'
    # - 'Goals are good...' stays yellow on Kindle -> remains locked as 'quote' (no update!)
    week_3_payload = [
        ScrapedBook(
            asin="B073PGQG54",
            title="Atomic Habits",
            author="James Clear",
            highlights=[
                ScrapedHighlight(text="ubiquitous", color="blue", location="Page: 12"),
                ScrapedHighlight(
                    text="Goals are good for setting a direction, systems are best for making progress.",
                    color="yellow",
                    location="Page: 27",
                ),
            ],
        )
    ]
    stats_w3 = repo.upsert_books(week_3_payload, settings)
    assert stats_w3.highlights_inserted == 0
    assert stats_w3.highlights_updated == 1

    refreshed = {h.id: h for h in repo.list_highlights()}
    assert refreshed[vocab_item.id].color == "blue"
    assert refreshed[vocab_item.id].intent == HighlightIntent.QUOTE.value
    assert refreshed[old_yellow_quote.id].intent == HighlightIntent.QUOTE.value
    assert refreshed[old_yellow_quote.id].intent_locked is True


def test_cli_sync_books_highlights_and_runs_flow(tmp_path: Path) -> None:
    db_path = tmp_path / "cli_kindle.db"
    fake_books = [
        ScrapedBook(
            asin="B008ZPGJ0O",
            title="Dune",
            author="Frank Herbert",
            highlights=[
                ScrapedHighlight(text="gom jabbar", color="yellow", location="Location: 140"),
                ScrapedHighlight(
                    text="Fear is the mind-killer.",
                    color="blue",
                    location="Location: 195",
                ),
            ],
        )
    ]

    with patch(
        "kindle_to_anki.cli.AmazonNotebookIngestor.fetch_books",
        return_value=fake_books,
    ):
        res_sync = runner.invoke(app, ["sync", "--db-path", str(db_path)])
        assert res_sync.exit_code == 0, res_sync.output
        assert "+2" in res_sync.output

    res_books = runner.invoke(app, ["books", "--db-path", str(db_path)])
    assert res_books.exit_code == 0
    assert "Dune" in res_books.output
    assert "B008ZPGJ0O" in res_books.output

    res_highlights = runner.invoke(
        app, ["highlights", "--intent", "anki_candidate", "--db-path", str(db_path)]
    )
    assert res_highlights.exit_code == 0
    assert "gom jabbar" in res_highlights.output
    assert "mind-killer" not in res_highlights.output

    res_runs = runner.invoke(app, ["runs", "--db-path", str(db_path)])
    assert res_runs.exit_code == 0
    assert "success" in res_runs.output


def test_cli_sync_reports_missing_auth_with_exit_code_2(tmp_path: Path) -> None:
    db_path = tmp_path / "unauth.db"
    with patch(
        "kindle_to_anki.cli.AmazonNotebookIngestor.fetch_books",
        side_effect=AuthenticationRequiredError("Run 'uv run kindle-to-anki auth' first."),
    ):
        res = runner.invoke(app, ["sync", "--db-path", str(db_path)])
        assert res.exit_code == 2
        assert "Authentication required" in res.output
