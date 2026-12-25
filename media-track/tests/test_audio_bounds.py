"""Tests for boundary-clamped audio slicing bounds, condensed interval merging, and TTS retry hygiene."""

import asyncio
from pathlib import Path
import sys
import types

from fi_media.config import load_config
from fi_media.models import AlignedLine
from fi_media.stage5_media import (
    _synthesize_edge_tts_jobs,
    compute_clamped_clip_bounds,
    merge_speech_intervals,
)


def _line(lid: str, start: float, end: float) -> AlignedLine:
    return AlignedLine(
        line_id=lid,
        seg_id=lid,
        chunk_idx=1,
        start=start,
        end=end,
        asr_text="Hei.",
        adjudicated_verbatim="Hei.",
        standard_written="Hei.",
    )


def test_clamped_clip_bounds_never_bleed_into_neighbors():
    lines = [_line("l1", 1.0, 2.0), _line("l2", 2.08, 3.0), _line("l3", 4.0, 5.0)]
    s, e = compute_clamped_clip_bounds(1, lines, duration_sec=10.0, pad_before=0.15, pad_after=0.20, min_neighbor_guard=0.03)
    assert s >= 2.03  # Never bleeds into l1
    assert e == 3.2   # Full right pad since l3 is 1.0s away


def test_merge_speech_intervals_merges_close_segments():
    merged = merge_speech_intervals([(1.0, 2.0), (2.2, 3.0), (6.0, 7.0)], duration_sec=10.0, merge_gap_ms=400, pad_ms=150)
    assert len(merged) == 2
    assert merged[0] == (0.85, 3.15)
    assert merged[1] == (5.85, 7.15)


def test_tts_config_defaults_and_no_nested_retries(tmp_path: Path, monkeypatch):
    cfg = load_config()
    assert cfg.media.slow_tts.voice_f == "fi-FI-NooraNeural"
    assert cfg.media.slow_tts.voice_m == "fi-FI-NooraNeural"
    assert (cfg.nlp.min_words, cfg.nlp.max_words) == (2, 16)
    assert (cfg.nlp.min_duration_sec, cfg.nlp.max_duration_sec) == (1.0, 8.0)

    seen_kwargs: list[dict] = []

    class FakeCommunicate:
        def __init__(self, **kwargs):
            seen_kwargs.append(kwargs)

        async def save(self, path: str) -> None:
            Path(path).write_bytes(b"\x00" * 600)

    fake_mod = types.ModuleType("edge_tts")
    fake_mod.Communicate = FakeCommunicate
    monkeypatch.setitem(sys.modules, "edge_tts", fake_mod)

    out_mp3 = tmp_path / "c1_slow.mp3"
    done, fallbacks = asyncio.run(
        _synthesize_edge_tts_jobs(
            [("Mitä helvettiä?", "fi-FI-NooraNeural", "-25%", out_mp3)],
            fallback_voice="fi-FI-NooraNeural",
        )
    )
    assert done == 1
    assert fallbacks == 0
    assert out_mp3.exists() and out_mp3.stat().st_size == 600
    assert seen_kwargs and seen_kwargs[0]["max_retries"] == 0
