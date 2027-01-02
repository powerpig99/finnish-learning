"""Pydantic configuration loader for Finnish media-track."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Union

import yaml
from pydantic import BaseModel, Field


MEDIA_TRACK_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = MEDIA_TRACK_ROOT.parent

LearnerMode = Literal["strict_i_plus_1", "puhekieli_b1_b2", "bridge_a2_b1"]


class MlxLocalAsrConfig(BaseModel):
    hf_repo: str = "mlx-community/whisper-large-v3-turbo"
    diarize_device: str = "mps"


class ColabCliAsrConfig(BaseModel):
    session_name: str = "fi-asr-batch"
    gpu: Literal["T4", "L4", "G4", "A100", "H100"] = "L4"
    compute_type: str = "float16"
    exec_timeout_sec: int = 1800
    cache_models_on_drive: bool = True
    drive_cache_dir: str = "/content/drive/MyDrive/.cache/hf"
    drive_env_path: str = "/content/drive/MyDrive/.secrets/finnish_media.env"


class AsrConfig(BaseModel):
    backend: Literal["mlx_local", "colab_cli"] = "mlx_local"
    model: str = "large-v3-turbo"
    language: str = "fi"
    chunk_minutes: int = 10
    max_acts: int | None = 6
    start_offset_sec: float = 0.0
    auto_fetch_yle_subs: bool = True
    diarize: Union[bool, Literal["auto"]] = False
    mlx_local: MlxLocalAsrConfig = Field(default_factory=MlxLocalAsrConfig)
    colab_cli: ColabCliAsrConfig = Field(default_factory=ColabCliAsrConfig)


class MlxLocalLlmConfig(BaseModel):
    model: str = "mlx-community/Mistral-Small-24B-Instruct-2501-4bit"
    max_tokens: int = 4096
    temperature: float = 0.1


class ColabCliLlmConfig(BaseModel):
    session_name: str = "fi-llm-batch"
    gpu: Literal["T4", "L4", "G4", "A100", "H100"] = "L4"
    exec_timeout_sec: int = 1800
    model: str = "Qwen/Qwen2.5-14B-Instruct"


class LlmConfig(BaseModel):
    backend: Literal["agent_handoff", "mlx_local", "colab_cli"] = "agent_handoff"
    batch_size_diff: int = 30
    batch_size_mwe: int = 40
    diff_shard_threshold: int | None = 150
    mwe_shard_threshold: int | None = 250
    guide_card_shard_threshold: int | None = 80
    mlx_local: MlxLocalLlmConfig = Field(default_factory=MlxLocalLlmConfig)
    colab_cli: ColabCliLlmConfig = Field(default_factory=ColabCliLlmConfig)


class StrictModeConfig(BaseModel):
    max_unknown_lemmas: int = 1
    min_zipf: float = 2.2
    cards_per_chunk_cap: int | None = None


class MultiUnknownModeConfig(BaseModel):
    max_unknown_lemmas: int = 2
    min_zipf_for_i1: float = 2.0
    min_zipf_for_i2: float = 3.2
    cards_per_chunk_cap: int | None = None


class NlpConfig(BaseModel):
    spacy_model: str = "fi_core_news_lg"
    mode: LearnerMode = "strict_i_plus_1"
    seed_top_n_default: int = 3000
    srt_clean_match_threshold: float = 0.92
    srt_drift_sync_threshold_ms: int = 250
    proofread_audio_only: bool = True
    min_words: int = 2
    max_words: int = 16
    min_duration_sec: float = 1.0
    max_duration_sec: float = 8.0
    strict_i_plus_1: StrictModeConfig = Field(default_factory=StrictModeConfig)
    puhekieli_b1_b2: MultiUnknownModeConfig = Field(default_factory=MultiUnknownModeConfig)
    bridge_a2_b1: MultiUnknownModeConfig = Field(
        default_factory=lambda: MultiUnknownModeConfig(
            max_unknown_lemmas=2, min_zipf_for_i1=2.5, min_zipf_for_i2=3.8
        )
    )


class SlowTtsConfig(BaseModel):
    enabled: bool = True
    mode: Literal["spoken_reduction", "all", "off"] = "spoken_reduction"
    voice_f: str = "fi-FI-NooraNeural"
    voice_m: str = "fi-FI-NooraNeural"  # Switch back to "fi-FI-HarriNeural" when upstream WS 1006 drops resolve
    slow_rate: str = "-25%"


class MediaConfig(BaseModel):
    clip_pad_before_sec: float = 0.15
    clip_pad_after_sec: float = 0.20
    min_neighbor_guard_sec: float = 0.03
    fade_ms: int = 25
    audio_bitrate: str = "128k"
    screenshot_width_px: int = 640
    webp_quality: int = 75
    condensed_merge_gap_ms: int = 400
    condensed_pad_ms: int = 150
    slow_tts: SlowTtsConfig = Field(default_factory=SlowTtsConfig)


class ExistingDeckSource(BaseModel):
    query: str
    field: str = "Word"
    source: str = "existing_anki"


class AnkiConfig(BaseModel):
    ankiconnect_url: str = "http://127.0.0.1:8765"
    deck_name: str = "Finnish::MediaImmersion"
    existing_deck_sources: list[ExistingDeckSource] = Field(
        default_factory=lambda: [
            ExistingDeckSource(
                query='deck:"1. Suomi - Tuhat Sanaa"',
                field="Word",
                source="anki_tuhat_sanaa",
            ),
            ExistingDeckSource(
                query='deck:"finnish - 10000 sentences sorted by ease pt1*"',
                field="Sentence",
                source="anki_10000_sentences",
            ),
        ]
    )
    note_type: str = "FinnishMedia_iPlus1"
    note_type_3mode: str = "FinnishMedia_iPlus1_3Mode"
    mature_interval_days: int = 21
    auto_launch_anki: bool = True
    auto_launch_wait_sec: int = 15
    auto_sync_ankiweb: bool = True
    add_notes_batch_size: int = Field(default=50, ge=1)
    add_notes_timeout_sec: float = 120.0
    genanki_model_id: int = 1847293001
    genanki_deck_id: int = 2048919001
    genanki_model_id_3mode: int = 1847293002
    genanki_deck_id_3mode: int = 2048919002


CardMode = Literal["1mode", "3mode"]
SlowTtsMode = Literal["spoken_reduction", "all", "off"]


class EpisodePreset(BaseModel):
    """Default per-episode settings for episode ids starting with `prefix`."""

    prefix: str
    deck: str | None = None
    card_mode: CardMode | None = None
    slow_tts_mode: SlowTtsMode | None = None


def _default_presets() -> list[EpisodePreset]:
    return [
        EpisodePreset(
            prefix="not_a_toe_",
            deck="Finnish::MediaImmersion::Not a ToE",
            card_mode="3mode",
            slow_tts_mode="all",
        )
    ]


class BackupConfig(BaseModel):
    dir: str | None = None          # None -> data/backups; FI_PIPE_BACKUP_DIR overrides
    keep: int = Field(default=10, ge=1)
    auto_snapshot: bool = True
    auto_keep: int = Field(default=5, ge=1)


class ServeConfig(BaseModel):
    extra_static_dirs: list[str] = Field(default_factory=list)


class PipelineConfig(BaseModel):
    asr: AsrConfig = Field(default_factory=AsrConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)
    nlp: NlpConfig = Field(default_factory=NlpConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    anki: AnkiConfig = Field(default_factory=AnkiConfig)
    backup: BackupConfig = Field(default_factory=BackupConfig)
    serve: ServeConfig = Field(default_factory=ServeConfig)
    episode_presets: list[EpisodePreset] = Field(default_factory=_default_presets)

    @property
    def root_dir(self) -> Path:
        return MEDIA_TRACK_ROOT

    @property
    def repo_root(self) -> Path:
        return REPO_ROOT

    @property
    def data_dir(self) -> Path:
        return MEDIA_TRACK_ROOT / "data"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "known_lemmas.sqlite"

    @property
    def episodes_dir(self) -> Path:
        return MEDIA_TRACK_ROOT / "episodes"

    @property
    def prompts_dir(self) -> Path:
        return MEDIA_TRACK_ROOT / "prompts"

    @property
    def templates_dir(self) -> Path:
        return MEDIA_TRACK_ROOT / "templates"

    @property
    def workers_dir(self) -> Path:
        return MEDIA_TRACK_ROOT / "workers"

    def episode_dir(self, episode_id: str) -> Path:
        return self.episodes_dir / episode_id


def load_config(path: Path | None = None) -> PipelineConfig:
    cfg_path = path or (MEDIA_TRACK_ROOT / "config.yaml")
    if not cfg_path.exists():
        return PipelineConfig()
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    return PipelineConfig.model_validate(raw)
