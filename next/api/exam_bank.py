"""Build and serve the independent CazzExam recall question bank.

The builder reads only the small, checked-in JSON manifests under ``repo/data``
and writes an independent SQLite database.  The HTTP router opens that database
read-only for every request; it never opens the study or account databases.

Public endpoints expose only summary facts and original-bank questions.  Recall
content is available only in an explicit local-review context (environment flag
plus loopback client and Host); historical paper metadata is public.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import ipaddress
import io
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
from types import MappingProxyType
import unicodedata
from typing import Any, Iterable, Literal, Mapping
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

try:  # PDFium is a runtime dependency, but keep import failures contained.
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover - exercised only until deps are installed
    pdfium = None  # type: ignore[assignment]

try:  # ``pm_slots`` ships beside this module in the integrated application.
    from . import pm_slots
except ImportError:  # pragma: no cover - supports ``import exam_bank`` callers
    import pm_slots

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = Path(__file__).resolve().parent / ".local" / "exam-bank.sqlite3"
CAZZEXAM_BANK_DB = "CAZZEXAM_BANK_DB"
LOCAL_REVIEW_ENV = "CAZZEXAM_BANK_LOCAL_REVIEW"

PM_DEFAULT_DB = (
    Path(__file__).resolve().parent / ".local" / "project-manager-bank.sqlite3"
)
CAZZEXAM_PM_BANK_DB = "CAZZEXAM_PM_BANK_DB"
CAZZEXAM_PM_MATERIALS_ROOT = "CAZZEXAM_PM_MATERIALS_ROOT"

MATERIAL_PAGE_RENDER_SCALE = 3
MATERIAL_PAGE_MAX_EDGE = 1920
MATERIAL_PAGE_LOCK_TIMEOUT = 6.0
MATERIAL_PAGE_MAX_TEXT_LENGTH = 9
# PDFium is not thread-safe even across documents, so every open, render,
# bitmap conversion and close below runs while holding this process-wide lock.
_PDFIUM_LOCK = threading.Lock()

PM_ORIGINAL_FILE = "data/questions/project-manager-questions.json"
PM_SESSIONS_FILE = "data/sources/project-manager-2023-2026.json"
PM_SYLLABUS_FILE = "data/syllabus/project-manager-syllabus.json"
# Descriptive aliases keep the PM profile easy to discover without changing the
# older architect constants relied upon by existing callers.
PROJECT_MANAGER_DEFAULT_DB = PM_DEFAULT_DB
PROJECT_MANAGER_ORIGINAL_FILE = PM_ORIGINAL_FILE
PROJECT_MANAGER_SESSIONS_FILE = PM_SESSIONS_FILE
PROJECT_MANAGER_SYLLABUS_FILE = PM_SYLLABUS_FILE

# A stable application marker lets the builder refuse to overwrite an unrelated
# SQLite file and lets the read-only runtime recognise its own database.
APPLICATION_ID = 0x435A424B  # "CZBK"
SCHEMA_VERSION = 1
QUALIFICATION_META_KEY = "qualification"
MATERIALS_META_KEY = "materials"

KINDS = ("choice", "case", "essay")
SUBJECT_LABELS = {
    "choice": "综合知识",
    "case": "案例分析",
    "essay": "论文写作",
}
UNIVERSAL_CANDIDATE_FLAGS = ("source_number_unverified", "answer_unverified")
SUBSTANTIVE_FLAGS = (
    "options_incomplete",
    "answer_missing_or_invalid",
    "figure_required_unverified",
    "duplicate_content",
    "answer_conflict",
    "session_attribution_conflict",
)
ALL_FLAGS = UNIVERSAL_CANDIDATE_FLAGS + SUBSTANTIVE_FLAGS
FLAG_ORDER = {flag: index for index, flag in enumerate(ALL_FLAGS)}

SOURCE_FILE_RE = re.compile(
    r"past-papers/comprehensive-by-year/(\d{4})(上|下)\.md"
)
# URL pinning is verified against the locally imported corpus for exactly these
# source paths; any other path keeps whatever URL the manifest supplied.
PINNED_SOURCE_FILES = frozenset(
    (
        "past-papers/comprehensive-by-year/2024上.md",
        "past-papers/comprehensive-by-year/2024下.md",
        "past-papers/comprehensive-by-year/2025上.md",
        "past-papers/comprehensive-by-year/2025下.md",
        "past-papers/comprehensive-by-year/2026上.md",
    )
)
FIGURE_MARKERS = (
    "如图",
    "下图",
    "上图",
    "图中",
    "如表",
    "上表",
    "下表",
    "表中",
    "见表",
    "附图",
    "图示",
)
ORIGINAL_FILE = "data/questions/architecture-questions.json"
CANDIDATE_FILE = "data/materials/peterGuy326/questions.nif.json"
CATALOG_FILE = "data/sources/catalog.json"
ATTRIBUTION_FILE = "data/materials/peterGuy326/ATTRIBUTION.md"
SESSIONS_FILE = "data/sources/architect-2023-2026.json"
SYLLABUS_FILE = "data/syllabus/architecture-syllabus.json"
ATTRIBUTION_RELATIVE = ATTRIBUTION_FILE
CANDIDATE_SOURCE_URL = (
    "https://github.com/PeterGuy326/senior-software-architect-review/blob/main/"
)
CANDIDATE_SOURCE_URL_PINNED = (
    "https://github.com/PeterGuy326/senior-software-architect-review/blob/"
    "668d58243223b9f7f7f50bd6f3bbda92f6373aab/"
)

Qualification = Literal["architect", "project-manager"]


@dataclass(frozen=True)
class BankProfile:
    """Immutable description of one independently built question bank."""

    qualification: Qualification
    repo: str
    original_file: str
    sessions_file: str
    syllabus_file: str
    default_db: Path
    db_env: str
    candidate_file: str | None = None
    catalog_file: str | None = None
    attribution_file: str | None = None
    candidate_source_url: str | None = None
    candidate_source_url_pinned: str | None = None
    pinned_source_files: frozenset[str] = frozenset()
    supports_candidates: bool = False
    supports_materials: bool = False


ARCHITECT_PROFILE = BankProfile(
    qualification="architect",
    repo="architecture",
    original_file=ORIGINAL_FILE,
    sessions_file=SESSIONS_FILE,
    syllabus_file=SYLLABUS_FILE,
    default_db=DEFAULT_DB,
    db_env=CAZZEXAM_BANK_DB,
    candidate_file=CANDIDATE_FILE,
    catalog_file=CATALOG_FILE,
    attribution_file=ATTRIBUTION_FILE,
    candidate_source_url=CANDIDATE_SOURCE_URL,
    candidate_source_url_pinned=CANDIDATE_SOURCE_URL_PINNED,
    pinned_source_files=PINNED_SOURCE_FILES,
    supports_candidates=True,
    supports_materials=False,
)

PROJECT_MANAGER_PROFILE = BankProfile(
    qualification="project-manager",
    repo="project-manager",
    original_file=PM_ORIGINAL_FILE,
    sessions_file=PM_SESSIONS_FILE,
    syllabus_file=PM_SYLLABUS_FILE,
    default_db=PM_DEFAULT_DB,
    db_env=CAZZEXAM_PM_BANK_DB,
    supports_candidates=False,
    supports_materials=True,
)

PROFILES: Mapping[Qualification, BankProfile] = MappingProxyType(
    {
        ARCHITECT_PROFILE.qualification: ARCHITECT_PROFILE,
        PROJECT_MANAGER_PROFILE.qualification: PROJECT_MANAGER_PROFILE,
    }
)
QUALIFICATION_CHOICES = tuple(PROFILES)

# Material identifiers are intentionally narrow so they are safe in both URLs
# and JSON documents.  Paths are stored normalized with forward slashes, but
# both separators are accepted in the private PM manifest.
MATERIAL_ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}\Z", re.ASCII)
# Page numbers are parsed from a bounded path string (never an ``int`` path
# converter) so invalid values can be answered with 404 instead of FastAPI's
# automatic 422.  Nine digits already outgrow any realistic document.
MATERIAL_PAGE_RE = re.compile(r"[1-9][0-9]{0,8}\Z", re.ASCII)

SCHEMA = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE session (
    id TEXT PRIMARY KEY,
    position INTEGER NOT NULL,
    info TEXT NOT NULL
);
CREATE TABLE paper (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    info TEXT NOT NULL,
    record_count INTEGER NOT NULL,
    flagged_count INTEGER NOT NULL
);
CREATE TABLE question (
    id TEXT PRIMARY KEY,
    paper_id TEXT,
    kind TEXT NOT NULL,
    subject INTEGER,
    stem TEXT NOT NULL,
    options TEXT NOT NULL,
    answer TEXT,
    analysis TEXT,
    items TEXT NOT NULL,
    verification TEXT NOT NULL,
    flags TEXT NOT NULL,
    source TEXT NOT NULL,
    is_scoreable INTEGER NOT NULL,
    position INTEGER NOT NULL
);
CREATE INDEX question_kind_position ON question(kind, position);
CREATE INDEX question_paper_position ON question(paper_id, position);
CREATE INDEX question_verification ON question(verification);
"""


