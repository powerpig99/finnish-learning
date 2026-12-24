# Finnish Learning Companion

**Live Site:** [https://powerpig99.github.io/finnish-learning/](https://powerpig99.github.io/finnish-learning/)

A dual-surface Finnish TV & Movie Immersion workspace tailored for spoken Finnish (*puhekieli*) acquisition — combining a **local-first full-media Episode Workbook & strict *i+1* Anki pipeline** (`media-track/`) with **copyright-safe public Media Immersion Notes** (`index.html`, `media-notes/`) powered by native Finnish neural audio (`fi-FI-NooraNeural` & `fi-FI-HarriNeural`).

## Repository Structure

```text
Finnish/
├── index.html                                 # Course Hub landing page (GitHub Pages root)
├── README.md
├── .github/
│   └── workflows/
│       └── deploy.yml                         # Stages ONLY index.html + media-notes/ for GitHub Pages
├── scripts/
│   ├── media_aikuiset_s01e01_data.py          # Copyright-safe full-episode Media Immersion notes source
│   └── build_media_notes.py                   # Neural FI audio + workbook data + catalog.js builder
├── media-notes/
│   ├── assets/                                # Shared Media Immersion Notes stylesheet & app shell
│   ├── catalog.js                             # Auto-generated guide catalog rendered dynamically by index.html
│   └── aikuiset-s01e01/                       # Public full-episode Media Immersion Notes + neural MP3s
└── media-track/                               # Local-first TV/Movie Immersion pipeline (`fi-pipe`; episodes/ gitignored)
```

## Quick Start

1. **Preview Locally (Hub, Public Notes & Private Local Episode Workbooks on one HTTP origin):**
   ```bash
   cd media-track && uv run fi-pipe serve -e aikuiset_s01e01 --open
   ```
   Opens `http://127.0.0.1:8767` (avoids macOS Safari `file://` sandbox restrictions).

2. **Process Any New Finnish Episode or Movie (`media-track/`):**
   ```bash
   cd media-track
   uv run fi-pipe run -e <ep> --video "/path/to/video.mp4"   # auto-symlinks into episodes/<ep>/raw/
   ```
   - Automatically fetches official Yle Areena Finnish `.vtt` subtitles via `yt-dlp` when present in metadata/filename.
   - Runs Apple Silicon `mlx-whisper` (`large-v3-turbo`, `fi`), pairs ASR with subtitles, normalizes *puhekieli* → *kirjakieli*, lemmatizes with Homebrew `libvoikko` + spaCy `fi_core_news_lg`, scores with `wordfreq` Zipf against your SQLite known-lemma ledger (seeded from top 3,000 Finnish lemmas + your mature Anki cards), slices boundary-clamped actor clips + WebP stills + Slow Finnish `edge-tts`, renders the local Episode Workbook, and syncs directly to Anki (`Finnish::MediaImmersion`) + AnkiWeb (pass `--apkg` to also write a portable offline `.apkg`).

3. **Build Public Copyright-Safe Media Immersion Notes:**
   ```bash
   uv run --directory media-track python ../scripts/build_media_notes.py aikuiset-s01e01
   ```
