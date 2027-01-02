"""Stage 3: Full-episode Finnish spaCy lemmatization, wordfreq Zipf lookup, MWE extraction, and multi-mode scoring."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from rich.console import Console

from fi_media.backup import DataSafetyError
from fi_media.config import LearnerMode, PipelineConfig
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
    ApprovedCardsDocument,
    CandidatesDocument,
    CardCandidate,
    ExtractedMwe,
    MweTaskBatch,
    MweTaskItem,
    MweTaskResponse,
    ShardedTaskManifest,
    TaskShardRef,
)
from fi_media.pos_map import (
    TRIVIAL_FI_FUNCTION_WORDS,
    FinnishFrequencyIndex,
    FinnishLemmatizer,
    TokenLemma,
    get_voikko,
)

console = Console()

MULTI_SPEAKER_DASH_RE = re.compile(
    r"(?:^|\s)[-–—]\s*\S+.*(?:^|\s)[-–—]\s*\S+|[.!?…»\"”]\s+[-–—]\s*[A-ZÄÖÅ]"
)
CONTENT_TARGET_POS = {"VERB", "NOUN", "ADJ", "ADV"}

# English-only lyrics/exclamations filter (excludes Finnish homographs like 'on', 'me', 'no', 'se')
ENGLISH_STOPWORDS = {
    "the", "and", "you", "your", "that", "this", "with", "from", "have", "what",
    "when", "where", "which", "would", "could", "should", "must", "can't", "don't",
    "won't", "i'm", "it's", "there", "their", "about", "because", "really", "anyone",
    "wrong", "hard", "feelings", "judge", "asking", "care", "point", "exist", "living",
    "if", "to", "be", "is", "are", "was", "were", "my", "we", "they", "our", "all",
    "can", "will", "make", "not", "for", "but", "it", "of", "own", "just", "know",
    "think", "want", "need", "born", "choose", "rules", "meant", "die", "valid",
    "sorry", "please", "thank", "thanks", "yes", "nope", "yeah", "okay", "fuck", "fucking",
}


def compute_roi_score(
    freq_zipf: float,
    ep_count: int,
    *,
    has_spoken_reduction: bool = False,
    unknown_count: int = 1,
    is_mwe: bool = False,
    is_strict_mode: bool = True,
) -> float:
    """ROI score calibrated for Finnish wordfreq Zipf (0.0-8.0) + recurrence + puhekieli/MWE value."""
    base = max(0.0, freq_zipf) * 0.65
    recurrence = 0.8 * min(max(ep_count - 1, 0), 3)
    spoken_bonus = 0.5 if has_spoken_reduction else 0.0
    i2_penalty = 0.6 if unknown_count >= 2 else 0.0
    mwe_bonus = 0.8 if is_mwe else 0.0
    if is_mwe and not is_strict_mode:
        mwe_bonus = 0.9
    return round(base + recurrence + spoken_bonus + mwe_bonus - i2_penalty, 4)


def _word_count(text: str) -> int:
    words = re.findall(r"[A-Za-zÄÖÅäöåÉéŠšŽž]+(?:-[A-Za-zÄÖÅäöåÉéŠšŽž]+)?", text or "")
    return sum(1 for w in words if len(w) >= 2)


def _is_likely_english_only(text: str) -> bool:
    """Detect predominantly English lines (e.g. English theme songs or pure English replies)."""
    tokens = re.findall(r"[a-zäöå']+", (text or "").lower())
    if not tokens:
        return False
    if any(ch in text.lower() for ch in ("ä", "ö", "å")):
        return False
    en_hits = sum(1 for t in tokens if t in ENGLISH_STOPWORDS)
    return (en_hits >= 2 and (en_hits / len(tokens)) >= 0.28) or (len(tokens) <= 2 and en_hits == len(tokens))


VALID_UTTERANCE_START_RE = re.compile(r'^[«"“\'(\[]?[A-ZÄÖÅ0-9]')
VALID_UTTERANCE_END_RE = re.compile(r'[.!?][»"”\')\] ]*$')


def _line_within_bounds(line: AlignedLine, cfg: PipelineConfig) -> bool:
    wc = _word_count(line.adjudicated_verbatim)
    if wc < cfg.nlp.min_words or wc > cfg.nlp.max_words:
        return False
    dur = round(line.end - line.start, 3)
    if dur < cfg.nlp.min_duration_sec or dur > cfg.nlp.max_duration_sec:
        return False
    return True


def _is_clean_single_speaker(line: AlignedLine) -> bool:
    txt = (line.adjudicated_verbatim or "").strip()
    if not txt:
        return False
    if MULTI_SPEAKER_DASH_RE.search(txt):
        return False
    if txt.endswith(("…", "...", ",", "-", "–")):
        return False
    if _is_likely_english_only(txt):
        return False
    if not VALID_UTTERANCE_START_RE.match(txt):
        return False
    if not VALID_UTTERANCE_END_RE.search(txt):
        return False
    voikko = get_voikko()
    if voikko.available:
        check_txt = (line.standard_written or txt).strip()
        if not any(ch in check_txt.lower() for ch in ("ä", "ö", "å")):
            words = [w for w in re.findall(r"[A-Za-zÄÖÅäöå]+", check_txt) if len(w) >= 2]
            if not any(
                any(a.get("CLASS") != "lyhenne" for a in voikko.analyze(w))
                for w in words
            ):
                return False
    return True


def score_and_select_candidates(
    episode_id: str,
    lines: list[AlignedLine],
    line_tokens: dict[str, list[TokenLemma]],
    known_keys: set[tuple[str, str]],
    known_lemmas_any_pos: set[str],
    freq_index: FinnishFrequencyIndex,
    cfg: PipelineConfig,
    *,
    mwe_items: list[ExtractedMwe] | None = None,
    mode: LearnerMode | None = None,
    chunk_filter: int | None = None,
    existing_line_ids: set[str] | None = None,
    existing_card_ids: set[str] | None = None,
) -> CandidatesDocument:
    """
    Pure scoring & multi-mode Finnish selection engine (unit-testable without spaCy or LLM).
    Computes episode-wide ep_count and deduplicates to at most 1 card per target lemma per episode.
    """
    active_mode: LearnerMode = mode or cfg.nlp.mode
    is_strict = active_mode == "strict_i_plus_1"
    skip_lines = existing_line_ids or set()
    used_cids = set(existing_card_ids or set())

    # Episode-wide lemma recurrence count (on kirjakieli standard_written tokens)
    ep_counts: Counter[tuple[str, str]] = Counter()
    for tokens in line_tokens.values():
        seen_in_line = {(t.lemma, t.pos) for t in tokens}
        for key in seen_in_line:
            ep_counts[key] += 1

    mwe_by_line: dict[str, ExtractedMwe] = {m.line_id: m for m in (mwe_items or [])}
    mwe_ep_counts: Counter[str] = Counter(m.canonical_mwe.strip().lower() for m in (mwe_items or []))

    raw_candidates: list[CardCandidate] = []
    guide_only: list[CardCandidate] = []
    card_seq = 0

    def _next_card_id(cidx: int) -> str:
        nonlocal card_seq
        while True:
            card_seq += 1
            cid = f"{episode_id}_c{cidx:02d}_{card_seq:04d}"
            if cid not in used_cids:
                used_cids.add(cid)
                return cid

    for line in lines:
        if chunk_filter is not None and line.chunk_idx != chunk_filter:
            continue
        if line.line_id in skip_lines:
            continue

        if not _line_within_bounds(line, cfg):
            continue
        if not _is_clean_single_speaker(line):
            continue

        tokens = line_tokens.get(line.line_id, [])
        unknowns: list[tuple[str, str, float]] = []
        seen_u: set[tuple[str, str]] = set()
        for tok in tokens:
            if tok.pos not in CONTENT_TARGET_POS:
                continue
            if tok.lemma in TRIVIAL_FI_FUNCTION_WORDS:
                continue
            key = (tok.lemma, tok.pos)
            if key in known_keys or tok.lemma in known_lemmas_any_pos:
                continue
            if freq_index.is_uninflected_english_loan(tok.lemma):
                continue
            if key in seen_u:
                continue
            seen_u.add(key)
            zipf = freq_index.lookup(tok.lemma, tok.pos)
            unknowns.append((tok.lemma, tok.pos, zipf))

        has_reduction = line.diff_type in ("spoken_reduction", "idiom_swap") or bool(line.reduction_notes)
        mwe = mwe_by_line.get(line.line_id)

        # Case A: Extracted unknown Finnish MWE / idiom / spoken discourse chunk (must be 2+ words)
        if mwe is not None:
            canon_mwe = " ".join(mwe.canonical_mwe.strip().lower().split())
            mwe_key = (canon_mwe, "MWE")
            if len(canon_mwe.split()) >= 2 and mwe_key not in known_keys and canon_mwe not in known_lemmas_any_pos:
                mwe_parts = set(re.findall(r"[a-zäöå]+", f"{canon_mwe} {mwe.expression.lower()}"))
                mwe_covered_lemmas = set(mwe_parts)
                for tok in tokens:
                    surf_parts = set(re.findall(r"[a-zäöå]+", (tok.surface or "").lower()))
                    if tok.lemma in mwe_parts or (surf_parts & mwe_parts):
                        mwe_covered_lemmas.add(tok.lemma)
                non_mwe_unknowns = [u for u in unknowns if u[0] not in mwe_covered_lemmas]
                max_extra = 0 if is_strict else 1
                if len(non_mwe_unknowns) <= max_extra:
                    mwe_count = max(1, mwe_ep_counts[canon_mwe])
                    proxy_zipf = 4.8 if mwe.is_spoken_chunk else 4.3
                    score = compute_roi_score(
                        proxy_zipf,
                        mwe_count,
                        has_spoken_reduction=has_reduction,
                        unknown_count=1 + len(non_mwe_unknowns),
                        is_mwe=True,
                        is_strict_mode=is_strict,
                    )
                    raw_candidates.append(
                        CardCandidate(
                            card_id=_next_card_id(line.chunk_idx),
                            line_id=line.line_id,
                            chunk_idx=line.chunk_idx,
                            start=line.start,
                            end=line.end,
                            speaker=line.speaker,
                            sentence_verbatim=line.adjudicated_verbatim,
                            sentence_standard=line.standard_written,
                            target_lemma=canon_mwe,
                            target_pos="MWE",
                            secondary_unknowns=[u[0] for u in non_mwe_unknowns],
                            unknown_count=1 + len(non_mwe_unknowns),
                            freq_zipf=proxy_zipf,
                            ep_count=mwe_count,
                            roi_score=score,
                            is_mwe=True,
                            has_spoken_reduction=has_reduction,
                            reduction_notes=line.reduction_notes,
                            tier="card_candidate",
                        )
                    )
                    continue

        if not unknowns:
            continue

        unknowns.sort(key=lambda u: (-u[2], u[0]))
        primary_lemma, primary_pos, primary_zipf = unknowns[0]
        ep_c = max(1, ep_counts[(primary_lemma, primary_pos)])

        if is_strict:
            min_z1 = cfg.nlp.strict_i_plus_1.min_zipf
            max_unk = cfg.nlp.strict_i_plus_1.max_unknown_lemmas
            min_z2 = 9.9
            cap = cfg.nlp.strict_i_plus_1.cards_per_chunk_cap
        elif active_mode == "puhekieli_b1_b2":
            min_z1 = cfg.nlp.puhekieli_b1_b2.min_zipf_for_i1
            min_z2 = cfg.nlp.puhekieli_b1_b2.min_zipf_for_i2
            max_unk = cfg.nlp.puhekieli_b1_b2.max_unknown_lemmas
            cap = cfg.nlp.puhekieli_b1_b2.cards_per_chunk_cap
        else:
            min_z1 = cfg.nlp.bridge_a2_b1.min_zipf_for_i1
            min_z2 = cfg.nlp.bridge_a2_b1.min_zipf_for_i2
            max_unk = cfg.nlp.bridge_a2_b1.max_unknown_lemmas
            cap = cfg.nlp.bridge_a2_b1.cards_per_chunk_cap

        if len(unknowns) == 1:
            score = compute_roi_score(
                primary_zipf,
                ep_c,
                has_spoken_reduction=has_reduction,
                unknown_count=1,
                is_mwe=False,
                is_strict_mode=is_strict,
            )
            passes = (primary_zipf >= min_z1) or (ep_c >= 2 and primary_zipf > 0.0)
            cand = CardCandidate(
                card_id=_next_card_id(line.chunk_idx),
                line_id=line.line_id,
                chunk_idx=line.chunk_idx,
                start=line.start,
                end=line.end,
                speaker=line.speaker,
                sentence_verbatim=line.adjudicated_verbatim,
                sentence_standard=line.standard_written,
                target_lemma=primary_lemma,
                target_pos=primary_pos,
                secondary_unknowns=[],
                unknown_count=1,
                freq_zipf=round(primary_zipf, 3),
                ep_count=ep_c,
                roi_score=score,
                is_mwe=False,
                has_spoken_reduction=has_reduction,
                reduction_notes=line.reduction_notes,
                tier="card_candidate" if passes else "guide_only",
            )
            if cand.tier == "card_candidate":
                raw_candidates.append(cand)
            else:
                guide_only.append(cand)
        elif not is_strict and len(unknowns) <= max_unk:
            all_high_roi = all(
                (u_zipf >= min_z2 or (ep_counts[(u_lem, u_pos)] >= 2 and u_zipf > 0.0))
                for u_lem, u_pos, u_zipf in unknowns
            )
            if all_high_roi:
                score = compute_roi_score(
                    primary_zipf,
                    ep_c,
                    has_spoken_reduction=has_reduction,
                    unknown_count=len(unknowns),
                    is_mwe=False,
                    is_strict_mode=False,
                )
                raw_candidates.append(
                    CardCandidate(
                        card_id=_next_card_id(line.chunk_idx),
                        line_id=line.line_id,
                        chunk_idx=line.chunk_idx,
                        start=line.start,
                        end=line.end,
                        speaker=line.speaker,
                        sentence_verbatim=line.adjudicated_verbatim,
                        sentence_standard=line.standard_written,
                        target_lemma=primary_lemma,
                        target_pos=primary_pos,
                        secondary_unknowns=[u[0] for u in unknowns[1:]],
                        unknown_count=len(unknowns),
                        freq_zipf=round(primary_zipf, 3),
                        ep_count=ep_c,
                        roi_score=score,
                        is_mwe=False,
                        has_spoken_reduction=has_reduction,
                        reduction_notes=line.reduction_notes,
                        tier="card_candidate",
                    )
                )

    best_by_target: dict[tuple[str, str], CardCandidate] = {}
    for cand in sorted(raw_candidates, key=lambda c: (-c.roi_score, c.start)):
        key = (cand.target_lemma, cand.target_pos)
        if key not in best_by_target:
            best_by_target[key] = cand

    if is_strict:
        cap = cfg.nlp.strict_i_plus_1.cards_per_chunk_cap
    elif active_mode == "puhekieli_b1_b2":
        cap = cfg.nlp.puhekieli_b1_b2.cards_per_chunk_cap
    else:
        cap = cfg.nlp.bridge_a2_b1.cards_per_chunk_cap

    by_chunk: dict[int, list[CardCandidate]] = {}
    for cand in best_by_target.values():
        by_chunk.setdefault(cand.chunk_idx, []).append(cand)

    final_candidates: list[CardCandidate] = []
    for cidx in sorted(by_chunk.keys()):
        chunk_pool = sorted(by_chunk[cidx], key=lambda c: (-c.roi_score, c.start))
        if cap is not None and cap > 0:
            chunk_pool = chunk_pool[:cap]
        chunk_pool.sort(key=lambda c: c.start)
        final_candidates.extend(chunk_pool)

    seen_go: set[str] = set()
    final_guide_only: list[CardCandidate] = []
    for g in guide_only:
        if g.target_lemma not in seen_go:
            seen_go.add(g.target_lemma)
            final_guide_only.append(g)

    return CandidatesDocument(
        episode_id=episode_id,
        mode=active_mode,
        candidates=final_candidates,
        guide_only=final_guide_only,
    )


def _load_existing_approved_refs(ep_dir: Path) -> tuple[set[str], set[str]]:
    curation_dir = ep_dir / "curation"
    if not curation_dir.exists():
        return set(), set()
    line_ids: set[str] = set()
    card_ids: set[str] = set()
    for p in sorted(curation_dir.glob("approved_cards_*.json")):
        try:
            doc = ApprovedCardsDocument.model_validate_json(p.read_text(encoding="utf-8"))
            for c in doc.cards:
                if c.line_id:
                    line_ids.add(c.line_id)
                if c.card_id:
                    card_ids.add(c.card_id)
        except ValueError as exc:
            raise DataSafetyError(f"Cannot read {p}; fix or restore it before re-filtering: {exc}") from exc
    return line_ids, card_ids


def prepare_filter(
    episode_id: str,
    cfg: PipelineConfig,
    *,
    mode_override: LearnerMode | None = None,
    llm_backend_override: str | None = None,
) -> tuple[Path, Path | None]:
    """Run full-episode Finnish spaCy lemmatization and stage the Stage 3 MWE extraction task."""
    ep_dir = cfg.episode_dir(episode_id)
    work_dir = ep_dir / "work"
    aligned_path = work_dir / "aligned_lines.json"
    if not aligned_path.exists():
        raise FileNotFoundError(
            f"Stage 2 output missing: {aligned_path}. Run `prepare-diff` / `apply-diff` first."
        )

    aligned = AlignedEpisodeDocument.model_validate_json(aligned_path.read_text(encoding="utf-8"))
    mode: LearnerMode = mode_override or cfg.nlp.mode

    db = LedgerDB(cfg.db_path)
    known_keys = db.get_known_set(include_learning=True)
    known_strings = db.get_known_lemma_strings(include_learning=True)
    existing_lines, _existing_cids = _load_existing_approved_refs(ep_dir)

    console.print(f"[cyan]Lemmatizing {len(aligned.lines)} Finnish lines with {cfg.nlp.spacy_model}...[/cyan]")
    lemmatizer = FinnishLemmatizer(cfg.nlp.spacy_model)
    token_lists = lemmatizer.lemmatize_batch([ln.standard_written for ln in aligned.lines])

    analysis_payload: dict[str, list[dict[str, object]]] = {}
    mwe_items: list[MweTaskItem] = []

    for ln, toks in zip(aligned.lines, token_lists):
        analysis_payload[ln.line_id] = [
            {"surface": t.surface, "lemma": t.lemma, "pos": t.pos, "is_stop": t.is_stop}
            for t in toks
        ]
        if not toks or ln.line_id in existing_lines or not _line_within_bounds(ln, cfg) or not _is_clean_single_speaker(ln):
            continue
        unique_toks = {(t.lemma, t.pos) for t in toks if t.pos in CONTENT_TARGET_POS and t.lemma not in TRIVIAL_FI_FUNCTION_WORDS}
        unknown_cnt = sum(
            1 for lem, pos in unique_toks if (lem, pos) not in known_keys and lem not in known_strings
        )
        known_ratio = round(1.0 - (unknown_cnt / max(1, len(unique_toks))), 3)
        # In strict_i_plus_1: inspect 0-unknown lines (hidden idioms!) and 1-unknown lines (idiomatic/phrasal verbs)
        if unknown_cnt == 0:
            mwe_items.append(
                MweTaskItem(
                    line_id=ln.line_id,
                    chunk_idx=ln.chunk_idx,
                    adjudicated_verbatim=ln.adjudicated_verbatim,
                    standard_written=ln.standard_written,
                    unknown_count=0,
                    known_ratio=known_ratio,
                )
            )
        elif unknown_cnt <= (1 if mode == "strict_i_plus_1" else 2):
            mwe_items.append(
                MweTaskItem(
                    line_id=ln.line_id,
                    chunk_idx=ln.chunk_idx,
                    adjudicated_verbatim=ln.adjudicated_verbatim,
                    standard_written=ln.standard_written,
                    unknown_count=unknown_cnt,
                    known_ratio=known_ratio,
                )
            )

    analysis_path = work_dir / "nlp_analysis.json"
    analysis_path.write_text(json.dumps(analysis_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    tasks_dir = work_dir / "tasks"
    request_path = tasks_dir / "stage3_mwe_request.json"
    response_path = tasks_dir / "stage3_mwe_response.json"
    manifest_path = tasks_dir / "stage3_mwe_manifest.json"
    prompt_path = cfg.prompts_dir / "mwe_extractor.md"

    if not mwe_items:
        cleanup_stale_task_files(
            tasks_dir,
            ["stage3_mwe_manifest.json", "stage3_mwe_request.json", "stage3_mwe_shard*_request.json"],
        )
        empty_resp = MweTaskResponse(episode_id=episode_id, items=[])
        tasks_dir.mkdir(parents=True, exist_ok=True)
        response_path.write_text(empty_resp.model_dump_json(indent=2), encoding="utf-8")
        return analysis_path, None

    threshold = cfg.llm.mwe_shard_threshold
    if threshold is not None and threshold > 0 and len(mwe_items) > threshold:
        shards_data = split_balanced(mwe_items, threshold)
        shard_refs: list[TaskShardRef] = []
        keep_files: set[Path] = {manifest_path}
        all_auto = True
        for s_idx, shard_items in enumerate(shards_data, start=1):
            s_req = tasks_dir / f"stage3_mwe_shard{s_idx:02d}_request.json"
            s_resp = tasks_dir / f"stage3_mwe_shard{s_idx:02d}_response.json"
            keep_files.add(s_req)
            batch = MweTaskBatch(
                episode_id=episode_id,
                mode=mode,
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
                response_model=MweTaskResponse,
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
            stage="stage3_mwe",
            episode_id=episode_id,
            total_items=len(mwe_items),
            shard_threshold=threshold,
            expected_merged_response_path=str(response_path),
            shards=shard_refs,
        )
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        cleanup_stale_task_files(
            tasks_dir,
            ["stage3_mwe_request.json", "stage3_mwe_shard*_request.json"],
            keep=keep_files,
        )
        if all_auto:
            return analysis_path, None
        return analysis_path, manifest_path

    cleanup_stale_task_files(
        tasks_dir,
        ["stage3_mwe_manifest.json", "stage3_mwe_shard*_request.json"],
    )
    batch = MweTaskBatch(
        episode_id=episode_id,
        mode=mode,
        prompt_file=str(prompt_path),
        expected_response_path=str(response_path),
        items=mwe_items,
    )
    auto_resp = dispatch_or_prepare_task(
        request_payload=batch,
        request_path=request_path,
        response_path=response_path,
        prompt_path=prompt_path,
        response_model=MweTaskResponse,
        cfg=cfg,
        backend_override=llm_backend_override,
    )
    if auto_resp is not None:
        return analysis_path, None
    return analysis_path, request_path


def apply_filter(
    episode_id: str,
    cfg: PipelineConfig,
    *,
    chunk_idx: int | None = None,
    mode_override: LearnerMode | None = None,
    ignore_existing_cards: bool = False,
) -> CandidatesDocument:
    """Merge validated MWEs, score candidates across the episode, and write work/candidates.json."""
    ep_dir = cfg.episode_dir(episode_id)
    work_dir = ep_dir / "work"
    aligned = AlignedEpisodeDocument.model_validate_json(
        (work_dir / "aligned_lines.json").read_text(encoding="utf-8")
    )
    analysis_raw = json.loads((work_dir / "nlp_analysis.json").read_text(encoding="utf-8"))
    line_tokens = {lid: [TokenLemma(**t) for t in toks] for lid, toks in analysis_raw.items()}

    tasks_dir = work_dir / "tasks"
    manifest_path = tasks_dir / "stage3_mwe_manifest.json"
    response_path = tasks_dir / "stage3_mwe_response.json"
    mwe_items: list[ExtractedMwe] = []
    if manifest_path.exists():
        manifest = ShardedTaskManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        seen_line_ids: set[str] = set()
        for shard in manifest.shards:
            s_req = MweTaskBatch.model_validate_json(Path(shard.request_path).read_text(encoding="utf-8"))
            s_resp = load_validated_response(Path(shard.response_path), MweTaskResponse)
            allowed_ids = {item.line_id for item in s_req.items}
            invalid = sorted({item.line_id for item in s_resp.items} - allowed_ids)
            if invalid:
                raise ValueError(
                    f"{Path(shard.response_path).name} contains unknown line_id(s): {invalid[:5]}"
                )
            for item in s_resp.items:
                if item.line_id not in seen_line_ids:
                    seen_line_ids.add(item.line_id)
                    mwe_items.append(item)
        response_path.write_text(
            MweTaskResponse(episode_id=episode_id, items=mwe_items).model_dump_json(indent=2),
            encoding="utf-8",
        )
    elif response_path.exists():
        mwe_resp = load_validated_response(response_path, MweTaskResponse)
        mwe_items = mwe_resp.items

    db = LedgerDB(cfg.db_path)
    known_keys = db.get_known_set(include_learning=True)
    known_strings = db.get_known_lemma_strings(include_learning=True)
    freq_tsv = cfg.data_dir / "finnish_freq.tsv"
    freq_index = FinnishFrequencyIndex(freq_tsv if freq_tsv.exists() else None, use_wordfreq=True)
    existing_lines, existing_cids = (
        (set(), set()) if ignore_existing_cards else _load_existing_approved_refs(ep_dir)
    )
    if not ignore_existing_cards:
        # Never hand a card_id that already lives in Anki to a different card.
        existing_cids = existing_cids | db.get_synced_card_ids(episode_id)

    doc = score_and_select_candidates(
        episode_id=episode_id,
        lines=aligned.lines,
        line_tokens=line_tokens,
        known_keys=known_keys,
        known_lemmas_any_pos=known_strings,
        freq_index=freq_index,
        cfg=cfg,
        mwe_items=mwe_items,
        mode=mode_override,
        chunk_filter=chunk_idx,
        existing_line_ids=existing_lines,
        existing_card_ids=existing_cids,
    )
    out_path = work_dir / "candidates.json"
    out_path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
    db.update_episode_status(episode_id, "filtered")
    return doc
