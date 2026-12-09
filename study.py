"""Practice sets, examination papers, attempts, results and settings."""
from __future__ import annotations

import json
import os
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

import accounts
from accounts import current_user
from db import now
from library import ensure_indexed
from llm import ModelError
from pdfs import render_pdf
from questions import EXAMS, LABELS, PRACTICE_MARKS, generate, mark, plan_marks
from vector_store import DocumentUnavailable, NoSearchableText

router = APIRouter(prefix="/api")
Difficulty = Literal["easy", "medium", "hard"]
PRIVATE_FIELDS = ("correct", "answer", "explanation", "source", "context")


class SetRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=30)
    topics: str = Field(default="", max_length=500)
    difficulty: Difficulty = "medium"


class PracticeRequest(SetRequest):
    type: Literal["mcq", "numerical", "theory"]
    count: int = Field(ge=1, le=20)


class Counts(BaseModel):
    mcq: int = Field(ge=0, le=40)
    numerical: int = Field(ge=0, le=40)
    theory: int = Field(ge=0, le=40)


class Marks(BaseModel):
    mcq: float = Field(gt=0, le=20, multiple_of=0.5)
    numerical: float = Field(gt=0, le=20, multiple_of=0.5)
    theory: float = Field(gt=0, le=20, multiple_of=0.5)


class PlanRequest(BaseModel):
    exam_type: Literal["mid", "end"]
    counts: Counts
    marks: Marks | None = None


class ExamRequest(SetRequest, PlanRequest):
    institution: str = Field(default="", max_length=120)


class Answer(BaseModel):
    id: str = Field(max_length=40)
    choice: int | None = Field(default=None, ge=0, le=3)
    final: str = Field(default="", max_length=100)
    text: str = Field(default="", max_length=8000)


class AttemptRequest(BaseModel):
    answers: list[Answer] = Field(default_factory=list, max_length=40)
    time_taken: int = Field(default=0, ge=0, le=7 * 24 * 3600)


class Settings(BaseModel):
    name: str = Field(default="", max_length=60)
    institution: str = Field(default="", max_length=120)
    difficulty: Difficulty = "medium"
    count: int = Field(default=5, ge=1, le=20)


class Restore(BaseModel):
    key: str = Field(min_length=20, max_length=100)


def _require_model():
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(400, "This needs a configured language model. Add a Gemini API key (OPENAI_API_KEY).")


# --- question sets ---------------------------------------------------------

