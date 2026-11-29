"""Versioned concept library and local study HTTP API."""
from contextlib import ExitStack, asynccontextmanager, closing
import json
from pathlib import Path
import sqlite3
from threading import Lock
import unicodedata

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from accounts import open_accounts, router as account_router
from content import CONCEPTS, MAPPINGS, QUALIFICATIONS, RELATIONS, SOURCE_LABEL, VERSION
from exam_bank import router as exam_bank_router
from practice_content import TOPIC_QUESTIONS
from study import open_study_db, resolve_study_db_path, router as study_router
from topic_content import CASE_SECTIONS, SEARCH_CLUES, TOPIC_CHAPTERS, TOPIC_INFO, TOPIC_SLUG

WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
CASE_HEADING = "贯穿案例"
CONCEPT_TITLES = {slug: title for _cid, slug, title, _summary, _aliases, _paragraphs in CONCEPTS}

SCHEMA = """
CREATE TABLE concept (
    id TEXT PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    aliases TEXT NOT NULL,
    sections TEXT NOT NULL
);
CREATE TABLE qualification (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE mapping (
    concept_id TEXT REFERENCES concept(id) NOT NULL,
    qualification_id TEXT REFERENCES qualification(id) NOT NULL,
    label TEXT NOT NULL,
    PRIMARY KEY (concept_id, qualification_id)
);
CREATE TABLE relation (
    source_id TEXT REFERENCES concept(id) NOT NULL,
    target_id TEXT REFERENCES concept(id) NOT NULL,
    kind TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (source_id, target_id),
    CHECK (source_id <> target_id)
);
"""


def concept_sections(slug, paragraphs):
    sections = [
        {"heading": heading, "body": body}
        for heading, body in zip(("核心解释", "实际例子", "边界与取舍"), paragraphs, strict=True)
    ]
    if slug in CASE_SECTIONS:
        sections.insert(2, {"heading": CASE_HEADING, "body": CASE_SECTIONS[slug]})
    return sections


def populate(conn):
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    with conn:
        conn.executemany(
            "INSERT INTO concept VALUES (?, ?, ?, ?, ?, ?)",
            [
                (cid, slug, title, summary, json.dumps(aliases),
                 json.dumps(concept_sections(slug, paragraphs)))
                for cid, slug, title, summary, aliases, paragraphs in CONCEPTS
            ],
        )
        conn.executemany("INSERT INTO qualification VALUES (?, ?)", QUALIFICATIONS.items())
        conn.executemany("INSERT INTO mapping VALUES (?, ?, ?)", MAPPINGS)
        conn.executemany("INSERT INTO relation VALUES (?, ?, ?, ?)", RELATIONS)
    conn.execute("PRAGMA query_only = ON")


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def match(row, query):
    if not query:
        return 0, None
    title = normalized(row["title"])
    aliases = list(map(normalized, json.loads(row["aliases"])))
    if query == title:
        return 100, "标题完全匹配"
    if query in aliases:
        return 90, "别名完全匹配"
    if query in title:
        return 80, "标题包含关键词"
    if any(query in alias for alias in aliases):
        return 70, "别名包含关键词"
    # Questions such as “为什么要做服务拆分？” find their explicit terms.
    # Avoid matching ASCII inside longer words, e.g. ACID in "acidity".
    import re
    def mentioned(term):
        if term.isascii():
            return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", query)
        return len(term) >= 2 and term in query

    if mentioned(title):
        return 60, "问题中包含概念标题"
    if any(mentioned(alias) for alias in aliases):
        return 50, "问题中包含概念别名"
    if query in normalized(row["summary"]):
        return 40, "摘要包含关键词"
    clue_rules = SEARCH_CLUES.get(row["slug"])
    if clue_rules:
        compact = "".join(character for character in query if character.isalnum())
        # Any rule suffices; a rule needs every group; a group needs any term.
        if any(
            all(
                any(
                    "".join(character for character in term if character.isalnum()) in compact
                    for term in group
                )
                for group in rule
            )
            for rule in clue_rules
        ):
            return 30, "专题问题线索：跨服务一致性"
    return -1, None


def card(row, reason=None):
    return {
        "id": row["id"], "slug": row["slug"], "title": row["title"],
        "summary": row["summary"], "aliases": json.loads(row["aliases"]),
        "match_reason": reason,
    }


