from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import torch
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.analysis import VoiceAnalyzer
from app.config import load_settings
from app.errors import VoiceAnalyzerError
from app.schemas import AnalysisResponse, ErrorResponse

settings = load_settings()
logger = logging.getLogger("uvicorn.error")

os.environ.setdefault("OMP_NUM_THREADS", str(settings.torch_num_threads))
os.environ.setdefault("MKL_NUM_THREADS", str(settings.torch_num_threads))
os.environ.setdefault("NUMEXPR_NUM_THREADS", str(settings.torch_num_threads))
torch.set_num_threads(max(1, settings.torch_num_threads))
try:
    torch.set_num_interop_threads(max(1, settings.torch_interop_threads))
except RuntimeError:
    pass

analyzer = VoiceAnalyzer(settings)
analysis_executor: ThreadPoolExecutor | None = None
analysis_semaphore: asyncio.Semaphore | None = None

app = FastAPI(title="SpeechGym Voice Analyzer", version="1.0")


@app.on_event("startup")
async def startup() -> None:
    global analysis_executor, analysis_semaphore
    max_concurrent = max(1, settings.max_concurrent_analyses)
    analysis_executor = ThreadPoolExecutor(max_workers=max_concurrent, thread_name_prefix="voice-analysis")
    analysis_semaphore = asyncio.Semaphore(max_concurrent)


@app.on_event("shutdown")
def shutdown() -> None:
    if analysis_executor is not None:
        analysis_executor.shutdown(wait=False, cancel_futures=True)


@app.get("/health")
def health():
    payload = analyzer.health()
    payload["runtime"] = {
        "device": settings.device,
        "torch_num_threads": settings.torch_num_threads,
        "torch_interop_threads": settings.torch_interop_threads,
        "max_concurrent_analyses": settings.max_concurrent_analyses,
        "uvicorn_workers": int(os.getenv("VOICE_ANALYZER_UVICORN_WORKERS", "1")),
    }
    return payload


@app.post("/analyze", response_model=AnalysisResponse, response_model_by_alias=True)
async def analyze(request: Request):
    if analysis_executor is None or analysis_semaphore is None:
        raise HTTPException(status_code=503, detail="Voice analyzer is not initialized")

    session_id, audio, whisper_json_bytes = await _parse_analyze_form(request)
    suffix = Path(audio.filename or "").suffix or ".audio"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp_path = Path(tmp.name)
            while True:
                chunk = await audio.read(1024 * 1024)
                if not chunk:
                    break
                tmp.write(chunk)
        if not whisper_json_bytes:
            raise VoiceAnalyzerError("INVALID_WHISPER_JSON", "Whisper JSON file is empty")

        async with analysis_semaphore:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(
                analysis_executor,
                analyzer.analyze,
                session_id,
                tmp_path,
                whisper_json_bytes,
            )
    except VoiceAnalyzerError:
        raise
    except Exception as exception:
        raise VoiceAnalyzerError("MODEL_INFERENCE_FAILED", str(exception)) from exception
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


async def _parse_analyze_form(request: Request) -> tuple[str, StarletteUploadFile, bytes]:
    try:
        form = await request.form()
    except Exception as exception:
        raise VoiceAnalyzerError("INVALID_REQUEST", f"Invalid multipart form data: {exception}") from exception

    session_id_value = form.get("session_id") or form.get("sessionId")
    session_id = str(session_id_value or "").strip()
    if not session_id:
        raise VoiceAnalyzerError("INVALID_REQUEST", "session_id form field is required")

    audio = form.get("audio") or form.get("file")
    if not isinstance(audio, StarletteUploadFile):
        raise VoiceAnalyzerError("INVALID_REQUEST", "audio file field is required")

    whisper_json = form.get("whisper_json") or form.get("whisperJson")
    whisper_json_bytes = await _read_whisper_json_part(whisper_json)
    return session_id, audio, whisper_json_bytes


async def _read_whisper_json_part(part: object) -> bytes:
    if isinstance(part, StarletteUploadFile):
        return await part.read()
    if isinstance(part, bytes):
        return part
    if isinstance(part, str):
        return part.encode("utf-8")
    raise VoiceAnalyzerError("INVALID_REQUEST", "whisper_json form field is required")


@app.exception_handler(VoiceAnalyzerError)
def voice_analyzer_error_handler(_: Request, exception: VoiceAnalyzerError):
    logger.warning("Voice analyzer request failed code=%s message=%s", exception.code, exception.message)
    status_code = 422
    if exception.code == "INVALID_REQUEST":
        status_code = 400
    if exception.code in {"MODEL_LOAD_FAILED", "MODEL_INFERENCE_FAILED"}:
        status_code = 503
    payload = ErrorResponse(error=exception.code, message=exception.message)
    return JSONResponse(status_code=status_code, content=payload.model_dump())
