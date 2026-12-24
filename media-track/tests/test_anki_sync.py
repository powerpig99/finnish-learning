"""Tests for Stage 6 Finnish Anki note building and offline .apkg generation."""

from pathlib import Path

from fi_media.config import PipelineConfig
from fi_media.models import ApprovedCard, ApprovedCardsDocument
from fi_media.stage6_anki import export_chunk_apkg


def test_export_chunk_apkg_creates_valid_package(tmp_path: Path, monkeypatch):
    cfg = PipelineConfig()
    ep_dir = tmp_path / "episodes" / "aikuiset_test"
    curation_dir = ep_dir / "curation"
    media_dir = ep_dir / "output" / "media"
    curation_dir.mkdir(parents=True)
    media_dir.mkdir(parents=True)

    (media_dir / "line1.mp3").write_bytes(b"ID3fakeaudio")
    (media_dir / "card1.webp").write_bytes(b"RIFFfakewebp")

    card = ApprovedCard(
        card_id="aikuiset_test_c01_0001",
        line_id="aikuiset_test_0001",
        chunk_idx=1,
        start=10.0,
        end=13.0,
        sentence_verbatim="Mä haluun skoolata sille.",
        sentence_standard="Minä haluan skoolata sille.",
        target_lemma="skoolata",
        target_pos="VERB",
        sentence_verbatim_html="Mä haluun <b>skoolata</b> sille.",
        sentence_translation="I want to toast to that.",
        target_display="skoolata (v. + ALL)",
        gloss="to toast / raise a glass to",
        phonetic_note="mä haluun → minä haluan",
        source_meta="aikuiset_test · 00:10",
        audio_file="line1.mp3",
        screenshot_file="card1.webp",
        approved=True,
    )
    (curation_dir / "approved_cards_episode.json").write_text(
        ApprovedCardsDocument(episode_id="aikuiset_test", chunk_idx=0, cards=[card]).model_dump_json(),
        encoding="utf-8",
    )

    monkeypatch.setattr(PipelineConfig, "episodes_dir", property(lambda self: tmp_path / "episodes"))
    apkg = export_chunk_apkg("aikuiset_test", 0, cfg)
    assert apkg.exists()
    assert apkg.stat().st_size > 500


def test_log_card_auto_registers_missing_episode_row(tmp_path: Path):
    from fi_media.db import LedgerDB

    ledger = LedgerDB(tmp_path / "known_lemmas.sqlite")
    ledger.log_card(
        card_id="aikuiset_s01e01_c01_0001",
        episode_id="aikuiset_s01e01",
        chunk_idx=1,
        target_lemma="skoolata",
        target_pos="VERB",
        status="synced",
        anki_note_id=123456,
    )
    assert "aikuiset_s01e01_c01_0001" in ledger.get_synced_card_ids("aikuiset_s01e01")
    with ledger.connect() as conn:
        row = conn.execute(
            "SELECT episode_id FROM episodes WHERE episode_id = ?",
            ("aikuiset_s01e01",),
        ).fetchone()
    assert row is not None


def test_ensure_raw_video_link_creates_symlink_for_resumed_runs(tmp_path: Path):
    from fi_media.cli import _ensure_raw_video_link

    ep_dir = tmp_path / "episodes" / "aikuiset_s01e02"
    src_mp4 = tmp_path / "Aikuiset_S01E02_Offline [1-4438405].mp4"
    src_mp4.write_bytes(b"fake-mp4")

    resolved = _ensure_raw_video_link(ep_dir, src_mp4)
    assert resolved == src_mp4.resolve()
    linked = ep_dir / "raw" / src_mp4.name
    assert linked.is_symlink()
    assert linked.resolve() == src_mp4.resolve()
