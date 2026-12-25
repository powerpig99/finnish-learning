"""Stage 2: Subtitle sync, Whisper-to-SRT/VTT pairing, and Finnish puhekieli vs. kirjakieli diffing."""

from __future__ import annotations

import html
import re
import shutil
import statistics
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pysubs2
from rapidfuzz import fuzz
from rich.console import Console

from fi_media.config import PipelineConfig
from fi_media.db import LedgerDB
from fi_media.llm import (
    cleanup_stale_task_files,
    dispatch_or_prepare_task,
    load_validated_response,
    split_balanced,
)
from fi_media.models import (
    AlignedEpisodeDocument,
    AlignedLine,
    DiffAdjudicationItem,
    DiffTaskBatch,
    DiffTaskItem,
    DiffTaskResponse,
    ShardedTaskManifest,
    TaskShardRef,
    TranscriptSegment,
    WhisperXDocument,
)
from fi_media.pos_map import FinnishFrequencyIndex, get_voikko

_PUHEKIELI_FREQ_INDEX: FinnishFrequencyIndex | None = None


def _get_puhekieli_freq_index() -> FinnishFrequencyIndex:
    global _PUHEKIELI_FREQ_INDEX
    if _PUHEKIELI_FREQ_INDEX is None:
        _PUHEKIELI_FREQ_INDEX = FinnishFrequencyIndex(use_wordfreq=True)
    return _PUHEKIELI_FREQ_INDEX

console = Console()

