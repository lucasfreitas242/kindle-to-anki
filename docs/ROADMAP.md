# Project Roadmap & Milestone 2 Design

## Milestone 1 — Kindle Notebook Ingestion & SQLite Storage (Completed)

- [x] Playwright session authentication (`kindle-to-anki auth`) with `0600` local cookie persistence (`data/auth_state.json`).
- [x] Headless paginated scraping of `read.amazon.com/notebook` (`books`, `highlights`, colors, notes, and locations).
- [x] Idempotent SQLite repository (`data/kindle.db`) using deterministic `SHA-256(asin + normalized_text)` deduplication and `sync_runs` audit history.
- [x] Highlight intent classification (`yellow` -> `anki_candidate`; `blue`/`pink`/`orange` or quote note tag -> `quote`) with manual `set-intent` locking.

---

## Milestone 2 — Curation & Vocabulary Enrichment (Next)

Real-world highlights from Kindle need curation and linguistic enrichment before becoming high-quality Anki cards.

### 1. Book & Highlight Curation

1. **Book-Level Filtering (`books.language` & `books.anki_enabled`)**
   - Kindle libraries often contain both English and Portuguese books.
   - Add `language` (`en`, `pt`, etc.) and `anki_enabled` (`bool`, default `True`) to `books`.
   - Automatically skip non-English or disabled books during Anki candidate selection, plus a CLI toggle (`kindle-to-anki book-toggle <ASIN> --disable`).

2. **Legacy Quote Filtering via Word Count**
   - Historical highlights made before adopting color-coding are all `yellow`.
   - Add a configurable `KINDLE_MAX_ANKI_WORDS` threshold (e.g., `8` words): yellow highlights above the threshold default to `quote` (while still allowing manual override via `set-intent`).

3. **Surface-Form Cleaning & Lemmatization**
   - Kindle word taps often include adjacent punctuation (`"smug."`, `"reliable,"`, `"parcel."`) or inflected forms (`"witnesses"`, `"cloaks"`).
   - Clean outer punctuation/quotes into a normalized `clean_term` (`"smug"`, `"reliable"`), and resolve the dictionary base form (`lemma`, e.g., `"witness"`, `"cloak"`) during enrichment so duplicate words across different books don't create duplicate Anki cards.

---

### 2. Vocabulary Enrichment Pipeline

```mermaid
flowchart LR
    H["SQLite: highlights\n(intent = anki_candidate)"] --> C["Cleaner & Book Filter\n(EN only, strip punctuation)"]
    C --> E["Enricher Adapter\n(Dictionary API + LLM)"]
    E --> V["SQLite: vocab_cards\n(status = ready)"]
```

#### Pluggable Enricher Architecture (`src/kindle_to_anki/enrichers/`)
- **`BaseEnricher` Protocol**: Accepts `(surface_term, book_title, book_author, note)` and returns structured card fields.
- **Recommended Strategy — Hybrid Dictionary + LLM (e.g., Gemini API)**:
  - **Free Dictionary API (`dictionaryapi.dev`)**: Fetches standard IPA phonetics and audio pronunciation URLs when available.
  - **Structured LLM Prompt**: Uses the book title/author as context (helpful for British vs. American usage or literary terms like `"parcel"` or `"brandy"` in *Harry Potter*) to return strict JSON:
    - `lemma`: Canonical base word or phrasal verb/idiom (`"witness"`, `"take delivery of"`)
    - `part_of_speech`: `noun` | `verb` | `adjective` | `adverb` | `idiom` | `phrasal_verb`
    - `ipa`: Phonetic transcription (`"/smʌɡ/"`)
    - `definition_en`: Short, clear learner-friendly English definition
    - `translation_pt`: Natural Portuguese (PT-BR) translation for that sense
    - `example_en`: 1–2 natural English example sentences

#### Proposed `vocab_cards` Table Schema
| Column | Type | Purpose |
| :--- | :--- | :--- |
| `id` | `INTEGER PK` | Primary key |
| `highlight_id` | `INTEGER FK` | Source highlight in `highlights.id` |
| `lemma_key` | `TEXT UNIQUE` | Lowercased `lemma + part_of_speech` to prevent duplicate cards across books |
| `lemma` | `TEXT` | Dictionary headword/phrase shown on the card front |
| `surface_form` | `TEXT` | Original cleaned word encountered in the book |
| `part_of_speech` | `TEXT` | Grammatical category |
| `ipa` | `TEXT NULL` | IPA pronunciation |
| `audio_url` | `TEXT NULL` | Optional pronunciation audio URL |
| `definition_en` | `TEXT` | English definition |
| `translation_pt` | `TEXT NULL` | PT-BR translation / gloss |
| `example_en` | `TEXT` | Example sentence(s) |
| `status` | `TEXT` | `ready` \| `exported` \| `skipped` |
| `anki_note_id` | `INTEGER NULL` | External Anki Note ID once synced |

#### Planned CLI Commands for Milestone 2
- `kindle-to-anki curate`: Apply book language filters and word-count rules to classify highlights.
- `kindle-to-anki enrich [--limit N]`: Enrich pending `anki_candidate` highlights into `vocab_cards`.
- `kindle-to-anki cards`: Preview generated flashcards in the terminal before exporting to Anki.

---

## Milestone 3 — Anki & AnkiDroid Export

- **AnkiConnect Exporter**: Push `ready` cards from `vocab_cards` directly to Anki Desktop (`http://localhost:8765`), which syncs to **AnkiDroid** via AnkiWeb.
- **`.apkg` Package Exporter (`genanki`)**: Standalone deck export file that can be imported directly on AnkiDroid without Anki Desktop running.

---

## Milestone 4 — Weekly Automation & Sideloaded Books

- **Linux `systemd --user` Timer**: Weekly `Persistent=true` schedule running `sync` + `enrich`, using `notify-send` desktop alerts when new cards are ready or when `auth_state.json` needs re-authentication.
- **Sideloaded / Send-to-Kindle Ingestors**: Add `EmailExportIngestor` (Kindle CSV/HTML notebook export) and/or `MyClippingsIngestor` (USB MTP `My Clippings.txt`) feeding the same `KindleRepository`.
