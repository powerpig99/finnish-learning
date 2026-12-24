# Agent-in-the-Loop Workflow (`agent_handoff`) — Finnish Media Track

One resumable loop processes any Finnish TV episode or feature film end-to-end with **zero paid LLM API keys**: Python runs all deterministic media, Yle subtitle fetching, NLP (`fi_core_news_lg` + `wordfreq`), SQLite, HTML, and Anki stages via `fi-pipe run`, pausing **only** at the 4 reasoning/curation gates.

## Process Any Episode or Movie (`<ep>`)

1. **Drop or symlink the video** (and optional `.srt`/`.vtt` — Yle Areena `.mp4` downloads auto-fetch official `fin` VTT subtitles via `yt-dlp`!) into `media-track/episodes/<ep>/raw/`.
2. **Repeat one command until complete:**
   ```bash
   cd media-track && uv run fi-pipe run -e <ep>
   ```
   `fi-pipe run` advances deterministically through all ready stages and pauses only when an artifact is missing:
   - **Gate 1 — Stage 2 Puhekieli & Diff (`stage2_diff_request.json` or `stage2_diff_manifest.json`):** Read `prompts/diff_adjudicator.md`, write `stage2_diff_response.json` (or each `stage2_diff_shardNN_response.json` when items > `150`), then re-run `fi-pipe run -e <ep>`. Always produce canonical *kirjakieli* in `standard_written` for every *puhekieli* line so `fi_core_news_lg` lemmatizes accurately.
   - **Gate 2 — Stage 3 MWE (`stage3_mwe_request.json` or `stage3_mwe_manifest.json`):** Read `prompts/mwe_extractor.md`, write `stage3_mwe_response.json` (or each shard when items > `250`), then re-run `fi-pipe run -e <ep>`.
   - **Gate 3 — Stage 4 Guide (`stage4_guide_episode_request.json` or `stage4_guide_episode_manifest.json`):**
     - **Monolithic (≤ 80 cards):** Read `prompts/guide_and_gloss.md`, write `stage4_guide_episode_response.json`.
     - **Axis-split (> 80 cards):** Read `prompts/guide_macro_overview.md` for `stage4_guide_episode_overview_response.json` and `prompts/guide_card_enricher.md` for each `stage4_guide_episode_cards_shardNN_response.json`.
   - **Gate 4 — Curation (`curation/review_queue_episode.yaml`):** Review/edit decisions (`approve` / `skip` / `known`), then finish with:
     ```bash
     uv run fi-pipe run -e <ep> --from-yaml   # slices media, builds Episode Workbook, auto-syncs Anki + AnkiWeb
     ```

3. **Optional — Public Copyright-Safe `Media Immersion Notes`:**
   - Author a curated highlight set (~45–65 original Finnish expressions, zero copyrighted transcripts/audio) in `scripts/media_<slug>_data.py`.
   - Run `uv run --with edge-tts python3 scripts/build_media_notes.py <slug>` — synthesizes `fi-FI-NooraNeural` & `fi-FI-HarriNeural` MP3s, writes `media-notes/<slug>/{data.js,index.html}` against shared `media-notes/assets/`, and auto-updates `media-notes/catalog.js`.

4. **Preview Locally (One HTTP Origin — Avoids Safari `file://` Restrictions):**
   ```bash
   cd media-track && uv run fi-pipe serve -e <ep> --open
   ```
   Serves the full repo on `http://127.0.0.1:8767` (Hub, Public Notes, and all local Episode Workbooks).
