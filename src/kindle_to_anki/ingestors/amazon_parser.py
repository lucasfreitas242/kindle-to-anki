"""Pure HTML parsers for Amazon Kindle Notebook (`read.amazon.com/notebook`)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from kindle_to_anki.domain import (
    HighlightColor,
    ScrapedBook,
    ScrapedHighlight,
    normalize_text,
)

_AUTHOR_PREFIX_RE = re.compile(r"^(?:by|por|von|de|par)\s*:\s*", re.IGNORECASE)
_NOTE_PREFIX_RE = re.compile(r"^(?:note|nota)\s*:\s*", re.IGNORECASE)

_CLASS_TO_COLOR: dict[str, str] = {
    "kp-notebook-highlight-yellow": HighlightColor.YELLOW.value,
    "kp-notebook-highlight-blue": HighlightColor.BLUE.value,
    "kp-notebook-highlight-pink": HighlightColor.PINK.value,
    "kp-notebook-highlight-orange": HighlightColor.ORANGE.value,
}

_HEADER_COLOR_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("yellow", HighlightColor.YELLOW.value),
    ("amarelo", HighlightColor.YELLOW.value),
    ("blue", HighlightColor.BLUE.value),
    ("azul", HighlightColor.BLUE.value),
    ("pink", HighlightColor.PINK.value),
    ("rosa", HighlightColor.PINK.value),
    ("orange", HighlightColor.ORANGE.value),
    ("laranja", HighlightColor.ORANGE.value),
)


def clean_author_name(raw_author: str | None) -> str | None:
    if not raw_author:
        return None
    cleaned = _AUTHOR_PREFIX_RE.sub("", normalize_text(raw_author)).strip()
    return cleaned or None


def parse_library_books_html(html: str) -> list[ScrapedBook]:
    """Parse book entries from the `#kp-notebook-library` sidebar HTML."""
    soup = BeautifulSoup(html, "html.parser")
    books: list[ScrapedBook] = []

    for book_el in soup.select(".kp-notebook-library-each-book"):
        asin = (book_el.get("id") or "").strip()
        if not asin:
            continue

        title_el = book_el.select_one("h2.kp-notebook-searchable") or book_el.select_one("h2")
        title = normalize_text(title_el.get_text(" ", strip=True)) if title_el else asin

        author_el = book_el.select_one("p.kp-notebook-searchable") or book_el.select_one("p")
        author = clean_author_name(author_el.get_text(" ", strip=True) if author_el else None)

        cover_el = book_el.select_one("img.kp-notebook-cover-image") or book_el.select_one("img")
        cover_url = str(cover_el.get("src")).strip() if cover_el and cover_el.get("src") else None

        date_el = book_el.select_one('[id^="kp-notebook-annotated-date"]')
        last_annotated = (
            normalize_text(date_el.get_text(" ", strip=True)) if date_el else None
        ) or None

        books.append(
            ScrapedBook(
                asin=asin,
                title=title,
                author=author,
                cover_url=cover_url,
                last_annotated_text=last_annotated,
            )
        )

    return books


def _extract_color_from_highlight(highlight_el: Tag | None, header_text: str) -> str:
    if highlight_el is not None:
        classes = highlight_el.get("class") or []
        if isinstance(classes, str):
            classes = classes.split()
        for cls in classes:
            if cls in _CLASS_TO_COLOR:
                return _CLASS_TO_COLOR[cls]

    lowered_header = header_text.lower()
    for keyword, color in _HEADER_COLOR_KEYWORDS:
        if keyword in lowered_header:
            return color

    return HighlightColor.YELLOW.value


def _extract_location(container: Tag, header_text: str) -> str | None:
    if "|" in header_text:
        after_pipe = normalize_text(header_text.split("|", 1)[1])
        if after_pipe:
            return after_pipe

    loc_input = container.select_one("input#kp-annotation-location")
    if loc_input and loc_input.get("value"):
        return f"Location: {str(loc_input.get('value')).strip()}"

    return None


def _extract_note_text(note_el: Tag | None) -> str | None:
    if note_el is None:
        return None
    inner_note = note_el.select_one("#note") or note_el.select_one('[id^="note"]')
    if inner_note is not None and inner_note is not note_el:
        raw = inner_note.get_text(" ", strip=True)
    else:
        raw = _NOTE_PREFIX_RE.sub("", note_el.get_text(" ", strip=True))
    cleaned = normalize_text(raw)
    return cleaned or None


def _find_annotation_root(tag: Tag, root_wrapper: Tag) -> Tag:
    """Walk up to the top-level annotation block inside `#kp-notebook-annotations`."""
    current: Tag = tag
    while current.parent is not None and isinstance(current.parent, Tag):
        if current.parent is root_wrapper:
            return current
        if current.parent.get("id") == "kp-notebook-annotations":
            return current
        current = current.parent
    return current


def parse_book_annotations_html(html: str) -> list[ScrapedHighlight]:
    """Parse all highlights, colors, locations, and notes from `#kp-notebook-annotations` HTML."""
    soup = BeautifulSoup(html, "html.parser")
    annotations_root: Tag = soup.select_one("#kp-notebook-annotations") or soup

    highlights: list[ScrapedHighlight] = []
    consumed_note_ids: set[int] = set()

    for highlight_el in annotations_root.select(".kp-notebook-highlight"):
        text_span = highlight_el.select_one("#highlight") or highlight_el.select_one(
            '[id^="highlight"]'
        )
        raw_text = (
            text_span.get_text(" ", strip=True)
            if text_span is not None
            else highlight_el.get_text(" ", strip=True)
        )
        clean_text = normalize_text(raw_text)

        block = _find_annotation_root(highlight_el, annotations_root)
        header_el = block.select_one('[id^="annotationHighlightHeader"]')
        header_text = normalize_text(header_el.get_text(" ", strip=True)) if header_el else ""

        color = _extract_color_from_highlight(highlight_el, header_text)
        location = _extract_location(block, header_text)

        note_text: str | None = None
        # Attach a note only when the block owns a single highlight so multi-item wrappers stay safe
        if len(block.select(".kp-notebook-highlight")) == 1:
            for candidate_note in block.select(".kp-notebook-note"):
                consumed_note_ids.add(id(candidate_note))
                extracted = _extract_note_text(candidate_note)
                if extracted:
                    note_text = extracted
                    break

        if clean_text or note_text:
            highlights.append(
                ScrapedHighlight(
                    text=clean_text,
                    color=color,
                    note=note_text,
                    location=location,
                )
            )

    # Emit standalone notes (notes added at a location without highlighting text)
    for note_el in annotations_root.select(".kp-notebook-note"):
        if id(note_el) in consumed_note_ids:
            continue
        note_text = _extract_note_text(note_el)
        if not note_text:
            continue

        block = _find_annotation_root(note_el, annotations_root)
        header_el = block.select_one('[id^="annotationNoteHeader"]') or block.select_one(
            '[id^="annotationHighlightHeader"]'
        )
        header_text = normalize_text(header_el.get_text(" ", strip=True)) if header_el else ""
        location = _extract_location(block, header_text)

        highlights.append(
            ScrapedHighlight(
                text="",
                color=HighlightColor.UNKNOWN.value,
                note=note_text,
                location=location,
            )
        )

    return highlights
