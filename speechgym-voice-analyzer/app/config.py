from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class MetricThreshold:
    optimal_threshold: float
    higher_is_better: bool
    bands: dict[str, float]


@dataclass(frozen=True)
class Settings:
    model_name: str
    sample_rate: int
    min_segment_sec: float
    max_segment_sec: float
    device: str
    timeout_sec: int
    thresholds_path: Path
    enable_wavlm: bool
    torch_num_threads: int
    torch_interop_threads: int
    max_concurrent_analyses: int


def load_settings() -> Settings:
    return Settings(
        model_name=os.getenv("VOICE_ANALYZER_MODEL_NAME", "WavLM"),
        sample_rate=int(os.getenv("VOICE_ANALYZER_SAMPLE_RATE", "16000")),
        min_segment_sec=float(os.getenv("VOICE_ANALYZER_MIN_SEGMENT_SEC", "0.8")),
        max_segment_sec=float(os.getenv("VOICE_ANALYZER_MAX_SEGMENT_SEC", "20")),
        device=os.getenv("VOICE_ANALYZER_DEVICE", "cpu"),
        timeout_sec=int(os.getenv("VOICE_ANALYZER_TIMEOUT_SEC", "180")),
        thresholds_path=Path(os.getenv("VOICE_ANALYZER_THRESHOLDS_PATH", "voice_thresholds.yml")),
        enable_wavlm=os.getenv("VOICE_ANALYZER_ENABLE_WAVLM", "true").lower() == "true",
        torch_num_threads=int(os.getenv("VOICE_ANALYZER_TORCH_NUM_THREADS", "1")),
        torch_interop_threads=int(os.getenv("VOICE_ANALYZER_TORCH_INTEROP_THREADS", "1")),
        max_concurrent_analyses=int(os.getenv("VOICE_ANALYZER_MAX_CONCURRENT_ANALYSES", "1")),
    )


def load_thresholds(path: Path) -> dict[str, MetricThreshold]:
    with path.open("r", encoding="utf-8") as file:
        raw: dict[str, Any] = yaml.safe_load(file) or {}
    metrics = raw.get("metrics") or {}
    result: dict[str, MetricThreshold] = {}
    for metric_id, payload in metrics.items():
        if not isinstance(payload, dict):
            continue
        result[str(metric_id)] = MetricThreshold(
            optimal_threshold=float(payload.get("optimal_threshold", 0.0)),
            higher_is_better=bool(payload.get("higher_is_better", True)),
            bands={str(key): float(value) for key, value in (payload.get("bands") or {}).items()},
        )
    return result



