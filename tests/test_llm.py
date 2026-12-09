"""When Google overloads one model, requests move on to a backup model instead of failing."""
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import ingest
import llm
from tests.test_background import scanned_pdf

BUSY = {"error": {"code": 503, "message": "This model is currently experiencing high demand.", "status": "UNAVAILABLE"}}


def answer(text):
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


class FallbackTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.seen = []
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "k", "OPENAI_MODEL": "gemini-main",
                                           "OPENAI_BASE_URL": "https://g.invalid/v1"})
        self.env.start()
        os.environ.pop("NOTEWISE_FALLBACK_MODELS", None)
        self.sleep = patch("llm.asyncio.sleep", new=AsyncMock())
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()
        self.env.stop()

    def client(self, busy):
        def handler(request):
            model = json.loads(request.content)["model"]
            self.seen.append(model)
            return httpx.Response(503, json=BUSY) if model in busy else httpx.Response(200, json=answer(f"from {model}"))
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def test_an_overloaded_model_hands_over_to_a_backup(self):
        async with self.client({"gemini-main"}) as client:
            result = await llm.complete(client, [{"role": "user", "content": "hi"}], False)
        self.assertEqual(result["answer"], "from gemini-3.5-flash")
        self.assertEqual(self.seen, ["gemini-main"] * 3 + ["gemini-3.5-flash"])

    async def test_structured_requests_fall_back_too(self):
        def handler(request):
            model = json.loads(request.content)["model"]
            self.seen.append(model)
            if model != "gemini-2.5-flash":
                return httpx.Response(503, json=BUSY)
            return httpx.Response(200, json=answer('{"questions": []}'))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            self.assertEqual(await llm.complete_json(client, [{"role": "user", "content": "q"}]), {"questions": []})
        self.assertEqual(self.seen[-1], "gemini-2.5-flash")

    async def test_when_every_model_is_busy_the_message_says_so(self):
        async with self.client({"gemini-main", "gemini-3.5-flash", "gemini-2.5-flash"}) as client:
            with self.assertRaises(llm.ModelError) as caught:
                await llm.complete(client, [{"role": "user", "content": "hi"}], False)
        self.assertIn("busy", str(caught.exception))
        self.assertEqual(caught.exception.status, 503)

    async def test_a_working_model_is_used_alone(self):
        async with self.client(set()) as client:
            await llm.complete(client, [{"role": "user", "content": "hi"}], False)
        self.assertEqual(self.seen, ["gemini-main"])

    def test_backups_can_be_configured_and_are_not_repeated(self):
        with patch.dict(os.environ, {"NOTEWISE_FALLBACK_MODELS": "gemini-main, gemini-x"}):
            self.assertEqual(llm.models("gemini-main"), ["gemini-main", "gemini-x"])
        self.assertEqual(llm.models("gpt-4o-mini"), ["gpt-4o-mini"])


class OcrFallbackTest(unittest.TestCase):
    def test_scanned_pages_use_a_backup_model_while_the_main_one_is_busy(self):
        seen = []

        def handler(request):
            model = json.loads(request.content)["model"]
            seen.append(model)
            if model == "gemini-main":
                return httpx.Response(503, json=BUSY)
            return httpx.Response(200, json=answer("Read by the backup model"))

        with patch.dict(os.environ, {"OPENAI_API_KEY": "k", "OPENAI_MODEL": "gemini-main",
                                     "OPENAI_BASE_URL": "https://g.invalid/v1"}), patch("ingest.time.sleep"):
            ingest._remote_paused_until = 0.0
            ingest._client = httpx.Client(transport=httpx.MockTransport(handler))
            try:
                chunks, _ = ingest.extract(scanned_pdf(["x"]), "scan.pdf")
            finally:
                ingest._client = None
                ingest._remote_paused_until = 0.0
        self.assertIn("Read by the backup model", chunks[0]["text"])
        self.assertEqual(seen, ["gemini-main"] * 4 + ["gemini-3.5-flash"])


if __name__ == "__main__":
    unittest.main()
