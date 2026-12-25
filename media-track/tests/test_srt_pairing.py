"""Tests for Yle WebVTT parsing, puhekieli detection, and ASR-to-subtitle pairing."""

from pathlib import Path

from fi_media.models import TranscriptSegment
from fi_media.stage2_diff import (
    has_finnish_puhekieli_features,
    load_clean_subtitles,
    pair_segments_with_cues,
    strip_sdh,
)


def test_strip_sdh_handles_yle_continuation_dash_and_inline_speakers():
    text, multi = strip_sdh("Mä haluun skoolata sille, -")
    assert text == "Mä haluun skoolata sille,"
    assert not multi

    text2, multi2 = strip_sdh("Kauan ootte tapaillu?\n-Pari viikkoo. -Melkeen kolme.")
    assert multi2
    assert "Pari viikkoo." in text2
    assert "Melkeen kolme." in text2


def test_has_finnish_puhekieli_features():
    assert has_finnish_puhekieli_features("Mä haluun skoolata sille.")
    assert has_finnish_puhekieli_features("Anteeks, että me puhutaan tällasii.")
    assert has_finnish_puhekieli_features("Kauan ootte tapaillu?")
    assert has_finnish_puhekieli_features("Pari viikkoo.")
    # Regressions from S01E01/S01E02: standalone participles, clitics, productive puhekieli
    assert has_finnish_puhekieli_features("Se kutsui ite ittensä.")
    assert has_finnish_puhekieli_features("Oisko parempi ilman rintsikoita?")
    assert has_finnish_puhekieli_features("Yes, nähään. Moi.")
    assert has_finnish_puhekieli_features("Ilmaseks sait kuitenkin vahingossa.")
    assert has_finnish_puhekieli_features("Hyi saatana. Anna mullekin.")
    assert has_finnish_puhekieli_features("Se oli tullu ajoissa.")
    assert has_finnish_puhekieli_features("Iskä! Tota varten on jooga.")
    # Standard kirjakieli and non-Finnish lyrics should not trigger false puhekieli alerts
    assert not has_finnish_puhekieli_features("Kaikki yrittää olla hyviä ihmisiä.")
    assert not has_finnish_puhekieli_features("Oona perustaa uuden kahvilan.")
    assert not has_finnish_puhekieli_features("Warm it up, la la-la la la.")
    assert not has_finnish_puhekieli_features("Pour les hommes,")


def test_load_yle_vtt_and_pair_routes_puhekieli_even_on_exact_match(tmp_path: Path):
    vtt = tmp_path / "yle.fi.vtt"
    vtt.write_text(
        "WEBVTT\n"
        "X-TIMESTAMP-MAP=LOCAL:00:00:00.000,MPEGTS:180000\n\n"
        "1\n"
        "00:00:01.000 --> 00:00:04.000\n"
        "Anteeks, että me puhutaan tällasii.\n\n"
        "2\n"
        "00:00:05.000 --> 00:00:08.000\n"
        "Oona perustaa uuden kahvilan.\n",
        encoding="utf-8",
    )
    cues = load_clean_subtitles(vtt)
    assert len(cues) == 2

    segs = [
        TranscriptSegment(seg_id="s1", chunk_idx=1, start=1.0, end=4.0, text="Anteeks, että me puhutaan tällasii."),
        TranscriptSegment(seg_id="s2", chunk_idx=1, start=5.0, end=8.0, text="Oona perustaa uuden kahvilan."),
    ]
    lines, tasks = pair_segments_with_cues("ep01", segs, cues)
    assert len(lines) == 2
    # Line 1 is exact ASR==SRT match, yet contains puhekieli -> MUST enter Stage 2 task!
    assert lines[0].diff_type == "spoken_reduction"
    assert [t.line_id for t in tasks] == [lines[0].line_id]
    # Line 2 is clean kirjakieli -> bypasses Stage 2 cleanly
    assert lines[1].diff_type == "clean_match"