def _passages(app, user, request: SetRequest, numeric: bool, limit: int) -> tuple[list[dict], list[dict]]:
    documents = ensure_indexed(app, user, request.document_ids)
    ids = [d["id"] for d in documents]
    topics = [t.strip() for t in re.split(r"[,;\n]", request.topics) if t.strip()][:8]
    index = app.state.index
    if topics:
        found = [p for t in topics for p in index.search(ids, t, max(4, limit // len(topics)))]
    else:
        found = index.overview(ids, limit)
        if numeric:
            found += index.overview(ids, 8, numeric=True)
    return list({p["text"]: p for p in found}.values())[:30], documents


async def _create(app, user, request: SetRequest, kind: str, title: str, slots, duration: int, meta: dict):
    _require_model()
    wanted = sum(len(marks) for _, _, marks in slots)
    try:
        passages, documents = await run_in_threadpool(
            _passages, app, user, request, any(t == "numerical" for _, t, _ in slots), 20)
    except DocumentUnavailable:
        raise HTTPException(400, "Some selected documents are no longer available.")
    except NoSearchableText as exc:
        raise HTTPException(400, str(exc)) from exc
    if not passages:
        raise HTTPException(400, "No readable material was found in the selected documents.")
    try:
        questions = await generate(app.state.client, passages, slots, request.difficulty, request.topics)
    except ModelError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    if not questions:
        raise HTTPException(502, "No usable questions could be made from this material. Try other topics or types.")
    if kind == "exam" and len(questions) < wanted:
        # An examination is never saved with the wrong total.
        raise HTTPException(422, f"Your material supported only {len(questions)} of {wanted} questions, so the paper "
                                 "would not reach its total marks. Add material, widen the topics, or change the mix.")
    if len(questions) < wanted:
        meta["warning"] = f"Your material supported {len(questions)} of the {wanted} questions requested."
    meta["documents"] = [{"id": d["id"], "name": d["name"]} for d in documents]
    set_id = uuid.uuid4().hex
    total = sum(q["marks"] for q in questions)

    def save():
        with app.state.db.tx() as run:
            run("INSERT INTO question_sets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (set_id, user["id"], kind, title, request.difficulty, request.topics, duration, total,
                 json.dumps(meta), now()))
            for position, q in enumerate(questions, 1):
                body = {k: q[k] for k in ("question", "options", "correct", "answer", "unit", "explanation",
                                          "topic", "section", "source")}
                run("INSERT INTO questions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (uuid.uuid4().hex, set_id, position, q["type"], q["marks"], q["source_document_id"],
                     json.dumps(body), q["context"]))

    await run_in_threadpool(save)
    return await run_in_threadpool(_public, app.state.db, user, set_id)


def load_set(db, user, set_id: str) -> dict:
    rows = db.query("SELECT * FROM question_sets WHERE id = ? AND user_id = ?", (set_id, user["id"]))
    if not rows:
        raise HTTPException(404, "That question set was not found.")
    found = rows[0]
    questions = db.query("SELECT * FROM questions WHERE set_id = ? ORDER BY position", (set_id,))
    meta = json.loads(found.pop("meta"))
    found.pop("user_id")
    return {**found, **meta, "questions": [
        {**json.loads(q["body"]), "id": q["id"], "number": q["position"], "type": q["type"], "marks": q["marks"],
         "context": q["context"]} for q in questions]}


def _public(db, user, set_id: str) -> dict:
    """A set as the student sees it before submitting: no answers or explanations."""
    found = load_set(db, user, set_id)
    found["questions"] = [{k: v for k, v in q.items() if k not in PRIVATE_FIELDS} for q in found["questions"]]
    return found


@router.post("/sets/practice")
async def practice(body: PracticeRequest, request: Request, user: dict = Depends(current_user)):
    slots = [(LABELS[body.type], body.type, [PRACTICE_MARKS[body.type]] * body.count)]
    title = f"{LABELS[body.type].removesuffix(' Questions')} practice"
    if body.topics.strip():
        title += f": {body.topics.strip()[:60]}"
    return await _create(request.app, user, body, body.type, title, slots, 0, {})


@router.post("/exam/plan")
def plan(body: PlanRequest):
    return plan_marks(body.exam_type, body.counts.model_dump(), body.marks.model_dump() if body.marks else None)


@router.post("/sets/exam")
async def exam(body: ExamRequest, request: Request, user: dict = Depends(current_user)):
    planned = plan_marks(body.exam_type, body.counts.model_dump(), body.marks.model_dump() if body.marks else None)
    if not planned["valid"]:
        raise HTTPException(400, planned["error"])
    slots = [(f"Section {'ABC'[i]} – {row['label']}", row["type"], row["marks"]) for i, row in enumerate(planned["rows"])]
    instructions = ["Answer all questions.", "The marks for each question are shown in brackets.",
                    "Show all working and units in numerical answers."]
    if body.counts.numerical == 0:
        instructions.pop()
    meta = {"institution": body.institution.strip(), "exam_type": body.exam_type, "instructions": instructions}
    return await _create(request.app, user, body, "exam", EXAMS[body.exam_type][0], slots, planned["duration"], meta)


@router.get("/sets")
def sets(request: Request, user: dict = Depends(current_user)):
    rows = request.app.state.db.query(
        "SELECT id, kind, title, difficulty, total_marks, created_at FROM question_sets WHERE user_id = ? "
        "ORDER BY created_at DESC, id LIMIT 100", (user["id"],))
    return {"sets": rows}


@router.get("/sets/{set_id}")
def get_set(set_id: str, request: Request, user: dict = Depends(current_user)):
    return _public(request.app.state.db, user, set_id)


@router.get("/sets/{set_id}/pdf")
def pdf(set_id: str, request: Request, kind: Literal["paper", "key", "solutions"] = "paper",
        user: dict = Depends(current_user)):
    found = load_set(request.app.state.db, user, set_id)
    with request.app.state.extract_lock:  # PyMuPDF is not thread safe.
        data = render_pdf(found, kind)
    name = f"notewise-{found.get('exam_type') or found['kind']}-{kind}.pdf"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/sets/{set_id}/key")
def key(set_id: str, request: Request, user: dict = Depends(current_user)):
    found = load_set(request.app.state.db, user, set_id)
    for q in found["questions"]:
        q.pop("context")
    return found


# --- attempts and results ---------------------------------------------------

@router.post("/sets/{set_id}/attempts")
async def attempt(set_id: str, body: AttemptRequest, request: Request, user: dict = Depends(current_user)):
    db = request.app.state.db
    found = await run_in_threadpool(load_set, db, user, set_id)
    answers = {a.id: a.model_dump() for a in body.answers}
    if any(q["type"] != "mcq" and (answers.get(q["id"], {}).get("text") or answers.get(q["id"], {}).get("final"))
           for q in found["questions"]):
        _require_model()
    try:
        results = await mark(request.app.state.client, found["questions"], answers)
    except ModelError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    attempt_id = uuid.uuid4().hex
    count = {s: sum(r["status"] == s for r in results.values())
             for s in ("correct", "partial", "incorrect", "unattempted")}

    def save():
        with db.tx() as run:
            run("INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (attempt_id, user["id"], set_id, now(), body.time_taken, len(results), count["correct"],
                 count["partial"], count["incorrect"], count["unattempted"], found["total_marks"],
                 sum(r["awarded"] for r in results.values())))
            for q in found["questions"]:
                given, result = answers.get(q["id"], {}), results[q["id"]]
                run("INSERT INTO answers VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (attempt_id, q["id"], given.get("choice"), given.get("final", ""), given.get("text", ""),
                     result["awarded"], result["status"], json.dumps(result["feedback"])))
        return _result(db, user, attempt_id)

    return await run_in_threadpool(save)


