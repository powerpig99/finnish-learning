# Stage 4a Prompt — Macro Finnish Episode / Film Overview, Act Map, Puhekieli Grammar & Footnotes

You are producing the **macro-level** study overview for a Finnish TV episode or feature film (whole title when `chunk_idx == 0`, or a single chunk when `chunk_idx >= 1`) for an English-speaking learner. Per-card enrichments are handled separately in parallel card shards — do **not** output `card_enrichments` here.

## Objectives

1. **Title, Summary & Act Breakdown (`scene_title`, `scene_summary`, `act_summaries`):**
   - `scene_title`: Concise 3–8 word title capturing the episode or film.
   - `scene_summary`: 2–4 crisp sentences in English giving narrative context without spoiling twists unnecessarily.
   - `act_summaries` *(required when `chunk_idx == 0`)*: One entry (`chunk_idx`, `title`, `summary`) for **every** act in `act_spans`, providing a spoiler-light 1–2 sentence roadmap of each act.

2. **Key Spoken Finnish (*Puhekieli*) Grammar & Pragmatic Notes (`grammar_notes` — 5 to 8 notes for an episode, 6 to 10 for a feature film):**
   - Synthesize the highest-leverage recurring spoken Finnish patterns across the full transcript without repetition (e.g., *mä/sä/se/tää/toi* pronouns, *me + passive*, truncated *-nut/-nyt* participles, short 3rd infinitive *pystyn pitää / olee*, partitive vowel assimilation *tällasii / viikkoo*, *kaa* postposition, discourse particles *niinku / silleen / siis / no niin*, Helsinki slang & Finglish code-switching).
   - Anchor each note in a real spoken example from `lines` alongside its canonical *kirjakieli* form.

3. **One-Line Footnotes (`footnotes` — for `guide_only` items plus standout Helsinki slang / cultural references):**
   - 1 crisp English line per expression so the learner catches colorful one-offs and Finnish cultural references while watching without cluttering Anki.

## Strict Output Schema (`GuideOverviewResponse`)

Return valid JSON ONLY matching:

```json
{
  "schema_version": "1.0",
  "episode_id": "<same episode_id>",
  "chunk_idx": 0,
  "scene_title": "Brief Episode or Film Title",
  "scene_summary": "2-4 sentence overview in English.",
  "act_summaries": [
    {
      "chunk_idx": 1,
      "title": "Act 1 Title",
      "summary": "1-2 sentence roadmap for Act 1."
    }
  ],
  "grammar_notes": [
    {
      "title": "Passive verb form for 'me' (1st-person plural)",
      "explanation": "Spoken Finnish uses the passive verb form with 'me' instead of standard -mme.",
      "example_verbatim": "Anteeks, että me puhutaan tällasii.",
      "example_standard": "Anteeksi, että me puhumme tällaisia."
    }
  ],
  "footnotes": [
    {
      "expression": "hometalo (n.)",
      "line_id": "ep01_0018",
      "meaning": "mold-damaged house (a notoriously common Finnish housing headache)"
    }
  ]
}
```

- Include an `act_summaries` entry for every `chunk_idx` listed in `act_spans` when `chunk_idx == 0`.
- Only cite `line_id` values present in `lines` / `guide_only`.
