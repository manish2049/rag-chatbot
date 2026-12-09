"""Hybrid (BM25 keyword + vector) search index.

The index lives in memory and is rebuilt from the database's stored text and embeddings (see library.py).
"""
import os
import re
import sqlite3
import unicodedata
import uuid
from threading import Lock

import sqlite_vec
from huggingface_hub import snapshot_download
from model2vec import StaticModel


MODEL_ID = "minishlab/potion-base-8M"
MODEL_REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"

RRF_K = 60          # Standard Reciprocal Rank Fusion damping constant.
CANDIDATES = 30     # How deep each retriever looks before fusion.
GUARANTEED = 2      # The best hits of each retriever always survive fusion.

STOPWORDS = frozenset("""a an and are as at be been being but by can could did do does for from had has have how i if in
into is it its me my of on or our please should show so tell than that the their them then there these they this those
to us was we were what when where which who whom why will with would you your give explain describe according document
notes pdf file""".split())

SUPERSCRIPTS = str.maketrans({c: f"^{d}" for c, d in zip("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")})
NUMBER = r"(?<![\w.])-?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?(?!\d)"
TOKEN = re.compile(rf"(?P<power>\d+(?:\.\d+)?\^-?\d+)|(?P<number>{NUMBER})(?P<percent>\s?%)?(?![^\W\d_])|(?P<word>[^\W_]+)")


def terms(text: str) -> list[str]:
    """Search tokens that keep decimals, signs, percentages, exponents and compound terms whole."""
    text = re.sub(r"([^\W\d_]{2,})-\n([^\W\d_]{2,})", r"\1\2 \1-\2", text)  # words hyphenated across lines
    text = unicodedata.normalize("NFKC", text.translate(SUPERSCRIPTS)).replace("\u2212", "-").casefold()
    text = re.sub(r"(?<=\w)_\{?(\w+)\}?", r"\1", text)  # H_2O is searched as h2o
    result = []
    for match in TOKEN.finditer(text):
        if match["power"]:
            result.append(match["power"].replace(".", "d").replace("^-", "pm").replace("^", "p"))
        elif match["number"]:
            value = match["number"].replace(",", "")
            plain = "n" + value.lstrip("-").replace(".", "d")
            result.append(plain)
            if value.startswith("-"):
                result.append("neg" + plain)
            if match["percent"]:
                result.append(plain + "pct")
        else:
            result.append(match["word"])
    # "TCP/IP" or "R-squared" are also searchable as one term.
    for compound in re.findall(r"[^\W_]+(?:[-/][^\W_]+)+", text):
        if re.search(r"[^\W\d_]", compound):
            result.append(re.sub(r"[-/]", "", compound))
    return result


def keyword_query(question: str) -> str:
    words = [t for t in terms(question) if t not in STOPWORDS and (len(t) > 1 or not t.isascii())]
    # Adjacent word pairs add weight to exact phrases such as "net profit margin".
    phrases = [f"{a} {b}" for a, b in zip(words, words[1:])]
    return " OR ".join(f'"{t}"' for t in dict.fromkeys(words[:40] + phrases[:20]))


def _normalized(text: str) -> str:
    return " ".join(text.split()).casefold()


def download_model():
    return snapshot_download(
        repo_id=MODEL_ID,
        revision=MODEL_REVISION,
        allow_patterns=["config.json", "tokenizer.json", "model.safetensors", "README.md"],
    )


class DocumentLimitReached(ValueError):
    pass


class DocumentUnavailable(ValueError):
    pass


class NoSearchableText(ValueError):
    pass


