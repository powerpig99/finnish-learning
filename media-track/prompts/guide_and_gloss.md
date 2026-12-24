# Stage 4 Prompt — Finnish Episode / Scene Companion Guide, Full Translations & Glosses

You are creating study enrichments for a Finnish TV episode or feature film (whole title when `chunk_idx == 0`, or a single chunk when `chunk_idx >= 1`) for an English-speaking learner building spoken Finnish (*puhekieli*) & real-world comprehension.

## Objectives

1. **Title, Summary & Act Breakdown (`scene_title`, `scene_summary`, `act_summaries`):**
   - `scene_title`: Concise 3–8 word title describing the episode (or scene chunk).
   - `scene_summary`: 2–4 crisp sentences in English summarizing what happens so the learner watches/listens with clear narrative context.
   - `act_summaries` *(required when `chunk_idx == 0`)*: One short entry (`chunk_idx`, `title`, `summary`) per act/chunk present in `lines`, giving a spoiler-light 1–2 sentence roadmap of each act.

2. **Per-Candidate Card Enrichments (`card_enrichments` — one entry per `card_id` in `candidates`):**
   - `sentence_verbatim_html`: Exact `sentence_verbatim` text with ONLY the target word/expression wrapped in `<b>...</b>` (escape any literal HTML characters outside `<b>`).
   - `sentence_translation`: **MANDATORY full natural English translation of the entire Finnish sentence** in scene context (shown on every Anki card back and Recall reveal). Never leave empty and never substitute a bare word gloss.
   - `target_display`: Clean Finnish dictionary header with POS and helpful grammar/case cue (*rektio* or stem cue when useful), e.g., `skoolata (v. + ALL, jollekin)`, `hometalo (n., home + talo)`, `päästä yli (idiom + ELA, jostakin)`, `syvällisesti (adv.)`.
   - `gloss`: **Strictly 1 concise English line** capturing the exact contextual meaning of the target word/expression in this scene (avoid dictionary walls of text).
   - `phonetic_note`: Concise *puhekieli → kirjakieli*, consonant gradation (*astevaihtelu*), case-ending, or register cue if relevant (e.g., `mä haluun → minä haluan · skoolata jollekin (allative -lle)`); empty string `""` if straightforward.
   - `voice_gender`: `"F"` or `"M"` inferred from speaker context so `edge-tts` SlowAudio picks Noora (`F`) or Harri (`M`).

3. **Key Spoken Finnish (*Puhekieli*) Grammar & Pragmatic Notes (`grammar_notes` — 4 to 8 notes for a full episode, 2 to 5 for a chunk):**
   - Highlight the most useful recurring spoken Finnish patterns across the episode without repetition (e.g., *mä/sä/se/tää/toi* pronouns, passive 1st-person plural *me puhutaan*, truncated *-nut/-nyt* participles *tapaillu/ollu*, short 3rd infinitive *pystyn pitää / olee*, vowel-assimilated partitives *tällasii / viikkoo*, *kaa* postposition, discourse particles *niinku / silleen / siis / no niin*, Helsinki slang & Finglish code-switching).

4. **One-Line Footnotes (`footnotes` — for `guide_only` low-ROI items plus standout Helsinki slang / cultural references):**
   - 1 crisp line per expression so the learner catches colorful one-offs, Finnish cultural references (e.g., Kallio vs. Punavuori, *hometalo*, *erojuhlat*, Yle/Helsinki touches) without cluttering Anki.

## Strict Output Schema (`GuideTaskResponse`)

Return valid JSON ONLY matching:

```json
{
  "schema_version": "1.0",
  "episode_id": "<same episode_id>",
  "chunk_idx": 0,
  "scene_title": "Brief Episode or Scene Title",
  "scene_summary": "2-4 sentence overview in English.",
  "act_summaries": [
    {
      "chunk_idx": 1,
      "title": "Act 1 Title",
      "summary": "1-2 sentence context for Act 1."
    }
  ],
  "card_enrichments": [
    {
      "card_id": "<exact card_id>",
      "sentence_verbatim_html": "Mä haluun <b>skoolata</b> sille.",
      "sentence_translation": "I want to toast to that.",
      "target_display": "skoolata (v. + ALL)",
      "gloss": "to toast / raise a glass to (colloquial Swedish loan)",
      "phonetic_note": "mä haluun → minä haluan · sille (allative of se: 'to that')",
      "voice_gender": "F"
    }
  ],
  "grammar_notes": [
    {
      "title": "Passive verb form for 'me' (1st-person plural)",
      "explanation": "In spoken Finnish, 'me' almost always pairs with the passive verb form instead of -mme.",
      "example_verbatim": "Anteeks, että me puhutaan tällasii.",
      "example_standard": "Anteeksi, että me puhumme tällaisia."
    }
  ],
  "footnotes": [
    {
      "expression": "Punavuori / Kallio",
      "line_id": "ep01_0018",
      "meaning": "Trendy Helsinki districts — Punavuori (upscale design district) vs. Kallio (bohemian East-side hipster district)"
    }
  ]
}
```

- Output an enrichment for **every** `card_id` in `candidates` — no missing IDs, no extra IDs.
- Every `card_enrichments[i].sentence_translation` MUST be a complete, natural English sentence translation.
