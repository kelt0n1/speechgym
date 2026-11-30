import json
import math
import struct
import subprocess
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


@pytest.mark.filterwarnings('error:The given buffer is not writable')
@pytest.mark.parametrize(('width', 'frames', 'expected'), [
    (1, bytes([0, 128, 255]), [-1.0, 0.0, 127 / 128]),
    (2, struct.pack('<hhh', -32768, 0, 32767), [-1.0, 0.0, 32767 / 32768]),
    (4, struct.pack('<iii', -2147483648, 0, 2147483647), [-1.0, 0.0, 1.0]),
])
def test_pcm_decoding_has_no_read_only_buffer_warning(analyzer, width, frames, expected):
    decoded = analyzer._decode_pcm(frames, width)
    assert decoded.tolist() == pytest.approx(expected)
    decoded.zero_()
    assert analyzer._decode_pcm(frames, width).tolist() == pytest.approx(expected)


@pytest.mark.filterwarnings('error:The given buffer is not writable')
def test_ffmpeg_pcm_decoding_has_no_read_only_buffer_warning(analyzer, monkeypatch):
    raw = struct.pack('<hhh', -32768, 0, 32767)
    monkeypatch.setattr(subprocess, 'run', lambda *args, **kwargs: subprocess.CompletedProcess(
        args, 0, stdout=raw, stderr=b''))
    waveform, sample_rate = analyzer._load_audio_with_ffmpeg(Path('recording.mp4'))
    assert sample_rate == analyzer.settings.sample_rate
    assert waveform.shape == (1, 3)
    assert waveform[0].tolist() == pytest.approx([-1.0, 0.0, 32767 / 32768])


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
