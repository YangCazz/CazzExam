"""Local study records and server-side grading for original practice."""

from contextlib import closing, contextmanager
from datetime import UTC, datetime
import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

from accounts import active_account, require_same_origin
from content import CONCEPTS, MAPPINGS, QUALIFICATIONS
from practice_content import OPTION_IDS, QUESTIONS, TOPIC_ONLY_QUESTIONS, TOPIC_QUESTIONS
from topic_content import TOPIC_SLUG


DEFAULT_STUDY_DB = Path(__file__).resolve().parent / ".local" / "study.sqlite3"
CONCEPT_BY_SLUG = {
    slug: (concept_id, title, summary)
    for concept_id, slug, title, summary, _aliases, _sections in CONCEPTS
}
CONCEPT_BY_ID = {
    concept_id: (slug, title, summary)
    for slug, (concept_id, title, summary) in CONCEPT_BY_SLUG.items()
}
QUESTION_BY_ID = {
    question.id: question
    for question in (*QUESTIONS, *TOPIC_ONLY_QUESTIONS)
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS study_entry (
    concept_id TEXT PRIMARY KEY,
    saved INTEGER NOT NULL CHECK (saved IN (0, 1)),
    note TEXT NOT NULL CHECK (length(note) <= 2000),
    last_read_at TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS practice_attempt (
    id INTEGER PRIMARY KEY,
    attempt_id TEXT UNIQUE,
    question_id TEXT NOT NULL,
    option_id TEXT NOT NULL,
    correct INTEGER NOT NULL CHECK (correct IN (0, 1)),
    answered_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS practice_attempt_question ON practice_attempt (question_id, id DESC);
"""

router = APIRouter(prefix="/api/v1")


class EntryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    saved: StrictBool | None = None
    note: StrictStr | None = Field(default=None, max_length=2000)
    mark_read: StrictBool | None = None


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    option_id: StrictStr = Field(min_length=1, max_length=16)
    attempt_id: StrictStr | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def timestamp():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def resolve_study_db_path(explicit_path: str | Path | None):
    path = explicit_path or os.environ.get("CAZZEXAM_STUDY_DB") or DEFAULT_STUDY_DB
    return ":memory:" if str(path) == ":memory:" else Path(path).resolve()


@contextmanager
def open_study_db(db_path: str | Path):
    if isinstance(db_path, Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, check_same_thread=False)) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        yield db


@contextmanager
def study_transaction(request: Request):
    if request.method != "GET":
        require_same_origin(request)
    account = active_account(request)
    account_id = account["id"] if account is not None else None
    scope = request.headers.get("x-cazzexam-study-scope")
    if scope is not None and scope != (account_id or "guest"):
        raise HTTPException(409, "账户已切换，请刷新页面后继续。")

    state = request.app.state
    if account_id is not None and state.account_directory is not None:
        with open_study_db(state.account_directory / f"{account_id}.sqlite3") as db, db:
            yield db
        return

    with state.study_lock:
        db = state.study_databases.get(account_id)
        if db is None:
            db = state.study_connections.enter_context(open_study_db(":memory:"))
            state.study_databases[account_id] = db
        with db:
            yield db


def entry_payload(row):
    slug, title, summary = CONCEPT_BY_ID[row["concept_id"]]
    return {
        "slug": slug,
        "saved": bool(row["saved"]),
        "note": row["note"],
        "last_read_at": row["last_read_at"],
        "title": title,
        "summary": summary,
    }


def question_summary(question):
    return {
        "id": question.id,
        "slug": question.slug,
        "concept_title": CONCEPT_BY_SLUG[question.slug][1],
        "prompt": question.prompt,
    }


def study_snapshot(db):
    rows = db.execute("""
        SELECT concept_id, saved, note, last_read_at
        FROM study_entry
        WHERE saved = 1 OR note <> '' OR last_read_at IS NOT NULL
        ORDER BY updated_at DESC, concept_id
    """).fetchall()
    stats = db.execute("SELECT COUNT(*) AS answered, COALESCE(SUM(correct), 0) AS correct FROM practice_attempt")
    latest_wrong = db.execute("""
        SELECT question_id, answered_at
        FROM practice_attempt
        WHERE id IN (SELECT MAX(id) FROM practice_attempt GROUP BY question_id) AND correct = 0
        ORDER BY id DESC
    """).fetchall()
    return {
        "entries": [entry_payload(row) for row in rows if row["concept_id"] in CONCEPT_BY_ID],
        "practice": dict(stats.fetchone()),
        "review": [
            {**question_summary(QUESTION_BY_ID[row["question_id"]]), "last_answered_at": row["answered_at"]}
            for row in latest_wrong if row["question_id"] in QUESTION_BY_ID
        ],
    }


@router.get("/study")
def study(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with study_transaction(request) as db:
        db.execute("BEGIN")
        return study_snapshot(db)


@router.get("/study/export")
def export_study(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with study_transaction(request) as db:
        db.execute("BEGIN")
        snapshot = study_snapshot(db)
        attempts = db.execute("""
            SELECT question_id, option_id, correct, answered_at
            FROM practice_attempt ORDER BY id
        """).fetchall()
        return {
            **snapshot,
            "attempts": [{**dict(row), "correct": bool(row["correct"])} for row in attempts],
            "exported_at": timestamp(),
        }


@router.patch("/study/{slug}")
def patch_study(slug: str, patch: EntryPatch, request: Request, response: Response):
    concept = CONCEPT_BY_SLUG.get(slug)
    if concept is None:
        raise HTTPException(404, "没有找到这个概念")
    changes = patch.model_dump(exclude_unset=True)
    if None in changes.values() or (patch.saved is None and patch.note is None and not patch.mark_read):
        raise HTTPException(422, "请提供要保存的学习记录")

    response.headers["Cache-Control"] = "no-store"
    concept_id, _, _ = concept
    note = patch.note
    if note is not None and not note.strip():
        note = ""
    with study_transaction(request) as db:
        updated_at = timestamp()
        row = db.execute("""
            INSERT INTO study_entry (concept_id, saved, note, last_read_at, updated_at)
            VALUES (:concept_id, COALESCE(:saved, 0), COALESCE(:note, ''), :last_read_at, :updated_at)
            ON CONFLICT(concept_id) DO UPDATE SET
                saved = COALESCE(:saved, study_entry.saved),
                note = COALESCE(:note, study_entry.note),
                last_read_at = COALESCE(:last_read_at, study_entry.last_read_at),
                updated_at = excluded.updated_at
            RETURNING concept_id, saved, note, last_read_at
        """, {
            "concept_id": concept_id,
            "saved": patch.saved,
            "note": note,
            "last_read_at": updated_at if patch.mark_read else None,
            "updated_at": updated_at,
        }).fetchone()
        return entry_payload(row)


@router.get("/practice")
def practice(slug: str | None = Query(default=None, max_length=120),
             question: str | None = Query(default=None, max_length=120),
             qualification: str | None = Query(default=None, max_length=40),
             topic: str | None = Query(default=None, max_length=120)):
    if qualification is not None and qualification not in QUALIFICATIONS:
        raise HTTPException(422, "未知的考试视角")
    if slug is not None and slug not in CONCEPT_BY_SLUG:
        raise HTTPException(404, "没有找到这个概念")
    if question is not None and question not in QUESTION_BY_ID:
        raise HTTPException(404, "没有找到这道练习")
    if topic is not None and topic != TOPIC_SLUG:
        raise HTTPException(404, "没有找到这个专题")
    if question is not None:
        bank = (QUESTION_BY_ID[question],)
    elif slug is not None:
        bank = QUESTIONS
    elif topic is not None:
        bank = TOPIC_QUESTIONS
    elif qualification is not None:
        concept_ids = {concept_id for concept_id, scope, _ in MAPPINGS if scope == qualification}
        bank = tuple(item for item in QUESTIONS if CONCEPT_BY_SLUG[item.slug][0] in concept_ids)
    else:
        bank = QUESTIONS
    return {"questions": [
        {
            **question_summary(item),
            "options": [
                {"id": option_id, "text": option}
                for option_id, option in zip(OPTION_IDS, item.options, strict=True)
            ],
        }
        for item in bank if slug is None or item.slug == slug
    ]}


@router.post("/practice/{question_id}/answer")
def grade_answer(question_id: str, answer: Answer, request: Request, response: Response):
    question = QUESTION_BY_ID.get(question_id)
    if question is None:
        raise HTTPException(404, "没有找到这道练习")
    if answer.option_id not in OPTION_IDS:
        raise HTTPException(422, "请选择这道题中的一个选项")

    correct = answer.option_id == question.answer
    response.headers["Cache-Control"] = "no-store"
    with study_transaction(request) as db:
        inserted = db.execute("""
            INSERT INTO practice_attempt (attempt_id, question_id, option_id, correct, answered_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(attempt_id) DO NOTHING
        """, (answer.attempt_id, question_id, answer.option_id, correct, timestamp()))
        if not inserted.rowcount:
            previous = db.execute("""
                SELECT question_id, option_id FROM practice_attempt WHERE attempt_id = ?
            """, (answer.attempt_id,)).fetchone()
            if (previous["question_id"], previous["option_id"]) != (question_id, answer.option_id):
                raise HTTPException(409, "此作答已记录，无法更改选项")

    return {"correct": correct, "correct_option_id": question.answer, "explanation": question.explanation}
