"""PakkaCode web server: stores assignments and attempts, serves the web app.

It never executes student code and never trusts a score sent by a browser. It issues the
random seed after the code is locked, keeps answers write-once, and hands the raw attempt
to the teacher's browser, which rebuilds the viva and marks it again.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "engine"), str(ROOT / "server")]

import examiner            # noqa: E402
import sample_class        # noqa: E402
import store               # noqa: E402
import pakka_engine     # noqa: E402

AI_PER_DAY = int(os.environ.get("AI_DAILY_LIMIT", "300"))
AI_PER_VISITOR = int(os.environ.get("AI_VISITOR_LIMIT", "20"))
MAX_TURNS = 2

app = FastAPI(title="PakkaCode", version=pakka_engine.ENGINE_VERSION)
store.init()


class NewAssignment(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    checks: str = Field(min_length=1, max_length=4000)
    seconds: int = Field(default=90, ge=0, le=600)
    max_attempts: int = Field(default=2, ge=0, le=20)


class NewAttempt(BaseModel):
    code: str = Field(max_length=12)
    name: str = Field(min_length=1, max_length=80)
    roll: str = Field(min_length=1, max_length=40)
    source: str = Field(min_length=1, max_length=pakka_engine.MAX_SOURCE_CHARS)


class Answer(BaseModel):
    question: str = Field(pattern=r"^q\d{1,2}$")
    text: str = Field(default="", max_length=600)
    seconds: int = Field(default=0, ge=0, le=86400)
    away: int = Field(default=0, ge=0, le=9999)


class Facts(BaseModel):
    line: int
    text: str = Field(max_length=400)
    call: str = Field(max_length=400)
    normal: str = Field(max_length=600)
    without: str = Field(max_length=600)


class Explanation(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    lang: Literal["en", "hi", "te"] = "en"
    facts: Facts


class PracticeExplanation(Explanation):
    source: str = Field(min_length=1, max_length=pakka_engine.MAX_SOURCE_CHARS)
    earlier: list[dict] = Field(default_factory=list, max_length=1)


class Finish(BaseModel):
    claimed: int = Field(ge=0, le=100)


class TeacherReview(BaseModel):
    note: str = Field(default="", max_length=1000)
    reviewed: bool = False


def visitor(request: Request):
    return request.client.host if request.client else "unknown"


def owned(con, code, key):
    row = con.execute("SELECT * FROM assignments WHERE code = ?", (code.upper(),)).fetchone()
    if not row:
        raise HTTPException(404, "no_assignment")
    if not store.matches(key, row["key_hash"]):
        raise HTTPException(403, "wrong_key")
    return row


def open_attempt(con, attempt, token):
    row = con.execute("SELECT * FROM attempts WHERE id = ?", (attempt,)).fetchone()
    if not row or not store.matches(token, row["token_hash"]):
        raise HTTPException(404, "no_attempt")
    if row["finished"]:
        raise HTTPException(409, "already_finished")
    return row


def ask_examiner(who, source, facts, turns, text, lang):
    """Spend one AI call if limits allow; otherwise leave it to the teacher."""
    if not examiner.enabled():
        return None
    with store.db() as con:
        if not (store.spend(con, who, "ai", AI_PER_VISITOR) and store.spend(con, "*", "ai", AI_PER_DAY)):
            return None
    return examiner.review(source, facts.model_dump(), turns, text, lang)


@app.get("/api/config")
def config():
    return {"ai": examiner.enabled(), "engine": store.ENGINE_ID}


@app.post("/api/assignments", status_code=201)
def create_assignment(body: NewAssignment, request: Request):
    try:
        pakka_engine.parse_checks(body.checks)      # parses literals only, runs nothing
    except pakka_engine.VivaError as exc:
        raise HTTPException(422, {"error": exc.code, "params": exc.params})
    with store.db() as con:
        if not store.spend(con, visitor(request), "create", 100):
            raise HTTPException(429, "too_many")
        code, key = store.add_assignment(con, body.title.strip(), body.description.strip(), body.checks.strip(),
                                         body.seconds, body.max_attempts)
    return {"code": code, "key": key}


@app.post("/api/sample-class", status_code=201)
def create_sample(request: Request):
    """Each visitor gets a private copy, so nobody edits anybody else's demo."""
    with store.db() as con:
        if not store.spend(con, visitor(request), "sample", 30):
            raise HTTPException(429, "too_many")
        code, key = sample_class.create(con)
    return {"code": code, "key": key}


@app.get("/api/assignments/{code}")
def read_assignment(code: str):
    with store.db() as con:
        row = con.execute("SELECT * FROM assignments WHERE code = ?", (code.upper(),)).fetchone()
    if not row:
        raise HTTPException(404, "no_assignment")
    return dict({k: row[k] for k in ("code", "title", "description", "checks", "seconds", "max_attempts", "sample")},
                engine=store.ENGINE_ID)


