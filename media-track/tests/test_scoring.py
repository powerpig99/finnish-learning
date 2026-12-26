"""Tests for Finnish strict_i_plus_1 & puhekieli_b1_b2 scoring and filtering."""

from pathlib import Path

from fi_media.config import PipelineConfig
from fi_media.models import AlignedLine, ExtractedMwe
from fi_media.pos_map import FinnishFrequencyIndex, TokenLemma
from fi_media.stage3_filter import (
    _is_clean_single_speaker,
    _is_likely_english_only,
    _line_within_bounds,
    score_and_select_candidates,
)


def test_english_line_detector():
    assert _is_likely_english_only("If I can't choose to be born and I'm meant to make my own rules.")
    assert not _is_likely_english_only("Mä haluun skoolata sille tänään.")
    assert not _is_likely_english_only("Tää on ihan perfect juttu!")


def test_yle_single_dash_two_speaker_filter():
    def _mk(text: str) -> AlignedLine:
        return AlignedLine(
            line_id="ep_0001",
            seg_id="s1",
            chunk_idx=1,
            start=1.0,
            end=4.0,
            asr_text=text,
            srt_text=text,
            diff_type="clean_match",
            adjudicated_verbatim=text,
            standard_written=text,
        )

    assert not _is_clean_single_speaker(_mk("Yks, kaks ja kolme. Tykkään. -Vihaan."))
    assert not _is_clean_single_speaker(_mk("Oletko varma? -En oikeasti."))
    assert not _is_clean_single_speaker(_mk("-Moi! -Moi vaan!"))
    assert not _is_clean_single_speaker(_mk("Warm it up, la la-la la la."))
    assert not _is_clean_single_speaker(_mk("Pour les hommes, c'est commode."))
    assert _is_clean_single_speaker(_mk("Tää kahvila-asia on nyt ihan hoidettu."))
    assert _is_clean_single_speaker(_mk("Mä haluun skoolata sille tänään."))


def test_stage3_honors_config_bounds_in_strict_mode(tmp_path: Path):
    tsv = tmp_path / "fi_freq.tsv"
    tsv.write_text("lemma\tzipf\nhelvetti\t4.20\n", encoding="utf-8")
    freq = FinnishFrequencyIndex(tsv, use_wordfreq=False)
    cfg = PipelineConfig()  # min_words=2, min_duration_sec=1.0, max_words=16, max_duration_sec=8.0

    ok_2w = AlignedLine(
        line_id="ep_2w",
        seg_id="s1",
        chunk_idx=1,
        start=1.0,
        end=2.1,  # 1.1s >= 1.0s (previously blocked by hardcoded 1.2s & min_words=3)
        asr_text="Mitä helvettiä?",
        srt_text="Mitä helvettiä?",
        diff_type="clean_match",
        adjudicated_verbatim="Mitä helvettiä?",
        standard_written="Mitä helvettiä?",
    )
    too_short = AlignedLine(
        line_id="ep_short",
        seg_id="s2",
        chunk_idx=1,
        start=5.0,
        end=5.7,  # 0.7s < 1.0s
        asr_text="Totta munassa.",
        srt_text="Totta munassa.",
        diff_type="clean_match",
        adjudicated_verbatim="Totta munassa.",
        standard_written="Totta kai.",
    )
    assert _line_within_bounds(ok_2w, cfg)
    assert not _line_within_bounds(too_short, cfg)

    line_tokens = {
        "ep_2w": [TokenLemma("Mitä", "mikä", "PRON"), TokenLemma("helvettiä", "helvetti", "NOUN")],
        "ep_short": [TokenLemma("Totta", "tosi", "ADJ"), TokenLemma("kai", "kai", "ADV")],
    }
    known = {("helvetti", "NOUN"), ("tosi", "ADJ")}
    mwes = [
        ExtractedMwe(line_id="ep_2w", expression="Mitä helvettiä?", canonical_mwe="mitä helvettiä", is_spoken_chunk=True),
        ExtractedMwe(line_id="ep_short", expression="Totta munassa", canonical_mwe="totta munassa", is_spoken_chunk=True),
    ]
    doc = score_and_select_candidates(
        "ep", [ok_2w, too_short], line_tokens, known, {k[0] for k in known}, freq, cfg, mwe_items=mwes, mode="strict_i_plus_1"
    )
    assert [c.target_lemma for c in doc.candidates] == ["mitä helvettiä"]