class BankError(RuntimeError):
    """The local manifests or output target are not suitable for a build."""


class BankUnavailable(RuntimeError):
    """The generated database is missing, unreadable, or not ours."""


def _profile(qualification: str = "architect") -> BankProfile:
    try:
        return PROFILES[qualification]  # type: ignore[index]
    except KeyError as exc:
        raise ValueError(f"未知资格：{qualification}") from exc


# ---------------------------------------------------------------------------
# Small shared helpers


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return str(value)


def _normalized(value: Any) -> str:
    return " ".join(unicodedata.normalize("NFKC", _text(value)).split())


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_json_text(value).encode("utf-8")).hexdigest()


def _fingerprint(stem: Any, options: Iterable[str]) -> str:
    canonical = _normalized(stem) + "\n" + "\n".join(_normalized(option) for option in options)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _option_id(index: int) -> str:
    if 0 <= index < 26:
        return chr(ord("A") + index)
    return f"O{index + 1}"


def _option_pairs(options: Iterable[Any]) -> list[dict[str, str]]:
    return [{"id": _option_id(index), "text": _text(option)} for index, option in enumerate(options)]


def _option_texts(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [_text(option) for option in raw]


def _valid_option_set(texts: list[str]) -> bool:
    return len(texts) == 4 and all(isinstance(text, str) and text.strip() for text in texts)


def _answer_id(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    answer = raw.strip().upper()
    return answer if answer in {"A", "B", "C", "D"} else None


def _valid_existing_answer(raw: Any, option_count: int) -> str | None:
    answer = _answer_id(raw)
    if answer is None:
        return None
    index = ord(answer) - ord("A")
    return answer if index < option_count else None


def _as_year(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _ordered_flags(flags: Iterable[str]) -> list[str]:
    return sorted(set(flags), key=lambda flag: (FLAG_ORDER.get(flag, len(FLAG_ORDER)), flag))


def _ordered_substantive(flags: Iterable[str]) -> list[str]:
    return _ordered_flags(flag for flag in flags if flag in SUBSTANTIVE_FLAGS)


def _json_loads(raw: Any, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BankError(f"无法读取本地数据文件：{path.name}") from exc


def _read_optional_json(path: Path) -> Any | None:
    if not path.is_file():
        return None
    return _read_json(path)


# ---------------------------------------------------------------------------
# Input normalisation and build planning


def _normalize_items(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise BankError("题目子问题格式不正确")
    items: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise BankError("题目子问题格式不正确")
        seq = item.get("seq", index + 1)
        answer = item.get("answer")
        items.append(
            {
                "seq": seq,
                "stem": _text(item.get("stem")),
                "answer": _text(answer) if answer is not None else None,
                "score": item.get("score"),
            }
        )
    return items


def _original_source(profile: BankProfile = ARCHITECT_PROFILE) -> dict[str, Any]:
    return {
        "repo": profile.repo,
        "file": profile.original_file,
        "local_only": False,
    }


def _plan_original_questions(
    root: Path, profile: BankProfile = ARCHITECT_PROFILE
) -> list[dict[str, Any]]:
    original_file = profile.original_file
    payload = _read_optional_json(root / original_file)
    if payload is None:
        return []
    if not isinstance(payload, dict) or not isinstance(payload.get("questions"), list):
        raise BankError("原始题库格式不正确")

    rows: list[dict[str, Any]] = []
    for index, raw in enumerate(payload["questions"]):
        if not isinstance(raw, dict):
            raise BankError("原始题库题目格式不正确")
        kind = _text(raw.get("qtype")).strip().lower()
        if kind not in KINDS:
            raise BankError("原始题库包含未知题型")

        subject = raw.get("subject")
        if not isinstance(subject, int) or isinstance(subject, bool):
            try:
                subject = int(subject)
            except (TypeError, ValueError):
                subject = None

        stem = _text(raw.get("stem"))
        raw_options = raw.get("options")
        if raw_options is None:
            raw_options = []
        if not isinstance(raw_options, list):
            raw_options = [raw_options]
        option_texts = _option_texts(raw_options)
        options = _option_pairs(option_texts)
        answer = raw.get("answer")
        answer_text = _text(answer).strip() if answer is not None else None
        analysis = raw.get("analysis")
        items = _normalize_items(raw.get("items"))
        is_scoreable = (
            kind == "choice"
            and _valid_option_set(option_texts)
            and _answer_id(answer_text) is not None
        )
        payload_for_id = {
            "file": original_file,
            "kind": kind,
            "subject": subject,
            "stem": stem,
            "options": option_texts,
            "answer": answer_text,
            "analysis": _text(analysis) if analysis is not None else None,
            "items": items,
        }
        rows.append(
            {
                "base_id": _digest(payload_for_id)[:28],
                "kind": kind,
                "subject": subject,
                "stem": stem,
                "option_texts": option_texts,
                "options": options,
                "answer": answer_text,
                "analysis": _text(analysis) if analysis is not None else None,
                "items": items,
                "verification": "original",
                "flags": [],
                "source": _original_source(profile),
                "is_scoreable": is_scoreable,
                "position": index,
            }
        )

    counts = Counter(row["base_id"] for row in rows)
    seen: Counter[str] = Counter()
    for row in rows:
        base_id = row.pop("base_id")
        identifier = f"original-{row['kind']}-{base_id}"
        if counts[base_id] > 1:
            seen[base_id] += 1
            identifier = f"{identifier}-{seen[base_id]}"
        row["id"] = identifier
    return rows


def _candidate_rights(
    root: Path, profile: BankProfile = ARCHITECT_PROFILE
) -> bool:
    if profile.attribution_file is None or profile.catalog_file is None:
        return False
    attribution = root / profile.attribution_file
    if not attribution.is_file():
        return False
    try:
        if not attribution.read_text(encoding="utf-8").strip():
            return False
    except OSError:
        return False

    try:
        payload = _read_optional_json(root / profile.catalog_file)
    except BankError:
        return False
    if not isinstance(payload, dict) or not isinstance(payload.get("sources"), list):
        return False
    return any(
        isinstance(source, dict)
        and source.get("id") == "peterGuy326"
        and source.get("authorized_for_self_use") is True
        for source in payload["sources"]
    )


def _candidate_source(raw: dict[str, Any]) -> dict[str, Any] | None:
    if _text(raw.get("qtype")).strip().lower() != "choice":
        return None
    if _text(raw.get("source_type")).strip().lower() != "real":
        return None
    source = raw.get("source")
    if not isinstance(source, dict):
        return None
    source_file = source.get("file")
    if not isinstance(source_file, str):
        return None
    match = SOURCE_FILE_RE.fullmatch(source_file)
    if match is None:
        return None
    year = _as_year(raw.get("source_year"))
    if year is None or year < 2023 or year > 2026:
        return None
    if int(match.group(1)) != year:
        return None
    return source


def _session_id_from_source(source_file: str) -> str:
    match = SOURCE_FILE_RE.fullmatch(source_file)
    # Callers only pass files admitted by _candidate_source.
    assert match is not None
    half = "1" if match.group(2) == "上" else "2"
    return f"{match.group(1)}-h{half}"


def _candidate_row(raw: dict[str, Any], source: dict[str, Any], position: int) -> dict[str, Any]:
    source_file = source["file"]
    source_year = _as_year(raw.get("source_year"))
    subject = raw.get("subject")
    if not isinstance(subject, int) or isinstance(subject, bool):
        try:
            subject = int(subject)
        except (TypeError, ValueError):
            subject = None

    stem = _text(raw.get("stem"))
    option_texts = _option_texts(raw.get("options"))
    options = _option_pairs(option_texts)
    answer_raw = raw.get("answer")
    answer = _text(answer_raw).strip() if answer_raw is not None else None
    answer_id = _valid_existing_answer(answer, len(option_texts))
    analysis_raw = raw.get("analysis")
    items = _normalize_items(raw.get("items"))

    session_id = _session_id_from_source(source_file)
    flags = list(UNIVERSAL_CANDIDATE_FLAGS)
    if not _valid_option_set(option_texts):
        flags.append("options_incomplete")
    if answer_id is None:
        flags.append("answer_missing_or_invalid")
    figure_text = "\n".join([stem, *option_texts])
    if any(marker in figure_text for marker in FIGURE_MARKERS):
        flags.append("figure_required_unverified")
    if session_id == "2025-h2":
        flags.append("session_attribution_conflict")

    provenance = dict(source)
    if source_file in PINNED_SOURCE_FILES and provenance.get("url") == (
        CANDIDATE_SOURCE_URL + source_file
    ):
        provenance["url"] = CANDIDATE_SOURCE_URL_PINNED + quote(source_file)
    provenance["local_only"] = True
    provenance["attribution"] = ATTRIBUTION_RELATIVE

    return {
        "kind": "choice",
        "subject": subject,
        "stem": stem,
        "option_texts": option_texts,
        "options": options,
        "answer": answer,
        "_answer_id": answer_id,
        "analysis": _text(analysis_raw) if analysis_raw is not None else None,
        "items": items,
        "verification": "recall_candidate",
        "flags": _ordered_flags(flags),
        "source": provenance,
        "source_file": source_file,
        "source_year": source_year,
        "session_id": session_id,
        "paper_id": f"{session_id}-choice",
        "is_scoreable": False,
        "position": position,
        "fingerprint": _fingerprint(stem, option_texts),
    }


def _plan_candidate_questions(
    root: Path, profile: BankProfile = ARCHITECT_PROFILE
) -> list[dict[str, Any]]:
    if not profile.supports_candidates or profile.candidate_file is None:
        return []
    if not _candidate_rights(root, profile):
        return []
    payload = _read_optional_json(root / profile.candidate_file)
    if payload is None:
        return []
    if not isinstance(payload, dict) or not isinstance(payload.get("questions"), list):
        raise BankError("候选题库格式不正确")

    rows: list[dict[str, Any]] = []
    for raw in payload["questions"]:
        if not isinstance(raw, dict):
            continue
        source = _candidate_source(raw)
        if source is None:
            continue
        rows.append(_candidate_row(raw, source, len(rows)))

    # Duplicate and answer-conflict analysis is deliberately scoped to one
    # declared paper, never to the same text in another season.
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[(row["source_file"], row["fingerprint"])].append(row)
    for group in groups.values():
        if len(group) > 1:
            for row in group:
                row["flags"] = _ordered_flags([*row["flags"], "duplicate_content"])
        valid_answers = {row["_answer_id"] for row in group if row["_answer_id"] is not None}
        if len(valid_answers) > 1:
            for row in group:
                row["flags"] = _ordered_flags([*row["flags"], "answer_conflict"])

    # IDs are bound only to the declared source file, the content fingerprint,
    # and an occurrence suffix when the same paper repeats content.
    for (source_file, fingerprint), group in groups.items():
        base = hashlib.sha256(
            (source_file + "\x1f" + fingerprint).encode("utf-8")
        ).hexdigest()[:28]
        for occurrence, row in enumerate(group, start=1):
            identifier = f"candidate-{base}"
            if len(group) > 1:
                identifier = f"{identifier}-{occurrence}"
            row["id"] = identifier

    for row in rows:
        row.pop("_answer_id", None)
        row.pop("fingerprint", None)
    return rows


class _UnsafeMaterialPath(ValueError):
    """A material path from a private manifest is not safe to resolve."""


def _safe_material_path(value: Any) -> str:
    """Return a normalized, strictly relative, PDF-only material path."""
    if not isinstance(value, str):
        raise _UnsafeMaterialPath("材料路径必须是字符串")
    path = value.replace("\\", "/")
    if not path or "\x00" in path or ":" in path:
        raise _UnsafeMaterialPath("材料路径不安全")
    if path.startswith("/"):
        raise _UnsafeMaterialPath("材料路径必须是相对路径")
    components = path.split("/")
    if any(
        not component
        or component in {".", ".."}
        or component.rstrip(" .") in {"", ".", ".."}
        or any(ord(character) < 32 for character in component)
        for component in components
    ):
        raise _UnsafeMaterialPath("材料路径不安全")
    if not components[-1].lower().endswith(".pdf"):
        raise _UnsafeMaterialPath("材料文件必须是 PDF")
    return path


def _normalize_materials(raw: Any) -> dict[str, dict[str, str]]:
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise BankError("材料清单格式不正确")
    materials: dict[str, dict[str, str]] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise BankError("材料项格式不正确")
        material_id = item.get("id")
        if not isinstance(material_id, str) or MATERIAL_ID_RE.fullmatch(
            material_id
        ) is None:
            raise BankError("材料 id 格式不正确")
        if material_id in materials:
            raise BankError("材料 id 重复")
        label = item.get("label")
        if not isinstance(label, str) or not label.strip():
            raise BankError("材料缺少名称")
        try:
            relative_path = _safe_material_path(item.get("path"))
        except _UnsafeMaterialPath as exc:
            raise BankError("材料路径不安全") from exc
        materials[material_id] = {
            "label": label.strip(),
            "path": relative_path,
        }
    return materials


def _project_paper_materials(
    raw: Any, materials: Mapping[str, Mapping[str, str]]
) -> list[dict[str, str]]:
    """Project manifest references onto the trusted id/label index only."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise BankError("试卷材料格式不正确")
    projected: list[dict[str, str]] = []
    for reference in raw:
        if isinstance(reference, str):
            material_id = reference
        elif isinstance(reference, dict):
            material_id = reference.get("id")
        else:
            continue
        if not isinstance(material_id, str):
            continue
        material = materials.get(material_id)
        if not isinstance(material, dict):
            continue
        label = material.get("label")
        if not isinstance(label, str) or not label.strip():
            continue
        projected.append({"id": material_id, "label": label})
    return projected


def _plan_materials(
    root: Path, profile: BankProfile = PROJECT_MANAGER_PROFILE
) -> dict[str, dict[str, str]]:
    if not profile.supports_materials:
        return {}
    payload = _read_optional_json(root / profile.sessions_file)
    if not isinstance(payload, dict):
        return {}
    return _normalize_materials(payload.get("materials"))


def _plan_sessions_and_papers(
    root: Path,
    candidates: list[dict[str, Any]],
    profile: BankProfile = ARCHITECT_PROFILE,
    materials: Mapping[str, Mapping[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records = Counter(row["paper_id"] for row in candidates)
    flagged = Counter(
        row["paper_id"]
        for row in candidates
        if _ordered_substantive(row["flags"])
    )

    payload = _read_optional_json(root / profile.sessions_file)
    if payload is None:
        return [], []
    if not isinstance(payload, dict) or not isinstance(payload.get("sessions"), list):
        raise BankError("考试安排元数据格式不正确")

    sessions: list[dict[str, Any]] = []
    papers: list[dict[str, Any]] = []
    seen_sessions: set[str] = set()
    seen_papers: set[str] = set()
    for session_index, raw_session in enumerate(payload["sessions"]):
        if not isinstance(raw_session, dict):
            raise BankError("考试场次格式不正确")
        session_id = _text(raw_session.get("id"))
        if not session_id:
            raise BankError("考试场次缺少 id")
        if session_id in seen_sessions:
            raise BankError("考试场次 id 重复")
        seen_sessions.add(session_id)

        raw_papers = raw_session.get("papers", [])
        if raw_papers is None:
            raw_papers = []
        if not isinstance(raw_papers, list):
            raise BankError("考试试卷格式不正确")
        excluded = {"papers", "materials"} if profile.supports_materials else {"papers"}
        session_info = {
            key: value for key, value in raw_session.items() if key not in excluded
        }
        sessions.append(
            {
                "id": session_id,
                "position": session_index,
                "info": session_info,
            }
        )
        for paper_index, raw_paper in enumerate(raw_papers):
            if not isinstance(raw_paper, dict):
                raise BankError("考试试卷格式不正确")
            subject = _text(raw_paper.get("subject"))
            if not subject:
                raise BankError("考试试卷缺少 subject")
            paper_id = f"{session_id}-{subject}"
            if paper_id in seen_papers:
                raise BankError("考试试卷 id 重复")
            seen_papers.add(paper_id)
            paper_info = dict(raw_paper)
            paper_info["id"] = paper_id
            if profile.supports_materials and "materials" in paper_info:
                paper_info["materials"] = _project_paper_materials(
                    paper_info["materials"], materials or {}
                )
            papers.append(
                {
                    "id": paper_id,
                    "session_id": session_id,
                    "position": paper_index,
                    "info": paper_info,
                    "record_count": records.get(paper_id, 0),
                    "flagged_count": flagged.get(paper_id, 0),
                }
            )
    return sessions, papers


def _plan_syllabus(
    root: Path, profile: BankProfile = ARCHITECT_PROFILE
) -> dict[str, Any]:
    manifest = _read_optional_json(root / profile.sessions_file)
    if manifest is None:
        manifest = {}
    if not isinstance(manifest, dict):
        raise BankError("考试安排元数据格式不正确")
    metadata = manifest.get("syllabus", {})
    if not isinstance(metadata, dict):
        raise BankError("考纲元数据格式不正确")
    keys = ("title", "version", "reference_url", "publisher_url", "note")
    info = {key: metadata[key] for key in keys if key in metadata}
    if any(not isinstance(value, str) for value in info.values()):
        raise BankError("考纲元数据字段格式不正确")
    payload = _read_optional_json(root / profile.syllabus_file)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict) or not isinstance(payload.get("knowledge", []), list):
        raise BankError("考纲知识结构格式不正确")
    knowledge = []
    for row in payload.get("knowledge", []):
        if not isinstance(row, dict):
            raise BankError("考纲知识点格式不正确")
        knowledge.append({key: row.get(key) for key in ("code", "parent_code", "name", "description")})
    return {**info, "knowledge_count": len(knowledge), "knowledge": knowledge}


def _verified_slots_payload() -> Any | None:
    """Read the optional verified-slot manifest without disclosing its path."""
    configured = os.environ.get(pm_slots.VERIFIED_SLOTS_ENV)
    if not configured:
        return None
    path = Path(configured)
    if not path.is_absolute():
        raise BankError("已验证题目槽位必须配置绝对路径")
    try:
        if not path.is_file():
            raise BankError("已验证题目槽位文件不可用")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BankError("已验证题目槽位文件不可用") from exc


_OCR_SLOTS_UNAVAILABLE = "OCR 题目槽位文件不可用"


def _read_ocr_payload(path: Path) -> dict[str, Any]:
    """Read one v1 OCR slot object, never disclosing its path or contents."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise BankError(_OCR_SLOTS_UNAVAILABLE) from exc
    if not isinstance(payload, dict):
        raise BankError(_OCR_SLOTS_UNAVAILABLE)
    return payload


def _default_ocr_payloads(root: Path) -> list[dict[str, Any]] | None:
    """Load the registered default OCR objects independently and in order.

    Only a genuinely absent file is skipped; unreadable files, directories,
    permission failures, malformed JSON, non-object payloads and a payload
    whose ``paper_id`` disagrees with its registered map key are all rejected.
    """
    registered = getattr(pm_slots, "OCR_SLOTS_FILES", None)
    if not isinstance(registered, Mapping):
        return None
    payloads: list[dict[str, Any]] = []
    for paper_id, relative_path in registered.items():
        path = root / relative_path
        try:
            raw = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            raise BankError(_OCR_SLOTS_UNAVAILABLE) from exc
        try:
            payload = json.loads(raw)
        except ValueError as exc:
            raise BankError(_OCR_SLOTS_UNAVAILABLE) from exc
        if not isinstance(payload, dict) or payload.get("paper_id") != paper_id:
            raise BankError(_OCR_SLOTS_UNAVAILABLE)
        payloads.append(payload)
    return payloads or None


def _ocr_slots_payload(
    root: Path,
) -> dict[str, Any] | list[dict[str, Any]] | None:
    """Read optional private OCR slot payloads without disclosing their paths.

    An explicit ``CAZZEXAM_PM_OCR_FILE`` still selects exactly one absolute v1
    object and is returned as a single dict for backward compatibility.  When
    it is unset, every registered default file that exists is loaded on its own
    and returned as an ordered list; absent default files are skipped quietly.
    """
    configured = os.environ.get(pm_slots.OCR_SLOTS_ENV)
    if configured:
        path = Path(configured)
        if not path.is_absolute():
            raise BankError("OCR 题目槽位必须配置绝对路径")
        if not path.is_file():
            raise BankError(_OCR_SLOTS_UNAVAILABLE)
        return _read_ocr_payload(path)
    return _default_ocr_payloads(root)


def _plan_slots(
    root: Path,
    papers: Iterable[dict[str, Any]],
) -> dict[str, Any] | None:
    """Build the optional private PM slot index from its checked-in manifest."""
    verified = _verified_slots_payload()
    payload = _read_optional_json(root / pm_slots.SLOT_INDEX_FILE)
    ocr = _ocr_slots_payload(root)
    if payload is None:
        if ocr is not None:
            raise BankError("OCR 题目槽位索引清单缺失")
        return None
    paper_info = {paper["id"]: paper["info"] for paper in papers}
    try:
        return pm_slots.build_slot_index(
            payload,
            paper_info,
            verified_payload=verified,
            ocr_payload=ocr,
        )
    except pm_slots.SlotIndexError as exc:
        raise BankError(_text(exc).strip() or "题目槽位索引格式不正确") from exc


# ---------------------------------------------------------------------------
# SQLite build / read-only runtime


def _file_uri(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro"


def _assert_replaceable(
    destination: Path, qualification: str = "architect"
) -> None:
    if not destination.exists():
        return
    if not destination.is_file():
        raise BankError("输出路径已存在且不是普通文件，拒绝覆盖")
    try:
        connection = sqlite3.connect(_file_uri(destination), uri=True, timeout=2.0)
        try:
            application_id = connection.execute("PRAGMA application_id").fetchone()[0]
            qualification_row = connection.execute(
                "SELECT value FROM meta WHERE key = ?",
                (QUALIFICATION_META_KEY,),
            ).fetchone()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise BankError("输出文件不是本程序生成的题库数据库，拒绝覆盖") from exc
    if application_id != APPLICATION_ID:
        raise BankError("输出文件不是本程序生成的题库数据库，拒绝覆盖")
    stored_qualification = (
        qualification_row[0] if qualification_row is not None else "architect"
    )
    if stored_qualification != qualification:
        raise BankError("输出文件属于其他资格题库，拒绝覆盖")


def _write_database(
    path: Path,
    originals: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    sessions: list[dict[str, Any]],
    papers: list[dict[str, Any]],
    syllabus: dict[str, Any],
    profile: BankProfile = ARCHITECT_PROFILE,
    materials: Mapping[str, Mapping[str, str]] | None = None,
    slot_index: Mapping[str, Any] | None = None,
) -> None:
    connection = sqlite3.connect(str(path))
    try:
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.executescript(SCHEMA)
        with connection:
            connection.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?)",
                ("syllabus", _json_text(syllabus)),
            )
            connection.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
            connection.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?)",
                (QUALIFICATION_META_KEY, profile.qualification),
            )
            if profile.supports_materials:
                connection.execute(
                    "INSERT INTO meta(key, value) VALUES (?, ?)",
                    (MATERIALS_META_KEY, _json_text(dict(materials or {}))),
                )
                if slot_index is not None:
                    connection.execute(
                        "INSERT INTO meta(key, value) VALUES (?, ?)",
                        (pm_slots.SLOT_META_KEY, _json_text(dict(slot_index))),
                    )
            connection.executemany(
                "INSERT INTO session(id, position, info) VALUES (?, ?, ?)",
                [
                    (session["id"], session["position"], _json_text(session["info"]))
                    for session in sessions
                ],
            )
            connection.executemany(
                """
                INSERT INTO paper(id, session_id, position, info, record_count, flagged_count)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        paper["id"],
                        paper["session_id"],
                        paper["position"],
                        _json_text(paper["info"]),
                        paper["record_count"],
                        paper["flagged_count"],
                    )
                    for paper in papers
                ],
            )
            connection.executemany(
                """
                INSERT INTO question(
                    id, paper_id, kind, subject, stem, options, answer, analysis,
                    items, verification, flags, source, is_scoreable, position
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["id"],
                        row.get("paper_id"),
                        row["kind"],
                        row["subject"],
                        row["stem"],
                        _json_text(row["options"]),
                        row["answer"],
                        row["analysis"],
                        _json_text(row["items"]),
                        row["verification"],
                        _json_text(row["flags"]),
                        _json_text(row["source"]),
                        1 if row["is_scoreable"] else 0,
                        row["position"],
                    )
                    for row in [*originals, *candidates]
                ],
            )
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.commit()
    finally:
        connection.close()


def build_bank(
    destination: str | Path | None = None,
    root: str | Path = REPO_ROOT,
    qualification: str = "architect",
) -> dict[str, Any]:
    """Build a fresh independent question bank and atomically replace a prior bank.

    A pre-existing file is accepted only when it already carries this
    application's SQLite marker.  Anything else is left untouched.
    """
    profile = _profile(qualification)
    destination = resolve_bank_path(destination, profile.qualification)
    root = Path(root)
    _assert_replaceable(destination, profile.qualification)

    originals = _plan_original_questions(root, profile)
    candidates = _plan_candidate_questions(root, profile)
    materials = _plan_materials(root, profile)
    sessions, papers = _plan_sessions_and_papers(
        root, candidates, profile, materials
    )
    syllabus = _plan_syllabus(root, profile)
    slot_index = _plan_slots(root, papers) if profile.supports_materials else None

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    temporary.touch(exist_ok=False)
    try:
        _write_database(
            temporary,
            originals,
            candidates,
            sessions,
            papers,
            syllabus,
            profile,
            materials,
            slot_index=slot_index,
        )
        _assert_replaceable(destination, profile.qualification)
        os.replace(temporary, destination)
    except BaseException:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    original_counts = {kind: 0 for kind in KINDS}
    for row in originals:
        original_counts[row["kind"]] += 1
    return {
        "database": str(destination),
        "original_counts": original_counts,
        "candidate_count": len(candidates),
        "papers": {
            paper["id"]: {
                "record_count": paper["record_count"],
                "flagged_count": paper["flagged_count"],
            }
            for paper in papers
        },
    }


def resolve_bank_path(
    explicit: str | Path | None = None, qualification: str = "architect"
) -> Path:
    profile = _profile(qualification)
    if explicit is not None:
        return Path(explicit)
    configured = os.environ.get(profile.db_env)
    return Path(configured) if configured else profile.default_db


@contextmanager
def _read_connection(path: Path, qualification: str = "architect"):
    if not path.exists():
        raise BankUnavailable("题库尚未生成，请先运行 exam_bank.py 构建")
    if not path.is_file():
        raise BankUnavailable("题库路径不可用，请检查配置")
    connection = None
    try:
        connection = sqlite3.connect(_file_uri(path), uri=True, timeout=5.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        application_id = connection.execute("PRAGMA application_id").fetchone()[0]
        if application_id != APPLICATION_ID:
            raise BankUnavailable("题库文件格式不受支持，请重新构建")
        version_row = connection.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        if version_row is None or version_row[0] != str(SCHEMA_VERSION):
            raise BankUnavailable("题库结构版本不受支持，请重新构建")
        qualification_row = connection.execute(
            "SELECT value FROM meta WHERE key = ?",
            (QUALIFICATION_META_KEY,),
        ).fetchone()
        stored_qualification = (
            qualification_row[0] if qualification_row is not None else "architect"
        )
        if stored_qualification != qualification:
            raise BankUnavailable("题库文件属于其他资格，请检查配置")
        yield connection
    except BankUnavailable:
        raise
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise BankUnavailable("题库暂不可用，请稍后重试") from exc
    finally:
        if connection is not None:
            connection.close()


def _unavailable(exc: BankUnavailable) -> HTTPException:
    return HTTPException(status_code=503, detail=str(exc))


def _is_loopback_address(value: str | None) -> bool:
    if not value:
        return False
    candidate = value.strip().strip("[]")
    try:
        return ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return False


def local_review_enabled(request: Request) -> bool:
    if os.environ.get(LOCAL_REVIEW_ENV) != "1":
        return False
    client = request.client
    client_host = client.host if client is not None else None
    url_host = (request.url.hostname or "").lower()
    return _is_loopback_address(client_host) and (
        url_host == "localhost" or _is_loopback_address(url_host)
    )


def _require_local(request: Request) -> None:
    if not local_review_enabled(request):
        raise HTTPException(
            status_code=403,
            detail="历史试卷与候选题目仅限本地复核模式访问",
        )


def _materials_root() -> Path | None:
    configured = os.environ.get(CAZZEXAM_PM_MATERIALS_ROOT)
    if not configured:
        return None
    try:
        candidate = Path(configured)
        if not candidate.is_absolute():
            return None
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved if resolved.is_dir() else None


def _local_materials_available(request: Request) -> bool:
    return local_review_enabled(request) and _materials_root() is not None


def _load_materials(connection: sqlite3.Connection) -> dict[str, Any]:
    row = connection.execute(
        "SELECT value FROM meta WHERE key = ?", (MATERIALS_META_KEY,)
    ).fetchone()
    payload = _json_loads(row[0], {}) if row is not None else {}
    return payload if isinstance(payload, dict) else {}


def _load_slot_papers(connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Load private slot metadata, treating an absent or stale entry as empty."""
    row = connection.execute(
        "SELECT value FROM meta WHERE key = ?", (pm_slots.SLOT_META_KEY,)
    ).fetchone()
    payload = _json_loads(row[0], {}) if row is not None else {}
    if not isinstance(payload, dict):
        return {}
    return {
        paper_id: paper
        for paper_id, paper in payload.items()
        if isinstance(paper_id, str) and isinstance(paper, dict)
    }


def _find_slot(paper: Mapping[str, Any], number: int) -> dict[str, Any] | None:
    slots = paper.get("slots")
    if not isinstance(slots, list):
        return None
    for slot in slots:
        if not isinstance(slot, dict):
            continue
        value = slot.get("number")
        if isinstance(value, bool):
            continue
        try:
            if int(value) == number:
                return slot
        except (TypeError, ValueError):
            continue
    return None


def _material_file(root: Path, relative_path: Any) -> Path | None:
    try:
        safe_path = _safe_material_path(relative_path)
        candidate = (root / safe_path).resolve(strict=True)
    except (_UnsafeMaterialPath, OSError, RuntimeError, ValueError):
        return None
    try:
        if not candidate.is_relative_to(root):
            return None
    except ValueError:
        return None
    if candidate.suffix.lower() != ".pdf" or not candidate.is_file():
        return None
    try:
        with candidate.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                return None
    except OSError:
        return None
    return candidate


def _resolve_material_pdf(
    request: Request, material_id: str, qualification: Qualification
) -> Path:
    """Shared resolver for both material routes and all of their access gates."""
    if qualification != "project-manager":
        raise HTTPException(status_code=404, detail="材料不存在")
    if not local_review_enabled(request):
        raise HTTPException(
            status_code=403,
            detail="项目材料仅限本地复核模式访问",
        )
    root = _materials_root()
    if root is None or MATERIAL_ID_RE.fullmatch(material_id) is None:
        raise HTTPException(status_code=404, detail="材料不存在")

    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            materials = _load_materials(connection)
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc

    material = materials.get(material_id)
    if not isinstance(material, dict):
        raise HTTPException(status_code=404, detail="材料不存在")
    candidate = _material_file(root, material.get("path"))
    if candidate is None:
        raise HTTPException(status_code=404, detail="材料不存在")
    return candidate


def _material_page_unavailable() -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="材料页面暂时不可用，请稍后重试",
        headers={"Retry-After": "1"},
    )


def _parse_material_page(page: str) -> int:
    if (
        len(page) > MATERIAL_PAGE_MAX_TEXT_LENGTH
        or MATERIAL_PAGE_RE.fullmatch(page) is None
    ):
        raise HTTPException(status_code=404, detail="材料页面不存在")
    return int(page)


def _parse_material_crop(
    top: str | None, bottom: str | None
) -> tuple[int, int] | None:
    """Parse optional thousandth-based bounds along one rendered-page axis."""
    if top is None and bottom is None:
        return None
    if (
        top is None
        or bottom is None
        or re.fullmatch(r"[0-9]{1,4}", top) is None
        or re.fullmatch(r"[0-9]{1,4}", bottom) is None
    ):
        raise HTTPException(status_code=422, detail="材料页面截取范围无效")
    top_value = int(top)
    bottom_value = int(bottom)
    if not pm_slots.valid_page_crop(top_value, bottom_value):
        raise HTTPException(status_code=422, detail="材料页面截取范围无效")
    return top_value, bottom_value


def _render_material_page(
    pdf_path: Path,
    page_number: int,
    crop: tuple[int, int] | None = None,
    horizontal_crop: tuple[int, int] | None = None,
) -> bytes:
    """Render one PDF page to PNG while holding the process-wide PDFium lock."""
    if pdfium is None:
        raise _material_page_unavailable()
    if not _PDFIUM_LOCK.acquire(timeout=MATERIAL_PAGE_LOCK_TIMEOUT):
        raise _material_page_unavailable()

    try:
        with pdfium.PdfDocument(str(pdf_path)) as document:
            page_count = len(document)
            if page_number < 1 or page_number > page_count:
                raise HTTPException(status_code=404, detail="材料页面不存在")
            with closing(document[page_number - 1]) as page:
                width, height = page.get_size()
                if (
                    not math.isfinite(width)
                    or not math.isfinite(height)
                    or width <= 0
                    or height <= 0
                ):
                    raise HTTPException(status_code=404, detail="材料页面不存在")
                scale = float(MATERIAL_PAGE_RENDER_SCALE)
                edge_scale = MATERIAL_PAGE_MAX_EDGE / max(width, height)
                if edge_scale < scale:
                    # Bitmap sizes are ceil-rounded, so pull the edge cap down
                    # by one ULP to keep the longest side within the maximum.
                    scale = math.nextafter(edge_scale, 0.0)
                with closing(page.render(scale=scale)) as bitmap:
                    if bitmap.width <= 0 or bitmap.height <= 0:
                        raise HTTPException(
                            status_code=404, detail="材料页面不存在"
                        )
                    with closing(bitmap.to_pil()) as image:
                        with io.BytesIO() as buffer:
                            if crop is None and horizontal_crop is None:
                                image.save(buffer, format="PNG")
                            else:
                                top, bottom = crop or (0, 1000)
                                left, right = horizontal_crop or (0, 1000)
                                with closing(
                                    image.crop(
                                        (
                                            image.width * left // 1000,
                                            image.height * top // 1000,
                                            (image.width * right + 999) // 1000,
                                            (image.height * bottom + 999) // 1000,
                                        )
                                    )
                                ) as cropped:
                                    cropped.save(buffer, format="PNG")
                            return buffer.getvalue()
    except (pdfium.PdfiumError, OSError, ValueError):
        raise HTTPException(status_code=404, detail="材料页面不存在") from None
    finally:
        _PDFIUM_LOCK.release()


def _answer_available(answer: Any, analysis: Any, items: list[dict[str, Any]]) -> bool:
    if isinstance(answer, str) and answer.strip():
        return True
    if isinstance(analysis, str) and analysis.strip():
        return True
    return any(
        isinstance(item.get("answer"), str) and item["answer"].strip()
        for item in items
    )


def _public_source(source: Any) -> dict[str, Any]:
    if isinstance(source, dict):
        return source
    return {}


def _excerpt(stem: str, limit: int = 80) -> str:
    compact = " ".join(stem.split())
    if len(compact) <= limit:
        return compact
    return compact[:limit] + "…"


def _question_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "excerpt": _excerpt(row["stem"]),
        "verification": row["verification"],
        "flags": _json_loads(row["flags"], []),
    }


def _detail_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"seq": item.get("seq"), "stem": _text(item.get("stem")), "score": item.get("score")}
        for item in items
    ]


def _answer_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "seq": item.get("seq"),
            "answer": item.get("answer") if item.get("answer") is not None else "",
        }
        for item in items
    ]


class SlotCheckRequest(BaseModel):
    """Private local-review answer check for one PM paper slot."""

    option_id: Literal["A", "B", "C", "D"]


router = APIRouter(prefix="/api/v1/bank", tags=["exam-bank"])


@router.get("")
@router.get("/", include_in_schema=False)
def bank_overview(
    request: Request,
    response: Response,
    qualification: Qualification = Query(default="architect"),
):
    response.headers["Cache-Control"] = "no-store"
    local_review = local_review_enabled(request)
    local_materials = qualification == "project-manager" and _local_materials_available(request)
    slot_papers: list[str] = []
    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            syllabus_row = connection.execute(
                "SELECT value FROM meta WHERE key='syllabus'"
            ).fetchone()
            syllabus = _json_loads(syllabus_row[0], {}) if syllabus_row else {}
            sessions = [
                {
                    "id": row["id"],
                    **_json_loads(row["info"], {}),
                    "papers": [],
                }
                for row in connection.execute(
                    "SELECT id, info FROM session ORDER BY position, id"
                )
            ]
            by_session = {session["id"]: session for session in sessions}
            for row in connection.execute(
                "SELECT * FROM paper ORDER BY position, id"
            ):
                session = by_session.get(row["session_id"])
                if session is None:
                    continue
                info = _json_loads(row["info"], {})
                info["id"] = row["id"]
                info["record_count"] = row["record_count"]
                info["flagged_count"] = row["flagged_count"]
                session["papers"].append(info)

            counts = {kind: 0 for kind in KINDS}
            for row in connection.execute(
                """
                SELECT kind, COUNT(*) AS total FROM question
                WHERE verification = 'original'
                GROUP BY kind
                """
            ):
                if row["kind"] in counts:
                    counts[row["kind"]] = row["total"]
            if qualification == "project-manager" and local_materials:
                slot_papers = sorted(_load_slot_papers(connection))
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc

    overview = {
        "syllabus": {key: value for key, value in syllabus.items() if key != "knowledge"},
        "subjects": [
            {"id": kind, "label": SUBJECT_LABELS[kind]} for kind in KINDS
        ],
        "sessions": sessions,
        "original_counts": counts,
        "local_review": local_review,
    }
    if qualification == "project-manager":
        overview["local_materials"] = local_materials
        overview["slot_papers"] = slot_papers
    return overview


@router.get("/syllabus")
def bank_syllabus(
    response: Response,
    qualification: Qualification = Query(default="architect"),
):
    response.headers["Cache-Control"] = "no-store"
    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            row = connection.execute("SELECT value FROM meta WHERE key = 'syllabus'").fetchone()
            syllabus = _json_loads(row[0], None) if row is not None else None
            if not isinstance(syllabus, dict) or not isinstance(syllabus.get("knowledge"), list):
                raise BankUnavailable("题库缺少考纲正文，请重新构建")
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc
    return syllabus


@router.get("/questions")
def bank_questions(
    request: Request,
    response: Response,
    paper: str | None = Query(default=None, max_length=160),
    kind: str | None = Query(default=None, max_length=16),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    q: str = Query(default="", max_length=240),
    qualification: Qualification = Query(default="architect"),
):
    response.headers["Cache-Control"] = "no-store"
    if kind is not None and kind not in KINDS:
        raise HTTPException(status_code=422, detail="未知题型")

    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            if paper is not None:
                existing = connection.execute(
                    "SELECT 1 FROM paper WHERE id = ?", (paper,)
                ).fetchone()
                if existing is None:
                    raise HTTPException(status_code=404, detail="未知试卷")
                _require_local(request)
                where = ["paper_id = ?"]
                params: list[Any] = [paper]
            else:
                where = ["verification = 'original'"]
                params = []
            if kind is not None:
                where.append("kind = ?")
                params.append(kind)
            if q:
                where.append("instr(stem, ?) > 0")
                params.append(q)
            condition = " AND ".join(where)
            total = connection.execute(
                f"SELECT COUNT(*) FROM question WHERE {condition}", params
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT id, kind, stem, verification, flags
                FROM question WHERE {condition}
                ORDER BY position, id LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc

    return {
        "items": [_question_summary(row) for row in rows],
        "total": total,
    }


@router.get("/questions/{question_id}")
def bank_question(
    question_id: str,
    request: Request,
    response: Response,
    qualification: Qualification = Query(default="architect"),
):
    response.headers["Cache-Control"] = "no-store"
    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            row = connection.execute(
                "SELECT * FROM question WHERE id = ?", (question_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="没有找到该题目")
            if row["verification"] == "recall_candidate":
                _require_local(request)
            items = _json_loads(row["items"], [])
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc

    return {
        "id": row["id"],
        "kind": row["kind"],
        "stem": row["stem"],
        "options": _json_loads(row["options"], []),
        "items": _detail_items(items),
        "verification": row["verification"],
        "flags": _json_loads(row["flags"], []),
        "source": _public_source(_json_loads(row["source"], {})),
        "answer_available": _answer_available(row["answer"], row["analysis"], items),
    }


@router.get("/questions/{question_id}/answer")
def bank_answer(
    question_id: str,
    request: Request,
    response: Response,
    qualification: Qualification = Query(default="architect"),
):
    response.headers["Cache-Control"] = "no-store"
    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            row = connection.execute(
                "SELECT * FROM question WHERE id = ?", (question_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="没有找到该题目")
            if row["verification"] == "recall_candidate":
                _require_local(request)
            items = _json_loads(row["items"], [])
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc

    return {
        "answer": row["answer"],
        "analysis": row["analysis"],
        "items": _answer_items(items),
        "is_scoreable": bool(row["is_scoreable"]),
    }


@router.get("/papers/{paper_id}/slots")
def bank_paper_slots(
    paper_id: str,
    request: Request,
    response: Response,
    qualification: Qualification = Query(default="architect"),
):
    if qualification != "project-manager":
        raise HTTPException(status_code=404, detail="试卷槽位不存在")
    _require_local(request)
    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            paper = _load_slot_papers(connection).get(paper_id)
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc
    if not isinstance(paper, dict):
        raise HTTPException(status_code=404, detail="试卷槽位不存在")
    response.headers["Cache-Control"] = "no-store"
    return pm_slots.public_slot_paper(paper)


@router.post("/papers/{paper_id}/slots/{number}/check")
def bank_check_paper_slot(
    paper_id: str,
    number: int,
    payload: SlotCheckRequest,
    request: Request,
    response: Response,
    qualification: Qualification = Query(default="architect"),
):
    if qualification != "project-manager":
        raise HTTPException(status_code=404, detail="试卷槽位不存在")
    _require_local(request)
    if number <= 0:
        raise HTTPException(status_code=422, detail="题号必须为正整数")
    try:
        with _read_connection(
            resolve_bank_path(None, qualification), qualification
        ) as connection:
            paper = _load_slot_papers(connection).get(paper_id)
    except BankUnavailable as exc:
        raise _unavailable(exc) from exc
    if not isinstance(paper, dict):
        raise HTTPException(status_code=404, detail="试卷槽位不存在")

    slot = _find_slot(paper, number)
    if slot is None:
        raise HTTPException(status_code=404, detail="题号不存在")
    grading = slot.get("grading")
    if (
        paper.get("subject") != "choice"
        or slot.get("status") != "verified"
        or not isinstance(grading, dict)
    ):
        raise HTTPException(status_code=409, detail="该题目暂不可判分")
    correct_option_id = grading.get("answer_option_id")
    if not isinstance(correct_option_id, str):
        raise HTTPException(status_code=409, detail="该题目暂不可判分")
    correct_option_id = correct_option_id.strip().upper()
    if correct_option_id not in {"A", "B", "C", "D"}:
        raise HTTPException(status_code=409, detail="该题目暂不可判分")

    response.headers["Cache-Control"] = "no-store"
    return {
        "correct": payload.option_id == correct_option_id,
        "correct_option_id": correct_option_id,
    }


@router.get("/materials/{material_id}")
def bank_material(
    material_id: str,
    request: Request,
    qualification: Qualification = Query(default="architect"),
):
    candidate = _resolve_material_pdf(request, material_id, qualification)
    return FileResponse(
        candidate,
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Accept-Ranges": "bytes",
        },
    )


@router.get("/materials/{material_id}/pages/{page}")
def bank_material_page(
    material_id: str,
    page: str,
    request: Request,
    qualification: Qualification = Query(default="architect"),
    top: str | None = Query(default=None),
    bottom: str | None = Query(default=None),
    left: str | None = Query(default=None),
    right: str | None = Query(default=None),
):
    pdf_path = _resolve_material_pdf(request, material_id, qualification)
    page_number = _parse_material_page(page)
    crop = _parse_material_crop(top, bottom)
    horizontal_crop = _parse_material_crop(left, right)
    content = _render_material_page(pdf_path, page_number, crop, horizontal_crop)
    return Response(
        content=content,
        media_type="image/png",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="构建独立的 CazzExam 题库 SQLite 文件"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="输出路径（默认按资格读取对应的环境变量或 next/api/.local 数据库）",
    )
    parser.add_argument(
        "--qualification",
        choices=QUALIFICATION_CHOICES,
        default="architect",
        help="题库资格（默认 architect）",
    )
    arguments = parser.parse_args(argv)
    destination = resolve_bank_path(arguments.output, arguments.qualification)
    try:
        summary = build_bank(
            destination, qualification=arguments.qualification
        )
    except (BankError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"构建失败：{exc}\n")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
