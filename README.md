# Notewise

**[Open Notewise in your browser](https://notewise-study.onrender.com/)**

Notewise turns your class notes into exam practice. Upload a PDF or a photo of your notes to get multiple-choice questions, theory questions, or a list of topics to revise. If your notes contain enough formulas and values, you can also get numerical problems with worked solutions.

You can ask follow-up questions about the material. Each question is searched two ways at once: by meaning (a local Model2Vec model with the sqlite-vec vector database) and by exact words and numbers (BM25 keyword ranking with SQLite FTS5). The two rankings are merged with Reciprocal Rank Fusion, duplicates are removed, and up to eight passages go to Gemini with recent chat messages. Practice modes instead take passages spread across every uploaded file.

Arithmetic that Gemini requests runs in Python, math and tables are rendered in the chat, and you can open the supporting passage behind each citation. Numbers that match neither a retrieved passage nor a calculation are listed for you to check.

## Running and testing

```
pip install -r requirements.txt
OPENAI_API_KEY=... OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai OPENAI_MODEL=gemini-3.5-flash-lite uvicorn app:app
python -m unittest discover -s tests
node --test tests/test_render.js
```

The `OPENAI_*` names refer to the OpenAI-compatible request format; the hosted app points them at Gemini. `NOTEWISE_REASONING_EFFORT` (default `medium`) sets Gemini's thinking level for numerical questions.

## Limitations

- **Reading and searching notes.** Blurry photos, handwriting, and equations can be misread, and complex tables (merged cells, no borders with long text) can lose structure. OCR and the embedding model are set up for English. Search can return related passages that do not answer the question. Double-check formulas and exact terminology against the cited pages.
- **Accuracy.** Answers can contain mistakes. Python makes the arithmetic exact, but the model can still choose the wrong values or formula, and the number check cannot tell whether a real number was used in the wrong place. Suggested topics reflect the uploaded material. Check your syllabus when deciding what to revise.
- **Upload limits.** You can upload up to 10 PDF, PNG, JPEG, or WebP files at once, up to 20 MB each. PDFs can have up to 80 pages and must open without a password.
- **Temporary storage.** The service holds up to 30 documents across all users. A restart clears them, so keep your original notes.
- **AI availability.** Everyone using the hosted app shares its Gemini quota. If the quota runs out or Gemini is busy, question generation may be temporarily unavailable.