def test_strict_i_plus_1_vs_puhekieli_mode(tmp_path: Path):
    tsv = tmp_path / "fi_freq.tsv"
    tsv.write_text(
        "lemma\tzipf\n"
        "skoolata\t3.10\n"
        "erojuhla\t2.60\n"
        "hometalo\t3.50\n"
        "harvinainenharvinaisuus\t1.10\n",
        encoding="utf-8",
    )
    freq = FinnishFrequencyIndex(tsv, use_wordfreq=False)
    cfg = PipelineConfig()

    lines = [
        # i+1 (1 unknown: skoolata)
        AlignedLine(
            line_id="ep_0001",
            seg_id="s1",
            chunk_idx=1,
            start=1.0,
            end=4.0,
            asr_text="Mä haluun skoolata sille tänään.",
            srt_text="Mä haluun skoolata sille tänään.",
            diff_type="spoken_reduction",
            adjudicated_verbatim="Mä haluun skoolata sille tänään.",
            standard_written="Minä haluan skoolata sille tänään.",
            reduction_notes=["mä haluun -> minä haluan"],
        ),
        # i+2 (2 unknowns: erojuhla + hometalo) -> excluded in strict_i_plus_1, accepted in puhekieli_b1_b2 if high Zipf
        AlignedLine(
            line_id="ep_0002",
            seg_id="s2",
            chunk_idx=1,
            start=5.0,
            end=8.5,
            asr_text="Pidän erojuhlat hometalossa.",
            srt_text="Pidän erojuhlat hometalossa.",
            diff_type="clean_match",
            adjudicated_verbatim="Pidän erojuhlat hometalossa.",
            standard_written="Pidän erojuhlat hometalossa.",
        ),
        # 0-unknown line with opaque MWE ("ottaa päähän")
        AlignedLine(
            line_id="ep_0003",
            seg_id="s3",
            chunk_idx=1,
            start=10.0,
            end=13.0,
            asr_text="Mua ottaa päähän tää kaikki.",
            srt_text="Mua ottaa päähän tää kaikki.",
            diff_type="spoken_reduction",
            adjudicated_verbatim="Mua ottaa päähän tää kaikki.",
            standard_written="Minua ottaa päähän tämä kaikki.",
            reduction_notes=["mua -> minua", "tää -> tämä"],
        ),
        # Rare single unknown -> goes to guide_only
        AlignedLine(
            line_id="ep_0004",
            seg_id="s4",
            chunk_idx=1,
            start=14.0,
            end=17.0,
            asr_text="Tämä on aivan harvinainenharvinaisuus.",
            srt_text="Tämä on aivan harvinainenharvinaisuus.",
            diff_type="clean_match",
            adjudicated_verbatim="Tämä on aivan harvinainenharvinaisuus.",
            standard_written="Tämä on aivan harvinainenharvinaisuus.",
        ),
    ]

    line_tokens = {
        "ep_0001": [
            TokenLemma("Minä", "minä", "PRON"),
            TokenLemma("haluan", "haluta", "VERB"),
            TokenLemma("skoolata", "skoolata", "VERB"),
            TokenLemma("sille", "se", "PRON"),
            TokenLemma("tänään", "tänään", "ADV"),
        ],
        "ep_0002": [
            TokenLemma("Pidän", "pitää", "VERB"),
            TokenLemma("erojuhlat", "erojuhla", "NOUN"),
            TokenLemma("hometalossa", "hometalo", "NOUN"),
        ],
        "ep_0003": [
            TokenLemma("Minua", "minä", "PRON"),
            TokenLemma("ottaa", "ottaa", "VERB"),
            TokenLemma("päähän", "pää", "NOUN"),
            TokenLemma("tämä", "tämä", "PRON"),
            TokenLemma("kaikki", "kaikki", "PRON"),
        ],
        "ep_0004": [
            TokenLemma("Tämä", "tämä", "PRON"),
            TokenLemma("on", "olla", "AUX"),
            TokenLemma("aivan", "aivan", "ADV"),
            TokenLemma("harvinainenharvinaisuus", "harvinainenharvinaisuus", "NOUN"),
        ],
    }

    known = {("haluta", "VERB"), ("tänään", "ADV"), ("pitää", "VERB"), ("ottaa", "VERB"), ("pää", "NOUN"), ("aivan", "ADV")}
    known_strs = {k[0] for k in known}
    mwes = [ExtractedMwe(line_id="ep_0003", expression="ottaa päähän", canonical_mwe="ottaa päähän", is_spoken_chunk=True)]

    doc = score_and_select_candidates(
        "ep", lines, line_tokens, known, known_strs, freq, cfg, mwe_items=mwes, mode="strict_i_plus_1"
    )
    targets = [c.target_lemma for c in doc.candidates]
    assert "skoolata" in targets
    assert "ottaa päähän" in targets
    assert "hometalo" not in targets  # i+2 rejected in strict_i_plus_1
    assert [g.target_lemma for g in doc.guide_only] == ["harvinainenharvinaisuus"]


