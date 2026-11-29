import json
import unittest
from unittest.mock import patch
import httpx2
from fastapi.testclient import TestClient
import app
from defense import DefenseWorkflow
from test_deepseek_client import completion, make_client
from test_defense_pipeline import outputs, TEXT

class ReportWorkflowTests(unittest.TestCase):
    def test_plain_text_answers_are_delivered_through_the_complete_endpoint(self):
        replies = ['Разбор доклада модели.', 'План подготовки модели.', 'Новая речь модели.']
        requests = []
        def handler(request):
            text = replies[len(requests)]
            requests.append(request)
            return httpx2.Response(200, json=completion(text))
        provider = make_client(handler)
        with patch.object(app, 'get_workflow', return_value=DefenseWorkflow(provider)), TestClient(app.app) as http:
            response = http.post('/report', json={'whisper_json':{'text':TEXT}})
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()['report']
        self.assertEqual(report['defense']['executiveSummary'], replies[0])
        self.assertEqual(report['defense']['coaching']['rawText'], replies[1])
        self.assertEqual(report['next_pitch']['full_text'], replies[2])
        self.assertEqual(len(requests), 3)

    def test_real_sdk_json_contract_through_three_stage_endpoint(self):
        replies = outputs()
        requests = []
        def handler(request):
            requests.append(json.loads(request.content))
            return httpx2.Response(200, json=completion(json.dumps(replies[len(requests)-1], ensure_ascii=False)))
        provider = make_client(handler)
        with patch.object(app, "get_workflow", return_value=DefenseWorkflow(provider)), TestClient(app.app) as http:
            response = http.post("/report", json={"whisper_json":{"duration":90,"segments":[{"start":0,"end":90,"text":TEXT}]},"target_duration_sec":120})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(len(requests), 3)
        self.assertTrue(provider.sdk.is_closed())
        self.assertEqual(result["report"]["defense"]["schemaVersion"], "defense-v2.0")
        self.assertTrue(result["report"]["terminology"]["available"])
        self.assertTrue(result["report"]["next_pitch"]["full_text"])
        for request in requests:
            self.assertEqual(request["response_format"], {"type":"json_object"})
            self.assertIn("outputSchema", request["messages"][1]["content"])
            self.assertIn("ВКР", request["messages"][0]["content"])
