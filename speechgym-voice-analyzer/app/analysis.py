from __future__ import annotations

import json
import math
import subprocess
import time
import wave
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import torch
import torchaudio

from app.config import MetricThreshold, Settings, load_thresholds
from app.schemas import (
    AnalysisResponse,
    AudioInfo,
    Diagnostics,
    Metric,
    MetricAggregate,
    MetricPoint,
    SegmentResult,
    Summary,
)
from app.errors import VoiceAnalyzerError
from app.model_cache import download_checkpoint


METRIC_TITLES = {
    "confidence": "Уверенность голоса",
    "clarity": "Акустическая четкость",
    "energy": "Энергетика подачи",
    "stability": "Стабильность голоса",
    "pace": "Темп речи",
    "pauses": "Паузы между фрагментами",
}

METRIC_UNITS = {
    "confidence": "score",
    "clarity": "score",
    "energy": "score",
    "stability": "score",
    "pace": "wpm",
    "pauses": "sec",
}


@dataclass(frozen=True)
class WhisperSegment:
    segment_id: int
    start_sec: float
    end_sec: float
    text: str


class WavLmProbe:
    def __init__(self, device: str, enabled: bool, timeout_sec: float = 90):
        self.device = torch.device(device)
        self.enabled = enabled
        self._model = None
        self._load_error: str | None = None
        self.timeout_sec = timeout_sec

    @property
    def status(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "loaded": self._model is not None, "load_error": self._load_error}

    def embedding_norm(self, waveform: torch.Tensor) -> float | None:
        model = self._load()
        if model is None:
            if self.enabled and self._load_error is not None:
                raise VoiceAnalyzerError("MODEL_LOAD_FAILED", self._load_error)
            return None
        with torch.inference_mode():
            features, _ = model.extract_features(waveform.to(self.device))
            if not features:
                return None
            value = features[-1].float().norm(dim=-1).mean().item()
        return float(max(0.0, min(1.0, math.tanh(value / 80.0))))

    def _load(self):
        if not self.enabled:
            return None
        if self._model is not None:
            return self._model
        self._load_error = None
        try:
            checkpoint = Path(torch.hub.get_dir()) / 'checkpoints' / 'wavlm_base.pth'
            download_checkpoint('https://download.pytorch.org/torchaudio/models/wavlm_base.pth',
                                checkpoint, min(90, self.timeout_sec))
            model = torchaudio.pipelines.WAVLM_BASE.get_model(dl_kwargs={"model_dir": str(checkpoint.parent)}).to(self.device)
            model.eval()
            self._model = model
            return self._model
        except Exception as exception:
            self._load_error = str(exception)
            return None


