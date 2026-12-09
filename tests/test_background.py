"""Background reading of uploads: fair turns, model OCR with Tesseract fallback, deletes and restarts."""
import asyncio
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

import httpx
import pymupdf

import ingest
import library
import tests  # noqa: F401
from app import app
from tests import settled
from tests.corpus import PHYSICS, pdf


def scanned_pdf(lines) -> bytes:
    """A PDF whose only content is a picture of text, like a phone scan."""
    with pymupdf.open() as source:
        page = source.new_page()
        for row, line in enumerate(lines):
            page.insert_text((60, 80 + row * 30), line, fontsize=14)
        image = page.get_pixmap(dpi=150).tobytes("png")
    with pymupdf.open() as document:
        document.new_page().insert_image(document[0].rect, stream=image)
        return document.tobytes()


class ModelOcrTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "k", "OPENAI_MODEL": "gemini-test",
                                           "OPENAI_BASE_URL": "https://g.invalid/v1"})
        self.env.start()
        ingest._remote_paused_until = 0.0

    def tearDown(self):
        self.env.stop()
        ingest._client = None
        ingest._remote_paused_until = 0.0

    def use(self, handler):
        def record(request):
            self.calls.append(json.loads(request.content))
            return handler(request)
        ingest._client = httpx.Client(transport=httpx.MockTransport(record))

    def test_scanned_pages_are_read_by_the_model_with_tables_kept(self):
        text = "Generating functions\n\n$G(x) = \\sum_{n} a_n x^{n}$\n\n| n | P(X = n) |\n|---|---|\n| 0 | 0.25 |\n| 1 | 0.50 |"
        self.use(lambda request: httpx.Response(200, json={"choices": [{"message": {"content": text}}]}))
        chunks, pages = ingest.extract(scanned_pdf(["anything"]), "scan.pdf")
        joined = "\n".join(c["text"] for c in chunks)
        self.assertEqual(pages, 1)
        self.assertIn("$G(x) = \\sum_{n} a_n x^{n}$", joined)
        self.assertIn("| 0 | 0.25 |\n| 1 | 0.50 |", joined)
        self.assertNotIn("---", joined)
        content = self.calls[0]["messages"][0]["content"]
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertEqual(self.calls[0]["reasoning_effort"], "low")

    def test_pages_with_real_text_never_call_the_model(self):
        self.use(lambda request: httpx.Response(500))
        ingest.extract(pdf(PHYSICS), "physics.pdf")
        self.assertEqual(self.calls, [])

    @unittest.skipUnless(shutil.which("tesseract"), "tesseract not installed")
    def test_tesseract_reads_the_page_when_the_model_fails(self):
        self.use(lambda request: httpx.Response(401, json={"error": "bad key"}))
        chunks, _ = ingest.extract(scanned_pdf(["Ohm law relates voltage and current"]), "scan.pdf")
        self.assertIn("voltage", " ".join(c["text"] for c in chunks))
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(ingest.remote_ocr_enabled())  # a wrong key is not retried on every page

    def test_unsupported_reasoning_setting_is_dropped(self):
        replies = [httpx.Response(400), httpx.Response(200, json={"choices": [{"message": {"content": "Hello notes"}}]})]
        self.use(lambda request: replies.pop(0))
        chunks, _ = ingest.extract(scanned_pdf(["x"]), "scan.pdf")
        self.assertIn("Hello notes", chunks[0]["text"])
        self.assertNotIn("reasoning_effort", self.calls[1])


class JobsTest(unittest.TestCase):
    def test_users_take_turns(self):
        jobs = library.Jobs()
        for n in range(3):
            jobs.put("big", f"big{n}")
        jobs.put("small", "small0")
        jobs.put("other", "other0")
        self.assertEqual([jobs.get() for _ in range(5)], ["big0", "small0", "other0", "big1", "big2"])

    def test_close_releases_waiting_workers(self):
        jobs = library.Jobs()
        thread = threading.Thread(target=lambda: self.assertIsNone(jobs.get()))
        thread.start()
        jobs.close()
        thread.join(2)
        self.assertFalse(thread.is_alive())


class BackgroundTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.mkdtemp()
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "", "NOTEWISE_DATA_DIR": self.folder})
        self.env.start()
        await self.start()

    async def start(self, cookies=None):
        self.lifespan = app.router.lifespan_context(app)
        await self.lifespan.__aenter__()
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", cookies=cookies)

    async def stop(self):
        cookies = self.client.cookies
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)
        return cookies

    async def asyncTearDown(self):
        await self.stop()
        self.env.stop()
        shutil.rmtree(self.folder, ignore_errors=True)

    async def test_upload_returns_before_reading_and_others_are_not_blocked(self):
        gate = threading.Event()
        real = ingest.extract

        def slow(*args, **kwargs):
            gate.wait(10)
            return real(*args, **kwargs)

        physics = pdf(PHYSICS)
        with patch.object(library, "extract", slow):
            first = await self.client.post("/api/upload", files={"files": ("physics.pdf", physics)})
            self.assertEqual(first.json()["documents"][0]["status"], "processing")
            # While that file is being read, the server still answers everyone at once.
            listed = await asyncio.wait_for(self.client.get("/api/documents"), 2)
            self.assertEqual(listed.json()["documents"][0]["status"], "processing")
            gate.set()
            documents = await settled(self.client)
        self.assertEqual(documents[0]["status"], "ready")
        self.assertTrue(documents[0]["characters"])
        again = await self.client.post("/api/upload", files={"files": ("physics.pdf", physics)})
        self.assertEqual(again.json()["documents"][0]["id"], documents[0]["id"])

    async def test_deleting_while_processing_leaves_nothing_behind(self):
        gate = threading.Event()
        real = ingest.extract

        def slow(*args, **kwargs):
            gate.wait(10)
            return real(*args, **kwargs)

        with patch.object(library, "extract", slow):
            added = (await self.client.post("/api/upload", files={"files": ("physics.pdf", pdf(PHYSICS))})).json()
            document_id = added["documents"][0]["id"]
            (await self.client.delete(f"/api/documents/{document_id}")).raise_for_status()
            gate.set()
            self.assertEqual(await settled(self.client), [])
            await asyncio.sleep(0.3)
        for table in ("documents", "chunks", "files"):
            column = "id" if table == "documents" else "document_id"
            self.assertEqual(app.state.db.query(f"SELECT count(*) AS n FROM {table} WHERE {column} = ?",
                                                (document_id,))[0]["n"], 0)

    async def test_restart_resumes_unfinished_uploads(self):
        gate = threading.Event()

        def interrupted(*args, **kwargs):
            gate.wait(10)
            raise RuntimeError("the server stopped mid-read")

        with patch.object(library, "extract", interrupted):
            added = (await self.client.post("/api/upload", files={"files": ("physics.pdf", pdf(PHYSICS))})).json()
            document_id = added["documents"][0]["id"]
            app.state.jobs.close()  # the server is going down mid-read
            gate.set()
            cookies = await self.stop()
        await self.start(cookies)
        documents = await settled(self.client)
        self.assertEqual([(d["id"], d["status"]) for d in documents], [(document_id, "ready")])

    async def test_a_file_that_keeps_stopping_the_server_is_given_up(self):
        added = (await self.client.post("/api/upload", files={"files": ("physics.pdf", pdf(PHYSICS))})).json()
        document_id = added["documents"][0]["id"]
        await settled(self.client)
        app.state.db.query("UPDATE documents SET status = 'processing', attempts = 3 WHERE id = ?", (document_id,))
        cookies = await self.stop()
        await self.start(cookies)
        documents = await settled(self.client)
        self.assertEqual(documents[0]["status"], "failed")
        self.assertIn("several times", documents[0]["error"])


class FreshPageTest(unittest.IsolatedAsyncioTestCase):
    async def test_browsers_always_get_the_current_scripts(self):
        import hashlib
        import re
        async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            page = await client.get("/")
            self.assertEqual(page.headers["cache-control"], "no-cache")
            self.assertIn("notewise_key=", page.headers.get("set-cookie", ""))  # a new visitor still gets a key
            assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
            own = [a for a in assets if not a.startswith("/static/vendor/") and a.split("?")[0].endswith((".js", ".css"))]
            self.assertTrue(any(a.startswith("/static/pages.js?v=") for a in own))
            for asset in own:
                path, version = asset.split("?v=")
                with open("public/" + path.removeprefix("/static/"), "rb") as file:
                    self.assertEqual(version, hashlib.sha256(file.read()).hexdigest()[:12])
                response = await client.get(asset)
                self.assertEqual(response.status_code, 200)
                self.assertIn("immutable", response.headers["cache-control"])
            self.assertEqual((await client.get("/static/core.js")).headers["cache-control"], "no-cache")


if __name__ == "__main__":
    unittest.main()
