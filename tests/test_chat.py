"""End to end through the API, with a scripted stand-in for Gemini (no network, no API key)."""
import json
import os
import unittest
from unittest.mock import patch

import httpx

import tests  # noqa: F401
from tests import settled
from app import NOT_FOUND, app
from tests.corpus import PHYSICS, QUESTIONS, REPORT, pdf

ENV = {"OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "gemini-3.5-flash-lite",
       "OPENAI_BASE_URL": "https://gemini.invalid/v1"}


def reply(content=None, tool_calls=None, finish="stop"):
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": finish}]})


def tool_call(expression, signature=None):
    call = {"id": "call-1", "type": "function",
            "function": {"name": "calculate", "arguments": json.dumps({"expression": expression})}}
    if signature:
        call["extra_content"] = {"google": {"thought_signature": signature}}
    return call


class ChatTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests, self.script = [], []

        def model(request):
            self.requests.append(json.loads(request.content))
            return self.script.pop(0)

        self.env = patch.dict(os.environ, ENV)
        self.env.start()
        self.lifespan = app.router.lifespan_context(app)
        await self.lifespan.__aenter__()
        app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(model))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.files = [("files", ("report.pdf", pdf(REPORT))), ("files", ("physics.pdf", pdf(PHYSICS)))]
        response = await self.client.post("/api/upload", files=self.files)
        self.ids = [d["id"] for d in response.raise_for_status().json()["documents"]]
        await settled(self.client)

    async def asyncTearDown(self):
        await app.state.client.aclose()
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)
        self.env.stop()

    async def ask(self, message, **extra):
        return await self.client.post("/api/chat", json={"message": message, "document_ids": self.ids, **extra})

    async def test_context_for_every_question_type_and_accurate_citations(self):
        for category, question, name, page, value in QUESTIONS:
            with self.subTest(category=category):
                self.script = [reply("Answer [S1].")]
                body = (await self.ask(question)).raise_for_status().json()
                system = self.requests[-1]["messages"][0]["content"]
                self.assertIn(f'file="{name}" page="{page}"', system)
                self.assertIn(value, " ".join(system.split()))
                # Source S<n> in the response is exactly the passage the model saw as S<n>.
                for source in body["sources"]:
                    self.assertIn(f'<passage id="{source["id"]}" file="{source["name"]}" page="{source["page"]}">\n'
                                  f'{source["passage"]}\n</passage>', system)
                    self.assertIn(" ".join(source["excerpt"].strip("…").split()), " ".join(source["passage"].split()))
                self.assertEqual([s["id"] for s in body["sources"] if s["cited"]], ["S1"])

    async def test_calculation_runs_in_python_and_echoes_thought_signature(self):
        self.script = [reply(tool_calls=[tool_call("0.5 * 4.5 * 3.2**2", "sig-A")]),
                       reply("Calculated: 0.5 × 4.5 × 3.2^2 = 23.04 J [S1].")]
        body = (await self.ask("Calculate the kinetic energy of the trolley.")).raise_for_status().json()
        self.assertEqual(body["calculations"], [{"expression": "0.5 * 4.5 * 3.2**2", "result": "23.04", "approximate": False}])
        self.assertEqual(body["unverified_numbers"], [])
        second = self.requests[1]["messages"]
        self.assertEqual(second[-2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"], "sig-A")
        self.assertEqual(json.loads(second[-1]["content"])["result"], "23.04")
        self.assertNotIn("temperature", self.requests[0])
        self.assertEqual(self.requests[0]["reasoning_effort"], "medium")

    async def test_invented_number_is_flagged_and_not_found_passes_through(self):
        self.script = [reply("Profit was 55.5 million.")]
        self.assertEqual((await self.ask("What was net profit?")).json()["unverified_numbers"], ["55.5"])
        self.script = [reply(NOT_FOUND)]
        body = (await self.ask("Who won the 1998 football world cup?")).json()
        self.assertEqual(body["answer"], NOT_FOUND)
        self.assertFalse(any(s["cited"] for s in body["sources"]))
        self.assertIn(NOT_FOUND, self.requests[-1]["messages"][0]["content"])

    async def test_practice_modes_cover_both_files(self):
        for mode in ["mcq", "theory", "numerical", "topics"]:
            with self.subTest(mode=mode):
                self.script = [reply("1. Question [S1]")]
                body = (await self.ask("Create practice from my notes.", mode=mode)).raise_for_status().json()
                self.assertEqual({s["name"] for s in body["sources"]}, {"report.pdf", "physics.pdf"})

    async def test_model_failures(self):
        self.script = [httpx.Response(503), reply("Recovered [S1].")]
        with patch("llm.asyncio.sleep", return_value=None):
            self.assertEqual((await self.ask("Define gross margin")).json()["answer"], "Recovered [S1].")
        self.script = [httpx.Response(429)] * 9  # three tries on the model and on each of its two backups
        with patch("llm.asyncio.sleep", return_value=None):
            limited = await self.ask("Define gross margin")
        self.assertEqual(limited.status_code, 429)
        self.assertIn("quota", limited.json()["detail"])
        for response, text in [(httpx.Response(401), "API key"), (reply(""), "empty"),
                               (httpx.Response(200, text="<html>"), "unreadable")]:
            self.script = [response]
            failed = await self.ask("Define gross margin")
            self.assertEqual(failed.status_code, 502)
            self.assertIn(text, failed.json()["detail"])
        # A provider without tool support still answers.
        self.script = [httpx.Response(400), reply("Plain [S1].")]
        self.assertEqual((await self.ask("Define gross margin")).json()["answer"], "Plain [S1].")
        self.assertNotIn("tools", self.requests[-1])

    async def test_long_history_reupload_and_empty_file(self):
        self.script = [reply("ok")]
        history = [{"role": "user", "content": "q"}, {"role": "assistant", "content": "x" * 20000}]
        self.assertEqual((await self.ask("Define gross margin", history=history)).status_code, 200)
        again = (await self.client.post("/api/upload", files=self.files)).json()["documents"]
        self.assertEqual([d["id"] for d in again], self.ids)
        empty = await self.client.post("/api/upload", files={"files": ("empty.pdf", b"")})
        self.assertEqual(empty.status_code, 400)