def create_app(study_db_path: str | Path | None = None):
    @asynccontextmanager
    async def lifespan(application):
        study_path = resolve_study_db_path(study_db_path)
        account_directory = None if study_path == ":memory:" else study_path.with_name(study_path.name + ".accounts")
        with (
            closing(sqlite3.connect(":memory:", check_same_thread=False)) as conn,
            open_study_db(study_path) as study_db,
            open_accounts(account_directory) as accounts,
            ExitStack() as study_connections,
        ):
            conn.row_factory = sqlite3.Row
            populate(conn)
            application.state.db = conn
            application.state.db_lock = Lock()
            application.state.accounts = accounts
            application.state.account_directory = account_directory
            application.state.study_databases = {None: study_db}
            application.state.study_connections = study_connections
            application.state.study_lock = Lock()
            yield

    application = FastAPI(title="CazzExam Next API", version=VERSION, lifespan=lifespan)
    application.include_router(account_router)
    application.include_router(study_router)
    application.include_router(exam_bank_router)

    def read(sql, params=()):
        with application.state.db_lock:
            return application.state.db.execute(sql, params).fetchall()

    @application.get("/api/v1/qualifications")
    def qualifications():
        rows = read("""
            SELECT q.*, EXISTS(SELECT 1 FROM mapping m WHERE m.qualification_id=q.id) AS has_content
            FROM qualification q ORDER BY q.rowid
        """)
        return {"items": [{**dict(row), "has_content": bool(row["has_content"])} for row in rows],
                "content_version": VERSION}

    @application.get("/api/v1/concepts")
    def concepts(q: str = Query(default="", max_length=120),
                 qualification: str | None = Query(default=None, max_length=40)):
        if qualification is not None and qualification not in QUALIFICATIONS:
            raise HTTPException(422, "未知的考试视角")
        if qualification is not None:
            rows = read("""
                SELECT c.* FROM concept c JOIN mapping m ON c.id=m.concept_id
                WHERE m.qualification_id=? ORDER BY c.id
            """, (qualification,))
        else:
            rows = read("SELECT * FROM concept ORDER BY id")
        query = normalized(q)
        ranked = []
        for row in rows:
            score, reason = match(row, query)
            if score >= 0:
                ranked.append((score, card(row, reason)))
        ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
        return {"items": [item for _, item in ranked], "content_version": VERSION}

    @application.get("/api/v1/concepts/{slug}")
    def concept(slug: str):
        rows = read("SELECT * FROM concept WHERE slug=?", (slug,))
        if not rows:
            raise HTTPException(404, "没有找到这个概念")
        row, = rows
        relations = read("""
            SELECT c.slug, c.title, r.kind, r.reason
            FROM relation r JOIN concept c ON c.id=r.target_id
            WHERE r.source_id=? ORDER BY r.rowid
        """, (row["id"],))
        mappings = read("""
            SELECT qualification_id AS qualification, label
            FROM mapping WHERE concept_id=? ORDER BY rowid
        """, (row["id"],))
        return {
            **card(row), "sections": json.loads(row["sections"]),
            "relations": [dict(item) for item in relations],
            "mappings": [{**dict(item), "evidence_status": "editorial_topic", "source_url": None}
                         for item in mappings],
            "content_version": VERSION, "source_label": SOURCE_LABEL,
        }

    @application.get("/api/v1/topics/{slug}")
    def topic(slug: str):
        if slug != TOPIC_SLUG:
            raise HTTPException(404, "没有找到这个专题")
        return {
            "slug": TOPIC_SLUG,
            "title": "跨服务一致性",
            "qualification": "architect",
            "summary": TOPIC_INFO["summary"],
            "case_title": TOPIC_INFO["case_title"],
            "case_body": TOPIC_INFO["case_body"],
            "chapters": [
                {
                    "slug": chapter["slug"],
                    "title": CONCEPT_TITLES[chapter["slug"]],
                    "question": chapter["question"],
                    "objective": chapter["objective"],
                }
                for chapter in TOPIC_CHAPTERS
            ],
            "practice_count": len(TOPIC_QUESTIONS),
            "reference": dict(TOPIC_INFO["reference"]),
            "content_version": VERSION,
        }

    if (WEB_DIST / "index.html").is_file():
        application.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return application


app = create_app()
