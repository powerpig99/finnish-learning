# Agent-in-the-Loop Workflow (`agent_handoff`) — Finnish Media Track

One resumable loop processes any Finnish TV episode, feature film, or audio-only podcast end-to-end with **zero paid LLM API keys**: Python runs all deterministic media, Yle subtitle fetching, NLP (Homebrew `libvoikko` + spaCy `fi_core_news_lg` + `wordfreq`), SQLite, HTML, and Anki stages via `fi-pipe run`, pausing **only** at the 4 reasoning/curation gates.

## Process Any Episode, Movie, or Podcast (`<ep>`)

1. **Start the episode or podcast** by passing `--video` (accepts `.mp4`/`.mkv` video or `.m4a`/`.mp3` audio-only files; automatically symlinks into `media-track/episodes/<ep>/raw/` and auto-fetches official Yle Areena `fin` VTT subtitles via `yt-dlp` when available):
   ```bash
   cd media-track && uv run fi-pipe run -e <ep> --video "/path/to/media.mp4"
   # Not a ToE podcast (3-mode cards, deck and 0.75x SlowAudio come from episode_presets):
   cd media-track && uv run fi-pipe run -e not_a_toe_<n>_deep_dive --video "/path/to/podcast.m4a"
   # Other audio-only podcasts: pass the settings once, on the first run:
   cd media-track && uv run fi-pipe run -e <ep> --video "/path/to/podcast.m4a" \
     --deck "Finnish::MediaImmersion::<Series>" --card-mode 3mode --slow-tts-mode all
   ```
2. **Repeat `uv run fi-pipe run -e <ep>` until complete:**
   `fi-pipe run` advances deterministically through all ready stages and pauses only when an artifact is missing:
   - **Gate 1 — Stage 2 Puhekieli & Diff (`stage2_diff_request.json` or `stage2_diff_manifest.json`):** Read `prompts/diff_adjudicator.md`, write `stage2_diff_response.json` (or each `stage2_diff_shardNN_response.json` when items > `150`), then re-run `fi-pipe run -e <ep>`. Always produce canonical *kirjakieli* in `standard_written` (including `-ea/-eä → -ee-` adjectives like *törkeetä → törkeää*) so `libvoikko` + `fi_core_news_lg` lemmatize accurately.
   - **Gate 1 (no subtitles) — Stage 2 Proofreading (`stage2_proofread_request.json`):** Read `prompts/transcript_proofreader.md`, write `stage2_proofread_response.json` with `"reviewed": true`, an entry for every line flagged `suspected_spoken_reduction`, and any other line that changes. Then re-run `fi-pipe run -e <ep>`. Check names and terms against the source text when one exists, and listen to doubtful lines in one concatenated QA reel. Corrections are stored in `curation/transcript_corrections.json` and survive re-runs.
   - **Gate 2 — Stage 3 MWE (`stage3_mwe_request.json` or `stage3_mwe_manifest.json`):** Read `prompts/mwe_extractor.md`, write `stage3_mwe_response.json` (or each shard when items > `250`), then re-run `fi-pipe run -e <ep>`.
   - **Gate 3 — Stage 4 Guide (`stage4_guide_episode_request.json` or `stage4_guide_episode_manifest.json`):**
     - **Monolithic (≤ 80 cards):** Read `prompts/guide_and_gloss.md`, write `stage4_guide_episode_response.json`.
     - **Axis-split (> 80 cards):** Read `prompts/guide_macro_overview.md` for `stage4_guide_episode_overview_response.json` and `prompts/guide_card_enricher.md` for each `stage4_guide_episode_cards_shardNN_response.json`.
   - **Gate 4 — Curation (`curation/review_queue_episode.yaml`):** Review/edit decisions (`approve` / `skip` / `known`), then finish with:
     ```bash
     uv run fi-pipe run -e <ep> --from-yaml --apkg   # slices media, builds Episode Workbook, auto-launches & syncs Anki + AnkiWeb & writes .apkg
     # Deck, card mode and SlowAudio settings given earlier are reused automatically.
     ```

