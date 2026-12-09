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
        for name in ("NOTEWISE_FALLBACK_MODELS", "GROQ_API_KEY", "GROQ_MODELS"):
            os.environ.pop(name, None)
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


class GroqBackupTest(unittest.IsolatedAsyncioTestCase):
    GEMINI = {"gemini-main", "gemini-3.5-flash", "gemini-2.5-flash"}

    def setUp(self):
        self.calls = []
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "gemini-key", "OPENAI_MODEL": "gemini-main",
                                           "OPENAI_BASE_URL": "https://g.invalid/v1", "GROQ_API_KEY": "groq-key"})
        self.env.start()
        for name in ("NOTEWISE_FALLBACK_MODELS", "GROQ_MODELS"):
            os.environ.pop(name, None)
        self.sleep = patch("llm.asyncio.sleep", new=AsyncMock())
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()
        self.env.stop()

    def client(self, respond):
        def handler(request):
            body = json.loads(request.content)
            self.calls.append((request.url.host, request.headers["authorization"], body))
            return respond(body)
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def test_groq_answers_when_every_gemini_model_is_busy(self):
        respond = lambda b: httpx.Response(503, json=BUSY) if b["model"] in self.GEMINI else httpx.Response(
            200, json=answer(f"from {b['model']}"))
        async with self.client(respond) as client:
            result = await llm.complete(client, [{"role": "user", "content": "hi"}], False)
        self.assertEqual(result["answer"], "from openai/gpt-oss-120b")
        host, auth, _ = self.calls[-1]
        self.assertEqual((host, auth), ("api.groq.com", "Bearer groq-key"))
        self.assertTrue(all(a == "Bearer gemini-key" for h, a, _ in self.calls if h == "g.invalid"))

    async def test_gemini_is_always_asked_first(self):
        async with self.client(lambda b: httpx.Response(200, json=answer('{"ok": true}'))) as client:
            await llm.complete(client, [{"role": "user", "content": "hi"}], False)
            await llm.complete_json(client, [{"role": "user", "content": "q"}])
        self.assertEqual([c[2]["model"] for c in self.calls], ["gemini-main", "gemini-main"])

    async def test_groq_gets_plain_messages_mid_calculation(self):
        rounds = []

        def respond(body):
            if body["model"] == "gemini-main" and not rounds:
                rounds.append(1)
                call = {"id": "c1", "type": "function", "function": {"name": "calculate", "arguments": '{"expression": "2+3"}'},
                        "extra_content": {"google": {"thought_signature": "sig"}}}
                return httpx.Response(200, json={"choices": [{"message": {
                    "role": "assistant", "content": None, "tool_calls": [call],
                    "extra_content": {"google": {"thought_signature": "sig"}}}, "finish_reason": "tool_calls"}]})
            if body["model"] in self.GEMINI:
                return httpx.Response(503, json=BUSY)
            return httpx.Response(200, json=answer("The total is 5."))

        async with self.client(respond) as client:
            result = await llm.complete(client, [{"role": "user", "content": "2+3?"}], True)
        self.assertEqual(result["answer"], "The total is 5.")
        self.assertEqual(result["calculations"][0]["result"], "5")
        sent = self.calls[-1][2]["messages"]
        self.assertNotIn("extra_content", json.dumps(sent))
        self.assertEqual(sent[1]["tool_calls"][0]["function"]["name"], "calculate")
        self.assertEqual(sent[2]["role"], "tool")

    async def test_structured_requests_reach_groq(self):
        respond = lambda b: httpx.Response(503, json=BUSY) if b["model"] in self.GEMINI else httpx.Response(
            200, json=answer('{"questions": [1]}'))
        async with self.client(respond) as client:
            self.assertEqual(await llm.complete_json(client, [{"role": "user", "content": "q"}]), {"questions": [1]})
        self.assertEqual(self.calls[-1][2]["response_format"], {"type": "json_object"})

    async def test_a_broken_groq_key_does_not_hide_that_gemini_is_busy(self):
        respond = lambda b: httpx.Response(503, json=BUSY) if b["model"] in self.GEMINI else httpx.Response(401)
        async with self.client(respond) as client:
            with self.assertRaises(llm.ModelError) as caught:
                await llm.complete(client, [{"role": "user", "content": "hi"}], False)
        self.assertIn("busy", str(caught.exception))

    async def test_when_everything_is_busy_the_message_says_so(self):
        async with self.client(lambda b: httpx.Response(503, json=BUSY)) as client:
            with self.assertRaises(llm.ModelError) as caught:
                await llm.complete(client, [{"role": "user", "content": "hi"}], False)
        self.assertIn("busy", str(caught.exception))
        self.assertEqual([c[2]["model"] for c in self.calls][-1], "openai/gpt-oss-20b")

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
