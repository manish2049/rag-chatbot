import unittest

from ingest import extract
from tests.corpus import PHYSICS, QUESTIONS, REPORT, pdf
from vector_store import PassageIndex, keyword_query, terms


class TermsTest(unittest.TestCase):
    def test_numbers_signs_percentages_and_symbols_survive(self):
        self.assertEqual(terms("-4.22%"), ["n4d22", "negn4d22", "n4d22pct"])
        self.assertEqual(terms("1,240")[0], "n1240")
        self.assertNotEqual(terms("12.5"), terms("125"))
        self.assertIn("10p23", terms("10^23"))
        self.assertIn("h2o", terms("H_2O"))
        self.assertIn("zx4471", terms("ZX-4471"))
        self.assertIn("photosynthesis", terms("photo-\nsynthesis"))

    def test_query_syntax_cannot_break_fts(self):
        self.assertNotIn('""', keyword_query('what is "x" AND (y OR NEAR*) : -5?'))


class HybridTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = PassageIndex(10)
        documents = [(name, *extract(pdf(pages), name)) for name, pages in
                     [("report.pdf", REPORT), ("physics.pdf", PHYSICS)]]
        cls.ids = [d["id"] for d in cls.index.add_documents(documents)]

    @classmethod
    def tearDownClass(cls):
        cls.index.close()

    def test_every_question_type_reaches_its_passage(self):
        for category, question, name, page, value in QUESTIONS:
            with self.subTest(category=category):
                results = self.index.search(self.ids, question, limit=4)
                hit = [r for r in results if (r["name"], r["page"]) == (name, page)]
                self.assertTrue(hit, [(r["name"], r["page"]) for r in results])
                self.assertIn(value, " ".join(hit[0]["text"].split()))

    def test_both_retrievers_run_and_their_best_hits_survive_fusion(self):
        question = "Which shipment failed with ZX-4471?"
        with self.index.lock:
            vector = self.index.vector_search(self.ids, question)
            keyword = self.index.keyword_search(self.ids, question)
            texts = {i: r["text"] for i, r in self.index._rows(vector[:2] + keyword[:2]).items()}
        results = self.index.search(self.ids, question)
        self.assertEqual({k for r in results for k in r["retrieval"]}, {"vector", "keyword"})
        self.assertTrue(set(texts.values()) <= {r["text"] for r in results})
        self.assertIn("keyword", results[0]["retrieval"])
        self.assertIn("vector", results[0]["retrieval"])
        self.assertEqual(len({r["text"] for r in results}), len(results))

    def test_multi_document_question_uses_both_files(self):
        results = self.index.search(self.ids, "Compare the declared dividend with the Avogadro constant", limit=4)
        self.assertEqual({r["name"] for r in results}, {"report.pdf", "physics.pdf"})

    def test_follow_up_uses_the_previous_question(self):
        results = self.index.search(self.ids, "and what about its units?", limit=3,
                                    context="What is the Avogadro constant?")
        self.assertIn(("physics.pdf", 2), [(r["name"], r["page"]) for r in results])

    def test_overview_covers_every_file_and_prefers_numbers(self):
        passages = self.index.overview(self.ids, 8)
        self.assertEqual({p["name"] for p in passages}, {"report.pdf", "physics.pdf"})
        numeric = self.index.overview(self.ids, 12, numeric=True)
        self.assertNotIn("Photosynthesis", " ".join(p["text"] for p in numeric))

    def test_identical_upload_is_not_embedded_again(self):
        index = PassageIndex(1)
        document = ("a.pdf", [{"page": 1, "text": "Osmosis moves water."}], 1, "digest")
        first = index.add_documents([document])
        index.model.encode = lambda *_: self.fail("embedded twice")
        self.assertEqual(index.add_documents([document])[0]["id"], first[0]["id"])
        self.assertEqual(index.db.execute("SELECT count(*) FROM chunks").fetchone()[0], 1)
        index.close()
