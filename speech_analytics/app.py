"""SpeechThesis report API: real DeepSeek JSON transport and diploma-defense workflow."""
from __future__ import annotations
import os
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from pydantic import BaseModel, Field

app = FastAPI(title="SpeechThesis Defense Analysis", version="2.0.0")

class ReportRequest(BaseModel):
    model_config = {"extra": "ignore"}

    whisper_json: Dict[str, Any] = Field(
        ...,
        description="JSON от Whisper / faster-whisper: text, segments.",
    )
    target_duration_sec: int = Field(
        default=180,
        ge=30,
        le=7200,
        description="Целевая длительность научного доклада в секундах.",
    )
    notes: str = Field(
        default="",
        max_length=24000,
        description="Требования к докладу, определения терминов и их источники.",
    )


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str = field(repr=False)
    model: str
    base_url: str
    timeout_sec: int
    temperature: float
    max_tokens: int
    thinking: str = "disabled"


class ModelProviderError(RuntimeError):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class DeepSeekClient:
    def __init__(self, config: DeepSeekConfig, sdk_client: Optional[OpenAI] = None):
        self.config = config
        self.calls = []
        # Spring already retries transient service failures; avoid nested SDK retries.
        self.sdk = sdk_client or OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout_sec,
            max_retries=0,
        )

    def close(self) -> None:
        self.sdk.close()

    def chat_json(self, system_prompt, user_payload, stage):
        text = self._chat_text([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ], json_mode=True, stage=stage)
        try:
            candidate = text.strip()
            if candidate.startswith("```"):
                candidate = candidate.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
            result = json.loads(candidate)
            return result if isinstance(result, dict) else {"unstructuredText": text}
        except (ValueError, TypeError):
            return {"unstructuredText": text}

    def _chat_text(self, messages: List[Dict[str, str]], json_mode=False, stage="legacy") -> str:
        parameters = {
            "model": self.config.model,
            "messages": messages,
            "max_tokens": self.config.max_tokens,
            "extra_body": {"thinking": {"type": self.config.thinking}},
        }
        if self.config.thinking == "disabled":
            parameters["temperature"] = self.config.temperature
        if json_mode:
            parameters["response_format"] = {"type": "json_object"}
        started = time.monotonic()
        try:
            response = self.sdk.chat.completions.create(**parameters)
        except APITimeoutError as exc:
            raise ModelProviderError(504, "MODEL_TIMEOUT", "DeepSeek request timed out.") from exc
        except APIConnectionError as exc:
            raise ModelProviderError(502, "MODEL_CONNECTION_FAILED", "Cannot connect to DeepSeek.") from exc
        except APIStatusError as exc:
            if exc.status_code in (401, 403):
                error = (424, "MODEL_AUTHENTICATION_FAILED", "DeepSeek rejected the API key or its permissions.")
            elif exc.status_code == 402:
                error = (424, "MODEL_INSUFFICIENT_BALANCE", "DeepSeek account has insufficient balance.")
            elif exc.status_code == 429:
                error = (503, "MODEL_RATE_LIMITED", "DeepSeek rate limit reached. Try again later.")
            elif exc.status_code >= 500:
                error = (502, "MODEL_UNAVAILABLE", "DeepSeek is temporarily unavailable.")
            else:
                error = (424, "MODEL_REQUEST_REJECTED", "DeepSeek rejected the configured model or request.")
            raise ModelProviderError(*error) from exc

        if not response.choices:
            raise ModelProviderError(502, "MODEL_EMPTY_RESPONSE", "DeepSeek returned no choices.")
        choice = response.choices[0]
        content = choice.message.content
        if not isinstance(content, str) or not content.strip():
            raise ModelProviderError(502, "MODEL_EMPTY_RESPONSE", "DeepSeek returned empty content.")
        usage = response.usage
        self.calls.append({"stage": stage, "responseId": response.id, "model": response.model, "finishReason": choice.finish_reason,
                           "promptTokens": getattr(usage, "prompt_tokens", 0) or 0,
                           "completionTokens": getattr(usage, "completion_tokens", 0) or 0,
                           "totalTokens": getattr(usage, "total_tokens", 0) or 0,
                           "elapsedSec": round(time.monotonic() - started, 2)})
        logging.getLogger("uvicorn.error").info("DeepSeek stage completed stage=%s model=%s response_id=%s total_tokens=%s", stage, response.model, response.id, self.calls[-1]["totalTokens"])
        return content.strip()




def load_config() -> DeepSeekConfig:
    service_dir = Path(__file__).resolve().parent
    load_dotenv(service_dir / ".env")
    load_dotenv(service_dir.parent / ".env")
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise ModelProviderError(503, "MODEL_NOT_CONFIGURED", "DEEPSEEK_API_KEY is not configured.")
    try:
        config = DeepSeekConfig(
            api_key=api_key,
            model=os.getenv("DEEPSEEK_MODEL", "deepseek-flash").strip(),
            base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip(),
            timeout_sec=int(os.getenv("DEEPSEEK_TIMEOUT_SEC", "180")),
            temperature=float(os.getenv("DEEPSEEK_TEMPERATURE", "0.2")),
            max_tokens=int(os.getenv("DEEPSEEK_MAX_TOKENS", "24000")),
            thinking=os.getenv("DEEPSEEK_THINKING", "disabled").strip().lower(),
        )
        if (not config.model or not config.base_url.startswith("https://")
                or config.timeout_sec <= 0 or config.max_tokens <= 0
                or not 0 <= config.temperature <= 2
                or config.thinking not in {"enabled", "disabled"}):
            raise ValueError("Invalid DeepSeek settings.")
        return config
    except ValueError as exc:
        raise ModelProviderError(503, "MODEL_NOT_CONFIGURED", "Invalid DEEPSEEK configuration.") from exc


def get_workflow():
    from defense import DefenseWorkflow
    config = load_config()
    client = DeepSeekClient(config)
    return DefenseWorkflow(client)


# ============================================================
# 10. ONLY ENDPOINT: POST /report
# ============================================================

@app.post("/report")
def generate_report(payload: ReportRequest) -> JSONResponse:
    try:
        workflow = get_workflow()
        try:
            result = workflow.run(payload)
            return JSONResponse(content=result)
        finally:
            workflow.client.close()

    except HTTPException:
        raise

    except ModelProviderError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error": exc.code, "message": str(exc)},
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "REPORT_GENERATION_FAILED",
                "message": "Unable to generate a valid speech report.",
            },
        )


# ============================================================
# 11. HEALTHCHECK
# ============================================================

@app.get("/health")
async def healthcheck() -> Dict[str, str]:
    return {
        "status": "ok",
        "service": "speechgym-report-service",
        "pipeline_version": "defense-v2.0",
        "provider": "DeepSeek",
    }
