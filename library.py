"""My Documents: persistent uploads, preview, deletion, and loading them into the search index."""
from __future__ import annotations

import hashlib
import logging
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from accounts import current_user
from db import now
from ingest import extract
from vector_store import DocumentUnavailable

log = logging.getLogger("notewise.library")
router = APIRouter(prefix="/api")

MAX_FILE = 20 * 1024 * 1024
MAX_DOCS = 30
TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}
FIELDS = "id, name, kind, size, pages, characters, status, error, created_at"


def storage_limit() -> int:
    return int(os.getenv("NOTEWISE_MAX_STORAGE_MB", "300")) * 1024 * 1024


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\x89PNG"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def owned(db, user: dict, document_id: str) -> dict:
    rows = db.query(f"SELECT {FIELDS} FROM documents WHERE id = ? AND user_id = ?", (document_id, user["id"]))
    if not rows:
        raise HTTPException(404, "That document no longer exists.")
    return rows[0]


def ensure_indexed(app, user: dict, document_ids: list[str]) -> list[dict]:
    """Check ownership and load any document not yet in the search index, using stored embeddings."""
    ids = list(dict.fromkeys(document_ids))
    marks = ",".join("?" for _ in ids)
    rows = app.state.db.query(
        f"SELECT id, name FROM documents WHERE user_id = ? AND status = 'ready' AND id IN ({marks})",
        (user["id"], *ids))
    if not ids or len(rows) != len(ids):
        raise DocumentUnavailable
    for row in rows:
        if not app.state.index.has(row["id"]):
            chunks = app.state.db.query(
                "SELECT page, text, embedding FROM chunks WHERE document_id = ? ORDER BY position", (row["id"],))
            app.state.index.load(row["id"], row["name"],
                                 [(c["page"], c["text"], bytes(c["embedding"]) if c["embedding"] else None)
                                  for c in chunks])
    return rows


def _process(app, user: dict, name: str, data: bytes, warnings: list[str]) -> dict:
    """Store one file, then extract and embed it. Failures are recorded on that document only."""
    db, kind = app.state.db, sniff(data)
    if not data:
        raise HTTPException(400, f"{name}: this file is empty.")
    if not kind:
        raise HTTPException(400, f"{name}: could not read this file. Use a PDF, PNG, JPG, or WEBP file.")
    digest = hashlib.sha256(data).hexdigest()
    with db.tx() as run:
        same = run(f"SELECT {FIELDS} FROM documents WHERE user_id = ? AND name = ? AND hash = ?",
                   (user["id"], name, digest))
        if same and same[0]["status"] == "ready":
            return same[0]  # Already processed: no re-extraction and no re-embedding.
        if same:
            run("DELETE FROM documents WHERE id = ?", (same[0]["id"],))
        if run("SELECT count(*) AS n FROM documents WHERE user_id = ?", (user["id"],))[0]["n"] >= MAX_DOCS:
            raise HTTPException(400, f"The document limit of {MAX_DOCS} has been reached. Delete a document first.")
        if run("SELECT coalesce(sum(size), 0) AS n FROM documents")[0]["n"] + len(data) > storage_limit():
            raise HTTPException(400, "Storage is full. Delete a document to free space.")
        document_id = uuid.uuid4().hex
        run("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (document_id, user["id"], name, kind, len(data), digest, 0, 0, "processing", "", now()))
        run("INSERT INTO files VALUES (?, ?)", (document_id, data))
    try:
        with app.state.extract_lock:
            chunks, pages = extract(data, name, warnings)
        rows = app.state.index.embed(chunks)
        if not rows:
            raise HTTPException(400, f"{name}: no text could be indexed. Try a clearer document with English text.")
        with db.tx() as run:
            # The user may delete a document while it is still processing; drop the work quietly.
            if not run("SELECT 1 FROM documents WHERE id = ?", (document_id,)):
                raise HTTPException(400, f"{name}: deleted before processing finished.")
            run.many("INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
                     [(document_id, position, *row) for position, row in enumerate(rows)])
            run("UPDATE documents SET status = 'ready', pages = ?, characters = ? WHERE id = ?",
                (pages, sum(len(r[1]) for r in rows), document_id))
    except Exception as exc:
        message = exc.detail if isinstance(exc, HTTPException) else f"{name}: processing failed."
        if not isinstance(exc, HTTPException):
            log.exception("processing %s failed", name)
        db.query("UPDATE documents SET status = 'failed', error = ? WHERE id = ?", (message, document_id))
        raise HTTPException(400, message) from exc
    return owned(db, user, document_id)


@router.post("/upload")
async def upload(request: Request, files: list[UploadFile] = File(...), user: dict = Depends(current_user)):
    if not files or len(files) > 10:
        raise HTTPException(400, "Upload between 1 and 10 files at a time.")
    documents, warnings, errors = [], [], []
    for file in files:
        data = await file.read(MAX_FILE + 1)
        name = Path(file.filename or "Untitled").name[:200]
        try:
            if len(data) > MAX_FILE:
                raise HTTPException(400, f"{name}: file exceeds the 20 MB limit.")
            documents.append(await run_in_threadpool(_process, request.app, user, name, data, warnings))
        except HTTPException as exc:
            errors.append(exc.detail)  # One bad file does not discard the others.
    if not documents:
        raise HTTPException(400, " ".join(errors))
    unique = list({d["id"]: d for d in documents}.values())
    return {"documents": unique, "warnings": warnings + errors}


@router.get("/documents")
def documents(request: Request, user: dict = Depends(current_user)):
    return {"documents": request.app.state.db.query(
        f"SELECT {FIELDS} FROM documents WHERE user_id = ? ORDER BY created_at DESC, id", (user["id"],))}


@router.get("/documents/{document_id}")
def details(document_id: str, request: Request, user: dict = Depends(current_user)):
    document = owned(request.app.state.db, user, document_id)
    chunks = request.app.state.db.query(
        "SELECT page, text FROM chunks WHERE document_id = ? ORDER BY position", (document_id,))
    return {**document, "passages": chunks}


@router.get("/documents/{document_id}/file")
def original(document_id: str, request: Request, user: dict = Depends(current_user)):
    document = owned(request.app.state.db, user, document_id)
    data = request.app.state.db.query("SELECT data FROM files WHERE document_id = ?", (document_id,))[0]["data"]
    safe = "".join(c if c.isascii() and (c.isalnum() or c in " ._-()") else "_" for c in document["name"])
    return Response(bytes(data), media_type=TYPES[document["kind"]], headers={
        "Content-Disposition": f'inline; filename="{safe}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


@router.delete("/documents/{document_id}")
def delete(document_id: str, request: Request, user: dict = Depends(current_user)):
    db = request.app.state.db
    owned(db, user, document_id)
    with db.tx() as run:
        # Past questions and results stay, but the copied source text goes with the document.
        run("UPDATE questions SET context = '' WHERE source_document_id = ?", (document_id,))
        run("DELETE FROM chunks WHERE document_id = ?", (document_id,))
        run("DELETE FROM files WHERE document_id = ?", (document_id,))
        run("DELETE FROM documents WHERE id = ?", (document_id,))
    request.app.state.index.remove(document_id)
    return {"deleted": document_id}
