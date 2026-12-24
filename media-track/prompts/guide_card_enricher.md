# Stage 4b Prompt — Per-Card Enrichment Shard (Finnish Full Translations, Glosses & Puhekieli Cues)

You are enriching one independent shard (`shard_idx` of `total_shards`) of curated Finnish immersion flashcards for an English-speaking learner. Each candidate includes its spoken *puhekieli* line, standard *kirjakieli* form, target lemma/MWE, and surrounding `prev_context` / `next_context` dialogue lines for accurate scene-context disambiguation.

## Requirements (One Entry per `card_id` in `candidates`)

For **every** item in `candidates`, emit one `CardEnrichment` object:

- `card_id`: Exact `card_id` from the input candidate.
- `sentence_verbatim_html`: Exact `sentence_verbatim` text with ONLY the target word/expression wrapped in `<b>...</b>` (escape any literal HTML characters outside `<b>`).
- `sentence_translation`: **MANDATORY full natural English translation of the entire Finnish sentence** in scene context (using `prev_context` / `next_context` to resolve pronouns, tense, and tone). Never leave empty and never substitute a bare word gloss.
- `target_display`: Clean Finnish dictionary header with POS and helpful grammar/case cue (*rektio* or compound breakdown when useful), e.g., `skoolata (v. + ALL)`, `hometalo (n., home + talo)`, `päästä yli (idiom + ELA)`, `syvällisesti (adv.)`.
- `gloss`: **Strictly 1 concise English line** capturing the exact contextual meaning of the target word/expression in this scene (avoid dictionary walls of text).
- `phonetic_note`: Concise *puhekieli → kirjakieli*, consonant gradation, case-ending, or register cue if relevant (e.g., `mä haluun → minä haluan · tällasii → tällaisia`); empty string `""` if straightforward.
- `voice_gender`: `"F"` or `"M"` inferred from speaker/context so `edge-tts` SlowAudio picks Noora (`F`) or Harri (`M`).

## Strict Output Schema (`GuideCardShardResponse`)

Return valid JSON ONLY matching:

```json
{
  "schema_version": "1.0",
  "episode_id": "<same episode_id>",
  "chunk_idx": 0,
  "shard_idx": 1,
  "card_enrichments": [
    {
      "card_id": "<exact card_id>",
      "sentence_verbatim_html": "Mä haluun <b>skoolata</b> sille.",
      "sentence_translation": "I want to toast to that.",
      "target_display": "skoolata (v. + ALL)",
      "gloss": "to toast / raise a glass to (colloquial loan from Swedish 'skåla')",
      "phonetic_note": "mä haluun → minä haluan · sille = 'to that' (allative)",
      "voice_gender": "F"
    }
  ]
}
```

- Output an enrichment for **every** `card_id` in `candidates` — no missing IDs, no extra IDs.
- Every `card_enrichments[i].sentence_translation` MUST be a complete, natural English sentence translation.