@app.delete("/api/assignments/{code}", status_code=204)
def delete_assignment(code: str, x_teacher_key: str = Header(default="")):
    with store.db() as con:
        owned(con, code, x_teacher_key)
        con.execute("DELETE FROM assignments WHERE code = ?", (code.upper(),))


@app.get("/api/assignments/{code}/attempts")
def list_attempts(code: str, x_teacher_key: str = Header(default="")):
    with store.db() as con:
        owned(con, code, x_teacher_key)
        rows = con.execute("SELECT * FROM attempts WHERE code = ? ORDER BY roll, created", (code.upper(),)).fetchall()
    return [store.attempt_json(r) for r in rows]


@app.patch("/api/assignments/{code}/attempts/{attempt}")
def review_attempt(code: str, attempt: str, body: TeacherReview, x_teacher_key: str = Header(default="")):
    with store.db() as con:
        owned(con, code, x_teacher_key)
        done = con.execute("UPDATE attempts SET note = ?, reviewed = ? WHERE id = ? AND code = ?",
                           (body.note, int(body.reviewed), attempt, code.upper()))
        if not done.rowcount:
            raise HTTPException(404, "no_attempt")
    return {"ok": True}


@app.post("/api/attempts", status_code=201)
def begin_attempt(body: NewAttempt):
    code, roll = body.code.upper(), body.roll.strip().upper()
    with store.db() as con:
        con.execute("BEGIN IMMEDIATE")                 # so two tabs cannot both take the last attempt
        row = con.execute("SELECT * FROM assignments WHERE code = ?", (code,)).fetchone()
        if not row:
            raise HTTPException(404, "no_assignment")
        used = con.execute("SELECT COUNT(*) FROM attempts WHERE code = ? AND roll = ?", (code, roll)).fetchone()[0]
        if row["max_attempts"] and used >= row["max_attempts"]:
            raise HTTPException(409, "no_attempts_left")
        attempt, token, seed = store.add_attempt(con, code, body.name.strip(), roll, body.source)
    return {"id": attempt, "token": token, "seed": seed}


@app.post("/api/attempts/{attempt}/answers")
def save_answer(attempt: str, body: Answer, x_attempt_token: str = Header(default="")):
    with store.db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = open_attempt(con, attempt, x_attempt_token)
        answers = json.loads(row["answers"])
        if body.question in answers:
            raise HTTPException(409, "already_answered")
        answers[body.question] = {"text": body.text, "seconds": body.seconds, "away": body.away}
        con.execute("UPDATE attempts SET answers = ? WHERE id = ?", (json.dumps(answers), attempt))
    return {"ok": True}


@app.post("/api/attempts/{attempt}/explain")
def explain(attempt: str, body: Explanation, request: Request, x_attempt_token: str = Header(default="")):
    with store.db() as con:
        row = open_attempt(con, attempt, x_attempt_token)
    turns = json.loads(row["explanation"])
    if len(turns) >= MAX_TURNS:
        raise HTTPException(409, "already_answered")
    verdict = ask_examiner(visitor(request), row["source"], body.facts, turns, body.text, body.lang)
    with store.db() as con:
        con.execute("BEGIN IMMEDIATE")
        turns = json.loads(open_attempt(con, attempt, x_attempt_token)["explanation"])
        if len(turns) >= MAX_TURNS:
            raise HTTPException(409, "already_answered")
        turns.append({"text": body.text, "lang": body.lang, "review": verdict})
        con.execute("UPDATE attempts SET explanation = ? WHERE id = ?", (json.dumps(turns), attempt))
    return {"review": verdict, "more": bool(verdict) and len(turns) < MAX_TURNS}


@app.post("/api/attempts/{attempt}/finish")
def finish(attempt: str, body: Finish, x_attempt_token: str = Header(default="")):
    with store.db() as con:
        open_attempt(con, attempt, x_attempt_token)
        con.execute("UPDATE attempts SET finished = ?, claimed = ? WHERE id = ?", (time.time(), body.claimed, attempt))
    return {"ok": True}


@app.post("/api/practice/explain")
def practice_explain(body: PracticeExplanation, request: Request):
    """Practice mode stores nothing: the code and the words are used for one reply."""
    turns = [{"text": str(t.get("text", ""))[:1500], "review": {"follow_up": str(t.get("follow_up", ""))[:500]}}
             for t in body.earlier]
    verdict = ask_examiner(visitor(request), body.source, body.facts, turns, body.text, body.lang)
    return {"review": verdict, "more": bool(verdict) and not turns}


PYTHON_CDN = "https://cdn.jsdelivr.net/pyodide/"
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self' 'wasm-unsafe-eval' " + PYTHON_CDN,
    "connect-src 'self' https://fonts.googleapis.com https://fonts.gstatic.com " + PYTHON_CDN,
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src https://fonts.gstatic.com",
    "img-src 'self' data:",
    "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'self'",
])


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = CSP
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    return response


@app.get("/engine.py")
def engine_source():
    """The exact bytes this server started with, so ENGINE_ID always describes them."""
    return Response(store.ENGINE, media_type="text/x-python; charset=utf-8")


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
