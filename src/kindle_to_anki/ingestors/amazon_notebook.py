"""Playwright authenticator and scraper for `read.amazon.com/notebook`."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from kindle_to_anki.config import Settings
from kindle_to_anki.domain import ScrapedBook
from kindle_to_anki.ingestors.amazon_parser import (
    parse_book_annotations_html,
    parse_library_books_html,
)
from kindle_to_anki.ingestors.base import AuthenticationRequiredError, IngestorError

BookProgressCallback = Callable[[ScrapedBook, int, int], None]

_MAX_SIDEBAR_SCROLL_ROUNDS = 30
_MAX_ANNOTATION_PAGE_SCROLLS = 50


def _save_restricted_storage_state(save_fn: Callable[[str], object], target_path: Path) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    save_fn(str(target_path))
    try:
        os.chmod(target_path, 0o600)
    except OSError:
        pass


def authenticate_interactively(settings: Settings, *, timeout_seconds: int = 300) -> Path:
    """Open a visible Chromium window for the user to log into Amazon and save session cookies."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        try:
            context_kwargs: dict[str, object] = {}
            if settings.auth_state_path.exists():
                context_kwargs["storage_state"] = str(settings.auth_state_path)

            context = browser.new_context(**context_kwargs)  # type: ignore[arg-type]
            page = context.new_page()
            page.goto(settings.notebook_url, wait_until="domcontentloaded")

            try:
                page.locator("#kp-notebook-library").wait_for(
                    state="visible",
                    timeout=timeout_seconds * 1000,
                )
            except PlaywrightTimeoutError as exc:
                raise AuthenticationRequiredError(
                    f"Timed out after {timeout_seconds}s waiting for Kindle Notebook to load. "
                    "Please complete sign-in in the browser window and try again."
                ) from exc

            _save_restricted_storage_state(
                lambda path: context.storage_state(path=path),
                settings.auth_state_path,
            )
            return settings.auth_state_path
        finally:
            browser.close()


class AmazonNotebookIngestor:
    """Scrapes Kindle Store books and annotations from `read.amazon.com/notebook`."""

    source_name = "amazon_notebook"

    def __init__(
        self,
        settings: Settings,
        *,
        headless: bool = True,
        on_book_scraped: BookProgressCallback | None = None,
    ) -> None:
        self._settings = settings
        self._headless = headless
        self._on_book_scraped = on_book_scraped

    def fetch_books(
        self,
        *,
        asin_filter: str | None = None,
        limit_books: int | None = None,
    ) -> list[ScrapedBook]:
        if not self._settings.auth_state_path.exists():
            raise AuthenticationRequiredError(
                f"Saved Amazon session not found at '{self._settings.auth_state_path}'. "
                "Run 'uv run kindle-to-anki auth' first."
            )

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=self._headless)
            try:
                context = browser.new_context(
                    storage_state=str(self._settings.auth_state_path),
                )
                page = context.new_page()
                page.goto(self._settings.notebook_url, wait_until="domcontentloaded", timeout=45_000)

                self._ensure_authenticated_and_ready(page)
                self._scroll_library_sidebar(page)

                library_html = page.locator("#kp-notebook-library").inner_html()
                books = parse_library_books_html(library_html)

                if asin_filter:
                    normalized_asin = asin_filter.strip().upper()
                    books = [b for b in books if b.asin.upper() == normalized_asin]
                if limit_books is not None and limit_books > 0:
                    books = books[:limit_books]

                total = len(books)
                for idx, book in enumerate(books, start=1):
                    self._load_book_annotations(page, book.asin)
                    self._scroll_all_annotation_pages(page)
                    annotations_html = page.locator("#kp-notebook-annotations").inner_html()
                    book.highlights = parse_book_annotations_html(annotations_html)
                    if self._on_book_scraped is not None:
                        self._on_book_scraped(book, idx, total)

                # Refresh saved cookies so active sessions stay alive across weekly runs
                _save_restricted_storage_state(
                    lambda path: context.storage_state(path=path),
                    self._settings.auth_state_path,
                )
                return books
            finally:
                browser.close()

    def _ensure_authenticated_and_ready(self, page: Page) -> None:
        url_lower = page.url.lower()
        if "/ap/signin" in url_lower or "/ap/cvf" in url_lower or "/errors/validatecaptcha" in url_lower:
            raise AuthenticationRequiredError(
                "Amazon redirected to sign-in or human verification. "
                "Run 'uv run kindle-to-anki auth' in a visible browser to refresh your session."
            )

        try:
            page.locator("#kp-notebook-library").wait_for(state="visible", timeout=20_000)
        except PlaywrightTimeoutError as exc:
            if (
                "/ap/signin" in page.url.lower()
                or page.locator("#ap_email, input[name='email']").count() > 0
            ):
                raise AuthenticationRequiredError(
                    "Amazon session expired. Run 'uv run kindle-to-anki auth' to sign in again."
                ) from exc
            raise IngestorError(
                f"Kindle Notebook library (#kp-notebook-library) did not load at URL: {page.url}"
            ) from exc

    def _scroll_library_sidebar(self, page: Page) -> None:
        previous_count = 0
        for _ in range(_MAX_SIDEBAR_SCROLL_ROUNDS):
            items = page.locator("#kp-notebook-library .kp-notebook-library-each-book")
            current_count = items.count()
            if current_count == 0 or current_count == previous_count:
                break
            previous_count = current_count
            items.nth(current_count - 1).scroll_into_view_if_needed()
            page.wait_for_timeout(400)

    def _load_book_annotations(self, page: Page, asin: str) -> None:
        current_asin_input = page.locator("input#kp-notebook-annotations-asin")
        if current_asin_input.count() > 0:
            current_val = (current_asin_input.first.get_attribute("value") or "").strip()
            if current_val.upper() == asin.upper():
                return

        book_locator = page.locator(f'#kp-notebook-library [id="{asin}"]')
        if book_locator.count() == 0:
            raise IngestorError(f"Book card for ASIN '{asin}' was not found in the library sidebar.")

        book_locator.first.scroll_into_view_if_needed()
        book_locator.first.click()

        try:
            page.locator(f'input#kp-notebook-annotations-asin[value="{asin}"]').wait_for(
                state="attached",
                timeout=20_000,
            )
        except PlaywrightTimeoutError:
            # Fallback settle wait if Amazon omits the hidden ASIN input on empty notebooks
            page.wait_for_timeout(1_500)

    def _scroll_all_annotation_pages(self, page: Page) -> None:
        for _ in range(_MAX_ANNOTATION_PAGE_SCROLLS):
            next_token_locator = page.locator(
                "#kp-notebook-annotations input.kp-notebook-annotations-next-page-start"
            )
            if next_token_locator.count() == 0:
                break
            token_val = (next_token_locator.last.get_attribute("value") or "").strip()
            if not token_val:
                break

            before_tokens = next_token_locator.count()
            rows = page.locator("#kp-notebook-annotations .kp-notebook-highlight")
            if rows.count() > 0:
                rows.last.scroll_into_view_if_needed()
            else:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

            page.wait_for_timeout(900)
            # Remove consumed pagination inputs or stop when no further pages load
            if next_token_locator.count() == before_tokens:
                latest_val = (next_token_locator.last.get_attribute("value") or "").strip()
                if latest_val == token_val:
                    break
