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


def test_has_video_stream_distinguishes_audio_only_and_album_art() -> None:
    from fi_media.stage1_asr import has_video_stream

    assert has_video_stream({"streams": [{"codec_type": "audio"}]}) is False
    assert (
        has_video_stream({"streams": [{"codec_type": "video", "disposition": {"attached_pic": 1}}]})
        is False
    )
    assert (
        has_video_stream({"streams": [{"codec_type": "video", "disposition": {"attached_pic": 0}}]})
        is True
    )


def test_audio_only_m4a_stage5_skips_screenshots(tmp_path: Path, monkeypatch) -> None:
    import subprocess

    from fi_media.models import (
        AlignedEpisodeDocument,
        AlignedLine,
        TranscriptSegment,
        WhisperXDocument,
    )
    from fi_media.stage5_media import _find_source_video, build_chunk_media
    from fi_media.stage5_reader import build_scene_reader

    cfg = PipelineConfig()
    cfg.media.slow_tts.enabled = False
    monkeypatch.setattr(PipelineConfig, "data_dir", property(lambda self: tmp_path / "data"))
    monkeypatch.setattr(PipelineConfig, "episodes_dir", property(lambda self: tmp_path / "episodes"))

    ep_id = "podcast_audio_only_test"
    ep_dir = cfg.episode_dir(ep_id)
    (ep_dir / "raw").mkdir(parents=True)
    (ep_dir / "work").mkdir(parents=True)
    (ep_dir / "curation").mkdir(parents=True)

    m4a_path = ep_dir / "raw" / "sample.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:a", "aac", str(m4a_path),
        ],
        check=True,
    )
    assert _find_source_video(ep_dir) == m4a_path

    wx = WhisperXDocument(
        episode_id=ep_id,
        backend="mlx_local",
        model="mlx-community/whisper-large-v3-turbo",
        duration_sec=6.0,
        segments=[TranscriptSegment(seg_id="s1", chunk_idx=1, start=0.5, end=3.5, text="Fysiikka on mielen tapa koskettaa itseään.")],
    )
    (ep_dir / "work" / "whisperx.json").write_text(wx.model_dump_json(), encoding="utf-8")
    aligned = AlignedEpisodeDocument(
        episode_id=ep_id,
        lines=[
            AlignedLine(
                line_id="l1",
                seg_id="s1",
                chunk_idx=1,
                start=0.5,
                end=3.5,
                asr_text="Fysiikka on mielen tapa koskettaa itseään.",
                adjudicated_verbatim="Fysiikka on mielen tapa koskettaa itseään.",
                standard_written="Fysiikka on mielen tapa koskettaa itseään.",
            )
        ],
    )
    (ep_dir / "work" / "aligned_lines.json").write_text(aligned.model_dump_json(), encoding="utf-8")
    approved = ApprovedCardsDocument(
        episode_id=ep_id,
        chunk_idx=0,
        cards=[
            ApprovedCard(
                card_id="pod_001",
                line_id="l1",
                chunk_idx=1,
                start=0.5,
                end=3.5,
                sentence_verbatim="Fysiikka on mielen tapa koskettaa itseään.",
                sentence_standard="Fysiikka on mielen tapa koskettaa itseään.",
                sentence_verbatim_html="Fysiikka on mielen tapa <b>koskettaa</b> itseään.",
                sentence_translation="Physics is the mind's way of touching itself.",
                target_lemma="koskettaa",
                target_pos="VERB",
                target_display="koskettaa (v.)",
                gloss="to touch",
                source_meta="podcast · 00:00",
                approved=True,
            )
        ],
    )
    (ep_dir / "curation" / "approved_cards_episode.json").write_text(
        approved.model_dump_json(), encoding="utf-8"
    )

    out_doc, line_map, condensed = build_chunk_media(ep_id, 0, cfg, build_condensed=True)
    assert out_doc.cards[0].screenshot_file == ""
    assert (ep_dir / "output" / "media" / out_doc.cards[0].audio_file).exists()
    assert condensed is not None and condensed.exists()
    scene_html, _idx = build_scene_reader(ep_id, 0, cfg, line_audio_map=line_map)
    html_body = scene_html.read_text(encoding="utf-8")
    assert "Listen to the full podcast" in html_body
    assert 'class="card-thumb"' not in html_body