3. **Optional — Public `Media Immersion Notes`:**
   - Author a curated highlight set (up to 60 Finnish expressions, a ceiling; prefer fewer high-value ones; copyright-safe original sentences for third-party TV/film, or `own_authored=True` + `media_type="podcast"` + `group_key` for own-authored podcasts) in `scripts/media_<slug>_data.py`.
   - Verify schema, `has_reduction` parity, & full-field copyright safety (for non-`own_authored` guides: 0 exact/4-gram/character-name overlaps across study sentences and all prose/metadata fields against `aligned_lines.json`) with `uv run --directory media-track python ../scripts/build_media_notes.py <slug> --verify-only`, then run `uv run --directory media-track python ../scripts/build_media_notes.py <slug>` — verifies automatically, synthesizes `fi-FI-NooraNeural` MP3s (`max_retries=0`, dual-voice ready via `VOICES` when `HarriNeural` stabilizes; reuses `media-track/.venv`), writes `media-notes/<slug>/{data.js,index.html}` against shared `media-notes/assets/`, and auto-updates `media-notes/catalog.js`. Listen-verify tricky TTS clips via a single concatenated ffmpeg QA reel.
   - Follow the authoring guidelines in the docstring of `scripts/build_media_notes.py`. Keep ear-drill options similar in length, put explanations in `explain`, and don't quote the audio in `question`; verification fails otherwise. Write `standard` as the same sentence in kirjakieli.
   - Verification prints non-blocking advisories for oversized guides, rare words, near-duplicates from earlier guides and `-mattom-` stems. `--quiet-advisories` shows counts only.
   - A local build stores B1/B2/C1 tags for new terms in `scripts/media_levels.json`; commit it with the guide. Set `"level"` or `"show_standard"` on an item to override.
   - Rebuilds regenerate only missing clips or clips whose spoken text changed. Use `--all` for every guide, `--no-tts` to rebuild data and HTML only, `--episodes-dir PATH` for transcripts outside the checkout, and `--require-transcript` to fail when one is missing.
   - Before pushing, run `python3 scripts/build_media_notes.py --verify-only --all --quiet-advisories`, `python3 scripts/check_site.py` and `python3 -m unittest discover -s scripts -p 'media_*_test.py'`. GitHub Pages deploys only after these pass.

4. **Preview Locally (One HTTP Origin — Avoids Safari `file://` Restrictions):**
   ```bash
   cd media-track && uv run fi-pipe serve -e <ep> --open
   ```
   Serves the Hub, Public Notes, shared assets and all local Episode Workbooks on `http://127.0.0.1:8767`. Other files in the repo are not served.

5. **Multi-Episode / Batch Invariants:**
   - Keep batch/swarm workers on `workspace:"inherit"` (gitignored `episodes/`, `.venv`, and `known_lemmas.sqlite` live in the shared working copy), serialize all Stage 1 MLX Whisper and Stage 5 / `build_media_notes.py` Edge TTS runs through one ops worker (never two Whisper or two Edge TTS jobs concurrently), always glob-resolve and double-quote `"$VID"` for spaces/NFD/fullwidth filenames, and run Stage 3 → Stage 4 → `curate --from-yaml` strictly sequentially across episodes (`e01 → e02 → …`) for monotonic SQLite lemma deduplication.

## Per-Episode Settings

- `--deck`, `--card-mode`, `--slow-tts-mode` and `--mode` passed to `run` are stored in `curation/episode_settings.json` and reused on resume. Ids starting with `not_a_toe_` get deck `Finnish::MediaImmersion::Not a ToE`, `3mode` and SlowAudio for `all` cards from `episode_presets` in `config.yaml`.
- 3-mode typing ignores case, punctuation, quote style, spacing and hyphen/space differences, while `ä`, `ö` and letter length still matter. The check lives in `src/fi_media/anki_typing.py`.
- Spot-check any SlowAudio clips that Stage 5 flags for `-mattom-` stems.
- Do not pass `--allow-mode-change` or `--force` unless the owner asked for it.

## Re-running Curated Episodes

- Fix a subtitle-free transcript with `fi-pipe prepare-diff -e <ep> --reproofread`, or edit `curation/transcript_corrections.json` and run `fi-pipe apply-corrections -e <ep>`. Direct text edits in `aligned_lines.json` are also captured (`fi-pipe capture-corrections -e <ep>`).
- Re-running Stages 3–4 keeps previously approved cards exactly as approved and only requests enrichment for new candidates. If a corrected line belongs to an approved card, the card keeps its old text and a warning lists it.
- Run `uv run fi-pipe backup` before bulk changes. Local snapshots are also taken automatically after curation and export.
- If `fi-pipe` stops with "Stopped to protect existing data" or "Anki export failed", report the message. Do not work around it by deleting files or exporting an `.apkg`.
