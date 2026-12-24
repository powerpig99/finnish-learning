"""Tests for adaptive movie act chunking and conditional mitosis sharding."""

from fi_media.llm import split_balanced
from fi_media.models import TranscriptSegment
from fi_media.stage1_asr import assign_chunks


def test_assign_chunks_caps_feature_film_acts():
    # 120-minute feature film with dense segments -> scales to <= 6 balanced acts
    segs = [
        TranscriptSegment(seg_id=f"s{i}", start=i * 30.0, end=i * 30.0 + 5.0, text="Hei.")
        for i in range(240)
    ]
    ordered, chunks = assign_chunks(segs, duration_sec=7200.0, chunk_minutes=10, max_acts=6)
    assert len(chunks) == 6
    assert ordered[0].chunk_idx == 1
    assert ordered[-1].chunk_idx == 6


def test_assign_chunks_tv_episode_keeps_10m_acts():
    # 25-minute episode (like Aikuiset) -> 3 acts (~0-10m, 10-20m, 20-25m)
    segs = [
        TranscriptSegment(seg_id=f"s{i}", start=i * 20.0, end=i * 20.0 + 4.0, text="Moi.")
        for i in range(74)
    ]
    _ordered, chunks = assign_chunks(segs, duration_sec=1474.0, chunk_minutes=10, max_acts=6)
    assert len(chunks) == 3


def test_split_balanced():
    shards = split_balanced(list(range(175)), 80)
    assert [len(s) for s in shards] == [59, 58, 58]