HTML_TAG_RE = re.compile(r"<[^>]+>")
ASS_TAG_RE = re.compile(r"\{[^}]+\}")
SDH_BRACKET_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)")
MUSIC_RE = re.compile(r"[♪♫]+")
SPEAKER_PREFIX_RE = re.compile(r"^[A-ZÄÖÅ][A-ZÄÖÅ0-9\s\-]{1,22}\s*:\s*")
LEADING_DASH_RE = re.compile(r"^\s*[-–—]\s*")
TRAILING_CONT_DASH_RE = re.compile(r"\s+[-–—]\s*$")
INLINE_SPEAKER_DASH_RE = re.compile(r"(?<=[.!?])\s+-(?=[A-ZÄÖÅ])")
PUNCT_RE = re.compile(r"[^\w\s'-]", flags=re.UNICODE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")

# Common Finnish Whisper hallucination boilerplate on silence/credits
WHISPER_HALLUCINATION_RE = re.compile(
    r"^\s*(?:tekstitys\b.*|suomennos\b.*|yleisradio.*|kiitos katsomisesta.*|käännös\b.*|amara\.org.*)\s*$",
    flags=re.IGNORECASE,
)

# High-signal Finnish puhekieli (spoken Finnish) markers that should ALWAYS receive a
# clean kirjakieli `standard_written` rewrite for spaCy lemmatization and learner study,
# even when Whisper ASR and Yle subtitles both transcribe the spoken puhekieli verbatim.
PUHEKIELI_TOKEN_RE = re.compile(
    r"(?:^|\s)("
    # Spoken pronouns & cases (with optional Finnish clitics)
    r"(?:mä|mää|mun|mua|mulle|mulla|mul|multa|musta|"
    r"sä|sää|sun|sua|sulle|sulla|sul|sulta|susta|"
    r"tää|tän|tätä|tälle|tällä|tältä|tästä|täs|toi|ton|tolle|tolla|tolta|tosta|tossa|"
    r"ite|itte|ittensä|itteni|ittes|itelle)(?:kin|kään|han|hän|pa|pä)?|"
    r"ketä|kuka|mitää|mitäköhän|"
    # Spoken olla / tulla / mennä / nähdä / tietää / haluta / voida / pitää
    r"oon|oot|ootte|oo|ookko|ootko|ootsä|ois|oisit|oisivat|oisko|olisko|oliks|voiks|saaks|eiks|etköhän|enks|eks|onks|onko|miks|"
    r"tuu|tuun|tuut|tuutte|mee|meen|meet|meette|tee|teen|tehään|nää|näät|nähään|tiiä|tiä|oota|"
    r"haluun|haluut|haluu|halutaan|pystyy|pystyn|tarvii|tartte|tarttee|pitää|"
    r"aattelen|aattelin|aatteli|aatella|meinaa|meinaan|meinaat|meinasin|"
    # Common spoken particles, contractions & postpositions
    r"kaa|kans|kanssa|niinku|niiku|silleen|sillee|tälleen|tällee|jotenki|mitenki|"
    r"kuitenki|tietenki|ainaki|ehkäpä|oikeesti|ihanasti|hirveesti|kauheesti|"
    r"semmonen|semmosta|semmoset|semmosii|tämmönen|tämmöstä|tämmösii|tällanen|tällasii|"
    r"sellanen|sellasii|tommonen|tommosta|tommosii|joku|jotai|jotain|jossai|missää|tota|"
    r"anteeks|kiitti|moikka|heippa|tsau|joo|juu|jep|jeba|okei|vittu|vitun|paska|paskaa|"
    r"melkeen|melkee|oikeen|kauheen|hirveen|hirvee|vaikee|törkeetä|ilmaseks|seuraavaks|paljo|vähä|puol|sit|sitte|ny|nytten|mut|et|ku|joskus|"
    r"tänää|huomen|eile|viikkoo|kuukautta|vuotta|kertaa|"
    # Dropped final -t in -nut/-nyt participles (standalone or prefixed: "ollu", "tullu", "tapaillu", "miettiny")
    r"(?:[a-zäöå]*)(?:ollu|tullu|menny|käyny|tehny|nähny|sanonu|saanu|jääny|päässy|ottanu|antanu|laittanu|tapaillu|eroillu|puhunu|kuullu|luullu|tietäny|halunnu|pystyny|miettiny|tajunnu|avannu|seurannu|viittiny|perunu|ehtiny)"
    r")(?=$|\s|[.,!?;:])",
    flags=re.IGNORECASE,
)

# Spoken 1st-person plural passive construction ("me mennään", "me puhutaan", "me oltiin", "meidän")
ME_PASSIVE_RE = re.compile(
    r"\bme\s+[a-zäöå]+(?:taan|tään|daan|dään|laan|lään|naan|nään|raan|rään|tiin|ttiin)\b",
    flags=re.IGNORECASE,
)

# Spoken short 3rd infinitive / vowel-assimilated partitive (-oo, -ee, -ii, -uu, -yy, -ää at word end)
SPOKEN_LONG_VOWEL_END_RE = re.compile(
    r"\b[a-zäöå]{3,}(?:ii|oo|ee|uu|yy)(?=$|\s|[.,!?;:])",
    flags=re.IGNORECASE,
)

# Explicit kirjakieli words ending in long vowels that should NOT trigger false puhekieli alerts
STANDARD_LONG_VOWEL_OK = {
    "kotiin", "hyvin", "niin", "siis", "tosi", "kaksi", "yksi", "viisi", "kuusi", "uusi",
    "menee", "tulee", "tekee", "näkee", "lukee", "tuntee", "kulkee", "laskee", "koskee",
    "sanoo", "kertoo", "katsoo", "uskoo", "toivoo", "antaa", "ottaa", "alkaa", "jatkaa",
    "puhuu", "kuuluu", "loppuu", "tapahtuu", "muuttuu", "syntyy", "löytyy", "näkyy", "pysyy",
    "pystyy", "kääntyy", "päättyy", "riippuu", "puuttuu", "istuu", "kaatuu", "unohtuu",
    "hymyilee", "ajattelee", "kuuntelee", "katselee", "kävelee", "opiskelee", "keskustelee",
    "tapaa", "haluaa", "osaa", "vastaa", "maksaa", "ostaa", "muistaa", "rakastaa", "yrittää",
    "pitää", "tietää", "ymmärtää", "löytää", "käyttää", "näyttää", "päättää", "riittää",
    "viikkoo",  # actually puhekieli! Intentionally excluded below
}
STANDARD_LONG_VOWEL_OK.discard("viikkoo")


def has_finnish_puhekieli_features(text: str) -> bool:
    """
    Detect authentic Finnish puhekieli (spoken Finnish) features in a sentence.
    Crucial for Yle Areena subtitles (like Aikuiset) where BOTH ASR and official subtitles
    write spoken puhekieli verbatim — ensuring Stage 2 still produces canonical kirjakieli
    `standard_written` for clean spaCy lemmatization and puhekieli->kirjakieli study notes.
    """
    if not text:
        return False
    low = text.lower()
    if ME_PASSIVE_RE.search(low):
        return True
    if PUHEKIELI_TOKEN_RE.search(low):
        # Avoid triggering solely on standard kirjakieli words like 'pitää'/'kuka'/'joku'/'pystyy'/'kanssa'/'vuotta'
        hits = [m.group(1).lower() for m in PUHEKIELI_TOKEN_RE.finditer(low)]
        non_ambiguous = [
            h
            for h in hits
            if h
            not in {
                "pitää",
                "kuka",
                "joku",
                "pystyy",
                "pystyn",
                "kanssa",
                "vuotta",
                "kuukautta",
                "kertaa",
                "jotain",
                "onko",
                "joskus",
                "halutaan",
                "paska",
                "paskaa",
                "vittu",
                "vitun",
            }
        ]
        if non_ambiguous:
            return True
    # Check spoken final -ii / -oo / -ee / -uu assimilations (e.g. tällasii, viikkoo, olee, haluu)
    for m in SPOKEN_LONG_VOWEL_END_RE.finditer(low):
        tok = m.group(0).strip()
        if tok not in STANDARD_LONG_VOWEL_OK and tok.endswith(("ii", "oo", "olee", "haluu", "melkee")):
            return True

    # Morphological check via Voikko FST: catch productive puhekieli reductions/colloquialisms
    # (e.g. "oisko", "nähään", "ilmaseks", "rempasta") on Finnish lines without hardcoding a closed wordlist.
    voikko = get_voikko()
    if voikko.available:
        word_matches = [m for m in re.finditer(r"[A-Za-zÄÖÅäöå]+", text) if len(m.group(0)) >= 2]
        if word_matches:
            analyses_list = [(m, voikko.analyze(m.group(0))) for m in word_matches]
            has_fi_word = any(
                any(a.get("CLASS") != "lyhenne" for a in anas) for _, anas in analyses_list
            )
            if has_fi_word:
                freq_idx = _get_puhekieli_freq_index()
                for m, anas in analyses_list:
                    if anas:
                        continue
                    w = m.group(0)
                    prefix = text[: m.start()]
                    is_mid_cap = (
                        m.start() > 0
                        and bool(prefix.strip())
                        and not re.search(r'[.!?…]["”»\')\]]*\s*$', prefix)
                        and w[0].isupper()
                    )
                    if is_mid_cap:
                        continue
                    if freq_idx.is_uninflected_english_loan(w.lower()):
                        continue
                    return True
    return False


def has_finnish_spoken_diff(norm_asr: str, norm_srt: str) -> bool:
    """Return True if either side has puhekieli features or spoken/standard divergence."""
    if has_finnish_puhekieli_features(norm_asr) or has_finnish_puhekieli_features(norm_srt):
        return True
    return False


@dataclass
class CleanCue:
    start: float
    end: float
    text: str
    raw_multiline_dialogue: bool = False
    sublines: list[str] = field(default_factory=list)


def _extract_cue_sublines(raw_text: str) -> tuple[str, bool, list[str]]:
    """Strip SDH/HTML/ASS tags, handle Yle trailing continuation dashes & inline speaker turns."""
    text = html.unescape(raw_text or "")
    text = text.replace("\\N", "\n").replace("\\n", "\n")
    text = ASS_TAG_RE.sub("", text)
    text = HTML_TAG_RE.sub("", text)
    text = MUSIC_RE.sub(" ", text)

    # Split inline second-speaker turns like "Pari viikkoo. -Melkeen kolme." onto separate lines
    expanded_lines: list[str] = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        parts = INLINE_SPEAKER_DASH_RE.split(ln)
        if len(parts) > 1:
            expanded_lines.append(parts[0].strip())
            for p in parts[1:]:
                expanded_lines.append("-" + p.strip())
        else:
            expanded_lines.append(ln)

    dash_lines = sum(1 for ln in expanded_lines if LEADING_DASH_RE.match(ln))
    is_multi_speaker_dash = dash_lines >= 2 or (dash_lines == 1 and len(expanded_lines) >= 2)

    cleaned_lines: list[str] = []
    sublines: list[str] = []
    for ln in expanded_lines:
        ln = SDH_BRACKET_RE.sub("", ln).strip()
        ln = SPEAKER_PREFIX_RE.sub("", ln).strip()
        # Strip Yle trailing continuation hyphen ("kiitos vittu universumi, -" -> "kiitos vittu universumi,")
        ln = TRAILING_CONT_DASH_RE.sub("", ln).strip()
        plain = LEADING_DASH_RE.sub("", ln).strip()
        if not is_multi_speaker_dash:
            ln = plain
        if ln:
            cleaned_lines.append(ln)
        if plain:
            for part in SENTENCE_SPLIT_RE.split(plain):
                part = part.strip()
                if part:
                    sublines.append(part)

    joined = " ".join(cleaned_lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    return joined, is_multi_speaker_dash, sublines


def strip_sdh(raw_text: str) -> tuple[str, bool]:
    """Strip SDH tags, HTML/ASS markup, music symbols, and ALL-CAPS speaker prefixes."""
    joined, is_multi_speaker_dash, _sublines = _extract_cue_sublines(raw_text)
    return joined, is_multi_speaker_dash


def normalize_for_match(text: str) -> str:
    """Lowercase while preserving Finnish ä/ö/å (distinct letters in Finnish!) and stripping punctuation."""
    s = (text or "").replace("’", "'").replace("`", "'").lower()
    s = PUNCT_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_clean_subtitles(srt_path: Path) -> list[CleanCue]:
    """Load .srt, .vtt, .ass, or .ssa subtitles cleanly (handles Yle WebVTT headers)."""
    if srt_path.suffix.lower() == ".vtt":
        raw_vtt = srt_path.read_text(encoding="utf-8-sig")
        cleaned_lines = [
            ln for ln in raw_vtt.splitlines() if not ln.strip().startswith("X-TIMESTAMP-MAP=")
        ]
        subs = pysubs2.SSAFile.from_string("\n".join(cleaned_lines), format_="vtt")
    else:
        subs = pysubs2.load(str(srt_path), encoding="utf-8")

    cues: list[CleanCue] = []
    for ev in subs:
        if ev.is_comment:
            continue
        text, multi_dash, sublines = _extract_cue_sublines(ev.text)
        if not text:
            continue
        start = round(ev.start / 1000.0, 3)
        end = round(ev.end / 1000.0, 3)
        if end <= start:
            continue
        cues.append(
            CleanCue(
                start=start,
                end=end,
                text=text,
                raw_multiline_dialogue=multi_dash,
                sublines=sublines,
            )
        )
    cues.sort(key=lambda c: (c.start, c.end))
    return cues


def measure_srt_drift_ms(
    segments: list[TranscriptSegment],
    cues: list[CleanCue],
    *,
    search_window_sec: float = 3.0,
    min_anchor_similarity: float = 0.85,
) -> tuple[float | None, int]:
    """Estimate median absolute subtitle timing drift in ms using high-similarity anchor lines."""
    if not segments or not cues:
        return None, 0

    offsets_ms: list[float] = []
    for seg in segments:
        norm_seg = normalize_for_match(seg.text)
        if len(norm_seg.split()) < 2:
            continue
        best_sim = 0.0
        best_offset: float | None = None
        for cue in cues:
            if cue.end < seg.start - search_window_sec:
                continue
            if cue.start > seg.end + search_window_sec:
                break
            sim = fuzz.ratio(norm_seg, normalize_for_match(cue.text)) / 100.0
            if sim > best_sim:
                best_sim = sim
                best_offset = abs(seg.start - cue.start) * 1000.0
        if best_offset is not None and best_sim >= min_anchor_similarity:
            offsets_ms.append(best_offset)

    if len(offsets_ms) < 2:
        return None, len(offsets_ms)
    return round(statistics.median(offsets_ms), 1), len(offsets_ms)


def maybe_sync_srt(
    audio_flac: Path,
    srt_path: Path,
    work_dir: Path,
    segments: list[TranscriptSegment],
    *,
    threshold_ms: int = 250,
    force_sync: bool = False,
) -> tuple[Path, float | None, bool]:
    """Run ffsubsync automatically if external subtitle drift exceeds threshold_ms."""
    cues = load_clean_subtitles(srt_path)
    drift_ms, anchors = measure_srt_drift_ms(segments, cues)
    need_sync = force_sync or (drift_ms is not None and drift_ms > threshold_ms)
    if not need_sync:
        return srt_path, drift_ms, False

    ffsubsync_bin = shutil.which("ffsubsync")
    if not ffsubsync_bin:
        console.print(
            f"[yellow]Measured subtitle drift {drift_ms} ms (> {threshold_ms} ms, {anchors} anchors), "
            f"but `ffsubsync` is not on PATH; proceeding with original subtitles.[/yellow]"
        )
        return srt_path, drift_ms, False

    # Convert VTT to SRT first for ffsubsync compatibility if needed
    sync_input = srt_path
    if srt_path.suffix.lower() == ".vtt":
        conv_srt = work_dir / "source_sub_converted.srt"
        pysubs2.load(str(srt_path), encoding="utf-8", format_="vtt").save(str(conv_srt), format_="srt")
        sync_input = conv_srt

    synced_srt = work_dir / "synced.srt"
    console.print(
        f"[cyan]Subtitle drift {drift_ms} ms (> {threshold_ms} ms) — running ffsubsync -> {synced_srt.name}...[/cyan]"
    )
    proc = subprocess.run(
        [ffsubsync_bin, str(audio_flac), "-i", str(sync_input), "-o", str(synced_srt)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not synced_srt.exists():
        console.print(f"[yellow]ffsubsync failed ({proc.stderr.strip()}); keeping original subtitles.[/yellow]")
        return srt_path, drift_ms, False
    return synced_srt, drift_ms, True


def _cue_candidate_units(cue: CleanCue) -> list[str]:
    """Return atomic sublines/sentences for a cue (falling back to splitting cue.text)."""
    if cue.sublines:
        return cue.sublines
    parts: list[str] = []
    for chunk in re.split(r"\s+-\s*", cue.text):
        chunk = LEADING_DASH_RE.sub("", chunk).strip()
        if not chunk:
            continue
        for sent in SENTENCE_SPLIT_RE.split(chunk):
            sent = sent.strip()
            if sent:
                parts.append(sent)
    return parts or [cue.text]


def pair_segments_with_cues(
    episode_id: str,
    segments: list[TranscriptSegment],
    cues: list[CleanCue],
    *,
    clean_match_threshold: float = 0.92,
    min_overlap_ratio: float = 0.30,
    merge_gap_sec: float = 0.40,
    nearby_window_sec: float = 0.60,
) -> tuple[list[AlignedLine], list[DiffTaskItem]]:
    """
    Pair Whisper segments with overlapping SRT/VTT cues.
    - Discards punctuation-only segments, Whisper broadcast hallucinations, low-logprob
      no-SRT segments, and consecutive empty-SRT repetition loops.
    - Splits multi-turn/multi-sentence subtitle cues cleanly when multiple ASR segments share one cue.
    - Routes BOTH ASR-vs-SRT mismatches AND lines containing Finnish puhekieli features to
      Stage 2 adjudication so `standard_written` is always clean kirjakieli for spaCy.
    """
    valid_segments = [seg for seg in segments if any(ch.isalnum() for ch in (seg.text or ""))]

    seg_cue_indices: list[list[int]] = []
    cue_hit_counts: dict[int, int] = {}

    for seg in valid_segments:
        norm_asr = normalize_for_match(seg.text)
        ov_indices: list[int] = []
        for c_idx, cue in enumerate(cues):
            if cue.end <= seg.start:
                continue
            if cue.start >= seg.end:
                break
            ov = min(seg.end, cue.end) - max(seg.start, cue.start)
            cue_dur = max(0.05, cue.end - cue.start)
            seg_dur = max(0.05, seg.end - seg.start)
            if (ov / cue_dur) >= min_overlap_ratio or (ov / seg_dur) >= min_overlap_ratio:
                ov_indices.append(c_idx)

        if cues and not ov_indices and norm_asr:
            best_near_idx: int | None = None
            best_near_sim = 0.0
            for c_idx, cue in enumerate(cues):
                if cue.end < seg.start - nearby_window_sec:
                    continue
                if cue.start > seg.end + nearby_window_sec:
                    break
                candidates = [cue.text, *_cue_candidate_units(cue)]
                sim = max(
                    (fuzz.ratio(norm_asr, normalize_for_match(cand)) / 100.0 for cand in candidates),
                    default=0.0,
                )
                if sim > best_near_sim:
                    best_near_sim = sim
                    best_near_idx = c_idx
            if best_near_idx is not None and best_near_sim >= 0.80:
                ov_indices = [best_near_idx]

        seg_cue_indices.append(ov_indices)
        for c_idx in ov_indices:
            cue_hit_counts[c_idx] = cue_hit_counts.get(c_idx, 0) + 1

    # Flag consecutive empty-SRT Whisper repetition loops (>= 3 identical runs)
    repeat_loop_flags = [False] * len(valid_segments)
    if cues:
        run_start = 0
        while run_start < len(valid_segments):
            if seg_cue_indices[run_start]:
                run_start += 1
                continue
            norm_key = normalize_for_match(valid_segments[run_start].text)
            run_end = run_start + 1
            while (
                run_end < len(valid_segments)
                and not seg_cue_indices[run_end]
                and normalize_for_match(valid_segments[run_end].text) == norm_key
            ):
                run_end += 1
            if norm_key and (run_end - run_start) >= 3:
                for k in range(run_start, run_end):
                    repeat_loop_flags[k] = True
            run_start = run_end

    paired_lines: list[AlignedLine] = []
    mismatch_indices: list[int] = []
    line_counter = 0

    for idx, seg in enumerate(valid_segments):
        ov_indices = seg_cue_indices[idx]
        norm_asr = normalize_for_match(seg.text)

        if cues and not ov_indices:
            if repeat_loop_flags[idx]:
                continue
            if WHISPER_HALLUCINATION_RE.match(seg.text or ""):
                continue
            if seg.avg_logprob is not None and seg.avg_logprob < -1.0:
                continue

        if not ov_indices:
            srt_text = ""
        elif len(ov_indices) == 1:
            c_idx = ov_indices[0]
            cue = cues[c_idx]
            units = _cue_candidate_units(cue)
            if len(units) >= 2 and (cue_hit_counts.get(c_idx, 0) >= 2 or cue.raw_multiline_dialogue):
                full_sim = fuzz.ratio(norm_asr, normalize_for_match(cue.text)) / 100.0
                candidate_spans = list(units)
                for u_i in range(len(units) - 1):
                    candidate_spans.append(f"{units[u_i]} {units[u_i + 1]}")
                best_unit = max(
                    candidate_spans,
                    key=lambda u: fuzz.ratio(norm_asr, normalize_for_match(u)),
                )
                best_sim = fuzz.ratio(norm_asr, normalize_for_match(best_unit)) / 100.0
                srt_text = best_unit if best_sim > full_sim + 0.03 else cue.text
            else:
                srt_text = cue.text
        else:
            merged_full = re.sub(
                r"\s+", " ", " ".join(cues[c_idx].text for c_idx in ov_indices)
            ).strip()
            all_units = [u for c_idx in ov_indices for u in _cue_candidate_units(cues[c_idx])]
            shared_any = any(cue_hit_counts.get(c_idx, 0) >= 2 for c_idx in ov_indices)
            if shared_any and len(all_units) >= 2:
                full_sim = fuzz.ratio(norm_asr, normalize_for_match(merged_full)) / 100.0
                spans = list(all_units)
                for u_i in range(len(all_units) - 1):
                    spans.append(f"{all_units[u_i]} {all_units[u_i + 1]}")
                best_span = max(
                    spans,
                    key=lambda u: fuzz.ratio(norm_asr, normalize_for_match(u)),
                )
                best_sim = fuzz.ratio(norm_asr, normalize_for_match(best_span)) / 100.0
                srt_text = best_span if best_sim > full_sim + 0.05 else merged_full
            else:
                srt_text = merged_full

        line_counter += 1
        line_id = f"{episode_id}_{line_counter:04d}"
        norm_srt = normalize_for_match(srt_text)
        sim = (
            (fuzz.ratio(norm_asr, norm_srt) / 100.0)
            if (norm_asr and norm_srt)
            else (1.0 if not cues else 0.0)
        )

        needs_puhekieli_norm = has_finnish_spoken_diff(norm_asr, norm_srt)
        is_clean_standard = (
            (not cues and not needs_puhekieli_norm)
            or (bool(cues) and sim >= clean_match_threshold and not needs_puhekieli_norm)
        )

        if is_clean_standard:
            chosen = srt_text or seg.text
            paired_lines.append(
                AlignedLine(
                    line_id=line_id,
                    seg_id=seg.seg_id,
                    chunk_idx=seg.chunk_idx,
                    start=seg.start,
                    end=seg.end,
                    speaker=seg.speaker,
                    asr_text=seg.text,
                    srt_text=srt_text,
                    similarity=round(sim, 4),
                    diff_type="clean_match",
                    adjudicated_verbatim=chosen,
                    standard_written=chosen,
                    reduction_notes=[],
                )
            )
        else:
            paired_lines.append(
                AlignedLine(
                    line_id=line_id,
                    seg_id=seg.seg_id,
                    chunk_idx=seg.chunk_idx,
                    start=seg.start,
                    end=seg.end,
                    speaker=seg.speaker,
                    asr_text=seg.text,
                    srt_text=srt_text,
                    similarity=round(sim, 4),
                    diff_type="spoken_reduction",
                    adjudicated_verbatim=seg.text,
                    standard_written=srt_text or seg.text,
                    reduction_notes=[],
                )
            )
            mismatch_indices.append(len(paired_lines) - 1)

    task_items: list[DiffTaskItem] = []
    for idx in mismatch_indices:
        ln = paired_lines[idx]
        prev_ctx = paired_lines[idx - 1].srt_text or paired_lines[idx - 1].asr_text if idx > 0 else ""
        next_ctx = (
            paired_lines[idx + 1].srt_text or paired_lines[idx + 1].asr_text
            if idx + 1 < len(paired_lines)
            else ""
        )
        task_items.append(
            DiffTaskItem(
                line_id=ln.line_id,
                chunk_idx=ln.chunk_idx,
                start=ln.start,
                end=ln.end,
                speaker=ln.speaker,
                prev_context=prev_ctx,
                next_context=next_ctx,
                asr_text=ln.asr_text,
                srt_text=ln.srt_text,
                similarity=ln.similarity,
            )
        )
    return paired_lines, task_items


def prepare_diff(
    episode_id: str,
    cfg: PipelineConfig,
    *,
    srt_path: Path | None = None,
    force_sync: bool = False,
    llm_backend_override: str | None = None,
) -> tuple[AlignedEpisodeDocument, Path | None]:
    """Run Stage 2a sync + pairing and stage (or auto-run) the Stage 2b diff adjudication task."""
    ep_dir = cfg.episode_dir(episode_id)
    work_dir = ep_dir / "work"
    whisperx_path = work_dir / "whisperx.json"
    if not whisperx_path.exists():
        raise FileNotFoundError(f"Stage 1 output missing: {whisperx_path}. Run `fi-pipe ingest` first.")

    wx_doc = WhisperXDocument.model_validate_json(whisperx_path.read_text(encoding="utf-8"))
    audio_flac = work_dir / "audio_16k.flac"

    # Resolve subtitle priority: explicit --srt > raw/*.{srt,vtt} > embedded.fi.srt > yle.fi.{vtt,srt}
    resolved_srt = srt_path
    if resolved_srt is None:
        raw_dir = ep_dir / "raw"
        raw_subs = (
            [p for pat in ("*.srt", "*.vtt") for p in sorted(raw_dir.glob(pat))]
            if raw_dir.exists()
            else []
        )
        for cand in (
            *(raw_subs[:1]),
            work_dir / "embedded.fi.srt",
            work_dir / "yle.fi.vtt",
            work_dir / "yle.fi.srt",
        ):
            if cand.exists():
                resolved_srt = cand
                break

    drift_ms: float | None = None
    synced = False
    cues: list[CleanCue] = []
    if resolved_srt and resolved_srt.exists():
        is_external = resolved_srt.name not in {"embedded.fi.srt", "yle.fi.vtt", "yle.fi.srt"}
        if audio_flac.exists() and (is_external or force_sync):
            resolved_srt, drift_ms, synced = maybe_sync_srt(
                audio_flac,
                resolved_srt,
                work_dir,
                wx_doc.segments,
                threshold_ms=cfg.nlp.srt_drift_sync_threshold_ms,
                force_sync=force_sync,
            )
        else:
            cues_probe = load_clean_subtitles(resolved_srt)
            drift_ms, _ = measure_srt_drift_ms(wx_doc.segments, cues_probe)
            if drift_ms is not None and drift_ms > cfg.nlp.srt_drift_sync_threshold_ms and audio_flac.exists():
                resolved_srt, drift_ms, synced = maybe_sync_srt(
                    audio_flac,
                    resolved_srt,
                    work_dir,
                    wx_doc.segments,
                    threshold_ms=cfg.nlp.srt_drift_sync_threshold_ms,
                    force_sync=False,
                )
        cues = load_clean_subtitles(resolved_srt)

    lines, task_items = pair_segments_with_cues(
        episode_id,
        wx_doc.segments,
        cues,
        clean_match_threshold=cfg.nlp.srt_clean_match_threshold,
    )

    draft_doc = AlignedEpisodeDocument(
        episode_id=episode_id,
        srt_source=str(resolved_srt) if resolved_srt else None,
        srt_drift_ms=drift_ms,
        ffsubsync_applied=synced,
        lines=lines,
    )
    (work_dir / "aligned_lines_draft.json").write_text(
        draft_doc.model_dump_json(indent=2), encoding="utf-8"
    )

    tasks_dir = work_dir / "tasks"
    if not task_items:
        cleanup_stale_task_files(
            tasks_dir,
            ["stage2_diff_manifest.json", "stage2_diff_request.json", "stage2_diff_shard*_request.json"],
        )
        (work_dir / "aligned_lines.json").write_text(
            draft_doc.model_dump_json(indent=2), encoding="utf-8"
        )
        LedgerDB(cfg.db_path).update_episode_status(episode_id, "diffed")
        return draft_doc, None

    request_path = tasks_dir / "stage2_diff_request.json"
    response_path = tasks_dir / "stage2_diff_response.json"
    manifest_path = tasks_dir / "stage2_diff_manifest.json"
    prompt_path = cfg.prompts_dir / "diff_adjudicator.md"

    threshold = cfg.llm.diff_shard_threshold
    if threshold is not None and threshold > 0 and len(task_items) > threshold:
        shards_data = split_balanced(task_items, threshold)
        shard_refs: list[TaskShardRef] = []
        keep_files: set[Path] = {manifest_path}
        all_auto = True
        for s_idx, shard_items in enumerate(shards_data, start=1):
            s_req = tasks_dir / f"stage2_diff_shard{s_idx:02d}_request.json"
            s_resp = tasks_dir / f"stage2_diff_shard{s_idx:02d}_response.json"
            keep_files.add(s_req)
            batch = DiffTaskBatch(
                episode_id=episode_id,
                shard_idx=s_idx,
                total_shards=len(shards_data),
                prompt_file=str(prompt_path),
                expected_response_path=str(s_resp),
                items=shard_items,
            )
            auto_resp = dispatch_or_prepare_task(
                request_payload=batch,
                request_path=s_req,
                response_path=s_resp,
                prompt_path=prompt_path,
                response_model=DiffTaskResponse,
                cfg=cfg,
                backend_override=llm_backend_override,
            )
            if auto_resp is None:
                all_auto = False
            shard_refs.append(
                TaskShardRef(
                    shard_idx=s_idx,
                    label=f"shard{s_idx:02d}",
                    item_count=len(shard_items),
                    prompt_file=str(prompt_path),
                    request_path=str(s_req),
                    response_path=str(s_resp),
                )
            )
        manifest = ShardedTaskManifest(
            stage="stage2_diff",
            episode_id=episode_id,
            total_items=len(task_items),
            shard_threshold=threshold,
            expected_merged_response_path=str(response_path),
            shards=shard_refs,
        )
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        cleanup_stale_task_files(
            tasks_dir,
            ["stage2_diff_request.json", "stage2_diff_shard*_request.json"],
            keep=keep_files,
        )
        if all_auto:
            final_doc = apply_diff(episode_id, cfg)
            return final_doc, None
        return draft_doc, manifest_path

    cleanup_stale_task_files(
        tasks_dir,
        ["stage2_diff_manifest.json", "stage2_diff_shard*_request.json"],
    )
    batch = DiffTaskBatch(
        episode_id=episode_id,
        prompt_file=str(prompt_path),
        expected_response_path=str(response_path),
        items=task_items,
    )
    auto_resp = dispatch_or_prepare_task(
        request_payload=batch,
        request_path=request_path,
        response_path=response_path,
        prompt_path=prompt_path,
        response_model=DiffTaskResponse,
        cfg=cfg,
        backend_override=llm_backend_override,
    )
    if auto_resp is not None:
        final_doc = apply_diff(episode_id, cfg)
        return final_doc, None
    return draft_doc, request_path


def apply_diff(episode_id: str, cfg: PipelineConfig) -> AlignedEpisodeDocument:
    """Validate stage2_diff response (monolithic or sharded) and write work/aligned_lines.json."""
    work_dir = cfg.episode_dir(episode_id) / "work"
    draft_path = work_dir / "aligned_lines_draft.json"
    if not draft_path.exists():
        raise FileNotFoundError(f"Run `fi-pipe prepare-diff --episode {episode_id}` first.")

    draft = AlignedEpisodeDocument.model_validate_json(draft_path.read_text(encoding="utf-8"))
    tasks_dir = work_dir / "tasks"
    manifest_path = tasks_dir / "stage2_diff_manifest.json"
    request_path = tasks_dir / "stage2_diff_request.json"
    response_path = tasks_dir / "stage2_diff_response.json"

    by_id: dict[str, DiffAdjudicationItem] = {}
    if manifest_path.exists():
        manifest = ShardedTaskManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        merged_items: list[DiffAdjudicationItem] = []
        for shard in manifest.shards:
            s_req = DiffTaskBatch.model_validate_json(Path(shard.request_path).read_text(encoding="utf-8"))
            s_resp = load_validated_response(Path(shard.response_path), DiffTaskResponse)
            shard_by_id = {item.line_id: item for item in s_resp.items}
            expected_ids = {item.line_id for item in s_req.items}
            missing = sorted(expected_ids - set(shard_by_id.keys()))
            if missing:
                raise ValueError(
                    f"{Path(shard.response_path).name} is missing {len(missing)} line_id(s): {missing[:5]}"
                )
            for req_item in s_req.items:
                adj = shard_by_id[req_item.line_id]
                by_id[adj.line_id] = adj
                merged_items.append(adj)
        response_path.write_text(
            DiffTaskResponse(episode_id=episode_id, items=merged_items).model_dump_json(indent=2),
            encoding="utf-8",
        )
    elif request_path.exists():
        req = DiffTaskBatch.model_validate_json(request_path.read_text(encoding="utf-8"))
        resp = load_validated_response(response_path, DiffTaskResponse)
        by_id = {item.line_id: item for item in resp.items}
        expected_ids = {item.line_id for item in req.items}
        missing = sorted(expected_ids - set(by_id.keys()))
        if missing:
            raise ValueError(f"stage2_diff_response.json is missing {len(missing)} line_id(s): {missing[:5]}")

    if by_id:
        for line in draft.lines:
            adj = by_id.get(line.line_id)
            if adj is not None:
                line.diff_type = adj.diff_type
                line.adjudicated_verbatim = adj.adjudicated_verbatim.strip()
                line.standard_written = adj.standard_written.strip()
                line.reduction_notes = adj.reduction_notes

    out_path = work_dir / "aligned_lines.json"
    out_path.write_text(draft.model_dump_json(indent=2), encoding="utf-8")
    LedgerDB(cfg.db_path).update_episode_status(episode_id, "diffed")
    return draft
