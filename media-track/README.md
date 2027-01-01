# Finnish Media Immersion Companion Track (`media-track`)

A local-first, resumable Python + Agent-in-the-Loop pipeline (`fi-pipe`) that turns authentic Finnish TV episodes, feature films (`.mp4`/`.mkv`, including Yle Areena downloads with auto-fetched official Finnish `.vtt` subtitles!), and audio-only podcasts (`.m4a`/`.mp3`) into four high-leverage study artifacts for the **entire title** by default (or per chunk with `--chunk N`):

1. **Episode Companion Guide (Markdown)** — `episodes/<ep>/output/companion_guide_episode.md` (Act-by-Act map, full English translations, concise Finnish target glosses with *rektio* / case cues, and *puhekieli* grammar notes)
2. **Local Interactive HTML Episode Workbook** — `episodes/<ep>/output/episode_workbook.html` & `index.html` (calm single-column sidebar matching [Finnish Learning Companion](../index.html), Act filter pills, click-to-play native actor audio, *Puhekieli* / *Kirjakieli* toggle, full English translations, Listening Recall trainer, and embedded `condensed.mp3`)
3. **Atomic Listening-First Anki Deck (`Finnish::MediaImmersion`, 1-mode or 3-mode)** — native actor/podcast audio + midpoint `.webp` still (video sources) + `edge-tts` Slow Finnish (`fi-FI-NooraNeural` default at `-25%` while `HarriNeural` has upstream WS 1006 drops) + full `SentenceTranslation` on every card back (`FinnishMedia_iPlus1` 1-mode for TV/film; `FinnishMedia_iPlus1_3Mode` with Recognition + Dictation + EN→FI Production for `--card-mode 3mode` audio-only podcasts), synced automatically via AnkiConnect + AnkiWeb (with `.apkg` offline fallback)
4. **Condensed Dialogue Audio** — `episodes/<ep>/output/condensed.mp3` for passive review

## Copyright & Privacy Hygiene

- Everything under `media-track/episodes/`, `media-track/data/*.sqlite`, `media-track/data/*.tsv`, root `/*.mp4`, `/*.mp3`, and `**/.env` is **gitignored**.
- `.github/workflows/deploy.yml` stages **only** root `index.html` and copyright-safe `media-notes/` into `_site/` for GitHub Pages — nothing inside `media-track/` is ever published.

## Setup (Apple Silicon M4 Pro, Python 3.12)

```bash
brew install libvoikko webp yt-dlp ffmpeg
cd media-track
uv sync --python 3.12 --extra mlx --extra dev

# Verify environment (including libvoikko), initialize SQLite ledger, seed top 3,000 Finnish lemmas, and harvest mature Anki cards
uv run fi-pipe init
```

## Quick Workflow (One Resumable Command — Zero API Keys)

Pass `--video` on the first run (auto-symlinks into `media-track/episodes/<ep>/raw/`) and run the single resumable orchestrator ([AGENT_WORKFLOW.md](AGENT_WORKFLOW.md)):

```bash
cd media-track

# First run (auto-symlinks raw video, fetches Yle subs, runs MLX Whisper, pauses at Stage 2):
uv run fi-pipe run -e aikuiset_s01e02 --video "/path/to/Aikuiset_S01E02_Offline [1-4438405].mp4"

# Repeat after completing each prompted JSON gate (Stage 2 puhekieli/diff -> Stage 3 MWE -> Stage 4 guide):
uv run fi-pipe run -e aikuiset_s01e02

# After reviewing curation/review_queue_episode.yaml (add --apkg to also emit an offline backup):
uv run fi-pipe run -e aikuiset_s01e02 --from-yaml --apkg

# Preview Hub, Public Notes & Local Episode Workbook on one local HTTP origin:
uv run fi-pipe serve -e aikuiset_s01e02 --open
```

## Learner Modes (`config.yaml`)

- **`strict_i_plus_1` (default):** Seeds top 3,000 Finnish lemmas from `wordfreq` + mature cards (21+ days) from `1. Suomi - Tuhat Sanaa`, `finnish - 10000 sentences sorted by ease pt1*`, and `Finnish::MediaImmersion`; selects single-unknown high-ROI lines (`zipf >= 2.2` or `ep_count >= 2`) plus opaque idioms and *puhekieli* MWEs with no arbitrary card cap (`cards_per_chunk_cap: null`).
- **`puhekieli_b1_b2`:** Accepts $i+1$ and high-frequency $i+2$ lines (`zipf >= 3.2`) for wider spoken-Finnish mining.
- **`bridge_a2_b1`:** Intermediate bridge mode (`zipf >= 2.5` for $i+1$, `3.8` for $i+2$).
