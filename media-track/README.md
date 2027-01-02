# Finnish Media Immersion Companion Track (`media-track`)

A local-first, resumable Python + Agent-in-the-Loop pipeline (`fi-pipe`) that turns authentic Finnish TV episodes, feature films (`.mp4`/`.mkv`, including Yle Areena downloads with auto-fetched official Finnish `.vtt` subtitles!), and audio-only podcasts (`.m4a`/`.mp3`) into four high-leverage study artifacts for the **entire title** by default (or per chunk with `--chunk N`):

1. **Episode Companion Guide (Markdown)** — `episodes/<ep>/output/companion_guide_episode.md` (Act-by-Act map, full English translations, concise Finnish target glosses with *rektio* / case cues, and *puhekieli* grammar notes)
2. **Local Interactive HTML Episode Workbook** — `episodes/<ep>/output/episode_workbook.html` & `index.html` (calm single-column sidebar matching [Finnish Learning Companion](../index.html), Act filter pills, click-to-play native actor audio, *Puhekieli* / *Kirjakieli* toggle, full English translations, Listening Recall trainer, and embedded `condensed.mp3`)
3. **Atomic Listening-First Anki Deck (`Finnish::MediaImmersion`, 1-mode or 3-mode)** — native actor/podcast audio + midpoint `.webp` still (video sources) + `edge-tts` Slow Finnish (`fi-FI-NooraNeural` default at `-25%` while `HarriNeural` has upstream WS 1006 drops) + full `SentenceTranslation` on every card back (`FinnishMedia_iPlus1` 1-mode for TV/film; `FinnishMedia_iPlus1_3Mode` with Recognition + Dictation + EN→FI Production for `--card-mode 3mode` audio-only podcasts), synced automatically via AnkiConnect + AnkiWeb (with `.apkg` fallback when Anki is unreachable)
4. **Condensed Dialogue Audio** — `episodes/<ep>/output/condensed.mp3` for passive review

## Copyright & Privacy Hygiene

- Everything under `media-track/episodes/`, `media-track/data/*.sqlite`, `media-track/data/*.tsv`, `media-track/data/backups/`, root `/*.mp4`, `/*.mp3`, and `**/.env` is **gitignored**.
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

# Repeat after completing each prompted JSON gate (Stage 2 puhekieli/diff or proofreading -> Stage 3 MWE -> Stage 4 guide):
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

## Podcasts & Subtitle-Free Audio

Pass an audio file to `--video` like any other source. Audio-only episodes skip screenshots.

```bash
uv run fi-pipe run -e not_a_toe_531_deep_dive --video "/path/to/episode.m4a"
```

- **ASR filters:** credit-style Whisper hallucinations (*"Tekstitys: …"*, *"Kiitos katsomisesta"*), repetition loops (3+ identical segments) and low-confidence segments (`avg_logprob < -1.0`) are removed. Line numbering stays stable.
- **Proofreading gate:** new episodes without subtitles pause at `work/tasks/stage2_proofread_request.json`, which lists the whole transcript with `gap_before_sec` and `avg_logprob` hints. Follow `prompts/transcript_proofreader.md` and write `stage2_proofread_response.json`. Every line flagged `suspected_spoken_reduction` needs a decision, so *puhekieli* never reaches lemmatization unreviewed. Reopen the gate with `fi-pipe prepare-diff -e <ep> --reproofread`, or disable it with `nlp.proofread_audio_only: false`. Episodes aligned before the gate existed are not re-gated.
- **Durable corrections:** fixes live in `curation/transcript_corrections.json` and are reapplied whenever `prepare-diff`/`apply-diff` runs. After editing that file, run `fi-pipe apply-corrections -e <ep>`.
- **Hand edits:** text edits and deletions made directly in `work/aligned_lines.json` are captured automatically before Stage 2 rewrites it. Capture them explicitly with `fi-pipe capture-corrections --all` (or `-e <ep>`, plus `--dry-run` to preview). Edits that cannot be captured, such as changed timestamps, stop the run unless `--force` is given.
- An external `--srt` file is copied to `work/external_sub.*` so later runs without the flag still use it.

## Per-Episode Settings

`--deck`, `--card-mode`, `--slow-tts-mode` and (on `run`) `--mode` are saved in `curation/episode_settings.json`, so later runs and resume commands need no flags. Precedence: CLI flag, stored value, value inferred from an earlier export, `episode_presets` in `config.yaml`, global default. Episodes named `not_a_toe_*` default to deck `Finnish::MediaImmersion::Not a ToE`, `3mode`, and slow audio for `all` cards.

Changing `--card-mode` after an export is refused unless you pass `--allow-mode-change`. A replaced `.apkg` is kept in `work/apkg_backups/`. Live notes of the other mode are never overwritten; remove them in Anki first.

## 3-Mode Typing Check

Typed answers count as correct when they differ only in capitalization (including `Ä`/`ä` and `Ö`/`ö`), punctuation, apostrophes, dashes, arrows, quote style or spacing. A hyphen and a space are interchangeable (`ei kausaalinen` for `ei-kausaalinen`). The letters `ä`, `ö` and `å`, vowel and consonant length (`tuli` / `tulli` / `tuuli`), words run together and any missing, extra or wrong letter still count as mistakes. The letter bar and typing scripts live in the stdlib-only module `src/fi_media/anki_typing.py`.

## Data Safety & Backups

- Re-filtering or re-running an already curated episode keeps its approved cards unchanged and carries earlier `skip`/`known` decisions forward. To drop a card, set `decision: skip` in the review queue.
- Previous versions of curation files, guides and `aligned_lines.json` are copied to a sibling `backups/` folder before being overwritten.
- Cards that reached Anki (any `anki_note_id`) stay protected in the ledger.
- `fi-pipe backup` writes a timestamped zip of the ledger, every `curation/` folder and `work/` JSON/subtitles, keeping the newest 10. Choose a destination with `--dest`, `FI_PIPE_BACKUP_DIR` (environment or `.env`) or `backup.dir`. The default, `data/backups/`, is on the same disk.
- A local snapshot of the ledger and the episode is taken after curation and export in `data/backups/auto/<ep>/` (newest 5). To restore, unzip into `media-track/` with no `fi-pipe` running and remove any stale `data/known_lemmas.sqlite-wal`/`-shm` files first.
- Export falls back to `.apkg` only when Anki is unreachable. Other Anki errors stop the run. Notes are added in batches, rejected notes are listed, new cards with missing media are held back, and a failed AnkiWeb sync is retried on the next export.

## Local Preview Server

`fi-pipe serve` listens on `127.0.0.1:8767` only, rejects foreign `Host` headers and supports audio seeking. It serves `index.html`, `media-notes/`, `episodes/*/output/`, common asset folders (`assets/`, `static/`, `shared/`, `public/`) and any folder the Pages workflow copies with `cp -r <dir> _site/`. Add others under `serve.extra_static_dirs`. Older workbooks are served the current `reader.js` and `reader.css`.

## Own-Authored Public Notes

In `scripts/media_<slug>_data.py`, `META["own_authored"] = True` marks material you own. `scripts/build_media_notes.py` then skips the copyright overlap checks against the transcript. Use it only for your own content, such as the `not_a_toe_*` podcasts.
