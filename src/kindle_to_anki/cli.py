"""Command-line interface for Kindle to Anki ingestion and inspection."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from kindle_to_anki.config import Settings
from kindle_to_anki.db.repository import KindleRepository, create_db_engine
from kindle_to_anki.domain import HighlightIntent, ScrapedBook
from kindle_to_anki.ingestors.amazon_notebook import (
    AmazonNotebookIngestor,
    authenticate_interactively,
)
from kindle_to_anki.ingestors.base import AuthenticationRequiredError, IngestorError

app = typer.Typer(
    name="kindle-to-anki",
    help="Ingest Kindle highlights & notes into SQLite for downstream Anki card generation.",
    no_args_is_help=True,
)
console = Console()


def _load_settings(db_path: Path | None = None) -> Settings:
    settings = Settings()
    if db_path is not None:
        settings.db_path = db_path
    return settings


def _get_repo(settings: Settings) -> KindleRepository:
    engine = create_db_engine(settings.db_path)
    return KindleRepository(engine)


@app.command()
def auth(
    timeout: Annotated[
        int,
        typer.Option("--timeout", "-t", help="Seconds to wait for interactive Amazon sign-in."),
    ] = 300,
) -> None:
    """Open a visible browser window to sign into Amazon and save your session locally."""
    settings = _load_settings()
    console.print(
        f"[bold cyan]Opening Chromium at[/bold cyan] {settings.notebook_url}\n"
        "Please complete Amazon sign-in (and 2FA if prompted) in the browser window..."
    )
    try:
        saved_path = authenticate_interactively(settings, timeout_seconds=timeout)
    except IngestorError as exc:
        console.print(f"[bold red]Authentication failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(f"[bold green]Session saved successfully to[/bold green] {saved_path}")


@app.command()
def sync(
    asin: Annotated[
        str | None,
        typer.Option("--asin", help="Only sync a specific book ASIN."),
    ] = None,
    limit_books: Annotated[
        int | None,
        typer.Option("--limit-books", "-n", help="Maximum number of recent books to scrape."),
    ] = None,
    headed: Annotated[
        bool,
        typer.Option("--headed", help="Run Chromium with a visible window instead of headless."),
    ] = False,
    db_path: Annotated[
        Path | None,
        typer.Option("--db-path", help="Override SQLite database path."),
    ] = None,
) -> None:
    """Scrape Kindle highlights via Playwright and idempotently upsert them into SQLite."""
    settings = _load_settings(db_path)
    repo = _get_repo(settings)
    run_id = repo.start_sync_run(source=AmazonNotebookIngestor.source_name)

    def _on_book(book: ScrapedBook, idx: int, total: int) -> None:
        console.print(
            f"  [dim][{idx}/{total}][/dim] [bold]{book.title}[/bold] "
            f"([cyan]{len(book.highlights)}[/cyan] annotations)"
        )

    ingestor = AmazonNotebookIngestor(
        settings,
        headless=not headed,
        on_book_scraped=_on_book,
    )

    console.print("[bold cyan]Starting Kindle Notebook sync...[/bold cyan]")
    try:
        scraped_books = ingestor.fetch_books(asin_filter=asin, limit_books=limit_books)
        stats = repo.upsert_books(
            scraped_books,
            settings,
            source=AmazonNotebookIngestor.source_name,
        )
        repo.finish_sync_run(run_id, stats)
    except AuthenticationRequiredError as exc:
        repo.fail_sync_run(run_id, str(exc))
        console.print(f"[bold yellow]Authentication required:[/bold yellow] {exc}")
        raise typer.Exit(code=2) from exc
    except Exception as exc:
        repo.fail_sync_run(run_id, str(exc))
        console.print(f"[bold red]Sync failed:[/bold red] {exc}")
        raise typer.Exit(code=1) from exc

    summary = Table(title="Sync Summary", show_header=True, header_style="bold green")
    summary.add_column("Books Processed", justify="right")
    summary.add_column("Highlights Seen", justify="right")
    summary.add_column("New Inserted", justify="right")
    summary.add_column("Existing Updated", justify="right")
    summary.add_row(
        str(stats.books_processed),
        str(stats.highlights_seen),
        f"+{stats.highlights_inserted}",
        str(stats.highlights_updated),
    )
    console.print(summary)


@app.command()
def books(
    db_path: Annotated[
        Path | None,
        typer.Option("--db-path", help="Override SQLite database path."),
    ] = None,
) -> None:
    """List synced Kindle books and highlight counts stored in SQLite."""
    settings = _load_settings(db_path)
    repo = _get_repo(settings)
    items = repo.list_books()

    if not items:
        console.print("[yellow]No books synced yet. Run 'uv run kindle-to-anki sync'.[/yellow]")
        return

    table = Table(title=f"Synced Books ({len(items)})", header_style="bold cyan")
    table.add_column("ASIN", style="dim")
    table.add_column("Title", style="bold")
    table.add_column("Author")
    table.add_column("Total", justify="right")
    table.add_column("Anki", justify="right", style="green")
    table.add_column("Quotes", justify="right", style="blue")
    table.add_column("Last Annotated", style="dim")

    for b in items:
        table.add_row(
            b.asin,
            b.title,
            b.author or "-",
            str(b.total_highlights),
            str(b.anki_candidates),
            str(b.quotes),
            b.last_annotated_text or "-",
        )
    console.print(table)


@app.command()
def highlights(
    asin: Annotated[
        str | None,
        typer.Option("--asin", help="Filter by book ASIN."),
    ] = None,
    intent: Annotated[
        HighlightIntent | None,
        typer.Option("--intent", "-i", help="Filter by highlight intent."),
    ] = None,
    color: Annotated[
        str | None,
        typer.Option("--color", "-c", help="Filter by highlight color (yellow, blue, pink, orange)."),
    ] = None,
    limit: Annotated[
        int,
        typer.Option("--limit", "-n", help="Maximum rows to display."),
    ] = 50,
    db_path: Annotated[
        Path | None,
        typer.Option("--db-path", help="Override SQLite database path."),
    ] = None,
) -> None:
    """Inspect highlights stored in SQLite."""
    settings = _load_settings(db_path)
    repo = _get_repo(settings)
    rows = repo.list_highlights(
        book_asin=asin,
        intent=intent.value if intent else None,
        color=color,
        limit=limit,
    )

    if not rows:
        console.print("[yellow]No matching highlights found.[/yellow]")
        return

    table = Table(title=f"Highlights (showing {len(rows)})", header_style="bold cyan")
    table.add_column("ID", justify="right", style="dim")
    table.add_column("Book", max_width=24)
    table.add_column("Color")
    table.add_column("Intent")
    table.add_column("Words", justify="right")
    table.add_column("Highlight Text", max_width=56)
    table.add_column("Note", max_width=20)

    for h in rows:
        table.add_row(
            str(h.id),
            h.book.title if h.book else "-",
            h.color,
            h.intent,
            str(h.word_count),
            h.text or "[dim](standalone note)[/dim]",
            h.note or "-",
        )
    console.print(table)


@app.command("set-intent")
def set_intent(
    highlight_id: Annotated[int, typer.Argument(help="Database ID of the highlight.")],
    intent: Annotated[HighlightIntent, typer.Argument(help="New intent to lock.")],
    db_path: Annotated[
        Path | None,
        typer.Option("--db-path", help="Override SQLite database path."),
    ] = None,
) -> None:
    """Manually reclassify a highlight (e.g. mark an old yellow phrase as 'quote' or 'ignored')."""
    settings = _load_settings(db_path)
    repo = _get_repo(settings)
    updated = repo.set_highlight_intent(highlight_id, intent)
    if not updated:
        console.print(f"[bold red]Highlight #{highlight_id} not found.[/bold red]")
        raise typer.Exit(code=1)
    console.print(
        f"[bold green]Highlight #{highlight_id} updated to '{intent.value}' (locked).[/bold green]"
    )


@app.command()
def runs(
    limit: Annotated[
        int,
        typer.Option("--limit", "-n", help="Number of recent sync runs to list."),
    ] = 10,
    db_path: Annotated[
        Path | None,
        typer.Option("--db-path", help="Override SQLite database path."),
    ] = None,
) -> None:
    """Show the audit history of sync pipeline executions."""
    settings = _load_settings(db_path)
    repo = _get_repo(settings)
    items = repo.list_sync_runs(limit=limit)

    if not items:
        console.print("[yellow]No sync runs recorded yet.[/yellow]")
        return

    table = Table(title="Recent Sync Runs", header_style="bold cyan")
    table.add_column("ID", justify="right", style="dim")
    table.add_column("Status")
    table.add_column("Source")
    table.add_column("Started At")
    table.add_column("Books", justify="right")
    table.add_column("+Inserted", justify="right", style="green")
    table.add_column("~Updated", justify="right", style="yellow")
    table.add_column("Error", max_width=40, style="red")

    for r in items:
        table.add_row(
            str(r.id),
            r.status,
            r.source,
            r.started_at.strftime("%Y-%m-%d %H:%M:%S"),
            str(r.books_processed),
            str(r.highlights_inserted),
            str(r.highlights_updated),
            r.error_message or "-",
        )
    console.print(table)
