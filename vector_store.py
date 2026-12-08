"""Session-scoped semantic search over the passages from uploaded documents."""
import os
import sqlite3
import uuid
from threading import Lock

import sqlite_vec
from huggingface_hub import snapshot_download
from model2vec import StaticModel


MODEL_ID = "minishlab/potion-base-8M"
MODEL_REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"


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
        # A private temporary database gives one worker a bounded-memory, disposable index.
        self.db = sqlite3.connect("", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.enable_load_extension(True)
        try:
            sqlite_vec.load(self.db)
        finally:
            self.db.enable_load_extension(False)
        self.db.execute("CREATE TABLE documents (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
        self.db.execute("""
            CREATE VIRTUAL TABLE passages USING vec0(
                document_id TEXT PARTITION KEY,
                embedding FLOAT[256] DISTANCE_METRIC=cosine,
                +page INTEGER,
                +text TEXT
            )
        """)

    def close(self):
        self.db.close()

    def add_documents(self, documents):
        result = []
        # Publish a whole upload together, including its metadata and embedding rows.
        with self.lock, self.db:
            count = self.db.execute("SELECT count(*) FROM documents").fetchone()[0]
            if count + len(documents) > self.max_documents:
                raise DocumentLimitReached
            for name, chunks, pages in documents:
                doc_id = uuid.uuid4().hex
                self.db.execute("INSERT INTO documents VALUES (?, ?)", (doc_id, name))
                indexed = 0
                for start in range(0, len(chunks), 64):
                    batch = chunks[start:start + 64]
                    vectors = self.model.encode([chunk["text"] for chunk in batch])
                    # Unknown-only text can encode to zero; its cosine distance is undefined.
                    rows = [(doc_id, chunk["page"], chunk["text"], vector.astype("float32").tobytes())
                            for chunk, vector in zip(batch, vectors, strict=True) if vector.any()]
                    indexed += len(rows)
                    self.db.executemany(
                        "INSERT INTO passages (document_id, page, text, embedding) VALUES (?, ?, ?, ?)",
                        rows,
                    )
                if not indexed:
                    raise NoSearchableText(f"{name}: no text could be indexed. Try a clearer document with English text.")
                result.append({"id": doc_id, "name": name, "pages": pages,
                               "characters": sum(len(c["text"]) for c in chunks)})
        return result

    def search(self, document_ids: list[str], question: str, limit: int = 8):
        ids = list(dict.fromkeys(document_ids))
        placeholders = ",".join("?" for _ in ids)
        with self.lock:
            names = dict(self.db.execute(
                f"SELECT id, name FROM documents WHERE id IN ({placeholders})", ids
            ).fetchall())
            if len(names) != len(ids):
                raise DocumentUnavailable
            vector = self.model.encode([question])[0]
            if not vector.any():
                raise NoSearchableText("Please include a topic or question in words.")
            query_vector = vector.astype("float32").tobytes()
            # vec0's k applies to each partition. Merge those neighbors by distance
            # so a multi-document question still gets the global best eight.
            neighbors = []
            for document_id in ids:
                neighbors.extend(self.db.execute(
                    """SELECT document_id, page, text, distance FROM passages
                       WHERE document_id = ? AND embedding MATCH ? AND k = ?
                       ORDER BY distance""",
                    (document_id, query_vector, limit),
                ))
        neighbors.sort(key=lambda row: row["distance"])
        return [{"name": names[row["document_id"]], "page": row["page"], "text": row["text"]}
                for row in neighbors[:limit]]