def _summary(row: dict) -> dict:
    meta = json.loads(row.pop("meta"))
    row["documents"] = meta.get("documents", [])
    row["percentage"] = round(100 * row["score"] / row["total_marks"], 1) if row["total_marks"] else 0
    return row


SUMMARY = ("SELECT a.id, a.set_id, a.created_at, a.time_taken, a.total_questions, a.correct, a.partial, a.incorrect, "
           "a.unattempted, a.total_marks, a.score, s.title, s.kind, s.difficulty, s.topics, s.meta "
           "FROM attempts a JOIN question_sets s ON s.id = a.set_id WHERE a.user_id = ?")


def _existing(db, user, documents: list[dict]) -> list[dict]:
    kept = {r["id"] for r in db.query("SELECT id FROM documents WHERE user_id = ?", (user["id"],))}
    return [{**d, "deleted": d["id"] not in kept} for d in documents]


def _result(db, user, attempt_id: str) -> dict:
    rows = db.query(SUMMARY + " AND a.id = ?", (user["id"], attempt_id))
    if not rows:
        raise HTTPException(404, "That result was not found.")
    result = _summary(rows[0])
    result["documents"] = _existing(db, user, result["documents"])
    answers = db.query("SELECT q.id, q.position, q.type, q.marks, q.body, n.choice, n.final, n.text, n.awarded, "
                       "n.status, n.feedback FROM answers n JOIN questions q ON q.id = n.question_id "
                       "WHERE n.attempt_id = ? ORDER BY q.position", (attempt_id,))
    result["questions"] = [{**json.loads(a.pop("body")), **a, "number": a["position"],
                            "feedback": json.loads(a["feedback"])} for a in answers]
    return result


