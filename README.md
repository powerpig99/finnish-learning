# Finnish Learning Companion

**Live Site:** [https://powerpig99.github.io/finnish-learning/](https://powerpig99.github.io/finnish-learning/)

A dual-surface Finnish TV, Movie & Podcast Immersion workspace tailored for spoken Finnish (*puhekieli*) and literary Finnish (*kirjakieli*) acquisition — combining a **local-first full-media Episode Workbook & strict *i+1* Anki pipeline** (`media-track/`, supporting both 1-mode TV/film cards and 3-mode audio-only podcast decks) with **public Media Immersion Notes** (`index.html`, `media-notes/`) powered by native Finnish neural audio (`fi-FI-NooraNeural`).

## Repository Structure

```text
Finnish/
├── index.html                                 # Course Hub landing page (GitHub Pages root)
├── README.md
├── .github/
│   └── workflows/
│       ├── checks.yml                         # Content, generated-file, audio and syntax checks
│       └── deploy.yml                         # After checks pass, stages ONLY index.html + media-notes/ for GitHub Pages
├── scripts/
│   ├── media_aikuiset_s01e01_data.py          # Copyright-safe Aikuiset S01–S03 study notes sources (30 guides)
│   ├── media_not_a_toe_*_data.py              # Own-authored Not a ToE Posts #528–#530 podcast study notes sources (6 guides)
│   ├── build_media_notes.py                   # Neural FI audio + workbook data + catalog.js builder
│   ├── media_notes_quality.py                 # Quiz checks, level tags, kirjakieli-line rule, advisories
│   ├── media_levels.json                      # Stored B1/B2/C1 level tags
│   ├── media_legacy_overlaps.json             # Hashes of pre-existing 4-gram overlaps in S01–S02
│   ├── media_quality_test.py                  # Unit tests for the build tooling
│   ├── build_search_index.py                  # Cross-guide search index (generated at deploy)
│   └── check_site.py                          # Verifies generated files and audio are current
├── media-notes/
│   ├── assets/                                # Shared guide stylesheet & app (app.js) and hub script (hub.js)
│   ├── catalog.js                             # Auto-generated guide catalog rendered dynamically by index.html
│   ├── aikuiset-s01e01/ … aikuiset-s03e10/    # 30 public Aikuiset S01–S03 study workbooks + neural MP3s
│   └── not-a-toe-{528,529,530}-{deep-dive,immersive}/ # 6 public Not a ToE Posts #528–#530 Finnish podcast workbooks + neural MP3s
└── media-track/                               # Local-first TV/Movie/Podcast Immersion pipeline (`fi-pipe`; episodes/ gitignored)
```

## Quick Start

1. **Preview Locally (Hub, Public Notes & Private Local Episode Workbooks on one HTTP origin):**
   ```bash
   cd media-track && uv run fi-pipe serve -e aikuiset_s01e01 --open
   ```
   Opens `http://127.0.0.1:8767` (avoids macOS Safari `file://` sandbox restrictions).

2. **Process Any New Finnish Episode, Movie, or Podcast (`media-track/`):**
   ```bash
   cd media-track
   uv run fi-pipe run -e <ep> --video "/path/to/video.mp4"   # auto-symlinks into episodes/<ep>/raw/
   # Audio-only podcast with 3-mode Anki cards (Recognition + Dictation + EN → FI Production) & 0.75x SlowAudio:
   uv run fi-pipe run -e <ep> --video "/path/to/podcast.m4a" --from-yaml --apkg \
     --deck "Finnish::MediaImmersion::Not a ToE" --card-mode 3mode --slow-tts-mode all
   ```
   - Automatically fetches official Yle Areena Finnish `.vtt` subtitles via `yt-dlp` when present in metadata/filename.
   - Runs Apple Silicon `mlx-whisper` (`large-v3-turbo`, `fi`), pairs ASR with subtitles, normalizes *puhekieli* → *kirjakieli*, lemmatizes with Homebrew `libvoikko` + spaCy `fi_core_news_lg`, scores with `wordfreq` Zipf against your SQLite known-lemma ledger (seeded from top 3,000 Finnish lemmas + your mature Anki cards), slices boundary-clamped actor clips + WebP stills + Slow Finnish `edge-tts`, renders the local Episode Workbook, and syncs directly to Anki (`Finnish::MediaImmersion`) + AnkiWeb (pass `--apkg` to also write a portable offline `.apkg`).

3. **Build Public Copyright-Safe Media Immersion Notes:**
   ```bash
   uv run --directory media-track python ../scripts/build_media_notes.py aikuiset-s01e01
   uv run --directory media-track python ../scripts/build_media_notes.py aikuiset-s01e01 --verify-only
   python3 scripts/build_media_notes.py --all --no-tts       # rebuild data and HTML without TTS
   python3 scripts/build_media_notes.py --all --verify-only --episodes-dir /path/to/media-track/episodes
   ```
   A full build regenerates only clips that are missing or whose spoken text changed. `--no-tts` fails if any clip is missing or stale.

## Using the Guides

- **Hub:** compact guide list with season filters, a *Continue* section for guides in progress, and search across every guide (press `/`). Results link straight to the item. Progress stays in your browser; use *Export* and *Import* at the bottom of the hub to back it up or move it.
- **Recall mode:** in Chapter 1, practise one card at a time in FI → EN or EN → FI. Keys: `Space` reveal, `←`/`→` move, `A` audio, `M` mastered, `D` direction, `Esc` exit.
- **Levels:** vocabulary and grammar carry approximate B1/B2/C1 tags that you can filter by.
- **Ear drills:** options are shuffled, and missed drills are saved so you can retry them.
- **Search:** ignores case and diacritics (`paiva` finds *päivä*) and covers both puhekieli and kirjakieli lines.

## Authoring and Checks

The full guidelines are in the docstring of `scripts/build_media_notes.py`.

- Keep ear-drill options similar in length and don't quote the audio in the question. The build rejects guides that break either rule.
- 60 vocabulary items is a ceiling. The build warns about larger guides, rare words, near-duplicates from earlier guides, and `-mattom-` stems the TTS voice can mispronounce.
- Vocabulary levels come from `wordfreq` frequencies summed per Voikko lemma (B1 ≈ top 3,000, B2 ≈ top 10,000). A local build stores tags for new terms in `scripts/media_levels.json`; commit that file. Set `"level"` on an item to override it.
- The kirjakieli line is shown whenever the spoken line has a real puhekieli form and hidden only for pure paraphrases. Set `"show_standard"` on an item to override it.
- Aikuiset S01–S02 predate the full-field copyright gate. Their pre-existing 4-gram overlaps are recorded by hash and only warn; `--strict-legacy` lists them. New and edited text is checked strictly.

Run the same checks as CI (standard library only):

```bash
python3 scripts/build_media_notes.py --verify-only --all --quiet-advisories
python3 scripts/check_site.py
python3 -m unittest discover -s scripts -p 'media_*_test.py'
```

GitHub Pages deploys only after these pass. The deploy also generates `media-notes/assets/search-index.js`; locally the hub builds the index in the browser.
