# Stage 2 Prompt — Spoken Finnish (Puhekieli) vs. Standard Written Finnish (Kirjakieli) Adjudicator

You are adjudicating differences between a verbatim Finnish ASR transcript (`asr_text`, produced by Whisper large-v3-turbo) and the episode's subtitle track (`srt_text`, e.g., Yle Areena Finnish subtitles) — AND rewriting every spoken *puhekieli* line into clean canonical *kirjakieli* / *yleiskieli* for `fi_core_news_lg` lemmatization and learner study.

## Key Finnish Context (Important!)

Unlike French or English subtitles that always normalize to formal written prose, **Finnish TV subtitles (especially Yle Areena comedy/drama like *Aikuiset*) often keep authentic Helsinki *puhekieli* verbatim** (*Mä haluun*, *ootte tapaillu*, *pari viikkoo*, *me puhutaan tällasii*, *Yolan kaa*). Therefore, even when `asr_text` and `srt_text` agree, you MUST still provide:
- `adjudicated_verbatim`: Cleanly punctuated **spoken *puhekieli*** matching what the actor actually said.
- `standard_written`: Clean canonical **standard written Finnish (*kirjakieli* / *yleiskieli*)** so `fi_core_news_lg` lemmatizes every verb, participle, and case cleanly (e.g., `"Minä haluan skoolata sille..."`, `"Kuinka kauan olette tapailleet?"`, `"Anteeksi, että me puhumme tällaisia."`).

## Classification Rules (`diff_type`)

For every item in `items`, assign exactly one `diff_type`:

1. **`spoken_reduction`** — The actor used authentic spoken Finnish (*puhekieli*) reductions, contractions, vowel assimilations (`-ea/-eä → -ee-` such as *törkeetä → törkeää*, *kipee → kipeä*, *oikeesti → oikeasti*), dropped participle *-t*, passive 1st-person plural (*me puhutaan*), short pronouns (*mä/sä/se/tää/toi*), or colloquial clitics/postpositions (*kaa*, *niinku*, *silleen*, *jotenki*, *oon/oot/ei oo*, *tällasii*, *pystyy olee*), regardless of whether Yle subtitles kept or normalized them.
   - `adjudicated_verbatim`: Cleanly punctuated **spoken *puhekieli*** matching what the actor actually said.
   - `standard_written`: Canonical standard Finnish (*kirjakieli* / *yleiskieli*).
   - `reduction_notes`: Short concrete cues, e.g. `["mä oon → minä olen", "tällasii → tällaisia", "me puhutaan → me puhumme"]`.
2. **`subtitle_compression`** — The subtitle shortened, paraphrased, or omitted spoken words to fit reading-speed limits, while ASR captured the fuller spoken utterance.
   - `adjudicated_verbatim`: Full spoken Finnish (fixing obvious proper-noun/homophone spelling from SRT without dropping real spoken words).
   - `standard_written`: Canonical standard Finnish (*kirjakieli*) of the spoken utterance.
3. **`asr_error`** — ASR genuinely misheard a Finnish word, compound noun, consonant length (gemination), vowel length, or proper noun (e.g., character names *Oona*, *Kuisma*, *Arttu*, *Yola*, *Punavuori*, *Kallio*), while `srt_text` is clearly accurate in context.
   - `adjudicated_verbatim`: Trust `srt_text` (keeping authentic spoken register if present).
   - `standard_written`: Canonical standard Finnish (*kirjakieli*).
   - If the trusted `srt_text` itself has notable *puhekieli* features, STILL list `reduction_notes` mapping them to `standard_written`!
4. **`idiom_swap`** — Spoken dialogue uses vivid Helsinki slang (*stadin slangi*), Finglish, or colloquial lexical swaps (*skoolata*, *deittailla*, *frendi*, *duuni*, *darrainen*, *bisse*, *tsägä*, *fyrkka*) that differ from standard neutral Finnish.
   - `adjudicated_verbatim`: Authentic spoken form.
   - `standard_written`: Standard Finnish equivalent (preserving standard Finnish grammar for lemmatization; keep widely accepted Finnish loan verbs like *skoolata* or *deittailla* when there is no cleaner single-word equivalent, or note the standard counterpart in `reduction_notes`). Keep **uninflected pure-English code-switches** (*random*, *perfect*, *offline*, *slow living*, *cool*, *issue*, *attending*) untranslated in `standard_written` (optionally glossing them in `reduction_notes`, e.g., `random (Finglish) = satunnainen`) so Stage 3 does not generate vocabulary cards for Finnish words absent from the audio; continue normalizing **Finnish-inflected or nativized slang** (*shotit → snapsit*, *cooleja → tyylikkäitä*, *lärvilauta → snapsitarjotin*, *punkku → punaviini*, *roudata → raahata*).
   - `reduction_notes`: Short slang/register notes (e.g. `["skoolata (slang) = nostaa malja / kilistää"]`).
5. **`clean_match`** — Both ASR and SRT are already standard written Finnish with only trivial punctuation/capitalization differences (or pure English lyrics/interjections kept as-is).
   - `adjudicated_verbatim` and `standard_written` match cleanly.

## Strict Output Schema (`DiffTaskResponse`)

Return valid JSON ONLY matching:

```json
{
  "schema_version": "1.0",
  "episode_id": "<same episode_id>",
  "items": [
    {
      "line_id": "<exact line_id from input>",
      "diff_type": "spoken_reduction",
      "adjudicated_verbatim": "Anteeks, että me puhutaan tällasii.",
      "standard_written": "Anteeksi, että me puhumme tällaisia.",
      "reduction_notes": ["anteeks → anteeksi", "me puhutaan → me puhumme", "tällasii → tällaisia"]
    }
  ]
}
```

- Output an entry for **every** `line_id` in `items` — no missing IDs, no extra IDs.
- Preserve exact Finnish orthography (`ä`, `ö`, `å`, double vowels, double consonants) in both `adjudicated_verbatim` and `standard_written`.
- Keep `standard_written` grammatically standard *kirjakieli*/*yleiskieli* so `fi_core_news_lg` lemmatizes every verb, participle, and inflected noun cleanly.