def test_uninflected_english_code_switch_skipped_in_stage3():
    from fi_media.pos_map import get_voikko

    if not get_voikko().available:
        return
    freq = FinnishFrequencyIndex(use_wordfreq=True)
    cfg = PipelineConfig()
    lines = [
        AlignedLine(
            line_id="ep_en",
            seg_id="s1",
            chunk_idx=1,
            start=1.0,
            end=3.5,
            asr_text="185 pitkä eli ihan perfect.",
            srt_text="185 pitkä eli ihan perfect.",
            diff_type="clean_match",
            adjudicated_verbatim="185 pitkä eli ihan perfect.",
            standard_written="185 pitkä eli ihan perfect.",
        ),
        AlignedLine(
            line_id="ep_slang",
            seg_id="s2",
            chunk_idx=1,
            start=5.0,
            end=7.5,
            asr_text="Mä haluun deittailla rauhassa.",
            srt_text="Mä haluun deittailla rauhassa.",
            diff_type="spoken_reduction",
            adjudicated_verbatim="Mä haluun deittailla rauhassa.",
            standard_written="Minä haluan deittailla rauhassa.",
        ),
    ]
    line_tokens = {
        "ep_en": [
            TokenLemma("pitkä", "pitkä", "ADJ"),
            TokenLemma("perfect", "perfect", "ADJ"),
        ],
        "ep_slang": [
            TokenLemma("haluan", "haluta", "VERB"),
            TokenLemma("deittailla", "deittailla", "VERB"),
            TokenLemma("rauhassa", "rauha", "NOUN"),
        ],
    }
    known = {("pitkä", "ADJ"), ("haluta", "VERB"), ("rauha", "NOUN")}
    doc = score_and_select_candidates(
        "ep", lines, line_tokens, known, {k[0] for k in known}, freq, cfg, mode="strict_i_plus_1"
    )
    assert [c.target_lemma for c in doc.candidates] == ["deittailla"]


def test_single_word_mwe_rejected_to_prevent_cross_episode_duplicates(tmp_path: Path):
    tsv = tmp_path / "fi_freq.tsv"
    tsv.write_text("lemma\tzipf\nläppä\t4.10\n", encoding="utf-8")
    freq = FinnishFrequencyIndex(tsv, use_wordfreq=False)
    cfg = PipelineConfig()
    line = AlignedLine(
        line_id="ep_mwe1",
        seg_id="s1",
        chunk_idx=1,
        start=1.0,
        end=3.5,
        asr_text="Läpällä, siis se on läppä.",
        srt_text="Läpällä, siis se on läppä.",
        diff_type="clean_match",
        adjudicated_verbatim="Läpällä, siis se on läppä.",
        standard_written="Läpällä, siis se on läppä.",
    )
    line_tokens = {"ep_mwe1": [TokenLemma("Läpällä", "läppä", "NOUN"), TokenLemma("läppä", "läppä", "NOUN")]}
    known = {("läppä", "NOUN")}
    mwes = [ExtractedMwe(line_id="ep_mwe1", expression="läpällä", canonical_mwe="läpällä", is_spoken_chunk=True)]
    doc = score_and_select_candidates(
        "ep", [line], line_tokens, known, {"läppä"}, freq, cfg, mwe_items=mwes, mode="strict_i_plus_1"
    )
    assert doc.candidates == []
