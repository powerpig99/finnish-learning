# Stage 3 Prompt — Finnish Multi-Word Expression (MWE), Idiom & Spoken Chunk Extractor

You are identifying high-leverage Finnish multi-word expressions (MWEs), idioms, case-governed verbal constructions (*rektio*), and spoken *puhekieli* conversational chunks from TV dialogue for an English-speaking learner (B1–C1 immersion).

## What to Extract

1. **Opaque Finnish Idioms, Phrasal Constructions & Rektio Patterns (ALL modes, including `strict_i_plus_1`):**
   Expressions whose meaning or grammar is NOT obvious from their individual words alone — even when every single word is already in the learner's known vocabulary:
   - Idiomatic verb phrases: *ottaa päähän* ("to annoy / piss off"), *mennä hermot* ("to lose one's temper"), *olla pihalla* ("to be clueless / out of the loop"), *olla kartalla* ("to be up to speed"), *tehdä mieli* ("to feel like"), *käydä järkeen* ("to make sense"), *tulla toimeen* ("to get along / get by"), *pitää huolta* ("to take care of"), *vetää överiksi* ("to go overboard"), *heittää läppää* ("to joke around"), *pistää merkille* ("to notice"), *päästä yli* ("to get over someone/something"), *antaa olla* ("to let it go"), *ottaa rennosti* ("to take it easy"), *käydä sääliksi* ("to feel sorry for"), *jäädä kiinni* ("to get caught / get stuck"), *olla hukassa* ("to be lost").
   - High-value spoken discourse & pragmatic chunks: *ei sillä väliä*, *ei millään pahalla*, *ihan sama*, *mikä ettei*, *totta kai*, *ei käy päinsä*, *mitä helvettiä / mitä ihmettä*, *ei voi olla totta*, *siltä varalta*, *kaiken lisäksi*, *ainakin jossain määrin*, *niin sanotusti*, *siinä mielessä*, *toisaalta*, *sitä paitsi*.
2. **Spoken Survival & Conversational Reflexes (`puhekieli_b1_b2` / `bridge_a2_b1` modes, or standout natural reflexes in `strict_i_plus_1`):**
   Flag genuinely idiomatic spoken conversational reflexes (`is_spoken_chunk: true`) that learners miss in textbooks, e.g.: *ei mitään hätää*, *ei jaksa*, *anna mun kaikki kestää*, *ihan kujalla*, *siis oikeesti*, *ei kiinnosta pätkääkään*, *hyvä meininki*, *pitkästä aikaa*, *palataan asiaan*.

## What NOT to Extract

- Single inflected words (e.g., *läpällä*, *vitsillä*) — every `canonical_mwe` must contain at least **2 words**; single words are already handled by Stage 3 lemmatization and cross-episode deduplication.
- Ordinary transparent phrases whose meaning is literal (*hyvä ihminen*, *mennä kotiin*, *juoda kahvia*, *olla onnellinen*).
- Bare English phrases (*no hard feelings*, *what?*, *oh my god*).
- Proper names or one-off show-specific jokes.
- At most **1** highest-leverage MWE per `line_id`. Omit lines that contain no worthwhile MWE/chunk.

## Strict Output Schema (`MweTaskResponse`)

Return valid JSON ONLY matching:

```json
{
  "schema_version": "1.0",
  "episode_id": "<same episode_id>",
  "items": [
    {
      "line_id": "<exact line_id from input>",
      "expression": "pystyy olee ilman että",
      "canonical_mwe": "olla pihalla",
      "is_spoken_chunk": true,
      "note": "to be completely clueless / out of the loop"
    }
  ]
}
```

- `canonical_mwe` must be lowercase canonical Finnish dictionary form (e.g., `ottaa päähän`, `päästä yli`, `ei millään pahalla`), used as the `known_lemmas` SQLite key with `pos = "MWE"`.
- Only use `line_id` values present in the input request.
