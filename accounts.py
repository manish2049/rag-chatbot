"""There are no logins: each browser holds a private random key, and sees only its own data."""
import hashlib
import json
import secrets
import uuid

from fastapi import Request, Response

from db import now

COOKIE = "notewise_key"
DEFAULTS = {"name": "", "institution": "", "difficulty": "medium", "count": 5}


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def set_cookie(request: Request, response: Response, key: str):
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie(COOKIE, key, max_age=2 * 365 * 24 * 3600, httponly=True, samesite="lax", secure=secure)


def find(db, key: str):
    rows = db.query("SELECT id, settings FROM users WHERE key_hash = ?", (_hash(key),)) if key else []
    return {"id": rows[0]["id"], "settings": {**DEFAULTS, **json.loads(rows[0]["settings"])}} if rows else None


def current_user(request: Request, response: Response) -> dict:
    db = request.app.state.db
    user = find(db, request.cookies.get(COOKIE, ""))
    if user:
        return user
    key, user_id = secrets.token_urlsafe(32), uuid.uuid4().hex
    db.query("INSERT INTO users VALUES (?, ?, ?, ?)", (user_id, _hash(key), "{}", now()))
    set_cookie(request, response, key)
    return {"id": user_id, "settings": dict(DEFAULTS)}
