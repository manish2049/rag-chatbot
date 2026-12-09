import os
import unittest
from unittest.mock import patch

import pymupdf as fitz
import httpx

from tests import settled

import library
import tests  # noqa: F401  (temporary data folder)
from app import app
from vector_store import NoSearchableText


def pdf(*pages):
    with fitz.open() as document:
        for text in pages:
            document.new_page().insert_text((50, 60), text)
        return document.tobytes()


class VectorRetrievalTest(unittest.IsolatedAsyncioTestCase):
    async def test_semantic_ranking_sources_and_document_scope(self):
        question = "Where do doctors work?"
        pages = (
            "Carbon dioxide is absorbed by leaves during photosynthesis.",
            "Igneous rocks form as molten material cools underground.",
            "A symphony is music usually written in four movements.",
            "A physician treats patients at a hospital.",
        )
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                async def upload(name, content):
                    response = await client.post("/api/upload", files={"files": (name, content, "application/pdf")})
                    document_id = response.raise_for_status().json()["documents"][0]["id"]
                    await settled(client)
                    return document_id

                notes = await upload("study.pdf", pdf(*pages))
                other = await upload("unselected.pdf", pdf(*([question + " In hospitals alongside other healthcare professionals."] * 12)))
                response = await client.post("/api/chat", json={"message": question, "document_ids": [notes]})
                sources = response.raise_for_status().json()["sources"]
                self.assertEqual((sources[0]["name"], sources[0]["page"]), ("study.pdf", 4))
                self.assertEqual({s["name"] for s in sources}, {"study.pdf"})

                combined = await client.post("/api/chat", json={"message": question, "document_ids": [notes, other]})
                results = combined.raise_for_status().json()["sources"]
                # The twelve identical pages count once, leaving room for distinct passages.
                self.assertEqual(len(results), 5)
                self.assertEqual(sum(s["name"] == "unselected.pdf" for s in results), 1)
                self.assertEqual(results[0]["name"], "unselected.pdf")
                stale = await client.post("/api/chat", json={"message": question, "document_ids": [notes, "missing"]})
                self.assertEqual(stale.status_code, 400)

                empty_query = await client.post("/api/chat", json={"message": "💡", "document_ids": [notes]})
                self.assertEqual(empty_query.status_code, 400)

                # Fail the second document during indexing, after the first insert.
                app.state.index.max_documents = 4  # the in-memory index already holds both uploads
                with self.assertRaises(NoSearchableText):
                    app.state.index.add_documents([
                        ("valid", [{"page": 1, "text": pages[0]}], 1),
                        ("unsearchable", [{"page": 1, "text": "💡"}], 1),
                    ])
                with patch.object(library, "MAX_DOCS", 4):
                    await upload("third.pdf", pdf(pages[1]))
                    await upload("fourth.pdf", pdf(pages[1]))
                    full = await client.post("/api/upload", files={"files": ("extra.pdf", pdf(pages[0]))})
                self.assertEqual(full.status_code, 400)
