"""Application settings loaded from environment variables or .env."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from kindle_to_anki.domain import HighlightColor, HighlightIntent, normalize_text


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KINDLE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    notebook_url: str = "https://read.amazon.com/notebook"
    db_path: Path = Path("data/kindle.db")
    auth_state_path: Path = Path("data/auth_state.json")
    anki_colors: str = "yellow"
    quote_note_tags: str = "q,quote,frase"

    @property
    def anki_color_set(self) -> set[str]:
        return {item.strip().lower() for item in self.anki_colors.split(",") if item.strip()}

    @property
    def quote_note_tag_set(self) -> set[str]:
        return {item.strip().lower() for item in self.quote_note_tags.split(",") if item.strip()}

    def classify_intent(self, color: str | None, note: str | None) -> HighlightIntent:
        """Determine whether a highlight should target Anki or remain a book quote."""
        if note:
            cleaned_note = normalize_text(note).lower().rstrip(".")
            if cleaned_note in self.quote_note_tag_set:
                return HighlightIntent.QUOTE

        normalized_color = (color or HighlightColor.YELLOW.value).strip().lower()
        if normalized_color in self.anki_color_set:
            return HighlightIntent.ANKI_CANDIDATE

        return HighlightIntent.QUOTE