class VoiceAnalyzer:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.thresholds = load_thresholds(settings.thresholds_path)
        self.wavlm = WavLmProbe(settings.device, settings.enable_wavlm, settings.timeout_sec)

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "model": self.settings.model_name,
            "sample_rate": self.settings.sample_rate,
            "wavlm": self.wavlm.status,
        }

    def analyze(self, session_id: str, audio_path: Path, whisper_json_bytes: bytes) -> AnalysisResponse:
        started_at = time.perf_counter()
        whisper_json = self._load_whisper_json(whisper_json_bytes)
        whisper_segments = self._parse_segments(whisper_json)
        if not whisper_segments:
            raise VoiceAnalyzerError("INVALID_WHISPER_JSON", "segments is missing or empty")

        waveform, original_sample_rate = self._load_audio(audio_path)

        original_channels = int(waveform.shape[0])
        waveform = self._to_model_audio(waveform, original_sample_rate)
        audio_duration_sec = round(waveform.shape[-1] / self.settings.sample_rate, 3)
        if audio_duration_sec <= 0:
            raise VoiceAnalyzerError("INVALID_AUDIO", "Audio is empty")

        segments: list[SegmentResult] = []
        series_by_metric: dict[str, list[MetricPoint]] = defaultdict(list)
        previous_used_end: float | None = None

        for source_segment in whisper_segments:
            if time.perf_counter() - started_at >= self.settings.timeout_sec:
                raise VoiceAnalyzerError("ANALYSIS_TIMEOUT", "Voice analysis deadline exceeded.")
            segment_result = self._analyze_segment(source_segment, waveform, audio_duration_sec)
            segments.append(segment_result)
            if not segment_result.used:
                continue

            for metric_id, value in segment_result.scores.items():
                thresholds = self.thresholds.get(metric_id)
                if thresholds is None:
                    continue
                series_by_metric[metric_id].append(MetricPoint(
                    time_sec=round(segment_result.start_sec, 3),
                    start_sec=segment_result.start_sec,
                    end_sec=segment_result.end_sec,
                    value=round(float(value), 3),
                    band=self._band(metric_id, float(value)),
                    segment_id=segment_result.segment_id,
                ))

            if previous_used_end is not None and "pauses" in self.thresholds:
                pause_value = max(0.0, segment_result.start_sec - previous_used_end)
                series_by_metric["pauses"].append(MetricPoint(
                    time_sec=round(previous_used_end, 3),
                    start_sec=round(previous_used_end, 3),
                    end_sec=segment_result.start_sec,
                    value=round(pause_value, 3),
                    band=self._band("pauses", pause_value),
                    segment_id=segment_result.segment_id,
                ))
            previous_used_end = segment_result.end_sec

        if not any(segment.used for segment in segments):
            raise VoiceAnalyzerError("NO_VALID_SEGMENTS", "No Whisper segments are suitable for voice analysis")

        if time.perf_counter() - started_at >= self.settings.timeout_sec:
            raise VoiceAnalyzerError("ANALYSIS_TIMEOUT", "Voice analysis deadline exceeded.")
        metrics = self._build_metrics(series_by_metric)
        summary = self._build_summary(metrics)
        processing_time_ms = int((time.perf_counter() - started_at) * 1000)

        return AnalysisResponse(
            session_id=session_id,
            audio=AudioInfo(
                duration_sec=audio_duration_sec,
                sample_rate=self.settings.sample_rate,
                channels=original_channels,
            ),
            summary=summary,
            metrics=metrics,
            segments=segments,
            diagnostics=Diagnostics(
                segments_total=len(segments),
                segments_used=sum(1 for item in segments if item.used),
                segments_skipped=sum(1 for item in segments if not item.used),
                model=self.settings.model_name,
                processing_time_ms=processing_time_ms,
            ),
        )

    def _load_whisper_json(self, whisper_json_bytes: bytes) -> dict[str, Any]:
        try:
            payload = json.loads(whisper_json_bytes.decode("utf-8"))
        except VoiceAnalyzerError:
            raise
        except Exception as exception:
            raise VoiceAnalyzerError("INVALID_WHISPER_JSON", f"Unable to parse Whisper JSON: {exception}") from exception
        if not isinstance(payload, dict):
            raise VoiceAnalyzerError("INVALID_WHISPER_JSON", "Whisper JSON must be an object")
        return payload

    def _load_audio(self, path: Path) -> tuple[torch.Tensor, int]:
        errors: list[str] = []
        try:
            waveform, sample_rate = torchaudio.load(str(path))
            return self._validate_audio(waveform.float(), int(sample_rate))
        except Exception as exception:
            errors.append(f"torchaudio: {exception}")

        for loader in (self._load_audio_with_ffmpeg, self._load_wav_with_stdlib):
            try:
                return loader(path)
            except Exception as exception:
                errors.append(f"{loader.__name__}: {exception}")

        raise VoiceAnalyzerError("INVALID_AUDIO", f"Unable to load audio: {'; '.join(errors)}")

    def _validate_audio(self, waveform: torch.Tensor, sample_rate: int) -> tuple[torch.Tensor, int]:
        if waveform.numel() == 0 or sample_rate <= 0:
            raise VoiceAnalyzerError("INVALID_AUDIO", "Audio is empty")
        return waveform.float(), int(sample_rate)

    def _load_audio_with_ffmpeg(self, path: Path) -> tuple[torch.Tensor, int]:
        command = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-ac",
            "1",
            "-ar",
            str(self.settings.sample_rate),
            "-f",
            "s16le",
            "pipe:1",
        ]
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=max(1, self.settings.timeout_sec),
        )
        if completed.returncode != 0:
            message = completed.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(message or f"ffmpeg exited with code {completed.returncode}")
        raw = completed.stdout
        if len(raw) < 2:
            raise RuntimeError("ffmpeg returned no audio samples")
        if len(raw) % 2:
            raw = raw[:-1]
        waveform = torch.frombuffer(bytearray(raw), dtype=torch.int16).float().unsqueeze(0) / 32768.0
        return self._validate_audio(waveform, self.settings.sample_rate)

    def _load_wav_with_stdlib(self, path: Path) -> tuple[torch.Tensor, int]:
        if path.suffix.lower() not in {".wav", ".wave"}:
            raise RuntimeError("not a WAV file")
        with wave.open(str(path), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            sample_rate = wav_file.getframerate()
            frames = wav_file.readframes(wav_file.getnframes())
        if channels <= 0 or not frames:
            raise RuntimeError("WAV contains no audio samples")
        samples = self._decode_pcm(frames, sample_width)
        frame_count = samples.numel() // channels
        waveform = samples[:frame_count * channels].reshape(frame_count, channels).transpose(0, 1).contiguous()
        return self._validate_audio(waveform, sample_rate)

    def _decode_pcm(self, frames: bytes, sample_width: int) -> torch.Tensor:
        if sample_width == 1:
            return (torch.frombuffer(bytearray(frames), dtype=torch.uint8).float() - 128.0) / 128.0
        if sample_width == 2:
            return torch.frombuffer(bytearray(frames), dtype=torch.int16).float() / 32768.0
        if sample_width == 3:
            values = []
            for index in range(0, len(frames) - 2, 3):
                chunk = frames[index:index + 3]
                sign = b"\xff" if chunk[2] & 0x80 else b"\x00"
                values.append(int.from_bytes(chunk + sign, byteorder="little", signed=True))
            return torch.tensor(values, dtype=torch.float32) / 8388608.0
        if sample_width == 4:
            return torch.frombuffer(bytearray(frames), dtype=torch.int32).float() / 2147483648.0
        raise RuntimeError(f"unsupported WAV sample width: {sample_width}")

    def _to_model_audio(self, waveform: torch.Tensor, sample_rate: int) -> torch.Tensor:
        if waveform.ndim != 2:
            raise VoiceAnalyzerError("INVALID_AUDIO", "Audio tensor must be channels x samples")
        if waveform.shape[0] > 1:
            waveform = waveform.mean(dim=0, keepdim=True)
        if sample_rate != self.settings.sample_rate:
            waveform = torchaudio.functional.resample(waveform, sample_rate, self.settings.sample_rate)
        return waveform.clamp(-1.0, 1.0)

    def _parse_segments(self, whisper_json: dict[str, Any]) -> list[WhisperSegment]:
        raw_segments = whisper_json.get("segments")
        if not isinstance(raw_segments, list):
            return []
        parsed: list[WhisperSegment] = []
        for index, raw in enumerate(raw_segments):
            if not isinstance(raw, dict):
                continue
            try:
                start_sec = float(raw.get("start"))
                end_sec = float(raw.get("end"))
            except (TypeError, ValueError):
                parsed.append(WhisperSegment(index, 0.0, 0.0, str(raw.get("text") or "")))
                continue
            segment_id = raw.get("id", index)
            try:
                segment_id = int(segment_id)
            except (TypeError, ValueError):
                segment_id = index
            parsed.append(WhisperSegment(segment_id, start_sec, end_sec, str(raw.get("text") or "")))
        return parsed

    def _analyze_segment(
        self,
        source_segment: WhisperSegment,
        waveform: torch.Tensor,
        audio_duration_sec: float,
    ) -> SegmentResult:
        start = round(float(source_segment.start_sec), 3)
        end = round(float(source_segment.end_sec), 3)
        duration = round(end - start, 3)
        skip_reason = self._skip_reason(start, end, audio_duration_sec)
        if skip_reason is not None:
            return SegmentResult(
                segment_id=source_segment.segment_id,
                start_sec=start,
                end_sec=end,
                duration_sec=max(0.0, duration),
                used=False,
                skip_reason=skip_reason,
                scores={},
            )

        start_frame = int(round(start * self.settings.sample_rate))
        end_frame = int(round(end * self.settings.sample_rate))
        chunk = waveform[:, start_frame:end_frame]
        if chunk.numel() == 0:
            return SegmentResult(
                segment_id=source_segment.segment_id,
                start_sec=start,
                end_sec=end,
                duration_sec=duration,
                used=False,
                skip_reason="empty_audio",
                scores={},
            )

        scores = self._score_chunk(chunk, duration, source_segment.text)
        return SegmentResult(
            segment_id=source_segment.segment_id,
            start_sec=start,
            end_sec=end,
            duration_sec=duration,
            used=True,
            skip_reason=None,
            scores=scores,
        )

    def _skip_reason(self, start: float, end: float, audio_duration_sec: float) -> str | None:
        if end <= start:
            return "invalid_timestamps"
        duration = end - start
        if duration < self.settings.min_segment_sec:
            return "too_short"
        if duration > self.settings.max_segment_sec:
            return "too_long"
        if start < 0 or end > audio_duration_sec + 0.05:
            return "out_of_bounds"
        return None

    def _score_chunk(self, chunk: torch.Tensor, duration_sec: float, text: str) -> dict[str, float]:
        mono = chunk.mean(dim=0).float()
        rms = torch.sqrt(torch.mean(mono.square()) + 1e-9).item()
        db = 20.0 * math.log10(max(rms, 1e-6))
        energy = self._normalize(db, -50.0, -18.0)

        frame_size = max(128, int(self.settings.sample_rate * 0.05))
        hop = max(64, frame_size // 2)
        if mono.numel() >= frame_size:
            frames = mono.unfold(0, frame_size, hop)
            frame_rms = torch.sqrt(torch.mean(frames.square(), dim=1) + 1e-9)
            variation = (frame_rms.std() / (frame_rms.mean() + 1e-6)).item()
            stability = 1.0 - self._normalize(variation, 0.25, 1.25)
        else:
            stability = 0.45

        zero_crossings = torch.mean((mono[1:] * mono[:-1] < 0).float()).item() if mono.numel() > 1 else 0.0
        activity_ratio = float(torch.mean((mono.abs() > max(0.01, rms * 0.35)).float()).item())
        clarity = (0.55 * activity_ratio) + (0.45 * (1.0 - self._normalize(zero_crossings, 0.08, 0.32)))

        wavlm_hint = self.wavlm.embedding_norm(chunk)
        confidence_base = (0.42 * energy) + (0.33 * stability) + (0.25 * clarity)
        confidence = confidence_base if wavlm_hint is None else ((confidence_base * 0.88) + (wavlm_hint * 0.12))

        scores = {
            "confidence": self._clamp(confidence),
            "clarity": self._clamp(clarity),
            "energy": self._clamp(energy),
            "stability": self._clamp(stability),
        }
        pace = self._pace_wpm(text, duration_sec)
        if pace > 0:
            scores["pace"] = pace
        return scores

    def _build_metrics(self, series_by_metric: dict[str, list[MetricPoint]]) -> list[Metric]:
        metrics: list[Metric] = []
        for metric_id in ("confidence", "clarity", "energy", "stability", "pace", "pauses"):
            thresholds = self.thresholds.get(metric_id)
            if thresholds is None:
                continue
            series = series_by_metric.get(metric_id, [])
            values = [point.value for point in series]
            aggregate = self._aggregate(metric_id, values)
            metrics.append(Metric(
                id=metric_id,
                title=METRIC_TITLES.get(metric_id, metric_id),
                unit=METRIC_UNITS.get(metric_id, "score"),
                available=bool(series),
                optimal_threshold=thresholds.optimal_threshold,
                higher_is_better=thresholds.higher_is_better,
                aggregate=aggregate,
                series=series,
            ))
        return metrics

    def _aggregate(self, metric_id: str, values: list[float]) -> MetricAggregate:
        if not values:
            return MetricAggregate(mean=None, min=None, max=None, band=None)
        mean = sum(values) / len(values)
        return MetricAggregate(
            mean=round(mean, 3),
            min=round(min(values), 3),
            max=round(max(values), 3),
            band=self._band(metric_id, mean),
        )

    def _build_summary(self, metrics: list[Metric]) -> Summary:
        score_metrics = {
            metric.id: metric.aggregate.mean
            for metric in metrics
            if metric.id in {"confidence", "clarity", "energy", "stability"} and metric.aggregate.mean is not None
        }
        overall = int(round(sum(score_metrics.values()) / len(score_metrics) * 100)) if score_metrics else 0
        strengths: list[str] = []
        risks: list[str] = []
        for metric in metrics:
            mean = metric.aggregate.mean
            if mean is None:
                continue
            if self._band(metric.id, mean) in {"good", "excellent"}:
                strengths.append(f"{metric.title}: {metric.aggregate.band}")
            elif self._band(metric.id, mean) in {"poor", "weak"}:
                risks.append(f"{metric.title}: {metric.aggregate.band}")

        if overall >= 75:
            comment = "Голос в целом устойчивый; отдельные отклонения стоит смотреть по таймингам графиков."
        elif overall >= 55:
            comment = "Голосовой профиль неоднородный: есть сильные фрагменты и зоны для тренировки."
        else:
            comment = "Голосовой анализ показывает выраженные риски по нескольким акустическим показателям."

        return Summary(
            overall_voice_score=max(0, min(100, overall)),
            main_strengths=strengths[:4],
            main_risks=risks[:4],
            short_comment=comment,
        )

    def _band(self, metric_id: str, value: float) -> str:
        threshold = self.thresholds.get(metric_id)
        if threshold is None:
            return "ok"
        if metric_id == "pace":
            return self._band_lower_is_better(threshold, abs(value - threshold.optimal_threshold))
        if threshold.higher_is_better:
            for band in ("excellent", "good", "ok", "weak", "poor"):
                if value >= threshold.bands.get(band, float("inf")):
                    return band
            return "poor"
        return self._band_lower_is_better(threshold, value)

    def _band_lower_is_better(self, threshold: MetricThreshold, value: float) -> str:
        for band in ("excellent", "good", "ok", "weak"):
            if value <= threshold.bands.get(band, float("-inf")):
                return band
        return "poor"

    def _pace_wpm(self, text: str, duration_sec: float) -> float:
        if duration_sec <= 0:
            return 0.0
        words = [word for word in text.replace("\n", " ").split(" ") if word.strip()]
        return round((len(words) * 60.0) / duration_sec, 3) if words else 0.0

    def _normalize(self, value: float, low: float, high: float) -> float:
        if high <= low:
            return 0.0
        return self._clamp((value - low) / (high - low))

    def _clamp(self, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            return 0.0
        return max(0.0, min(1.0, float(value)))



