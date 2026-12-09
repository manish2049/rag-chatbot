# Notewise

**[Open Notewise in your browser](https://notewise-study.onrender.com/)**

Notewise turns your class notes into exam practice.

- **My Documents** keeps your PDFs and images until you delete them.
- **Practice** offers multiple choice, numerical and theory questions at three difficulty levels, marked in the app.
- **Create Exam Paper** builds 30-mark mid-semester and 50-mark end-semester papers, with PDF question paper, answer key and solutions.
- **My Results** records every attempt, with charts; delete one or all.
- **Ask Notewise** answers questions from your notes with citations.

Search combines meaning (Model2Vec + sqlite-vec) with exact words and numbers (BM25, SQLite FTS5), merged by Reciprocal Rank Fusion. Numerical answers are computed in Python, not taken from the model.

## Permanent storage

Set `DATABASE_URL` to a Postgres connection string (for example a free [Neon](https://neon.tech) database) to keep data permanently. Without it, data is saved to `data/notewise.db` (set `NOTEWISE_DATA_DIR` to move it), which survives restarts on your own computer but **not** on Render's free plan. Tables are created and migrated at startup. The search index is rebuilt from stored embeddings when needed.

There are no logins: each browser holds a private access key (Settings → Your account).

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
- **Upload limits.** Up to 10 files at once, 20 MB and 80 PDF pages each, 30 documents per browser, and 300 MB in total (`NOTEWISE_MAX_STORAGE_MB`).
- **Access.** Anyone who can open the site can use it, which spends your Gemini quota and storage. Losing the browser's cookies without a saved access key loses access to that data.
- **PDF math.** Downloaded PDFs write fractions on one line, such as (1/2)mv². Printing from the browser keeps full equation layout.
- **AI availability.** Everyone using the hosted app shares its Gemini quota.