class PassageIndex:
    def __init__(self, max_documents: int):
        self.model = StaticModel.from_pretrained(os.getenv("NOTEWISE_MODEL_DIR") or download_model())
        self.max_documents = max_documents
        self.lock = Lock()
        # A disposable index: the durable copy of every passage and embedding is in db.py.
        self.db = sqlite3.connect("", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.enable_load_extension(True)
        try:
            sqlite_vec.load(self.db)
        finally:
            self.db.enable_load_extension(False)
        self.db.execute("CREATE TABLE documents (id TEXT PRIMARY KEY, name TEXT NOT NULL, hash TEXT, "
                        "pages INTEGER, characters INTEGER)")
        self.db.execute("CREATE TABLE chunks (id INTEGER PRIMARY KEY, document_id TEXT NOT NULL, "
                        "page INTEGER NOT NULL, text TEXT NOT NULL)")
        self.db.execute("CREATE INDEX chunks_document ON chunks (document_id, id)")
        # BM25 keyword index (SQLite's built-in FTS5) and vector index share the chunk ids.
        self.db.execute("CREATE VIRTUAL TABLE keywords USING fts5(terms, tokenize='porter unicode61')")
        self.db.execute("""
            CREATE VIRTUAL TABLE passages USING vec0(
                document_id TEXT PARTITION KEY,
                embedding FLOAT[256] DISTANCE_METRIC=cosine,
                +chunk_id INTEGER
            )
        """)

    def close(self):
        self.db.close()

    def find_document(self, name: str, digest: str):
        """An identical upload (same name and bytes) reuses its existing extraction and embeddings."""
        with self.lock:
            row = self.db.execute("SELECT id, name, pages, characters FROM documents WHERE name = ? AND hash = ?",
                                  (name, digest)).fetchone()
        return dict(row) if row else None

    def embed(self, chunks):
        """Return (page, text, embedding bytes or None) for every searchable chunk."""
        rows = []
        for start in range(0, len(chunks), 64):
            batch = chunks[start:start + 64]
            vectors = self.model.encode([chunk["text"] for chunk in batch])
            for chunk, vector in zip(batch, vectors, strict=True):
                # Unknown-only text can encode to zero; its cosine distance is undefined.
                data = vector.astype("float32").tobytes() if vector.any() else None
                if data or terms(chunk["text"]):
                    rows.append((chunk["page"], chunk["text"], data))
        return rows

    def _insert(self, doc_id, rows):
        for page, text, vector in rows:
            chunk_id = self.db.execute("INSERT INTO chunks (document_id, page, text) VALUES (?, ?, ?)",
                                       (doc_id, page, text)).lastrowid
            self.db.execute("INSERT INTO keywords (rowid, terms) VALUES (?, ?)", (chunk_id, " ".join(terms(text))))
            if vector:
                self.db.execute("INSERT INTO passages (document_id, chunk_id, embedding) VALUES (?, ?, ?)",
                                (doc_id, chunk_id, vector))

    def has(self, doc_id) -> bool:
        with self.lock:
            return bool(self.db.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone())

    def load(self, doc_id, name, rows):
        """Index a stored document without embedding it again."""
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone():
                return
            self.db.execute("INSERT INTO documents VALUES (?, ?, NULL, 0, 0)", (doc_id, name))
            self._insert(doc_id, rows)

    def remove(self, doc_id):
        with self.lock, self.db:
            ids = [r[0] for r in self.db.execute("SELECT id FROM chunks WHERE document_id = ?", (doc_id,))]
            for chunk_id in ids:
                self.db.execute("DELETE FROM keywords WHERE rowid = ?", (chunk_id,))
            self.db.execute("DELETE FROM passages WHERE document_id = ?", (doc_id,))
            self.db.execute("DELETE FROM chunks WHERE document_id = ?", (doc_id,))
            self.db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))

    def add_documents(self, documents):
        """Each document is (name, chunks, pages) with an optional content hash."""
        result = []
        # Publish a whole upload together, including its metadata and index rows.
        with self.lock, self.db:
            count = self.db.execute("SELECT count(*) FROM documents").fetchone()[0]
            for name, chunks, pages, *rest in documents:
                digest = rest[0] if rest else None
                if digest:
                    row = self.db.execute("SELECT id, name, pages, characters FROM documents WHERE name = ? AND hash = ?",
                                          (name, digest)).fetchone()
                    if row:
                        result.append(dict(row))
                        continue
                count += 1
                if count > self.max_documents:
                    raise DocumentLimitReached
                doc_id = uuid.uuid4().hex
                characters = sum(len(c["text"]) for c in chunks)
                self.db.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?)", (doc_id, name, digest, pages, characters))
                rows = self.embed(chunks)
                if not rows:
                    raise NoSearchableText(f"{name}: no text could be indexed. Try a clearer document with English text.")
                self._insert(doc_id, rows)
                result.append({"id": doc_id, "name": name, "pages": pages, "characters": characters})
        return result

    def _names(self, ids):
        placeholders = ",".join("?" for _ in ids)
        names = dict(self.db.execute(f"SELECT id, name FROM documents WHERE id IN ({placeholders})", ids).fetchall())
        if len(names) != len(ids):
            raise DocumentUnavailable
        return names

    def vector_search(self, ids: list[str], question: str, limit: int = CANDIDATES) -> list[int]:
        vector = self.model.encode([question])[0]
        if not vector.any():
            return []
        query_vector = vector.astype("float32").tobytes()
        # vec0's k applies to each partition. Merge those neighbors by distance
        # so a multi-document question still gets the global best matches.
        neighbors = []
        for document_id in ids:
            neighbors.extend(self.db.execute(
                """SELECT chunk_id, distance FROM passages
                   WHERE document_id = ? AND embedding MATCH ? AND k = ?
                   ORDER BY distance""",
                (document_id, query_vector, limit),
            ))
        neighbors.sort(key=lambda row: (row["distance"], row["chunk_id"]))
        return [row["chunk_id"] for row in neighbors[:limit]]

    def keyword_search(self, ids: list[str], question: str, limit: int = CANDIDATES) -> list[int]:
        query = keyword_query(question)
        if not query:
            return []
        placeholders = ",".join("?" for _ in ids)
        rows = self.db.execute(
            f"""SELECT chunks.id FROM keywords JOIN chunks ON chunks.id = keywords.rowid
                WHERE keywords MATCH ? AND chunks.document_id IN ({placeholders})
                ORDER BY bm25(keywords), chunks.id LIMIT ?""",
            (query, *ids, limit),
        )
        return [row[0] for row in rows]

    def search(self, document_ids: list[str], question: str, limit: int = 8, context: str = ""):
        """Run both retrievers and fuse their rankings with Reciprocal Rank Fusion.

        `context` is the previous question, used at half weight to resolve short follow-ups.
        """
        ids = list(dict.fromkeys(document_ids))
        with self.lock:
            names = self._names(ids)
            ranked = [("vector", 1.0, self.vector_search(ids, question)),
                      ("keyword", 1.0, self.keyword_search(ids, question))]
            if not any(hits for _, _, hits in ranked):
                if not keyword_query(question) and not self.model.encode([question])[0].any():
                    raise NoSearchableText("Please include a topic or question in words.")
            if context:
                combined = f"{context}\n{question}"
                ranked += [("vector", 0.5, self.vector_search(ids, combined)),
                           ("keyword", 0.5, self.keyword_search(ids, combined))]
            scores, found, guaranteed = {}, {}, set()
            for kind, weight, hits in ranked:
                for rank, chunk_id in enumerate(hits, 1):
                    scores[chunk_id] = scores.get(chunk_id, 0) + weight / (RRF_K + rank)
                    found.setdefault(chunk_id, set()).add(kind)
                if weight == 1.0:
                    guaranteed.update(hits[:GUARANTEED])
            rows = self._rows(list(scores))
        order = sorted(scores, key=lambda i: (-scores[i], i))
        # Drop repeated passages, including the same text found in two uploads.
        unique, seen = [], []
        for chunk_id in order:
            text = _normalized(rows[chunk_id]["text"])
            if any(text in other for other in seen):
                continue
            seen.append(text)
            unique.append(chunk_id)
        chosen = [i for i in unique if i in guaranteed][:limit]
        # A question spanning several files should see each file that matches its words.
        keyword_hits = {i for i in unique if "keyword" in found[i]}
        for document_id in ids:
            if len(chosen) >= limit:
                break
            if not any(rows[i]["document_id"] == document_id for i in chosen):
                best = next((i for i in unique if i in keyword_hits and rows[i]["document_id"] == document_id), None)
                if best is not None:
                    chosen.append(best)
        chosen += [i for i in unique if i not in chosen][:limit - len(chosen)]
        chosen.sort(key=unique.index)
        return [{"name": names[rows[i]["document_id"]], "document_id": rows[i]["document_id"], "page": rows[i]["page"],
                 "text": rows[i]["text"], "score": round(scores[i], 5), "retrieval": sorted(found[i])}
                for i in chosen]

    def _rows(self, chunk_ids):
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        return {row["id"]: row for row in self.db.execute(
            f"SELECT id, document_id, page, text FROM chunks WHERE id IN ({placeholders})", chunk_ids)}

    def overview(self, document_ids: list[str], limit: int = 12, numeric: bool = False):
        """Passages spread across the selected files, for whole-material tasks such as quizzes.

        A canned request like "create questions from my notes" has no topic to search for.
        """
        ids = list(dict.fromkeys(document_ids))
        with self.lock:
            names = self._names(ids)
            groups = []
            for document_id in ids:
                rows = self.db.execute("SELECT id, document_id, page, text FROM chunks WHERE document_id = ? ORDER BY id",
                                       (document_id,)).fetchall()
                if numeric:  # Prefer the passages that actually hold quantities.
                    rich = [r for r in rows if len(re.findall(NUMBER, r["text"])) >= 2 or "=" in r["text"]]
                    rows = rich or rows
                groups.append(rows)
        chosen, share = [], max(1, limit // len(groups))
        for rows in groups:
            take = min(share, len(rows))
            chosen.extend(rows[int((i + 0.5) * len(rows) / take)] for i in range(take))
        return [{"name": names[r["document_id"]], "document_id": r["document_id"], "page": r["page"],
                 "text": r["text"], "score": 0, "retrieval": ["overview"]} for r in chosen[:max(limit, len(groups))]]
