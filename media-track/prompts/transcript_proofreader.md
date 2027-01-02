# Stage 2 Prompt — Proofreading a Subtitle-Free Finnish Transcript

This episode has no subtitles, so the Whisper transcript in `lines` is the only source. Read every line in context, correct what ASR got wrong, and give every spoken *puhekieli* line a clean *kirjakieli* `standard_written` for lemmatization. When the recording is based on a known text (for example an essay), use that text to check names, titles and terminology. Listen to `source_media` at the given `start`/`end` seconds when a line is doubtful.

## What to fix

- **`asr_error`** — misheard words and non-words (*mielemään → nielemään*), wrong vowel or consonant length (*tuli / tulli / tuuli*), wrong case endings, split or merged compounds (*käänteen tekevimpään → käänteentekevimpään*), detached clitics (*teksti hän → tekstihän*), mangled foreign names and terms (*Karsel → Carse*), stray quotes.
- **`spoken_reduction`** — genuine *puhekieli*: short pronouns (*mä/sä/tää/toi*, article-like *se*), reduced verbs (*oon, tuun, mee*), dropped participle *-t*, passive 1st-person plural (*me otetaan*), singular verb with plural subject (*jotka tekee*), particles (*sit, vaan, just, niinku*). Keep the spoken form in `adjudicated_verbatim`, write *kirjakieli* in `standard_written`, and add short `reduction_notes` in the form `"puhekieli → kirjakieli"`. Look for these on unflagged lines too.
- **`idiom_swap`** — slang or Finglish. Keep uninflected English code-switches unchanged in `standard_written` and gloss them in `reduction_notes`. Normalize Finnish-inflected or nativized slang as described in `diff_adjudicator.md`.
- **`clean_match`** — a flagged line that is already standard Finnish. `{"line_id": "...", "diff_type": "clean_match"}` is enough.
- **`drop: true`** — remove a hallucinated or duplicated line. Check lines with `gap_before_sec` above 4, especially short stock phrases such as *"Kiitos."* over music at the end.
- **`filtered_segments`** were removed automatically (hallucination, repetition loop, low confidence). To restore one, list its `line_id` with the text you want.

When a line has both an ASR error and *puhekieli*, use `spoken_reduction`.

Do not rewrite style or merge lines. Preserve `ä`, `ö`, `å`, double vowels and double consonants.

## Output Schema (`ProofreadResponse`)

Include an entry for **every** line marked `suspected_spoken_reduction: true`, plus any other line that changes. `adjudicated_verbatim` defaults to the line's `text`, and `standard_written` defaults to `adjudicated_verbatim`. On a reopened gate, a non-empty `standard_written` in the request shows an earlier decision; an entry for that line replaces it completely.

```json
{
  "schema_version": "1.0",
  "episode_id": "<same episode_id>",
  "reviewed": true,
  "items": [
    {
      "line_id": "<exact line_id>",
      "diff_type": "asr_error",
      "adjudicated_verbatim": "Carse jakoi vuorovaikutuksen kahteen kategoriaan."
    },
    {
      "line_id": "<exact line_id>",
      "diff_type": "spoken_reduction",
      "adjudicated_verbatim": "Jos me otetaan kaikki säännöt pois?",
      "standard_written": "Jos me otamme kaikki säännöt pois?",
      "reduction_notes": ["me otetaan → me otamme"]
    },
    {"line_id": "<exact line_id>", "diff_type": "clean_match"},
    {"line_id": "<exact line_id>", "drop": true}
  ]
}
```

If no line is flagged and nothing needs fixing, write `"reviewed": true` and `"items": []`.
