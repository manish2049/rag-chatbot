"""My Documents, practice, exam papers, results and settings, end to end through the API."""
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import httpx
import pymupdf
from PIL import Image, ImageDraw, ImageFont

import library
from app import app
from pdfs import rich
from questions import matches, plan_marks
from tests.corpus import PHYSICS, REPORT, pdf
from tests import settled
from tests.fake_gemini import respond


def picture() -> bytes:
    image = Image.new("RGB", (900, 240), "white")
    ImageDraw.Draw(image).text((30, 80), "Ohm law: V = I x R", fill="black", font=ImageFont.load_default(56))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class PlanTest(unittest.TestCase):
    def test_totals_are_exact_and_invalid_mixes_get_a_valid_suggestion(self):
        for exam, total, mcq, numerical, theory in [("mid", 30, 5, 3, 2), ("end", 50, 10, 4, 4), ("end", 50, 0, 7, 0),
                                                    ("mid", 30, 30, 0, 0), ("mid", 30, 15, 0, 0), ("end", 50, 7, 2, 3)]:
            with self.subTest(exam=exam, mix=(mcq, numerical, theory)):
                plan = plan_marks(exam, {"mcq": mcq, "numerical": numerical, "theory": theory})
                self.assertTrue(plan["valid"], plan)
                self.assertEqual(sum(sum(r["marks"]) for r in plan["rows"]), total)
                self.assertEqual([r["count"] for r in plan["rows"]], [n for n in (mcq, numerical, theory) if n])
        example = plan_marks("mid", {"mcq": 5, "numerical": 3, "theory": 2})
        self.assertEqual([r["marks"] for r in example["rows"]], [[1] * 5, [5] * 3, [5] * 2])
        for exam, mix in [("mid", (40, 0, 0)), ("end", (0, 1, 1)), ("mid", (0, 20, 0)), ("mid", (0, 0, 0))]:
            with self.subTest(invalid=mix):
                plan = plan_marks(exam, dict(zip(("mcq", "numerical", "theory"), mix)))
                self.assertFalse(plan["valid"])
                self.assertTrue(plan["error"])
                self.assertTrue(plan_marks(exam, plan["suggestion"])["valid"])
        wrong = plan_marks("mid", {"mcq": 5, "numerical": 3, "theory": 2}, {"mcq": 1, "numerical": 5, "theory": 4})
        self.assertIn("add up to 28", wrong["error"])


class AnswerTest(unittest.TestCase):
    def test_rounding_units_fractions_and_signs(self):
        for given, expected in [("12.17", "12.1673003802"), ("12.2 %", "12.1673003802"), ("23.04 J", "23.04"),
                                ("-195.8", "-195.8"), ("1/3", "0.333333333333"), ("1,240", "1240"), ("5 m/s^2", "5")]:
            self.assertTrue(matches(given, expected), given)
        for given, expected in [("12", "12.1673003802"), ("195.8", "-195.8"), ("0.5*4.5*3.2", "7.2"), ("", "1"),
                                ("about five", "5"), ("2 or 5", "5")]:
            self.assertFalse(matches(given, expected), given)

    def test_pdf_text_has_no_raw_latex(self):
        out = rich(r"$\frac{230}{5}=46$, $ \sqrt{x_1^2} $, \(a_{ij}\), $$12.5\% \times v$$ costs $5 to $10, 10^23, H_2O, $mv$, $\frac{1}{2}mv^2$")
        for raw in ("\\frac", "\\sqrt", "$$", "\\(", "\\times", "^23", "$mv$"):
            self.assertNotIn(raw, out)
        for expected in ("230/5=46", "<sub>1</sub>", "<sup>2</sup>", "12.5% × v", "$5 to $10", "(1/2)mv<sup>2</sup>", "10<sup>23</sup>", "H<sub>2</sub>O"):
            self.assertIn(expected, out)


class PlatformTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.mkdtemp()
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "k", "OPENAI_MODEL": "gemini-test",
                                           "OPENAI_BASE_URL": "https://g.invalid/v1", "NOTEWISE_DATA_DIR": self.folder})
        self.env.start()
        self.prompts, self.cookies, self.lifespan = [], None, None
        if os.getenv("DATABASE_URL"):
            from db import Database
            db = Database()
            db.query("TRUNCATE users CASCADE")
            db.close()
        await self.start()

    async def start(self):
        """Start (or restart) the server, keeping the same browser cookie."""
        def model(request):
            body = json.loads(request.content)
            self.prompts.append(body)
            return httpx.Response(200, json=respond(body))

        self.lifespan = app.router.lifespan_context(app)
        await self.lifespan.__aenter__()
        app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(model))
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", cookies=self.cookies)

    async def stop(self):
        self.cookies = self.client.cookies
        await app.state.client.aclose()
        await self.client.aclose()
        await self.lifespan.__aexit__(None, None, None)

    async def asyncTearDown(self):
        await self.stop()
        self.env.stop()
        shutil.rmtree(self.folder, ignore_errors=True)

    async def get(self, url):
        return (await self.client.get(url)).raise_for_status().json()

    async def post(self, url, body):
        response = await self.client.post(url, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def upload(self, *files):
        response = await self.client.post("/api/upload", files=[("files", f) for f in files])
        ids = [d["id"] for d in response.raise_for_status().json()["documents"]]
        current = {d["id"]: d for d in await settled(self.client)}
        return [current[i] for i in ids]

    async def practice(self, ids, kind, count=3, difficulty="medium"):
        return await self.post("/api/sets/practice", {"type": kind, "document_ids": ids, "count": count, "difficulty": difficulty})

    def count(self, table):
        return app.state.db.query(f"SELECT count(*) AS n FROM {table}")[0]["n"]

    async def test_documents_persist_across_restart_and_delete_cleanly(self):
        files = [("report.pdf", pdf(REPORT)), ("physics.pdf", pdf(PHYSICS))]
        if shutil.which("tesseract"):
            files += [("note.png", picture())]
        added = await self.upload(*files)
        self.assertTrue(all(d["status"] == "ready" and d["size"] and d["created_at"] for d in added))
        await self.stop()
        await self.start()
        listed = (await self.get("/api/documents"))["documents"]
        self.assertEqual({d["id"] for d in listed}, {d["id"] for d in added})
        # The restarted index is rebuilt from stored embeddings, without embedding again.
        report, physics = added[0]["id"], added[1]["id"]
        with patch.object(app.state.index, "embed", side_effect=AssertionError("re-embedded")):
            await self.upload(files[0])
            answer = await self.post("/api/chat", {"message": "What does ZX-4471 mean?", "document_ids": [report, physics]})
        self.assertIn("ZX-4471", answer["sources"][0]["passage"])
        original = await self.client.get(f"/api/documents/{report}/file")
        self.assertEqual((original.content, original.headers["content-type"]), (files[0][1], "application/pdf"))
        self.assertTrue((await self.get(f"/api/documents/{report}"))["passages"])

        before = self.count("chunks")
        mine = app.state.db.query("SELECT count(*) AS n FROM chunks WHERE document_id = ?", (report,))[0]["n"]
        (await self.client.delete(f"/api/documents/{report}")).raise_for_status()
        self.assertEqual(self.count("chunks"), before - mine)
        self.assertEqual(self.count("files"), len(files) - 1)
        index = app.state.index.db
        for sql in ("SELECT count(*) FROM chunks WHERE document_id = ?", "SELECT count(*) FROM passages WHERE document_id = ?"):
            self.assertEqual(index.execute(sql, (report,)).fetchone()[0], 0)
        self.assertEqual(index.execute("SELECT count(*) FROM keywords").fetchone()[0],
                         index.execute("SELECT count(*) FROM chunks").fetchone()[0])
        self.assertEqual((await self.client.get(f"/api/documents/{report}/file")).status_code, 404)
        self.assertEqual((await self.client.post("/api/chat", json={"message": "x y", "document_ids": [report]})).status_code, 400)
        await self.post("/api/chat", {"message": "boiling point of nitrogen", "document_ids": [physics]})
        await self.stop()
        await self.start()
        self.assertNotIn(report, [d["id"] for d in (await self.get("/api/documents"))["documents"]])

    async def test_bad_files_do_not_affect_good_ones(self):
        mixed = await self.client.post("/api/upload", files=[("files", ("a.pdf", pdf(PHYSICS))), ("files", ("b.pdf", b"%PDF broken"))])
        self.assertEqual(mixed.status_code, 200)
        self.assertIn("could not read", mixed.json()["warnings"][0])
        await settled(self.client)
        statuses = {d["name"]: d["status"] for d in (await self.get("/api/documents"))["documents"]}
        self.assertEqual(statuses, {"a.pdf": "ready", "b.pdf": "failed"})
        with patch.object(library, "MAX_DOCS", 2):
            full = await self.client.post("/api/upload", files={"files": ("c.pdf", pdf(REPORT))})
        self.assertIn("limit", full.json()["detail"])

    async def test_practice_hides_answers_marks_them_and_keeps_every_attempt(self):
        ids = [d["id"] for d in await self.upload(("physics.pdf", pdf(PHYSICS)))]
        for level, word in [("easy", "EASY"), ("medium", "MEDIUM"), ("hard", "HARD")]:
            await self.practice(ids, "mcq", 1, level)
            self.assertIn(word, self.prompts[-1]["messages"][-1]["content"])
        sets = {kind: await self.practice(ids, kind) for kind in ("mcq", "numerical", "theory")}
        for kind, found in sets.items():
            self.assertEqual(len(found["questions"]), 3, kind)
            for q in found["questions"]:
                self.assertFalse({"correct", "answer", "explanation", "source", "context"} & set(q))
        key = {k: (await self.get(f"/api/sets/{s['id']}/key"))["questions"] for k, s in sets.items()}

        mcq = [{"id": key["mcq"][0]["id"], "choice": 0}, {"id": key["mcq"][1]["id"], "choice": 2}]
        first = await self.post(f"/api/sets/{sets['mcq']['id']}/attempts", {"answers": mcq, "time_taken": 42})
        self.assertEqual((first["score"], first["total_marks"], first["correct"], first["incorrect"], first["unattempted"]), (1, 3, 1, 1, 1))
        self.assertEqual(first["questions"][0]["source"]["name"], "physics.pdf")

        numeric = key["numerical"]
        calls = len(self.prompts)
        second = await self.post(f"/api/sets/{sets['numerical']['id']}/attempts", {"answers": [
            {"id": numeric[0]["id"], "final": f"{numeric[0]['answer']} J"}, {"id": numeric[1]["id"], "final": "1"}]})
        self.assertEqual((second["score"], second["correct"], second["incorrect"]), (5, 1, 1))
        self.assertEqual(len(self.prompts), calls, "numbers are marked in Python")
        self.assertIn("Calculated with Python", second["questions"][0]["explanation"])
        method = await self.post(f"/api/sets/{sets['numerical']['id']}/attempts",
                                 {"answers": [{"id": numeric[0]["id"], "final": "1", "text": "E = 0.5 m v^2"}]})
        self.assertEqual(method["score"], 4.5, "a wrong answer can never get full marks")

        third = await self.post(f"/api/sets/{sets['theory']['id']}/attempts",
                                {"answers": [{"id": key["theory"][0]["id"], "text": "No outside force."}]})
        self.assertEqual((third["partial"], third["score"]), (1, 3))
        self.assertEqual(third["questions"][0]["feedback"]["missed"], "External forces.")

        await self.post(f"/api/sets/{sets['mcq']['id']}/attempts", {"answers": mcq[:1]})
        await self.stop()
        await self.start()
        data = await self.get("/api/results")
        self.assertEqual(len(data["attempts"]), 5)
        self.assertEqual(data["stats"]["quizzes"], 5)
        self.assertEqual({r["label"] for r in data["stats"]["by_type"]}, {"mcq", "numerical", "theory"})
        self.assertTrue(data["stats"]["by_topic"])
        again = await self.get(f"/api/results/{first['id']}")
        self.assertEqual(again["questions"], first["questions"])

        # Delete one result: only it and its answers go.
        answers = self.count("answers")
        (await self.client.delete(f"/api/results/{first['id']}")).raise_for_status()
        self.assertEqual((self.count("attempts"), self.count("answers")), (4, answers - 3))
        self.assertEqual((await self.client.get(f"/api/results/{first['id']}")).status_code, 404)
        self.assertEqual((await self.client.delete("/api/results")).status_code, 400)
        kept = {t: self.count(t) for t in ("documents", "chunks", "files", "question_sets", "questions")}
        (await self.client.delete("/api/results?confirm=DELETE")).raise_for_status()
        self.assertEqual((self.count("attempts"), self.count("answers")), (0, 0))
        self.assertEqual({t: self.count(t) for t in kept}, kept)
        await self.stop()
        await self.start()
        self.assertEqual((await self.get("/api/results"))["attempts"], [])

    async def test_deleting_a_document_keeps_its_results(self):
        ids = [d["id"] for d in await self.upload(("physics.pdf", pdf(PHYSICS)))]
        found = await self.practice(ids, "mcq", 1)
        done = await self.post(f"/api/sets/{found['id']}/attempts", {"answers": []})
        (await self.client.delete(f"/api/documents/{ids[0]}")).raise_for_status()
        review = await self.get(f"/api/results/{done['id']}")
        self.assertTrue(review["documents"][0]["deleted"])
        self.assertEqual(app.state.db.query("SELECT context FROM questions")[0]["context"], "")

    async def test_exams_have_exact_totals_and_download_as_pdf(self):
        ids = [d["id"] for d in await self.upload(("physics.pdf", pdf(PHYSICS)))]
        for exam, total, counts, level in [("mid", 30, (5, 3, 2), "easy"), ("end", 50, (10, 4, 4), "hard")]:
            with self.subTest(exam=exam):
                body = {"exam_type": exam, "document_ids": ids, "difficulty": level, "institution": "Test University",
                        "counts": dict(zip(("mcq", "numerical", "theory"), counts))}
                paper = await self.post("/api/sets/exam", body)
                self.assertEqual(sum(q["marks"] for q in paper["questions"]), total)
                self.assertEqual(tuple(sum(q["type"] == t for q in paper["questions"]) for t in ("mcq", "numerical", "theory")), counts)
                self.assertEqual(len({q["question"] for q in paper["questions"]}), sum(counts))
                self.assertIn(level.upper(), self.prompts[-1]["messages"][-1]["content"])
                texts = {}
                for kind in ("paper", "key", "solutions"):
                    response = await self.client.get(f"/api/sets/{paper['id']}/pdf?kind={kind}")
                    self.assertEqual(response.headers["content-type"], "application/pdf")
                    with pymupdf.open("pdf", response.content) as document:
                        texts[kind] = "".join(p.get_text() for p in document)
                    for raw in ("\\frac", "\\sqrt", "\\times", "$", "**mv"):
                        self.assertNotIn(raw, texts[kind])
                self.assertIn("Test University", texts["paper"])
                self.assertIn("Section C", texts["paper"])
                self.assertNotIn("Answer:", texts["paper"])
                self.assertNotIn("Calculated with Python", texts["paper"])
                self.assertIn("Calculated with Python", texts["solutions"])
                done = await self.post(f"/api/sets/{paper['id']}/attempts", {"answers": []})
                self.assertEqual((done["total_marks"], done["unattempted"]), (total, sum(counts)))
        self.assertEqual((await self.get("/api/results"))["stats"]["exams"], 2)
        bad = await self.client.post("/api/sets/exam", json={"exam_type": "mid", "document_ids": ids,
                                     "counts": {"mcq": 1, "numerical": 1, "theory": 0}})
        self.assertEqual(bad.status_code, 400)
        only_mcq = await self.post("/api/sets/exam", {"exam_type": "mid", "document_ids": ids,
                                   "counts": {"mcq": 15, "numerical": 0, "theory": 0}})
        self.assertEqual({q["section"] for q in only_mcq["questions"]}, {"Section A – Multiple Choice Questions"})

    async def test_short_material_never_saves_a_wrong_exam(self):
        ids = [d["id"] for d in await self.upload(("physics.pdf", pdf(PHYSICS)))]
        with patch("tests.fake_gemini.question", return_value={}):
            short = await self.client.post("/api/sets/exam", json={"exam_type": "mid", "document_ids": ids,
                                           "counts": {"mcq": 5, "numerical": 3, "theory": 2}})
        self.assertIn(short.status_code, (422, 502))
        self.assertEqual(self.count("question_sets"), 0)

    async def test_another_browser_sees_and_deletes_nothing_and_the_key_restores(self):
        ids = [d["id"] for d in await self.upload(("physics.pdf", pdf(PHYSICS)))]
        found = await self.practice(ids, "mcq", 1)
        done = await self.post(f"/api/sets/{found['id']}/attempts", {"answers": []})
        key = (await self.get("/api/account/key"))["key"]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as other:
            self.assertEqual((await other.get("/api/documents")).json()["documents"], [])
            for method, url in [("GET", f"/api/documents/{ids[0]}"), ("GET", f"/api/documents/{ids[0]}/file"),
                                ("DELETE", f"/api/documents/{ids[0]}"), ("GET", f"/api/sets/{found['id']}"),
                                ("GET", f"/api/sets/{found['id']}/key"), ("GET", f"/api/sets/{found['id']}/pdf"),
                                ("GET", f"/api/results/{done['id']}"), ("DELETE", f"/api/results/{done['id']}")]:
                self.assertEqual((await other.request(method, url)).status_code, 404, url)
            await other.delete("/api/results?confirm=DELETE")
            self.assertEqual((await other.post("/api/chat", json={"message": "energy", "document_ids": ids})).status_code, 400)
            (await other.post("/api/account/restore", json={"key": key})).raise_for_status()
            self.assertEqual(len((await other.get("/api/documents")).json()["documents"]), 1)
            self.assertEqual(len((await other.get("/api/results")).json()["attempts"]), 1)
        saved = await self.client.put("/api/settings", json={"name": "Asha", "difficulty": "hard", "count": 8})
        saved.raise_for_status()
        await self.stop()
        await self.start()
        self.assertEqual((await self.get("/api/me"))["settings"]["name"], "Asha")
