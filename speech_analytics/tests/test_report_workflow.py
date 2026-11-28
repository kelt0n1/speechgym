import json
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx2
from fastapi.testclient import TestClient

import app
from test_deepseek_client import completion, make_client


FIXTURE = Path(__file__).parent / "fixtures" / "pitch_request.json"


class ReportWorkflowTests(unittest.TestCase):
    def test_whisper_notes_to_complete_report_through_real_endpoint(self):
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        transcript = payload["whisper_json"]["text"]
        outputs = [
            "<passport_pitch><strengths><item>Clear audience</item></strengths>"
            "<blockers><item>Clarify pilot</item></blockers>"
            "<next_version_changes><item>Explicit ask</item></next_version_changes>"
            "<terminology><items></items></terminology></passport_pitch>",
            f"<next_pitch_draft><title>Pilot pitch</title><full_text>{transcript}</full_text></next_pitch_draft>",
            f"<next_pitch><title>Pilot pitch</title><blocks><block><label>Pitch</label>"
            f"<text>{transcript}</text></block></blocks></next_pitch>",
            "<recommendations><summary><item>Make pilot ask explicit</item></summary><changes><change>"
            "<title>Ask</title><before>We seek partners</before><after>Invite five participants</after>"
            "<why_before_weaker>Vague</why_before_weaker><why_after_better>Concrete</why_after_better>"
            "<audience_effect><understands_better>Next step</understands_better>"
            "<feels_more>Clarity</feels_more></audience_effect></change></changes></recommendations>",
        ]
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            self.assertLessEqual(len(requests), len(outputs))
            return httpx2.Response(200, json=completion(outputs[len(requests) - 1]))

        provider = make_client(handler)
        with patch.object(app, "get_workflow", return_value=app.SpeechGymWorkflow(provider)), TestClient(app.app) as http:
            self.assertEqual(http.get("/health").status_code, 200)
            response = http.post("/report", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(len(requests), 4)
        self.assertTrue(provider.sdk.is_closed())
        self.assertEqual(result["meta"]["model"], "deepseek-flash")
        self.assertTrue(result["meta"]["notes_used"])
        self.assertEqual(result["meta"]["target_duration_sec"], 60)
        self.assertEqual(result["meta"]["actual_duration_sec"], 60)
        self.assertEqual(result["report"]["next_pitch"]["full_text"], transcript)
        self.assertTrue(result["report"]["next_pitch"]["blocks"])
        self.assertEqual(len(result["report"]["recommendations"]["changes"]), 1)
        self.assertTrue(result["report"]["terminology"]["available"])
        self.assertIn(payload["notes"], requests[0]["messages"][1]["content"])
        self.assertIn("Clear audience", requests[1]["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
