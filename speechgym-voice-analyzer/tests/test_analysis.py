import json
import math
import wave
from pathlib import Path

import pytest

from app.analysis import VoiceAnalyzer
from app.config import load_settings
from app.errors import VoiceAnalyzerError


def _write_wav(path: Path, seconds: float = 1.2, sample_rate: int = 16000):
    frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        payload = bytearray()
        for index in range(frames):
            sample = int(math.sin(2 * math.pi * 220 * index / sample_rate) * 12000)
            payload.extend(sample.to_bytes(2, byteorder="little", signed=True))
        wav.writeframes(bytes(payload))


@pytest.fixture()
def analyzer(monkeypatch):
    monkeypatch.setenv("VOICE_ANALYZER_ENABLE_WAVLM", "false")
    monkeypatch.setenv("VOICE_ANALYZER_THRESHOLDS_PATH", str(Path(__file__).resolve().parents[1] / "voice_thresholds.yml"))
    settings = load_settings()
    return VoiceAnalyzer(settings)


def test_filters_short_segments(tmp_path, analyzer):
    audio = tmp_path / "audio.wav"
    whisper = tmp_path / "whisper.json"
    _write_wav(audio, seconds=2.0)
    whisper.write_text(json.dumps({
        "segments": [
            {"id": 0, "start": 0.0, "end": 0.3, "text": "short"},
            {"id": 1, "start": 0.4, "end": 1.6, "text": "valid segment"},
        ]
    }), encoding="utf-8")

    response = analyzer.analyze("session", audio, whisper.read_bytes())

    assert response.diagnostics.segments_total == 2
    assert response.diagnostics.segments_used == 1
    assert response.segments[0].skip_reason == "too_short"
    assert response.metrics[0].series


def test_invalid_whisper_json_returns_domain_error(tmp_path, analyzer):
    audio = tmp_path / "audio.wav"
    whisper = tmp_path / "whisper.json"
    _write_wav(audio, seconds=1.0)
    whisper.write_text(json.dumps({"segments": []}), encoding="utf-8")

    with pytest.raises(VoiceAnalyzerError) as error:
        analyzer.analyze("session", audio, whisper.read_bytes())

    assert error.value.code == "INVALID_WHISPER_JSON"


def test_analysis_budget_is_enforced_before_processing_more_segments(tmp_path, analyzer, monkeypatch):
    from types import SimpleNamespace
    import app.analysis as analysis_module
    audio = tmp_path / 'audio.wav'
    _write_wav(audio)
    clock = iter([0, 1000])
    monkeypatch.setattr(analysis_module, 'time', SimpleNamespace(perf_counter=lambda: next(clock)))
    with pytest.raises(VoiceAnalyzerError) as error:
        analyzer.analyze('session', audio, json.dumps({'segments': [
            {'start': 0, 'end': 1.2, 'text': 'test valid segment'}]}).encode())
    assert error.value.code == 'ANALYSIS_TIMEOUT'


def test_transient_model_download_failure_can_be_retried(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import app.analysis as analysis_module
    model = Mock()
    model.to.return_value = model
    attempts = []
    def download(*args):
        attempts.append(True)
        if len(attempts) == 1:
            raise TimeoutError('temporary network failure')
    monkeypatch.setattr(analysis_module, 'download_checkpoint', download)
    monkeypatch.setattr(analysis_module.torchaudio, 'pipelines',
        SimpleNamespace(WAVLM_BASE=SimpleNamespace(get_model=lambda **kwargs: model)))
    probe = analysis_module.WavLmProbe('cpu', True)
    assert probe._load() is None
    assert probe.status['load_error']
    assert probe._load() is model
    assert probe.status['load_error'] is None
    assert len(attempts) == 2
