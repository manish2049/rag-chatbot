# Notewise

**[Open Notewise in your browser](https://notewise-study.onrender.com/)**

Upload your class notes. Notewise reads them and turns them into exam practice: multiple-choice,
numerical and theory questions you answer in the app, full university-style exam papers you can
download, and a record of how you are doing.

Every answer is grounded in your own material, and every number in a worked solution is computed in
Python rather than guessed by a language model.

---

## What you can do

### My Documents

Upload PDFs and photos of your notes (PDF, PNG, JPG, WEBP). Notewise extracts the text, keeping
tables as rows and exponents intact, and runs OCR on scanned pages and photographs.

- Your files stay until you delete them, and come back after a restart or on another device.
- See each file's type, size, page count, upload date and processing status.
- Preview the original, inspect the extracted text passage by passage, or delete a document. Deleting
  removes the file, its text, its embeddings and its keyword index, and leaves your results untouched.

### Practice

Three kinds of practice, each with a difficulty level and a question count you choose:

| Type | What you get |
|---|---|
| **MCQ** | Four options, one correct, marked instantly with an explanation |
| **Numerical** | A calculation to work out; your final answer is checked against a Python result, allowing sensible rounding |
| **Theory** | A written answer, marked by the model against a reference answer and the source passage |

You can narrow a set to one topic or chapter. Questions appear one at a time with a progress bar and
answered markers, or all at once if you prefer. Written answers come back with what you got right,
what you missed, what was wrong and how to improve.

### Create Exam Paper

Build a mid-semester (30 marks) or end-semester (50 marks) paper from your own material, in three steps:

1. **Choose the material** — which documents, and optionally which topics.
2. **Shape the paper** — difficulty, and how many MCQ, numerical and theory questions. Notewise works
   out the marks per question so the total lands exactly on 30 or 50. If your mix cannot add up, it
   says why and offers one that does. A paper is never saved with the wrong total.
3. **Add a heading** and generate.

The finished paper can be attempted online, printed, or downloaded as three separate PDFs: the
**question paper**, the **answer key**, and **full solutions** with worked steps and source references.

### My Results

Every attempt is saved on its own, so re-sitting a set never overwrites an earlier score.

- Marks, percentage, time taken, and counts of correct, partly correct, incorrect and unattempted.
- Charts of your score over time, and your performance by difficulty, question type and topic.
- Open any past attempt to see each question, your answer, the correct answer, the explanation and
  the marks awarded.
- Filter to practice or exams. Delete a single result, or clear the whole history behind a typed
  confirmation. Deleting results never touches your documents or question sets.

### Ask Notewise

Ask anything about your uploaded material and get an answer drawn from it, with the passages it came
from. Click a citation to read the supporting text. Arithmetic is run in Python and shown; any number
that matches neither a retrieved passage nor a calculation is flagged for you to check.

### Settings

Your name, your institution for exam headings, and your default difficulty and question count.
There are no logins — each browser holds a private access key, which you can view and paste into
another browser to reach the same documents and results.

---

## How it works

**Hybrid retrieval.** Every question is searched two ways at once: by meaning, using a local
[Model2Vec](https://github.com/MinishLab/model2vec) embedding model with
[sqlite-vec](https://github.com/asg017/sqlite-vec); and by exact words and numbers, using BM25
ranking in SQLite's FTS5. The two rankings are merged with Reciprocal Rank Fusion, duplicates are
dropped, and the surviving passages go to the model. Keyword search catches the exact codes,
decimals and formulas that vector search alone tends to miss.

**Numerical accuracy.** PDF tables keep their rows, and `10²³` stays `10^23` rather than becoming
`1023`. When a calculation is needed, the model calls a Python tool that evaluates the expression
with exact decimal arithmetic — parsed from an abstract syntax tree, never `eval`. Generated
numerical questions are only accepted if their calculation checks out and uses values present in the
material.

**Maths that renders.** Answers and questions are rendered with KaTeX, so equations appear as
equations rather than raw LaTeX, while ordinary amounts like `$5` stay as text.

**Where things are stored.** Documents, extracted text, embeddings, question sets and results live in
Postgres (or a local SQLite file). The search index is rebuilt from the stored embeddings after a
restart, so nothing is ever re-embedded unnecessarily.

---

## Running it yourself

```bash
pip install -r requirements.txt
OPENAI_API_KEY=your-gemini-key \
OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai \
OPENAI_MODEL=gemini-3.5-flash-lite \
uvicorn app:app
```

Then open <http://127.0.0.1:8000>. Install [Tesseract](https://github.com/tesseract-ocr/tesseract)
to read scanned pages and photographs.

### Configuration

| Variable | What it does |
|---|---|
| `OPENAI_API_KEY` | Your Gemini API key. Without it, uploads and search work but questions cannot be generated. |
| `OPENAI_BASE_URL` | The API endpoint. The names are `OPENAI_*` because Gemini is called through its OpenAI-compatible interface. |
| `OPENAI_MODEL` | The model, for example `gemini-3.5-flash-lite`. |
| `DATABASE_URL` | A Postgres connection string. **Set this in production.** |
| `NOTEWISE_DATA_DIR` | Where the SQLite file lives when `DATABASE_URL` is unset. Defaults to `data/`. |
| `NOTEWISE_MAX_STORAGE_MB` | Total upload budget, default 300. |
| `NOTEWISE_REASONING_EFFORT` | Gemini's thinking level for numerical work, default `medium`. |

### Permanent storage

Set `DATABASE_URL` to a Postgres connection string — a free [Neon](https://neon.tech) database works
well. Without it, data is written to a local SQLite file, which survives restarts on your own
computer but **not** on a host with an ephemeral filesystem such as Render's free plan. Tables are
created and migrated automatically at startup.

### Tests

```bash
python -m unittest discover -s tests   # 38 tests: extraction, retrieval, calculation, API
node --test tests/test_render.js       # 9 tests: Markdown and maths rendering
```

---

## Limitations

- **Reading notes.** Blurry photos, handwriting and equations can be misread, and complex tables
  (merged cells, or borderless ones with long text) can lose their structure. OCR and the embedding
  model are set up for English.
- **Accuracy.** Python makes the arithmetic exact, but the model can still pick the wrong values or
  formula, and the number check cannot tell whether a real number was used in the wrong place. Check
  anything important against the cited page.
- **Upload limits.** 10 files at a time, 20 MB and 80 PDF pages each, 30 documents per browser, and
  300 MB in total.
- **Access.** Anyone who can open the site can use it, which spends the Gemini quota and storage.
  Clearing your browser's cookies without having saved your access key loses access to that data.
- **PDF maths.** Downloaded PDFs write fractions on one line, such as `(1/2)mv²`. Printing from the
  browser keeps full equation layout.
- **Shared quota.** Everyone using the hosted app shares its Gemini quota.

## Built with

Python · FastAPI · Pydantic · Uvicorn · PyMuPDF · Pillow · Tesseract OCR · Model2Vec · sqlite-vec ·
SQLite FTS5 · PostgreSQL (psycopg) · Google Gemini · KaTeX · markdown-it · Docker · Render · Neon
