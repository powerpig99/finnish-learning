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


def test_ledger_wal_and_curation_records_learning_lemmas(tmp_path: Path, monkeypatch):
    import yaml

    from fi_media.db import LedgerDB
    from fi_media.stage4_guide import run_curation

    cfg = PipelineConfig()
    monkeypatch.setattr(PipelineConfig, "episodes_dir", property(lambda self: tmp_path / "episodes"))
    monkeypatch.setattr(PipelineConfig, "data_dir", property(lambda self: tmp_path / "data"))

    ep_dir = tmp_path / "episodes" / "aikuiset_test"
    (ep_dir / "work").mkdir(parents=True)
    (ep_dir / "curation").mkdir(parents=True)

    card = ApprovedCard(
        card_id="aikuiset_test_c01_0001",
        line_id="aikuiset_test_0001",
        chunk_idx=1,
        start=1.0,
        end=3.5,
        sentence_verbatim="Mä haluun skoolata sille.",
        sentence_standard="Minä haluan skoolata sille.",
        target_lemma="skoolata",
        target_pos="VERB",
        sentence_verbatim_html="Mä haluun <b>skoolata</b> sille.",
        sentence_translation="I want to toast to that.",
        target_display="skoolata (v. + ALL)",
        gloss="to toast",
        phonetic_note="",
        source_meta="aikuiset_test · 00:01",
        approved=False,
    )
    (ep_dir / "work" / "enriched_episode.json").write_text(
        ApprovedCardsDocument(episode_id="aikuiset_test", chunk_idx=0, cards=[card]).model_dump_json(),
        encoding="utf-8",
    )
    (ep_dir / "curation" / "review_queue_episode.yaml").write_text(
        yaml.safe_dump(
            {
                "episode_id": "aikuiset_test",
                "chunk_idx": 0,
                "cards": [{"card_id": card.card_id, "decision": "approve"}],
            }
        ),
        encoding="utf-8",
    )

    run_curation("aikuiset_test", 0, cfg, from_yaml=True)
    db = LedgerDB(cfg.db_path)
    with db.connect() as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    assert str(mode).lower() == "wal"
    assert ("skoolata", "VERB") in db.get_known_set(include_learning=True)
    assert ("skoolata", "VERB") not in db.get_known_set(include_learning=False)

    # Re-curating the same episode with decision: skip must clean up the un-synced curated_approved lemma
    (ep_dir / "curation" / "review_queue_episode.yaml").write_text(
        yaml.safe_dump(
            {
                "episode_id": "aikuiset_test",
                "chunk_idx": 0,
                "cards": [{"card_id": card.card_id, "decision": "skip"}],
            }
        ),
        encoding="utf-8",
    )
    run_curation("aikuiset_test", 0, cfg, from_yaml=True)
    assert ("skoolata", "VERB") not in db.get_known_set(include_learning=True)
