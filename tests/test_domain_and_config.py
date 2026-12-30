"""Tests for domain normalization, content hashing, and highlight intent classification."""

from kindle_to_anki.config import Settings
from kindle_to_anki.domain import (
    HighlightIntent,
    compute_content_hash,
    count_words,
    normalize_text,
)


def test_normalize_and_count_words() -> None:
    assert normalize_text("  serendipity \n\t in   action ") == "serendipity in action"
    assert count_words("  serendipity \n\t in   action ") == 3
    assert count_words("   ") == 0


def test_compute_content_hash_is_deterministic_across_whitespace() -> None:
    h1 = compute_content_hash("b00123abcd", "ephemeral   moment")
    h2 = compute_content_hash("B00123ABCD", "  ephemeral\nmoment ")
    h3 = compute_content_hash("B00999ZZZZ", "ephemeral moment")

    assert h1 == h2
    assert h1 != h3


def test_compute_content_hash_handles_standalone_notes() -> None:
    n1 = compute_content_hash("B001", "", note="Great chapter summary", location="Page: 10")
    n2 = compute_content_hash("B001", "", note="Great chapter summary", location="Page: 25")
    assert n1 != n2


def test_classify_intent_by_color_and_note_tags() -> None:
    settings = Settings(anki_colors="yellow", quote_note_tags="q,quote,frase")

    # Yellow without note -> Anki candidate
    assert settings.classify_intent("yellow", None) == HighlightIntent.ANKI_CANDIDATE
    assert settings.classify_intent("YELLOW", "check pronunciation") == HighlightIntent.ANKI_CANDIDATE

    # Blue / Pink / Orange -> Quote (not sent to Anki)
    assert settings.classify_intent("blue", None) == HighlightIntent.QUOTE
    assert settings.classify_intent("pink", None) == HighlightIntent.QUOTE
    assert settings.classify_intent("orange", None) == HighlightIntent.QUOTE

    # Yellow with quote note tag ('q', 'q.', 'frase') -> Quote
    assert settings.classify_intent("yellow", "q") == HighlightIntent.QUOTE
    assert settings.classify_intent("yellow", "Q.") == HighlightIntent.QUOTE
    assert settings.classify_intent("yellow", "frase") == HighlightIntent.QUOTE
