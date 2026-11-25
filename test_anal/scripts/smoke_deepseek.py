"""Explicit opt-in live checks. Sends only a synthetic pitch; makes paid API calls."""

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE_DIR))

from fastapi.testclient import TestClient

import app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=SERVICE_DIR / "data" / "deepseek_smoke_report.json")
    args = parser.parse_args()
    config = app.load_config()
    provider = app.DeepSeekClient(replace(config, max_tokens=128))
    try:
        models = {model.id for model in provider.sdk.models.list().data}
        if config.model not in models:
            raise RuntimeError("Configured model is not available to this account.")
        print("Model discovery: OK (" + config.model + ")", flush=True)
        reply = provider._chat_text([{"role": "user", "content": "Reply with exactly SPEECHGYM_OK and nothing else."}])
        if reply.strip() != "SPEECHGYM_OK":
            raise RuntimeError("Unexpected direct completion response.")
        print("OpenAI SDK chat completion: OK", flush=True)
    finally:
        provider.close()

    payload = json.loads((SERVICE_DIR / "tests" / "fixtures" / "pitch_request.json").read_text(encoding="utf-8"))
    started = time.monotonic()
    with TestClient(app.app) as http:
        assert http.get("/health").status_code == 200
        response = http.post("/report", json=payload)
    if response.status_code != 200:
        detail = response.json().get("detail", {})
        raise RuntimeError(f"POST /report failed: HTTP {response.status_code}, {detail.get('error', 'UNKNOWN_ERROR')}")
    result = response.json()
    report = result["report"]
    assert report["passport_pitch"]["strengths"], "Missing pitch strengths"
    assert report["next_pitch"]["full_text"], "Missing next pitch text"
    assert report["next_pitch"]["blocks"], "Missing next pitch blocks"
    assert report["recommendations"]["summary"], "Missing recommendation summary"
    assert report["recommendations"]["changes"], "Missing concrete changes"
    assert result["meta"]["model"] == config.model
    assert result["meta"]["notes_used"] is True
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Application POST /report: OK in {time.monotonic() - started:.1f}s", flush=True)
    print(f"Blocks: {len(report['next_pitch']['blocks'])}; changes: {len(report['recommendations']['changes'])}", flush=True)
    print("Synthetic report saved to: " + str(args.output.resolve()), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Do not print provider response bodies, headers, or credentials.
        print("Live check failed: " + (str(exc) if isinstance(exc, (app.ModelProviderError, RuntimeError)) else type(exc).__name__), file=sys.stderr)
        raise SystemExit(1)
