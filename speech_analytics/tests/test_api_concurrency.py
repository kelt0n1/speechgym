import asyncio
import inspect
import threading
import unittest
from unittest.mock import Mock, patch

from fastapi.routing import run_endpoint_function

import app


class ReportConcurrencyTest(unittest.IsolatedAsyncioTestCase):
    async def test_health_remains_responsive_during_blocking_workflow(self):
        route = next(route for route in app.app.routes if route.path == "/report")
        self.assertFalse(inspect.iscoroutinefunction(route.endpoint))
        started = threading.Event()
        release = threading.Event()

        def run_workflow(payload):
            started.set()
            if not release.wait(5):
                raise RuntimeError("Test did not release workflow.")
            return {"report": {"status": "complete"}}

        workflow = Mock()
        workflow.run.side_effect = run_workflow
        payload = app.ReportRequest(whisper_json={"text": "Demo pitch"}, pitch_type="investor_pitch", target_duration_sec=60)
        with patch.object(app, "get_workflow", return_value=workflow):
            processing = asyncio.create_task(run_endpoint_function(
                dependant=route.dependant,
                values={"payload": payload},
                is_coroutine=inspect.iscoroutinefunction(route.endpoint),
            ))
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 3))
                health = await asyncio.wait_for(app.healthcheck(), timeout=0.5)
                self.assertEqual(health["status"], "ok")
                self.assertFalse(processing.done())
            finally:
                release.set()
                response = await asyncio.wait_for(processing, timeout=3)
            self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
