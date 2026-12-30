# Kindle to Anki

A modular ingestion pipeline that extracts your Kindle highlights & notes from `read.amazon.com/notebook` via Playwright and persists them idempotently into a local SQLite database for downstream Anki / AnkiDroid card generation.

## Quickstart

### 1. Install dependencies & Chromium browser

```bash
uv sync
uv run playwright install chromium
```

### 2. Authenticate once with Amazon

Opens a visible Chromium window so you can sign into your Amazon account (including 2FA). Once your Kindle Notebook loads, your session state is saved locally to `data/auth_state.json`.

```bash
uv run kindle-to-anki auth
```

### 3. Run the sync pipeline

Scrapes your Kindle books and highlights headlessly and upserts them into `data/kindle.db` (deduplicated by `SHA-256(asin + normalized_text)`):

```bash
# Sync all books
uv run kindle-to-anki sync

# Test with only the 2 most recent books
uv run kindle-to-anki sync --limit-books 2

# Sync a single book by ASIN
uv run kindle-to-anki sync --asin B000XXXXXX
```

### 4. Inspect stored books & highlights

```bash
uv run kindle-to-anki books
uv run kindle-to-anki highlights --intent anki_candidate
uv run kindle-to-anki runs
```

## Highlight Intent Rules

By default (configurable via `.env`, see `.env.example`):
- **`yellow`** highlights -> classified as `anki_candidate` (unless their attached note is `q`, `quote`, or `frase`).
- **`blue` / `pink` / `orange`** highlights (or any highlight with note `q` / `quote` / `frase`) -> classified as `quote`.

## Weekly Scheduling (Linux `systemd --user` or `cron`)

Example weekly cron job (runs every Sunday at 10:00):

```cron
0 10 * * 0 cd /path/to/kindle-to-anki && $HOME/.local/bin/uv run kindle-to-anki sync >> /path/to/kindle-to-anki/data/sync.log 2>&1
```

## Roadmap & Next Milestones

See [docs/ROADMAP.md](docs/ROADMAP.md) for the Milestone 2 architecture (**Curation & Vocabulary Enrichment**), Anki/AnkiDroid export plan, and sideloaded book support.

