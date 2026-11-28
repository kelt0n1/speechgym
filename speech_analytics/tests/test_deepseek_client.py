import json
import os
import unittest
from dataclasses import replace
from unittest.mock import patch

import httpx2
from fastapi.testclient import TestClient
from openai import OpenAI

import app


CONFIG = app.DeepSeekConfig(
    api_key="test-not-a-real-key",
    model="deepseek-flash",
    base_url="https://api.deepseek.com",
    timeout_sec=1,
    temperature=0.2,
    max_tokens=15000,
)


def completion(content="<passport_pitch><strengths><item>Clear problem</item></strengths></passport_pitch>", finish="stop"):
    return {
        "id": "test-completion", "object": "chat.completion", "created": 1,
        "model": "deepseek-flash",
        "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content}}],
    }


def make_client(handler, config=CONFIG):
    transport = httpx2.MockTransport(handler)
    sdk = OpenAI(api_key=config.api_key, base_url=config.base_url, max_retries=0,
                 http_client=httpx2.Client(transport=transport))
    return app.DeepSeekClient(config, sdk_client=sdk)


class DeepSeekClientTests(unittest.TestCase):
    def test_openai_wire_contract_and_no_oauth(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx2.Response(200, json=completion())

        client = make_client(handler)
        try:
            result = client.chat_tagged("Return tags", {"pitch": "demo"}, "passport_pitch")
        finally:
            client.close()
        self.assertEqual(result["passport_pitch"]["strengths"], ["Clear problem"])
        self.assertEqual(len(requests), 1)
        self.assertEqual(str(requests[0].url), "https://api.deepseek.com/chat/completions")
        self.assertEqual(requests[0].headers["authorization"], "Bearer " + CONFIG.api_key)
        body = json.loads(requests[0].content)
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertEqual(body["thinking"], {"type": "disabled"})
        self.assertEqual(body["temperature"], 0.2)
        self.assertEqual(body["max_tokens"], 15000)
        self.assertEqual([message["role"] for message in body["messages"]], ["system", "user"])
        self.assertNotIn(CONFIG.api_key, repr(CONFIG))

    def test_thinking_mode_does_not_send_unsupported_temperature(self):
        bodies = []

        def handler(request):
            bodies.append(json.loads(request.content))
            return httpx2.Response(200, json=completion())

        client = make_client(handler, replace(CONFIG, thinking="enabled"))
        try:
            client._chat_text([{"role": "user", "content": "demo"}])
        finally:
            client.close()
        self.assertEqual(bodies[0]["thinking"], {"type": "enabled"})
        self.assertNotIn("temperature", bodies[0])

    def test_invalid_tagged_output_is_repaired_once(self):
        calls = []

        def handler(request):
            calls.append(json.loads(request.content))
            return httpx2.Response(200, json=completion("invalid" if len(calls) == 1 else
                "<passport_pitch><strengths><item>Repaired</item></strengths></passport_pitch>"))

        client = make_client(handler)
        try:
            result = client.chat_tagged("Return tags", {}, "passport_pitch")
        finally:
            client.close()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1]["messages"][1]["content"], "invalid")
        self.assertEqual(result["passport_pitch"]["strengths"], ["Repaired"])

    def test_status_errors_are_safe_and_not_retried_in_sdk(self):
        for status, expected_status, code in (
            (401, 424, "MODEL_AUTHENTICATION_FAILED"),
            (403, 424, "MODEL_AUTHENTICATION_FAILED"),
            (402, 424, "MODEL_INSUFFICIENT_BALANCE"),
            (404, 424, "MODEL_REQUEST_REJECTED"),
            (429, 503, "MODEL_RATE_LIMITED"),
            (503, 502, "MODEL_UNAVAILABLE"),
        ):
            with self.subTest(status=status):
                calls = []

                def handler(request):
                    calls.append(request)
                    return httpx2.Response(status, json={"error": {"message": CONFIG.api_key, "type": "error"}})

                client = make_client(handler)
                try:
                    with self.assertRaises(app.ModelProviderError) as caught:
                        client.chat_tagged("Return tags", {}, "passport_pitch")
                    self.assertEqual(caught.exception.status_code, expected_status)
                    self.assertEqual(caught.exception.code, code)
                    self.assertNotIn(CONFIG.api_key, str(caught.exception))
                    self.assertEqual(len(calls), 1)
                finally:
                    client.close()

    def test_connection_and_timeout_errors(self):
        for exception_type, code, status in (
            (httpx2.ConnectError, "MODEL_CONNECTION_FAILED", 502),
            (httpx2.ReadTimeout, "MODEL_TIMEOUT", 504),
        ):
            with self.subTest(code=code):
                def handler(request):
                    raise exception_type("Synthetic network failure", request=request)

                client = make_client(handler)
                try:
                    with self.assertRaises(app.ModelProviderError) as caught:
                        client._chat_text([])
                    self.assertEqual(caught.exception.code, code)
                    self.assertEqual(caught.exception.status_code, status)
                finally:
                    client.close()

    def test_empty_and_truncated_output_is_rejected(self):
        for payload, code in (
            (completion(""), "MODEL_EMPTY_RESPONSE"),
            (completion(None), "MODEL_EMPTY_RESPONSE"),
            ({**completion(), "choices": []}, "MODEL_EMPTY_RESPONSE"),
            (completion("<passport_pitch>", "length"), "MODEL_OUTPUT_TRUNCATED"),
        ):
            with self.subTest(code=code):
                client = make_client(lambda request: httpx2.Response(200, json=payload))
                try:
                    with self.assertRaises(app.ModelProviderError) as caught:
                        client.chat_tagged("Return tags", {}, "passport_pitch")
                    self.assertEqual(caught.exception.code, code)
                finally:
                    client.close()

    def test_settings_defaults_and_missing_key(self):
        with patch.object(app, "load_dotenv"), patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(app.ModelProviderError) as caught:
                app.load_config()
            self.assertEqual(caught.exception.code, "MODEL_NOT_CONFIGURED")
            os.environ["DEEPSEEK_API_KEY"] = "test-only"
            config = app.load_config()
            self.assertEqual(config.model, "deepseek-flash")
            self.assertEqual(config.thinking, "disabled")
            self.assertEqual(config.base_url, "https://api.deepseek.com")

    def test_invalid_settings_are_rejected(self):
        for name, value in (
            ("DEEPSEEK_TIMEOUT_SEC", "0"), ("DEEPSEEK_MAX_TOKENS", "-1"),
            ("DEEPSEEK_TEMPERATURE", "nan"), ("DEEPSEEK_TEMPERATURE", "bad"),
            ("DEEPSEEK_THINKING", "maybe"), ("DEEPSEEK_BASE_URL", "http://api.deepseek.com"),
        ):
            with self.subTest(name=name), patch.object(app, "load_dotenv"), patch.dict(
                    os.environ, {"DEEPSEEK_API_KEY": "test-only", name: value}, clear=True):
                with self.assertRaises(app.ModelProviderError):
                    app.load_config()

    def test_endpoint_returns_safe_dependency_failure(self):
        client = make_client(lambda request: httpx2.Response(401, json={"error": {"message": CONFIG.api_key}}))
        with patch.object(app, "get_workflow", return_value=app.SpeechGymWorkflow(client)), TestClient(app.app) as http:
            response = http.post("/report", json={"whisper_json": {"text": "Demo pitch"}})
        self.assertEqual(response.status_code, 424)
        self.assertEqual(response.json()["detail"]["error"], "MODEL_AUTHENTICATION_FAILED")
        self.assertNotIn(CONFIG.api_key, response.text)
        self.assertTrue(client.sdk.is_closed())

    def test_endpoint_input_validation_does_not_call_provider(self):
        def handler(request):
            self.fail("Invalid input must not be sent to DeepSeek")

        with TestClient(app.app) as http:
            self.assertEqual(http.post("/report", json={}).status_code, 422)
            self.assertEqual(http.post("/report", json={"whisper_json": {}, "target_duration_sec": 1}).status_code, 422)
            client = make_client(handler)
            with patch.object(app, "get_workflow", return_value=app.SpeechGymWorkflow(client)):
                response = http.post("/report", json={"whisper_json": {"text": " "}})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["detail"]["error"], "EMPTY_TRANSCRIPT")
            self.assertTrue(client.sdk.is_closed())


if __name__ == "__main__":
    unittest.main()