@router.get("/results")
def results(request: Request, user: dict = Depends(current_user)):
    db = request.app.state.db
    attempts = [_summary(r) for r in db.query(SUMMARY + " ORDER BY a.created_at DESC, a.id", (user["id"],))]
    performance = db.query(
        "SELECT q.type, q.body, n.awarded, q.marks FROM answers n JOIN questions q ON q.id = n.question_id "
        "JOIN attempts a ON a.id = n.attempt_id WHERE a.user_id = ?", (user["id"],))

    def ratio(pairs):
        totals: dict = {}
        for label, awarded, marks in pairs:
            entry = totals.setdefault(label, [0.0, 0.0, 0])
            entry[0] += awarded
            entry[1] += marks
            entry[2] += 1
        return [{"label": k, "percentage": round(100 * a / m, 1), "count": n} for k, (a, m, n) in totals.items()]

    percentages = [a["percentage"] for a in attempts]
    by_difficulty = ratio((a["difficulty"], a["score"], a["total_marks"]) for a in attempts)
    topics = ratio((json.loads(p["body"])["topic"], p["awarded"], p["marks"]) for p in performance)
    return {"attempts": attempts, "stats": {
        "quizzes": sum(a["kind"] != "exam" for a in attempts), "exams": sum(a["kind"] == "exam" for a in attempts),
        "average": round(sum(percentages) / len(percentages), 1) if percentages else None,
        "highest": max(percentages, default=None),
        "overall": ratio(("all", a["score"], a["total_marks"]) for a in attempts),
        "by_difficulty": sorted(by_difficulty, key=lambda r: ["easy", "medium", "hard"].index(r["label"])),
        "by_type": ratio((p["type"], p["awarded"], p["marks"]) for p in performance),
        "by_topic": sorted(topics, key=lambda r: (-r["count"], r["label"]))[:10]}}


@router.get("/results/{attempt_id}")
def result(attempt_id: str, request: Request, user: dict = Depends(current_user)):
    return _result(request.app.state.db, user, attempt_id)


@router.delete("/results/{attempt_id}")
def delete_result(attempt_id: str, request: Request, user: dict = Depends(current_user)):
    with request.app.state.db.tx() as run:
        if not run("SELECT 1 AS x FROM attempts WHERE id = ? AND user_id = ?", (attempt_id, user["id"])):
            raise HTTPException(404, "That result was not found.")
        run("DELETE FROM answers WHERE attempt_id = ?", (attempt_id,))
        run("DELETE FROM attempts WHERE id = ?", (attempt_id,))
    return {"deleted": 1}


@router.delete("/results")
def delete_all(request: Request, confirm: str = "", user: dict = Depends(current_user)):
    if confirm != "DELETE":
        raise HTTPException(400, "Clearing all results needs explicit confirmation.")
    with request.app.state.db.tx() as run:
        count = run("SELECT count(*) AS n FROM attempts WHERE user_id = ?", (user["id"],))[0]["n"]
        run("DELETE FROM answers WHERE attempt_id IN (SELECT id FROM attempts WHERE user_id = ?)", (user["id"],))
        run("DELETE FROM attempts WHERE user_id = ?", (user["id"],))
    return {"deleted": count}


# --- settings and the private browser key -------------------------------------

@router.get("/me")
def me(request: Request, user: dict = Depends(current_user)):
    return {"settings": user["settings"]}


@router.put("/settings")
def save_settings(body: Settings, request: Request, user: dict = Depends(current_user)):
    request.app.state.db.query("UPDATE users SET settings = ? WHERE id = ?", (body.model_dump_json(), user["id"]))
    return {"settings": body.model_dump()}


@router.get("/account/key")
def account_key(request: Request, user: dict = Depends(current_user)):
    key = request.cookies.get(accounts.COOKIE)
    if not key:
        raise HTTPException(400, "Reload the page, then try again.")
    return Response(json.dumps({"key": key}), media_type="application/json", headers={"Cache-Control": "no-store"})


@router.post("/account/restore")
def restore(body: Restore, request: Request, response: Response):
    if not accounts.find(request.app.state.db, body.key.strip()):
        raise HTTPException(400, "That access key was not recognised.")
    accounts.set_cookie(request, response, body.key.strip())
    return {"restored": True}
