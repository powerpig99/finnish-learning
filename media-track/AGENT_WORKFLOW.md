# Agent-in-the-Loop Workflow (`agent_handoff`) — Finnish Media Track

One resumable loop processes any Finnish TV episode, feature film, or audio-only podcast end-to-end with **zero paid LLM API keys**: Python runs all deterministic media, Yle subtitle fetching, NLP (Homebrew `libvoikko` + spaCy `fi_core_news_lg` + `wordfreq`), SQLite, HTML, and Anki stages via `fi-pipe run`, pausing **only** at the 4 reasoning/curation gates.

## Process Any Episode, Movie, or Podcast (`<ep>`)

1. **Start the episode or podcast** by passing `--video` (accepts `.mp4`/`.mkv` video or `.m4a`/`.mp3` audio-only files; automatically symlinks into `media-track/episodes/<ep>/raw/` and auto-fetches official Yle Areena `fin` VTT subtitles via `yt-dlp` when available):
   ```bash
   cd media-track && uv run fi-pipe run -e <ep> --video "/path/to/media.mp4"
   # Audio-only podcast with 3-mode Anki cards & 0.75x SlowAudio on all cards:
   cd media-track && uv run fi-pipe run -e <ep> --video "/path/to/podcast.m4a" \
     --deck "Finnish::MediaImmersion::Not a ToE" --card-mode 3mode --slow-tts-mode all
   ```
2. **Repeat `uv run fi-pipe run -e <ep>` until complete:**
   `fi-pipe run` advances deterministically through all ready stages and pauses only when an artifact is missing:
   - **Gate 1 — Stage 2 Puhekieli & Diff (`stage2_diff_request.json` or `stage2_diff_manifest.json`):** Read `prompts/diff_adjudicator.md`, write `stage2_diff_response.json` (or each `stage2_diff_shardNN_response.json` when items > `150`), then re-run `fi-pipe run -e <ep>`. Always produce canonical *kirjakieli* in `standard_written` (including `-ea/-eä → -ee-` adjectives like *törkeetä → törkeää*) so `libvoikko` + `fi_core_news_lg` lemmatize accurately.
   - **Gate 2 — Stage 3 MWE (`stage3_mwe_request.json` or `stage3_mwe_manifest.json`):** Read `prompts/mwe_extractor.md`, write `stage3_mwe_response.json` (or each shard when items > `250`), then re-run `fi-pipe run -e <ep>`.
   - **Gate 3 — Stage 4 Guide (`stage4_guide_episode_request.json` or `stage4_guide_episode_manifest.json`):**
     - **Monolithic (≤ 80 cards):** Read `prompts/guide_and_gloss.md`, write `stage4_guide_episode_response.json`.
     - **Axis-split (> 80 cards):** Read `prompts/guide_macro_overview.md` for `stage4_guide_episode_overview_response.json` and `prompts/guide_card_enricher.md` for each `stage4_guide_episode_cards_shardNN_response.json`.
   - **Gate 4 — Curation (`curation/review_queue_episode.yaml`):** Review/edit decisions (`approve` / `skip` / `known`), then finish with:
     ```bash
     uv run fi-pipe run -e <ep> --from-yaml --apkg   # slices media, builds Episode Workbook, auto-launches & syncs Anki + AnkiWeb & writes .apkg
     # For 3-mode podcast decks, pass: --deck "Finnish::MediaImmersion::Not a ToE" --card-mode 3mode --slow-tts-mode all
     ```

3. **Optional — Public `Media Immersion Notes`:**
   - Author a curated highlight set (~40–65 Finnish expressions; copyright-safe original sentences for third-party TV/film, or `own_authored=True` + `media_type="podcast"` + `group_key` for own-authored podcasts) in `scripts/media_<slug>_data.py`.
   - Verify schema, `has_reduction` parity, & full-field copyright safety (for non-`own_authored` guides: 0 exact/4-gram/character-name overlaps across study sentences and all prose/metadata fields against `aligned_lines.json`) with `uv run --directory media-track python ../scripts/build_media_notes.py <slug> --verify-only`, then run `uv run --directory media-track python ../scripts/build_media_notes.py <slug>` — verifies automatically, synthesizes `fi-FI-NooraNeural` MP3s (`max_retries=0`, dual-voice ready via `VOICES` when `HarriNeural` stabilizes; reuses `media-track/.venv`), writes `media-notes/<slug>/{data.js,index.html}` against shared `media-notes/assets/`, and auto-updates `media-notes/catalog.js`. Listen-verify tricky TTS clips via a single concatenated ffmpeg QA reel.

4. **Preview Locally (One HTTP Origin — Avoids Safari `file://` Restrictions):**
   ```bash
   cd media-track && uv run fi-pipe serve -e <ep> --open
   ```
   Serves the full repo on `http://127.0.0.1:8767` (Hub, Public Notes, and all local Episode Workbooks).

5. **Multi-Episode / Batch Invariants:**
   - Keep batch/swarm workers on `workspace:"inherit"` (gitignored `episodes/`, `.venv`, and `known_lemmas.sqlite` live in the shared working copy), serialize all Stage 1 MLX Whisper and Stage 5 / `build_media_notes.py` Edge TTS runs through one ops worker (never two Whisper or two Edge TTS jobs concurrently), always glob-resolve and double-quote `"$VID"` for spaces/NFD/fullwidth filenames, and run Stage 3 → Stage 4 → `curate --from-yaml` strictly sequentially across episodes (`e01 → e02 → …`) for monotonic SQLite lemma deduplication.
