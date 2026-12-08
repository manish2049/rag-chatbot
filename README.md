# Notewise

**[Open Notewise in your browser](https://notewise-study.onrender.com/)**

Notewise turns your class notes into exam practice. Upload a PDF or a photo of your notes to get multiple-choice questions, theory questions, or a list of topics to revise. If your notes contain enough formulas and values, you can also get numerical problems with worked solutions.

You can ask follow-up questions about the material. Notewise uses a local Model2Vec model to turn each passage and your question into numerical vectors (embeddings). It searches the uploaded documents in a SQLite vector database (sqlite-vec) for up to eight passages with the closest meaning, then sends those excerpts and recent chat messages to Gemini. Each answer includes document and page references so you can check it against your notes.

## Limitations

- **Reading and searching notes.** Blurry photos, handwriting, and equations can be misread. Semantic search can match paraphrases, but it can also return related passages that do not answer the question. Double-check formulas and exact terminology against the cited pages.
- **Accuracy.** Answers and calculations can contain mistakes. Suggested topics reflect the uploaded material. Check your syllabus when deciding what to revise.
- **Upload limits.** You can upload up to 10 PDF, PNG, JPEG, or WebP files at once, up to 20 MB each. PDFs can have up to 80 pages and must open without a password.
- **Temporary storage.** The service holds up to 30 documents across all users. A restart clears them, so keep your original notes.
- **AI availability.** Everyone using the hosted app shares its Gemini quota. If the quota runs out or Gemini is busy, question generation may be temporarily unavailable.