def test_3mode_anki_templates_validation_and_export(tmp_path: Path, monkeypatch) -> None:
    import re
    import zipfile
    from unittest.mock import patch

    from fi_media.stage6_anki import (
        ANKI_3MODE_TEMPLATES,
        NOTE_FIELDS_3MODE,
        export_chunk_ankiconnect,
        normalize_typing_text,
        validate_3mode_cards,
    )

    # Check template invariants: exact 1/1 {{type:SentencePlain}} on typing Fronts only, no top-level let/const
    assert len(ANKI_3MODE_TEMPLATES) == 3
    assert "{{type:" not in ANKI_3MODE_TEMPLATES[0]["Front"]
    assert "{{type:" not in ANKI_3MODE_TEMPLATES[0]["Back"]
    for tpl in ANKI_3MODE_TEMPLATES[1:]:
        assert tpl["Front"].count("{{type:SentencePlain}}") == 1
        assert 'id="fiAccentBar"' in tpl["Front"]
        assert "{{type:" not in tpl["Back"]
        assert "{{FrontSide}}" in tpl["Back"]
        for side in (tpl["Front"], tpl["Back"]):
            for script_body in re.findall(r"<script[^>]*>(.*?)</script>", side, flags=re.DOTALL):
                assert "(function()" in script_body
                assert not re.search(r"\b(?:let|const)\b", script_body)

    assert (
        normalize_typing_text("Mieli\u202f– se on «\u00a0palaava vastus\u00a0»…")
        == "Mieli — se on « palaava vastus »..."
    )

    cfg = PipelineConfig()
    monkeypatch.setattr(PipelineConfig, "data_dir", property(lambda self: tmp_path / "data"))
    monkeypatch.setattr(PipelineConfig, "episodes_dir", property(lambda self: tmp_path / "episodes"))

    ep_id = "ep_3mode_test"
    ep_dir = cfg.episode_dir(ep_id)
    (ep_dir / "curation").mkdir(parents=True)
    (ep_dir / "output" / "media").mkdir(parents=True)
    (ep_dir / "output" / "media" / "c1.mp3").write_bytes(b"ID3fake")
    (ep_dir / "output" / "media" / "c1_slow.mp3").write_bytes(b"ID3slow")

    card = ApprovedCard(
        card_id="ep_3mode_0001",
        line_id="l1",
        chunk_idx=1,
        start=1.0,
        end=3.0,
        sentence_verbatim="Fysiikka on mielen tapa koskettaa itseään — se jää jälkeen.",
        sentence_standard="Fysiikka on mielen tapa koskettaa itseään — se jää jälkeen.",
        sentence_verbatim_html="Fysiikka on mielen tapa <b>koskettaa</b> itseään — se jää jälkeen.",
        sentence_translation="Physics is the mind's way of touching itself — it remains behind.",
        target_lemma="koskettaa",
        target_pos="VERB",
        target_display="koskettaa (v.)",
        gloss="to touch",
        source_meta="not_a_toe · 00:01",
        audio_file="c1.mp3",
        slow_audio_file="c1_slow.mp3",
        approved=True,
    )
    validate_3mode_cards([card])

    doc = ApprovedCardsDocument(episode_id=ep_id, chunk_idx=0, cards=[card])
    (ep_dir / "curation" / "approved_cards_episode.json").write_text(
        doc.model_dump_json(indent=2), encoding="utf-8"
    )

    stored_notes: list[dict] = []
    created_models: dict[str, dict] = {}
    sync_calls = 0

    def fake_invoke(self, action: str, **params):
        nonlocal sync_calls
        if action == "version":
            return 6
        if action == "sync":
            sync_calls += 1
            return None
        if action == "createDeck":
            return True
        if action == "modelNames":
            return list(created_models.keys())
        if action == "createModel":
            created_models[params["modelName"]] = params
            return True
        if action == "modelFieldNames":
            return list(created_models[params["modelName"]]["inOrderFields"])
        if action == "modelTemplates":
            return {
                t["Name"]: {"Front": t["Front"], "Back": t["Back"]}
                for t in created_models[params["modelName"]]["cardTemplates"]
            }
        if action == "modelStyling":
            return {"css": created_models[params["modelName"]]["css"]}
        if action == "findNotes":
            return list(range(1, len(stored_notes) + 1))
        if action == "findCards":
            return list(range(1, len(stored_notes) * 3 + 1))
        if action == "notesInfo":
            return [
                {
                    "noteId": i + 1,
                    "fields": {k: {"value": v} for k, v in n["fields"].items()},
                }
                for i, n in enumerate(stored_notes)
            ]
        if action == "storeMediaFile":
            return params["filename"]
        if action == "addNotes":
            ids = []
            for n in params["notes"]:
                stored_notes.append(n)
                ids.append(len(stored_notes))
            return ids
        raise AssertionError(f"Unexpected AnkiConnect action: {action}")

    deck_target = "Finnish::MediaImmersion::Not a ToE"
    with patch("fi_media.stage6_anki.AnkiConnectClient.invoke", new=fake_invoke):
        res1 = export_chunk_ankiconnect(ep_id, 0, cfg, deck_name=deck_target, card_mode="3mode")
        res2 = export_chunk_ankiconnect(ep_id, 0, cfg, deck_name=deck_target, card_mode="3mode")

    assert res1 == {"added": 1, "updated": 0, "skipped": 0, "ankiweb_synced": 1}
    assert res2 == {"added": 0, "updated": 0, "skipped": 1, "ankiweb_synced": 0}
    assert sync_calls == 1
    assert cfg.anki.note_type_3mode in created_models
    assert created_models[cfg.anki.note_type_3mode]["inOrderFields"] == NOTE_FIELDS_3MODE
    assert stored_notes[0]["deckName"] == deck_target
    assert (
        stored_notes[0]["fields"]["SentencePlain"]
        == "Fysiikka on mielen tapa koskettaa itseään — se jää jälkeen."
    )

    apkg = export_chunk_apkg(ep_id, 0, cfg, deck_name=deck_target, card_mode="3mode")
    assert apkg.exists() and apkg.stat().st_size > 1000
    with zipfile.ZipFile(apkg) as zf:
        assert "media" in set(zf.namelist())
