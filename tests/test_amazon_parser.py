"""Tests for Amazon Kindle Notebook HTML parsers."""

from kindle_to_anki.ingestors.amazon_parser import (
    parse_book_annotations_html,
    parse_library_books_html,
)

SAMPLE_LIBRARY_HTML = """
<div id="kp-notebook-library">
  <div id="B073PGQG54" class="a-row kp-notebook-library-each-book">
    <img class="kp-notebook-cover-image" src="https://m.media-amazon.com/images/I/atomic.jpg" />
    <h2 class="a-size-base-plus kp-notebook-searchable">Atomic Habits</h2>
    <p class="a-size-base kp-notebook-searchable">By: James Clear</p>
    <span id="kp-notebook-annotated-date-B073PGQG54">Last accessed on Sunday December 27, 2026</span>
  </div>
  <div id="B008ZPGJ0O" class="a-row kp-notebook-library-each-book">
    <img class="kp-notebook-cover-image" src="https://m.media-amazon.com/images/I/dune.jpg" />
    <h2 class="a-size-base-plus kp-notebook-searchable">Dune</h2>
    <p class="a-size-base kp-notebook-searchable">Por: Frank Herbert</p>
    <span id="kp-notebook-annotated-date-B008ZPGJ0O">Acessado pela última vez em segunda-feira, 21 de dezembro de 2026</span>
  </div>
</div>
"""

SAMPLE_ANNOTATIONS_HTML = """
<div id="kp-notebook-annotations">
  <input type="hidden" id="kp-notebook-annotations-asin" value="B073PGQG54" />

  <!-- 1. Yellow vocabulary highlight with hidden empty note placeholder (Amazon default DOM) -->
  <div id="QT1" class="a-row a-spacing-base">
    <div class="a-column a-span10 kp-notebook-row-separator">
      <span id="annotationHighlightHeader">Yellow highlight | Page: 19</span>
      <div class="a-row kp-notebook-highlight kp-notebook-selectable kp-notebook-highlight-yellow">
        <span id="highlight">compounding</span>
      </div>
      <div id="note-QT1" class="a-row kp-notebook-note aok-hidden">
        <span id="note-label">Note:</span>
        <span id="note"></span>
      </div>
    </div>
  </div>

  <!-- 2. Blue phrase highlight (second color option on Kindle) -->
  <div id="QT2" class="a-row a-spacing-base">
    <div class="a-column a-span10 kp-notebook-row-separator">
      <span id="annotationHighlightHeader">Blue highlight | Location: 412</span>
      <div class="a-row kp-notebook-highlight kp-notebook-selectable kp-notebook-highlight-blue">
        <span id="highlight">You do not rise to the level of your goals. You fall to the level of your systems.</span>
      </div>
      <div id="note-QT2" class="a-row kp-notebook-note aok-hidden">
        <span id="note"></span>
      </div>
    </div>
  </div>

  <!-- 3. Localized PT-BR header fallback + attached note -->
  <div id="QT3" class="a-row a-spacing-base">
    <div class="a-column a-span10 kp-notebook-row-separator">
      <span id="annotationHighlightHeader-3">Destaque rosa | Posição: 890</span>
      <div class="a-row kp-notebook-highlight">
        <span id="highlight">plateau of latent potential</span>
      </div>
      <div id="note-QT3" class="a-row kp-notebook-note">
        <span id="note-label">Nota:</span>
        <span id="note">great idiom</span>
      </div>
    </div>
  </div>

  <!-- 4. Standalone note without highlight -->
  <div id="QT4" class="a-row a-spacing-base">
    <div class="a-column a-span10 kp-notebook-row-separator">
      <span id="annotationNoteHeader">Note | Page: 102</span>
      <div id="note-QT4" class="a-row kp-notebook-note">
        <span id="note-label">Note:</span>
        <span id="note">Review chapter 8 examples</span>
      </div>
    </div>
  </div>
</div>
"""


def test_parse_library_books_html_extracts_metadata_and_strips_author_prefixes() -> None:
    books = parse_library_books_html(SAMPLE_LIBRARY_HTML)
    assert len(books) == 2

    assert books[0].asin == "B073PGQG54"
    assert books[0].title == "Atomic Habits"
    assert books[0].author == "James Clear"
    assert books[0].cover_url == "https://m.media-amazon.com/images/I/atomic.jpg"
    assert books[0].last_annotated_text == "Last accessed on Sunday December 27, 2026"

    assert books[1].asin == "B008ZPGJ0O"
    assert books[1].title == "Dune"
    assert books[1].author == "Frank Herbert"


def test_parse_book_annotations_html_handles_colors_notes_and_hidden_placeholders() -> None:
    items = parse_book_annotations_html(SAMPLE_ANNOTATIONS_HTML)
    assert len(items) == 4

    # 1. Yellow highlight with empty hidden note placeholder -> note is None
    assert items[0].text == "compounding"
    assert items[0].color == "yellow"
    assert items[0].location == "Page: 19"
    assert items[0].note is None

    # 2. Blue highlight
    assert items[1].text.startswith("You do not rise")
    assert items[1].color == "blue"
    assert items[1].location == "Location: 412"
    assert items[1].note is None

    # 3. Localized header fallback ("Destaque rosa") + attached note
    assert items[2].text == "plateau of latent potential"
    assert items[2].color == "pink"
    assert items[2].location == "Posição: 890"
    assert items[2].note == "great idiom"

    # 4. Standalone note
    assert items[3].text == ""
    assert items[3].note == "Review chapter 8 examples"
    assert items[3].location == "Page: 102"
