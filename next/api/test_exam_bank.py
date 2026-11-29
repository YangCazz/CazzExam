"""Synthetic-fixture tests for the independent question-bank API."""
from __future__ import annotations

import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import exam_bank  # noqa: E402
import pm_slots  # noqa: E402


PROJECT_MANAGER = "project-manager"
PM_QUESTIONS_FILE = "data/questions/project-manager-questions.json"
PM_SESSIONS_FILE = "data/sources/project-manager-2023-2026.json"
PM_SYLLABUS_FILE = "data/syllabus/project-manager-syllabus.json"
PM_BANK_DB_ENV = getattr(
    exam_bank, "CAZZEXAM_PM_BANK_DB", "CAZZEXAM_PM_BANK_DB"
)
PM_MATERIALS_ROOT_ENV = getattr(
    exam_bank, "CAZZEXAM_PM_MATERIALS_ROOT", "CAZZEXAM_PM_MATERIALS_ROOT"
)
PM_SAMPLE_ID = "pm-sample-material"
PM_SAMPLE_LABEL = "Synthetic PM sample material"
PM_PDF_BYTES = b"%PDF-1.4\nsynthetic-pm-benign-material\n"
PM_ANSWER_ID = "pm-answer-material"
PM_ANSWER_LABEL = "Synthetic PM answer material"
PM_ANSWER_PDF_BYTES = b"%PDF-1.4\nsynthetic-pm-benign-answer\n"
PM_CASE_ID = "pm-case-material"
PM_CASE_LABEL = "Synthetic PM case material"
PM_CASE_PDF_BYTES = b"%PDF-1.4\nsynthetic-pm-benign-case\n"
PM_SLOTS_INDEX_FILE = "data/sources/project-manager-2023-slots.json"
PM_SLOTS_ENV = getattr(
    exam_bank,
    "CAZZEXAM_PM_VERIFIED_SLOTS_FILE",
    "CAZZEXAM_PM_VERIFIED_SLOTS_FILE",
)
PM_SLOT_STEM = "Synthetic licensed PM slot stem"
PM_SLOT_ANSWER = "B"
PM_SLOT_OPTIONS = (
    ("A", "Synthetic licensed option alpha"),
    ("B", "Synthetic licensed option beta"),
    ("C", "Synthetic licensed option gamma"),
    ("D", "Synthetic licensed option delta"),
)
PM_OCR_PROMPT_ID = "pm-2023-h2-b1-choice-prompt"
PM_OCR_STEM = "Synthetic OCR choice"
PM_OCR_OPTIONS = (
    ("B", "Synthetic OCR option beta"),
    ("A", "Synthetic OCR option alpha"),
    ("D", "Synthetic OCR option delta"),
    ("C", "Synthetic OCR option gamma"),
)
PM_FOUR_BATCH_IDS = (
    "2023-h2-b1-choice",
    "2023-h2-b2-choice",
    "2023-h2-b3-choice",
    "2023-h2-b4-choice",
)
PM_OCR_REFERENCE_ID = "pm-2023-h2-b4-choice-reference"
PM_OCR_REFERENCE_STEM = "Synthetic B4 reference-only OCR stem"
PM_OCR_REFERENCE_OPTIONS = (
    ("C", "Synthetic reference option gamma"),
    ("A", "Synthetic reference option alpha"),
    ("D", "Synthetic reference option delta"),
    ("B", "Synthetic reference option beta"),
)
PM_CASE_PAPER_ID = "2023-h2-b1-case"
PM_ESSAY_PAPER_ID = "2023-h2-b1-essay"
PM_CASE_OCR_REFERENCE_ID = "pm-2023-h2-b1-case-reference"
PM_ESSAY_OCR_PROMPT_ID = "pm-2023-h2-b1-essay-prompt"
PM_WRITTEN_ATTRIBUTION = "本机回忆版 · OCR 校对"
PM_CASE_OCR_STEM = "Synthetic case conflict recall stem"
PM_CASE_OCR_STEM_ONLY = "Synthetic case stem-only recall"
PM_CASE_OCR_PARTS = (
    "Synthetic audited case part one",
    "Synthetic audited case part two",
    "Synthetic audited case part three",
)
PM_CASE_OCR_FIGURE_ALT = "Synthetic case figure"
PM_CASE_OCR_CROP_ALT = "Synthetic case horizontal crop"
PM_ESSAY_OCR_TITLE = "Synthetic essay recall title"
PM_ESSAY_OCR_REQUIREMENTS = (
    "Synthetic essay requirement one；Synthetic essay requirement two"
)


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _source(label: str, year: int, half: str, ref: str) -> dict:
    return {
        "repo": "peterGuy326",
        "file": f"past-papers/comprehensive-by-year/{year}{half}.md",
        "ref": ref,
        "url": f"https://example.invalid/{label}",
        "license": "synthetic-license",
    }


def _candidate(
    stem: str,
    source: dict,
    *,
    year: int,
    options: list[str],
    answer,
    qtype: str = "choice",
    source_type: str = "real",
) -> dict:
    return {
        "qtype": qtype,
        "subject": 1,
        "source_type": source_type,
        "source_year": year,
        "stem": stem,
        "options": options,
        "answer": answer,
        "analysis": "synthetic candidate analysis",
        "items": [],
        "source": source,
    }


def _batch_label(paper_id: str) -> str:
    return paper_id.split("-")[2].upper()


def _ocr_material_id(paper_id: str) -> str:
    return f"pm-{paper_id}-prompt"


def _four_batch_ocr_stem(paper_id: str) -> str:
    return f"Synthetic {_batch_label(paper_id)} private OCR stem"


def _four_batch_ocr_options(paper_id: str):
    label = _batch_label(paper_id)
    return tuple(
        (option_id, f"Synthetic {label} private option {option_id}")
        for option_id in ("A", "B", "C", "D")
    )


class ExamBankTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.root = base / "repo"
        self.database = base / "build" / "exam-bank.sqlite3"
        self.pm_database = base / "build" / "project-manager-bank.sqlite3"
        self.pm_materials = base / "materials" / "project-manager"
        self.attribution = self.root / exam_bank.ATTRIBUTION_FILE
        self.catalog = self.root / exam_bank.CATALOG_FILE
        self._write_manifest()
        self._write_pm_manifest()
        self.app = FastAPI()
        self.app.include_router(exam_bank.router)

        @self.app.get("/api/v1/ping")
        def ping():
            return {"ok": True}

        self.environment = patch.dict(
            os.environ,
            {
                exam_bank.CAZZEXAM_BANK_DB: str(self.database),
                PM_BANK_DB_ENV: str(self.pm_database),
                PM_MATERIALS_ROOT_ENV: str(self.pm_materials),
                exam_bank.LOCAL_REVIEW_ENV: "0",
                PM_SLOTS_ENV: "",
                pm_slots.OCR_SLOTS_ENV: "",
            },
            clear=False,
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    # -- fixtures ---------------------------------------------------------

    def _write_manifest(self) -> None:
        _write_json(
            self.root / exam_bank.ORIGINAL_FILE,
            {
                "questions": [
                    {
                        "qtype": "choice",
                        "subject": 1,
                        "stem": "Synthetic original choice prompt",
                        "options": [
                            "option one",
                            "option two",
                            "option three",
                            "option four",
                        ],
                        "answer": "A",
                        "analysis": "Synthetic original choice reason",
                    },
                    {
                        "qtype": "case",
                        "subject": 2,
                        "stem": "Synthetic shared case scenario",
                        "options": [],
                        "answer": "Synthetic case conclusion",
                        "analysis": "Synthetic case reason",
                        "items": [
                            {
                                "seq": 1,
                                "stem": "Synthetic child prompt one",
                                "answer": "synthetic child answer one",
                                "score": 5,
                            },
                            {
                                "seq": 2,
                                "stem": "Synthetic child prompt two",
                                "answer": "synthetic child answer two",
                                "score": 7,
                            },
                        ],
                    },
                    {
                        "qtype": "essay",
                        "subject": 3,
                        "stem": "Synthetic essay prompt",
                        "options": [],
                        "answer": "Synthetic essay conclusion",
                        "analysis": "Synthetic writing outline",
                        "items": [],
                    },
                ]
            },
        )
        _write_json(
            self.root / exam_bank.SYLLABUS_FILE,
            {
                "knowledge": [
                    {
                        "code": "1",
                        "parent_code": None,
                        "name": "Synthetic knowledge root",
                        "description": "Synthetic root description",
                    },
                    {
                        "code": "1.1",
                        "parent_code": "1",
                        "name": "Synthetic knowledge child",
                        "description": "Synthetic child description",
                    },
                ]
            },
        )
        _write_json(
            self.root / exam_bank.SESSIONS_FILE,
            {
                "sessions": [
                    {
                        "id": "2023-h2",
                        "date": "2023-11-04",
                        "status": "held",
                        "batch": None,
                        "schedule_url": "https://example.invalid/2023",
                        "format_note": "Synthetic format note",
                        "papers": [
                            {
                                "subject": "choice",
                                "expected": 75,
                                "finding": "Synthetic finding",
                                "sources": [
                                    {
                                        "url": "https://example.invalid/source",
                                        "label": "Synthetic source",
                                        "access": "public",
                                        "independence": "synthetic",
                                        "note": "Synthetic note",
                                    }
                                ],
                            },
                            {"subject": "case", "expected": 5, "finding": "Synthetic", "sources": []},
                            {"subject": "essay", "expected": 4, "finding": "Synthetic", "sources": []},
                        ],
                    },
                    {
                        "id": "2024-h1",
                        "date": "2024-05-25",
                        "status": "not_held",
                        "batch": None,
                        "schedule_url": None,
                        "format_note": None,
                        "papers": [],
                    },
                    {
                        "id": "2024-h2",
                        "date": "2024-11-02",
                        "status": "held",
                        "batch": None,
                        "schedule_url": "https://example.invalid/2024",
                        "format_note": "Synthetic empty paper",
                        "papers": [
                            {"subject": "choice", "expected": 75, "finding": "Synthetic", "sources": []}
                        ],
                    },
                    {
                        "id": "2025-h2",
                        "date": "2025-11-08",
                        "status": "held",
                        "batch": None,
                        "schedule_url": "https://example.invalid/2025",
                        "format_note": "Synthetic conflict session",
                        "papers": [
                            {"subject": "choice", "expected": 75, "finding": "Synthetic", "sources": []}
                        ],
                    },
                ],
                "syllabus": {
                    "title": "Synthetic syllabus",
                    "version": "synthetic-v1",
                    "reference_url": "https://example.invalid/syllabus",
                    "publisher_url": "https://example.invalid/publisher",
                    "note": "Synthetic note",
                },
            },
        )
        _write_json(
            self.catalog,
            {
                "sources": [
                    {
                        "id": "peterGuy326",
                        "authorized_for_self_use": True,
                    }
                ]
            },
        )
        _write_text(
            self.attribution,
            "Synthetic attribution text for local fixtures.\n",
        )
        valid = _source("valid", 2023, "下", "synthetic-ref-valid")
        malformed = _source("malformed", 2023, "下", "synthetic-ref-malformed")
        duplicate_one = _source("duplicate-one", 2025, "下", "synthetic-ref-duplicate-one")
        duplicate_two = _source("duplicate-two", 2025, "下", "synthetic-ref-duplicate-two")
        _write_json(
            self.root / exam_bank.CANDIDATE_FILE,
            {
                "questions": [
                    _candidate(
                        "Synthetic NIF valid prompt",
                        valid,
                        year=2023,
                        options=["A. sample", "B. sample", "C. sample", "D. sample"],
                        answer="A",
                    ),
                    _candidate(
                        "Synthetic NIF malformed prompt",
                        malformed,
                        year=2023,
                        options=["A. sample", "B. sample", "C. sample"],
                        answer="Z",
                    ),
                    _candidate(
                        "Synthetic NIF duplicate prompt 如图",
                        duplicate_one,
                        year=2025,
                        options=["A. sample", "B. sample", "C. sample", "D. sample"],
                        answer="A",
                    ),
                    _candidate(
                        "Synthetic NIF duplicate prompt 如图",
                        duplicate_two,
                        year=2025,
                        options=["A. sample", "B. sample", "C. sample", "D. sample"],
                        answer="B",
                    ),
                    _candidate(
                        "Synthetic NIF wrong year prompt",
                        _source("wrong-year", 2022, "上", "synthetic-ref-wrong-year"),
                        year=2022,
                        options=["A. sample", "B. sample", "C. sample", "D. sample"],
                        answer="A",
                    ),
                    _candidate(
                        "Synthetic NIF recall prompt",
                        valid,
                        year=2023,
                        options=["A. sample", "B. sample", "C. sample", "D. sample"],
                        answer="A",
                        source_type="recall",
                    ),
                ]
            },
        )

    def _write_pm_manifest(self) -> None:
        _write_json(
            self.root / PM_QUESTIONS_FILE,
            {
                "questions": [
                    {
                        "qtype": "choice",
                        "subject": 1,
                        "stem": "Synthetic PM original alpha",
                        "options": [
                            "PM option one",
                            "PM option two",
                            "PM option three",
                            "PM option four",
                        ],
                        "answer": "A",
                        "analysis": "Synthetic PM alpha reason",
                    },
                    {
                        "qtype": "choice",
                        "subject": 1,
                        "stem": "Synthetic PM original beta",
                        "options": [
                            "PM beta one",
                            "PM beta two",
                            "PM beta three",
                            "PM beta four",
                        ],
                        "answer": "B",
                        "analysis": "Synthetic PM beta reason",
                    },
                ]
            },
        )
        _write_json(
            self.root / PM_SYLLABUS_FILE,
            {
                "knowledge": [
                    {
                        "code": "pm-1",
                        "parent_code": None,
                        "name": "Synthetic PM knowledge root",
                        "description": "Synthetic PM root description",
                    }
                ]
            },
        )
        _write_json(
            self.root / PM_SESSIONS_FILE,
            {
                "sessions": [
                    {
                        "id": "2023-h2-b1",
                        "date": "2023-11-04",
                        "status": "held",
                        "batch": None,
                        "schedule_url": "https://example.invalid/pm-2023",
                        "format_note": "Synthetic PM format note",
                        "papers": [
                            {
                                "subject": "choice",
                                "expected": 2,
                                "finding": "Synthetic PM finding",
                                "materials": [
                                    {"id": PM_SAMPLE_ID, "label": PM_SAMPLE_LABEL}
                                ],
                                "sources": [],
                            }
                        ],
                    }
                ],
                "materials": [
                    {
                        "id": PM_SAMPLE_ID,
                        "label": PM_SAMPLE_LABEL,
                        "path": "choice/sample.pdf",
                    }
                ],
                "syllabus": {
                    "title": "Synthetic PM syllabus",
                    "version": "synthetic-pm-v1",
                    "reference_url": "https://example.invalid/pm-syllabus",
                    "publisher_url": "https://example.invalid/pm-publisher",
                    "note": "Synthetic PM note",
                },
            },
        )
        pdf = self.pm_materials / "choice" / "sample.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(PM_PDF_BYTES)

    def _write_two_page_material_pdf(self) -> Path:
        """Replace the sample with a synthetic, valid two-page PDF fixture."""
        pdf = self.pm_materials / "choice" / "sample.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        landscape = Image.new("RGB", (900, 600), (220, 60, 60))
        portrait = Image.new("RGB", (600, 900), (40, 80, 200))
        bottom_half = Image.new("RGB", (900, 300), (40, 190, 60))
        landscape.paste(bottom_half, (0, 300))
        portrait.paste((30, 200, 50), (300, 0, 600, 900))
        try:
            landscape.save(
                pdf,
                format="PDF",
                save_all=True,
                append_images=[portrait],
                resolution=72.0,
            )
        finally:
            landscape.close()
            portrait.close()
            bottom_half.close()
        return pdf

    # -- project-manager slot fixtures -----------------------------------

    def _slot_index_path(self) -> Path:
        relative = PM_SLOTS_INDEX_FILE
        candidates = (
            "PM_SLOTS_FILE",
            "PM_SLOTS_INDEX_FILE",
            "PROJECT_MANAGER_SLOTS_FILE",
            "PM_SLOT_INDEX_FILE",
        )
        for name in candidates:
            value = getattr(exam_bank, name, None)
            if isinstance(value, (str, Path)) and str(value).endswith(".json"):
                relative = str(value)
                break
        else:
            profile = getattr(exam_bank, "PROJECT_MANAGER_PROFILE", None)
            for name in (
                "slots_file",
                "slot_file",
                "slot_index_file",
                "slots_index_file",
            ):
                value = getattr(profile, name, None)
                if isinstance(value, (str, Path)) and str(value).endswith(".json"):
                    relative = str(value)
                    break
        return self.root / relative

    def _write_slot_index(self, payload: dict) -> Path:
        destination = self._slot_index_path()
        _write_json(destination, payload)
        literal = self.root / PM_SLOTS_INDEX_FILE
        if destination != literal:
            _write_json(literal, payload)
        return destination

    def _read_pm_manifest(self) -> dict:
        return json.loads(
            (self.root / PM_SESSIONS_FILE).read_text(encoding="utf-8")
        )

    def _pm_expected(self, paper_id: str) -> int:
        for session in self._read_pm_manifest().get("sessions", []):
            for paper in session.get("papers", []):
                if f"{session.get('id')}-{paper.get('subject')}" == paper_id:
                    return int(paper.get("expected", 0))
        raise AssertionError(f"missing synthetic PM paper: {paper_id}")

    def _prepare_pm_slot_materials(
        self,
        *,
        include_case: bool = False,
        include_essay: bool = False,
        include_other_batch: bool = False,
        include_four_batches: bool = False,
    ) -> dict:
        manifest = self._read_pm_manifest()
        materials = manifest.setdefault("materials", [])

        def add_material(material_id: str, label: str, path: str) -> None:
            if not any(item.get("id") == material_id for item in materials):
                materials.append(
                    {"id": material_id, "label": label, "path": path}
                )

        add_material(PM_ANSWER_ID, PM_ANSWER_LABEL, "choice/answer.pdf")
        if include_case:
            add_material(PM_CASE_ID, PM_CASE_LABEL, "choice/case.pdf")

        answer_pdf = self.pm_materials / "choice" / "answer.pdf"
        answer_pdf.parent.mkdir(parents=True, exist_ok=True)
        answer_pdf.write_bytes(PM_ANSWER_PDF_BYTES)
        if include_case:
            case_pdf = self.pm_materials / "choice" / "case.pdf"
            case_pdf.write_bytes(PM_CASE_PDF_BYTES)

        sessions = manifest.setdefault("sessions", [])
        by_session = {
            session.get("id"): session
            for session in sessions
            if isinstance(session, dict)
        }
        choice_session = by_session["2023-h2-b1"]
        papers = choice_session.setdefault("papers", [])
        choice_paper = next(
            paper for paper in papers if paper.get("subject") == "choice"
        )
        choice_paper["materials"] = [
            {"id": PM_SAMPLE_ID, "label": PM_SAMPLE_LABEL},
            {"id": PM_ANSWER_ID, "label": PM_ANSWER_LABEL},
        ]
        if include_case and not any(
            paper.get("subject") == "case" for paper in papers
        ):
            papers.append(
                {
                    "subject": "case",
                    "expected": 1,
                    "finding": "Synthetic PM case finding",
                    "materials": [
                        {"id": PM_CASE_ID, "label": PM_CASE_LABEL}
                    ],
                    "sources": [],
                }
            )
        if include_essay and not any(
            paper.get("subject") == "essay" for paper in papers
        ):
            papers.append(
                {
                    "subject": "essay",
                    "expected": 1,
                    "finding": "Synthetic PM essay finding",
                    "materials": [
                        {"id": PM_SAMPLE_ID, "label": PM_SAMPLE_LABEL}
                    ],
                    "sources": [],
                }
            )
        if include_other_batch and "2023-h2-b2" not in by_session:
            sessions.append(
                {
                    "id": "2023-h2-b2",
                    "date": "2023-11-05",
                    "status": "held",
                    "batch": None,
                    "schedule_url": "https://example.invalid/pm-2023-b2",
                    "format_note": "Synthetic PM other batch",
                    "papers": [
                        {
                            "subject": "choice",
                            "expected": 1,
                            "finding": "Synthetic PM other batch",
                            "materials": [
                                {"id": PM_SAMPLE_ID, "label": PM_SAMPLE_LABEL},
                                {"id": PM_ANSWER_ID, "label": PM_ANSWER_LABEL},
                            ],
                            "sources": [],
                        }
                    ],
                }
            )
        if include_four_batches:
            known = {
                session.get("id"): session
                for session in sessions
                if isinstance(session, dict)
            }
            dates = {
                "b2": "2023-11-06",
                "b3": "2023-11-07",
                "b4": "2023-11-08",
            }
            for suffix in ("b2", "b3", "b4"):
                session_id = f"2023-h2-{suffix}"
                if session_id in known:
                    continue
                session = {
                    "id": session_id,
                    "date": dates[suffix],
                    "status": "held",
                    "batch": None,
                    "schedule_url": (
                        f"https://example.invalid/pm-2023-{suffix}"
                    ),
                    "format_note": f"Synthetic PM {suffix} batch",
                    "papers": [
                        {
                            "subject": "choice",
                            "expected": 75 if suffix == "b4" else 2,
                            "finding": f"Synthetic PM {suffix} finding",
                            "materials": [],
                            "sources": [],
                        }
                    ],
                }
                sessions.append(session)
                known[session_id] = session
            for paper_id in PM_FOUR_BATCH_IDS:
                prompt_id = _ocr_material_id(paper_id)
                label = f"Synthetic OCR prompt {paper_id}"
                add_material(
                    prompt_id,
                    label,
                    f"choice/{paper_id}-prompt.pdf",
                )
                prompt_pdf = (
                    self.pm_materials
                    / "choice"
                    / f"{paper_id}-prompt.pdf"
                )
                prompt_pdf.parent.mkdir(parents=True, exist_ok=True)
                prompt_pdf.write_bytes(
                    f"%PDF-1.4\nsynthetic-{paper_id}-prompt\n".encode(
                        "ascii"
                    )
                )
                session_id, subject = paper_id.rsplit("-", 1)
                paper = next(
                    item
                    for item in known[session_id]["papers"]
                    if item.get("subject") == subject
                )
                paper["materials"] = [
                    {"id": prompt_id, "label": label},
                    {"id": PM_ANSWER_ID, "label": PM_ANSWER_LABEL},
                ]
                if paper_id == "2023-h2-b4-choice":
                    add_material(
                        PM_OCR_REFERENCE_ID,
                        "Synthetic B4 reference-only prompt",
                        "choice/pm-2023-h2-b4-choice-reference.pdf",
                    )
                    reference_pdf = (
                        self.pm_materials
                        / "choice"
                        / "pm-2023-h2-b4-choice-reference.pdf"
                    )
                    reference_pdf.parent.mkdir(
                        parents=True, exist_ok=True
                    )
                    reference_pdf.write_bytes(
                        b"%PDF-1.4\nsynthetic-b4-reference-prompt\n"
                    )
                    paper["materials"].append(
                        {
                            "id": PM_OCR_REFERENCE_ID,
                            "label": "Synthetic B4 reference-only prompt",
                        }
                    )
        _write_json(self.root / PM_SESSIONS_FILE, manifest)
        return manifest

    def _located_slot(
        self,
        number: int = 1,
        *,
        status: str = "located",
        flags=("no_text_permission",),
        question_ref=None,
        answer_ref=None,
    ) -> dict:
        return {
            "number": number,
            "status": status,
            "flags": list(flags),
            "question_refs": [
                dict(
                    question_ref
                    or {"material_id": PM_SAMPLE_ID, "page": 1}
                )
            ],
            "answer_refs": [
                dict(
                    answer_ref
                    or {"material_id": PM_ANSWER_ID, "page": 1}
                )
            ],
        }

    def _write_pm_slots(
        self, slots_by_paper: dict[str, list[dict]], *, expected=None
    ) -> Path:
        expected = expected or {}
        return self._write_slot_index(
            {
                "papers": {
                    paper_id: {
                        "expected": expected.get(
                            paper_id, self._pm_expected(paper_id)
                        ),
                        "slots": slots,
                    }
                    for paper_id, slots in slots_by_paper.items()
                }
            }
        )

    def _four_batch_ocr_payload(
        self,
        paper_id: str,
        *,
        number: int = 1,
        material_id: str | None = None,
    ) -> dict:
        return {
            "version": 1,
            "paper_id": paper_id,
            "material_id": material_id or _ocr_material_id(paper_id),
            "questions": [
                {
                    "number": number,
                    "stem": _four_batch_ocr_stem(paper_id),
                    "options": [
                        {"id": option_id, "text": text}
                        for option_id, text in _four_batch_ocr_options(
                            paper_id
                        )
                    ],
                }
            ],
        }

    def _default_ocr_path(self, paper_id: str) -> Path:
        return self.root / pm_slots.OCR_SLOTS_FILES[paper_id]

    def _four_batch_reference_payload(self) -> dict:
        payload = self._four_batch_ocr_payload("2023-h2-b4-choice")
        payload["questions"].append(
            {
                "number": 47,
                "stem": PM_OCR_REFERENCE_STEM,
                "options": [
                    {"id": option_id, "text": text}
                    for option_id, text in PM_OCR_REFERENCE_OPTIONS
                ],
                "material_id": PM_OCR_REFERENCE_ID,
            }
        )
        return payload

    def _write_four_batch_slot_index(
        self,
        *,
        b1_status: str = "located",
        b4_reference: bool = False,
        b4_reference_flags=("reference_only_prompt",),
    ) -> Path:
        slots = {}
        for paper_id in PM_FOUR_BATCH_IDS:
            slots[paper_id] = [
                self._located_slot(
                    1,
                    question_ref={
                        "material_id": _ocr_material_id(paper_id),
                        "page": 2,
                        "end_page": 3,
                    },
                )
            ]
        slots["2023-h2-b1-choice"][0]["status"] = b1_status
        if b4_reference:
            slots["2023-h2-b4-choice"].append(
                {
                    "number": 47,
                    "status": "located",
                    "flags": list(b4_reference_flags),
                    "question_refs": [
                        {
                            "material_id": PM_OCR_REFERENCE_ID,
                            "page": 1,
                        }
                    ],
                    "answer_refs": [
                        {"material_id": PM_ANSWER_ID, "page": 1}
                    ],
                }
            )
        return self._write_pm_slots(slots)

    def _write_four_batch_ocr_fixture(self) -> dict[str, dict]:
        self._prepare_pm_slot_materials(
            include_other_batch=True,
            include_four_batches=True,
        )
        self._write_four_batch_slot_index()
        payloads = {}
        for paper_id in PM_FOUR_BATCH_IDS:
            path = self._default_ocr_path(paper_id)
            if paper_id in (
                "2023-h2-b1-choice",
                "2023-h2-b4-choice",
            ):
                payload = self._four_batch_ocr_payload(paper_id)
                _write_json(path, payload)
                payloads[paper_id] = payload
            else:
                path.unlink(missing_ok=True)
        return payloads

    def _case_essay_written_ocr_payloads(self) -> dict[str, dict]:
        return {
            PM_CASE_PAPER_ID: {
                "version": 1,
                "paper_id": PM_CASE_PAPER_ID,
                "material_id": PM_CASE_OCR_REFERENCE_ID,
                "questions": [
                    {
                        "number": 1,
                        "stem": PM_CASE_OCR_STEM,
                        "parts": [
                            {"number": number, "text": text}
                            for number, text in enumerate(PM_CASE_OCR_PARTS, 1)
                        ],
                        "figures": [
                            {
                                "page": 2,
                                "top": 80,
                                "bottom": 260,
                                "alt": PM_CASE_OCR_FIGURE_ALT,
                            },
                            {
                                "page": 2,
                                "top": 40,
                                "bottom": 200,
                                "left": 120,
                                "right": 880,
                                "alt": PM_CASE_OCR_CROP_ALT,
                            },
                        ],
                    },
                    {"number": 2, "stem": PM_CASE_OCR_STEM_ONLY},
                    {
                        "number": 3,
                        "parts": [
                            {"number": 1, "text": PM_CASE_OCR_PARTS[0]},
                            {"number": 2, "text": PM_CASE_OCR_PARTS[1]},
                        ],
                    },
                ],
            },
            PM_ESSAY_PAPER_ID: {
                "version": 1,
                "paper_id": PM_ESSAY_PAPER_ID,
                "material_id": PM_ESSAY_OCR_PROMPT_ID,
                "questions": [
                    {
                        "number": 1,
                        "title": PM_ESSAY_OCR_TITLE,
                        "requirements": PM_ESSAY_OCR_REQUIREMENTS,
                    }
                ],
            },
        }

    def _write_case_essay_ocr_fixture(self) -> dict[str, dict]:
        manifest = self._read_pm_manifest()
        materials = manifest.setdefault("materials", [])
        choice_paper_id = "2023-h2-b1-choice"
        choice_prompt = _ocr_material_id(choice_paper_id)
        for material_id, label, relative in (
            (
                choice_prompt,
                "Synthetic OCR choice prompt",
                "choice/pm-2023-h2-b1-choice-prompt.pdf",
            ),
            (
                PM_CASE_OCR_REFERENCE_ID,
                "Synthetic OCR case reference",
                "case/reference.pdf",
            ),
            (
                PM_ESSAY_OCR_PROMPT_ID,
                "Synthetic OCR essay prompt",
                "essay/prompt.pdf",
            ),
        ):
            materials.append(
                {"id": material_id, "label": label, "path": relative}
            )
            destination = self.pm_materials / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(
                f"%PDF-1.4\nsynthetic-{material_id}\n".encode("ascii")
            )

        session = next(
            item
            for item in manifest["sessions"]
            if item.get("id") == "2023-h2-b1"
        )
        choice = next(
            paper
            for paper in session["papers"]
            if paper.get("subject") == "choice"
        )
        choice["materials"] = [
            {"id": choice_prompt, "label": "Synthetic OCR choice prompt"}
        ]
        session["papers"].extend(
            [
                {
                    "subject": "case",
                    "expected": 3,
                    "finding": "Synthetic PM case finding",
                    "materials": [
                        {
                            "id": PM_CASE_OCR_REFERENCE_ID,
                            "label": "Synthetic OCR case reference",
                        }
                    ],
                    "sources": [],
                },
                {
                    "subject": "essay",
                    "expected": 1,
                    "finding": "Synthetic PM essay finding",
                    "materials": [
                        {
                            "id": PM_ESSAY_OCR_PROMPT_ID,
                            "label": "Synthetic OCR essay prompt",
                        }
                    ],
                    "sources": [],
                },
            ]
        )
        _write_json(self.root / PM_SESSIONS_FILE, manifest)

        page_two = {"material_id": PM_CASE_OCR_REFERENCE_ID, "page": 2}
        page_three = {"material_id": PM_CASE_OCR_REFERENCE_ID, "page": 3}
        self._write_pm_slots(
            {
                choice_paper_id: [
                    {
                        "number": 1,
                        "status": "located",
                        "flags": ["no_text_permission"],
                        "question_refs": [
                            {
                                "material_id": choice_prompt,
                                "page": 2,
                                "end_page": 3,
                            }
                        ],
                        "answer_refs": [],
                    }
                ],
                PM_CASE_PAPER_ID: [
                    {
                        "number": 1,
                        "status": "conflict",
                        "flags": [
                            "no_text_permission",
                            "case_context_missing",
                            "answer_conflict",
                        ],
                        "question_refs": [dict(page_two)],
                        "answer_refs": [
                            {
                                "material_id": PM_CASE_OCR_REFERENCE_ID,
                                "page": 2,
                                "end_page": 3,
                            }
                        ],
                        "parts": [
                            {
                                "number": number,
                                "question_refs": [dict(page_two)],
                            }
                            for number in (1, 2, 3)
                        ],
                        "note": "Synthetic audited conflict note",
                    },
                    {
                        "number": 2,
                        "status": "located",
                        "flags": [
                            "no_text_permission",
                            "case_context_missing",
                            "parts_incomplete",
                            "answer_missing",
                        ],
                        "question_refs": [dict(page_three)],
                        "answer_refs": [],
                        "parts": [
                            {
                                "number": 1,
                                "question_refs": [dict(page_three)],
                            }
                        ],
                    },
                    {
                        "number": 3,
                        "status": "located",
                        "flags": [
                            "no_text_permission",
                            "case_context_missing",
                            "answer_missing",
                        ],
                        "question_refs": [dict(page_three)],
                        "answer_refs": [dict(page_three)],
                        "parts": [
                            {
                                "number": number,
                                "question_refs": [dict(page_three)],
                            }
                            for number in (1, 2)
                        ],
                    },
                ],
                PM_ESSAY_PAPER_ID: [
                    {
                        "number": 1,
                        "status": "located",
                        "flags": ["no_text_permission"],
                        "question_refs": [
                            {
                                "material_id": PM_ESSAY_OCR_PROMPT_ID,
                                "page": 2,
                                "end_page": 3,
                            }
                        ],
                        "answer_refs": [],
                    }
                ],
            }
        )

        payloads = {
            choice_paper_id: self._four_batch_ocr_payload(choice_paper_id),
            **self._case_essay_written_ocr_payloads(),
        }
        for paper_id, payload in payloads.items():
            _write_json(self._default_ocr_path(paper_id), payload)
        return payloads

    def _synthetic_paper_info(self) -> dict[str, dict]:
        manifest = self._read_pm_manifest()
        registered = {
            item.get("id")
            for item in manifest.get("materials", [])
            if isinstance(item, dict)
        }
        papers = {}
        for session in manifest.get("sessions", []):
            for paper in session.get("papers", []):
                paper_id = f"{session['id']}-{paper['subject']}"
                papers[paper_id] = {
                    "subject": paper["subject"],
                    "expected": paper.get("expected"),
                    "materials": [
                        {"id": reference.get("id")}
                        for reference in paper.get("materials", [])
                        if isinstance(reference, dict)
                        and reference.get("id") in registered
                    ],
                }
        return papers

    def _read_slot_index_payload(self) -> dict:
        return json.loads(
            self._slot_index_path().read_text(encoding="utf-8")
        )

    def _verified_record(
        self,
        *,
        paper_id: str = "2023-h2-b1-choice",
        number: int = 1,
        rights: bool = True,
        stem: str = PM_SLOT_STEM,
        options=PM_SLOT_OPTIONS,
        answer_option_id: str = PM_SLOT_ANSWER,
        question_ref=None,
        answer_ref=None,
    ) -> dict:
        record = {
            "paper_id": paper_id,
            "number": number,
            "confirmed_same_version": True,
            "rights": {
                "scope": "local_transcription",
                "license": "synthetic-license-1",
                "attribution": "Synthetic permission attribution",
                "permission_ref": "synthetic-permission-1",
            },
            "question_ref": dict(
                question_ref or {"material_id": PM_SAMPLE_ID, "page": 1}
            ),
            "answer_ref": dict(
                answer_ref or {"material_id": PM_ANSWER_ID, "page": 1}
            ),
            "stem": stem,
            "options": [
                {"id": option_id, "text": text}
                for option_id, text in options
            ],
            "answer_option_id": answer_option_id,
        }
        if not rights:
            record.pop("rights", None)
        return record

    def _write_verified_slots(self, records: list[dict]) -> Path:
        path = (
            self.root
            / ".local"
            / "synthetic-project-manager-verified-slots.json"
        )
        _write_json(path, {"records": records})
        return path

    def _verified_environment(self, path: Path):
        return patch.dict(os.environ, {PM_SLOTS_ENV: str(path)})

    def _check_slot(
        self,
        client,
        paper_id: str,
        number: int,
        option_id: str,
        *,
        qualification: str = PROJECT_MANAGER,
    ):
        url = f"/api/v1/bank/papers/{paper_id}/slots/{number}/check"
        params = {"qualification": qualification}
        return client.post(url, params=params, json={"option_id": option_id})

    def _assert_no_raw_slot_fields(self, payload) -> None:
        forbidden = {
            "path",
            "file",
            "local_only",
            "permission_ref",
            "rights",
            "answer_option_id",
            "correct_option_id",
        }
        if isinstance(payload, dict):
            for key, value in payload.items():
                self.assertNotIn(
                    key, forbidden, f"unexpected raw slot field: {key}"
                )
                self._assert_no_raw_slot_fields(value)
        elif isinstance(payload, list):
            for value in payload:
                self._assert_no_raw_slot_fields(value)

    def _build(self):
        return exam_bank.build_bank(self.database, root=self.root)

    def _build_pm(self, destination=None):
        return exam_bank.build_bank(
            self.pm_database if destination is None else destination,
            root=self.root,
            qualification=PROJECT_MANAGER,
        )

    def _capture_logs(self) -> list[str]:
        records: list[str] = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record.getMessage())
        for name in ("", "uvicorn.error", "uvicorn.access"):
            logger = logging.getLogger(name)
            logger.addHandler(handler)
            self.addCleanup(logger.removeHandler, handler)
        return records

    def _client(self, *, host="127.0.0.1", address="127.0.0.1", port=50000):
        return TestClient(
            self.app,
            base_url=f"http://{host}",
            client=(address, port),
        )

    def _ids(self, client) -> list[str]:
        response = client.get("/api/v1/bank/questions", params={"limit": 100})
        self.assertEqual(response.status_code, 200, response.text)
        return [item["id"] for item in response.json()["items"]]

    # -- build and public summaries --------------------------------------

    def test_missing_database_is_503_and_native_routes_still_work(self):
        with self._client() as client:
            response = client.get("/api/v1/bank/")
            self.assertEqual(response.status_code, 503)
            self.assertIn("题库", response.json()["detail"])
            self.assertEqual(client.get("/api/v1/ping").status_code, 200)

    def test_overview_counts_flags_options_and_idempotence(self):
        summary = self._build()
        self.assertEqual(summary["original_counts"], {"choice": 1, "case": 1, "essay": 1})
        self.assertEqual(summary["candidate_count"], 4)
        self.assertEqual(summary["papers"]["2023-h2-choice"]["record_count"], 2)
        self.assertEqual(summary["papers"]["2023-h2-choice"]["flagged_count"], 1)
        self.assertEqual(summary["papers"]["2025-h2-choice"]["record_count"], 2)
        self.assertEqual(summary["papers"]["2025-h2-choice"]["flagged_count"], 2)

        with self._client() as client:
            response = client.get("/api/v1/bank", follow_redirects=False)
            self.assertEqual(response.status_code, 200, response.text)
            overview = response.json()
            self.assertEqual(overview["original_counts"], {"choice": 1, "case": 1, "essay": 1})
            self.assertEqual(overview["syllabus"]["knowledge_count"], 2)
            self.assertEqual(overview["syllabus"]["title"], "Synthetic syllabus")
            self.assertNotIn("knowledge", overview["syllabus"])

            syllabus_response = client.get("/api/v1/bank/syllabus")
            self.assertEqual(
                syllabus_response.status_code, 200, syllabus_response.text
            )
            self.assertEqual(
                syllabus_response.headers["cache-control"], "no-store"
            )
            syllabus = syllabus_response.json()
            self.assertEqual(syllabus["title"], "Synthetic syllabus")
            self.assertEqual(
                syllabus["knowledge"],
                [
                    {
                        "code": "1",
                        "parent_code": None,
                        "name": "Synthetic knowledge root",
                        "description": "Synthetic root description",
                    },
                    {
                        "code": "1.1",
                        "parent_code": "1",
                        "name": "Synthetic knowledge child",
                        "description": "Synthetic child description",
                    },
                ],
            )
            self.assertFalse(overview["local_review"])
            self.assertEqual(
                [subject["label"] for subject in overview["subjects"]],
                ["综合知识", "案例分析", "论文写作"],
            )
            sessions = {session["id"]: session for session in overview["sessions"]}
            self.assertEqual(sessions["2024-h1"]["papers"], [])
            self.assertEqual(sessions["2024-h1"]["status"], "not_held")
            papers = {
                paper["id"]: paper
                for session in overview["sessions"]
                for paper in session["papers"]
            }
            self.assertEqual(papers["2023-h2-choice"]["expected"], 75)
            self.assertEqual(papers["2025-h2-choice"]["flagged_count"], 2)
            self.assertEqual(papers["2024-h2-choice"]["record_count"], 0)

            choice_response = client.get(
                "/api/v1/bank/questions", params={"kind": "choice"}
            )
            self.assertEqual(choice_response.status_code, 200, choice_response.text)
            choice_list = choice_response.json()
            self.assertEqual(choice_list["total"], 1)
            self.assertEqual(choice_list["items"][0]["verification"], "original")
            self.assertEqual(choice_list["items"][0]["flags"], [])
            choice_id = choice_list["items"][0]["id"]

            detail = client.get(f"/api/v1/bank/questions/{choice_id}")
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.headers["cache-control"], "no-store")
            body = detail.json()
            self.assertNotIn("answer", body)
            self.assertNotIn("analysis", body)
            self.assertTrue(body["answer_available"])
            self.assertEqual(
                body["options"],
                [
                    {"id": "A", "text": "option one"},
                    {"id": "B", "text": "option two"},
                    {"id": "C", "text": "option three"},
                    {"id": "D", "text": "option four"},
                ],
            )
            answer = client.get(f"/api/v1/bank/questions/{choice_id}/answer")
            self.assertEqual(answer.status_code, 200, answer.text)
            self.assertEqual(answer.headers["cache-control"], "no-store")
            self.assertEqual(answer.json()["answer"], "A")
            self.assertEqual(answer.json()["analysis"], "Synthetic original choice reason")
            self.assertTrue(answer.json()["is_scoreable"])

            ids = self._ids(client)
            self._build()
            with self._client() as rebuilt_client:
                self.assertEqual(self._ids(rebuilt_client), ids)

    def test_case_and_essay_withhold_answers_until_reveal(self):
        self._build()
        with self._client() as client:
            case_item = client.get(
                "/api/v1/bank/questions", params={"kind": "case"}
            ).json()["items"][0]
            case_id = case_item["id"]
            case_detail = client.get(f"/api/v1/bank/questions/{case_id}").json()
            self.assertEqual(
                set(case_detail["items"][0]), {"seq", "stem", "score"}
            )
            self.assertNotIn("answer", case_detail)
            self.assertNotIn("analysis", case_detail)
            case_answer = client.get(
                f"/api/v1/bank/questions/{case_id}/answer"
            ).json()
            self.assertEqual(case_answer["answer"], "Synthetic case conclusion")
            self.assertEqual(
                [item["answer"] for item in case_answer["items"]],
                ["synthetic child answer one", "synthetic child answer two"],
            )
            self.assertFalse(case_answer["is_scoreable"])

            essay_item = client.get(
                "/api/v1/bank/questions", params={"kind": "essay"}
            ).json()["items"][0]
            essay_id = essay_item["id"]
            essay_detail = client.get(f"/api/v1/bank/questions/{essay_id}").json()
            self.assertNotIn("analysis", essay_detail)
            self.assertTrue(essay_detail["answer_available"])
            essay_answer = client.get(
                f"/api/v1/bank/questions/{essay_id}/answer"
            ).json()
            self.assertEqual(essay_answer["answer"], "Synthetic essay conclusion")
            self.assertEqual(essay_answer["analysis"], "Synthetic writing outline")
            self.assertFalse(essay_answer["is_scoreable"])

    def test_candidate_gate_is_local_and_host_bound(self):
        self._build()
        with self._client() as client:
            denied = client.get(
                "/api/v1/bank/questions", params={"paper": "2025-h2-choice"}
            )
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(
                client.get(
                    "/api/v1/bank/questions", params={"paper": "2024-h2-choice"}
                ).status_code,
                403,
            )
            self.assertEqual(
                client.get(
                    "/api/v1/bank/questions", params={"paper": "does-not-exist"}
                ).status_code,
                404,
            )
            self.assertEqual(
                client.get("/api/v1/bank/questions/candidate-unknown").status_code,
                404,
            )

        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as local:
                overview = local.get("/api/v1/bank/").json()
                self.assertTrue(overview["local_review"])
                response = local.get(
                    "/api/v1/bank/questions", params={"paper": "2025-h2-choice"}
                )
                self.assertEqual(response.status_code, 200, response.text)
                listing = response.json()
                self.assertEqual(listing["total"], 2)
                self.assertEqual(len(listing["items"]), 2)
                flags = set(listing["items"][0]["flags"])
                self.assertTrue(
                    {"duplicate_content", "answer_conflict", "session_attribution_conflict"}
                    <= flags
                )
                candidate_id = listing["items"][0]["id"]
                detail = local.get(f"/api/v1/bank/questions/{candidate_id}")
                self.assertEqual(detail.status_code, 200, detail.text)
                self.assertTrue(detail.json()["source"]["local_only"])
                self.assertEqual(
                    detail.json()["source"]["attribution"],
                    "data/materials/peterGuy326/ATTRIBUTION.md",
                )
                self.assertNotIn("answer", detail.json())
                self.assertNotIn("analysis", detail.json())
                revealed = local.get(
                    f"/api/v1/bank/questions/{candidate_id}/answer"
                )
                self.assertEqual(revealed.status_code, 200, revealed.text)
                self.assertFalse(revealed.json()["is_scoreable"])

                empty = local.get(
                    "/api/v1/bank/questions", params={"paper": "2024-h2-choice"}
                )
                self.assertEqual(empty.status_code, 200)
                self.assertEqual(empty.json()["total"], 0)

            with self._client(address="203.0.113.5") as remote:
                self.assertEqual(
                    remote.get(
                        "/api/v1/bank/questions", params={"paper": "2025-h2-choice"}
                    ).status_code,
                    403,
                )
            with self._client(host="example.com") as external_host:
                self.assertEqual(
                    external_host.get(
                        "/api/v1/bank/questions", params={"paper": "2025-h2-choice"}
                    ).status_code,
                    403,
                )
                self.assertFalse(external_host.get("/api/v1/bank/").json()["local_review"])

    def test_disabled_rights_keep_original_bank(self):
        _write_json(
            self.catalog,
            {
                "sources": [
                    {"id": "peterGuy326", "authorized_for_self_use": False}
                ]
            },
        )
        summary = self._build()
        self.assertEqual(summary["candidate_count"], 0)
        self.assertEqual(summary["original_counts"], {"choice": 1, "case": 1, "essay": 1})
        self.assertEqual(summary["papers"]["2025-h2-choice"]["record_count"], 0)

        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                overview = client.get("/api/v1/bank/").json()
                self.assertEqual(overview["original_counts"]["choice"], 1)
                response = client.get(
                    "/api/v1/bank/questions", params={"paper": "2025-h2-choice"}
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["total"], 0)
                self.assertEqual(
                    client.get(
                        "/api/v1/bank/questions", params={"kind": "choice"}
                    ).json()["total"],
                    1,
                )

    def test_candidate_row_pins_only_exact_repository_blob_url(self):
        source_file = "past-papers/comprehensive-by-year/2025下.md"
        blob = "https://github.com/PeterGuy326/senior-software-architect-review/blob/main/"
        pinned = (
            "https://github.com/PeterGuy326/senior-software-architect-review/blob/"
            "668d58243223b9f7f7f50bd6f3bbda92f6373aab/"
        )
        options = ["A. sample", "B. sample", "C. sample", "D. sample"]

        exact = _candidate(
            "Synthetic exact source URL prompt",
            {"repo": "peterGuy326", "file": source_file, "url": blob + source_file},
            year=2025,
            options=options,
            answer="A",
        )
        snapshot = json.loads(json.dumps(exact))
        row = exam_bank._candidate_row(exact, exact["source"], 0)
        self.assertEqual(
            row["source"]["url"],
            pinned + "past-papers/comprehensive-by-year/2025%E4%B8%8B.md",
        )
        self.assertEqual(exact, snapshot)
        self.assertIsNot(row["source"], exact["source"])

        unlisted_file = "past-papers/comprehensive-by-year/2023下.md"
        unlisted = _candidate(
            "Synthetic unlisted exact source URL prompt",
            {"repo": "peterGuy326", "file": unlisted_file, "url": blob + unlisted_file},
            year=2023,
            options=options,
            answer="A",
        )
        snapshot = json.loads(json.dumps(unlisted))
        row = exam_bank._candidate_row(unlisted, unlisted["source"], 0)
        self.assertEqual(row["source"]["url"], blob + unlisted_file)
        self.assertEqual(unlisted, snapshot)

        for url in (
            "https://example.invalid/unrelated",
            blob + "past-papers/comprehensive-by-year/2024上.md",
            pinned + source_file,
            blob + source_file + "?plain=1",
        ):
            fixture = _candidate(
                "Synthetic source lookalike prompt",
                {"repo": "peterGuy326", "file": source_file, "url": url},
                year=2025,
                options=options,
                answer="A",
            )
            snapshot = json.loads(json.dumps(fixture))
            row = exam_bank._candidate_row(fixture, fixture["source"], 0)
            self.assertEqual(row["source"]["url"], url)
            self.assertEqual(fixture, snapshot)

        missing = _candidate(
            "Synthetic missing source URL prompt",
            {"repo": "peterGuy326", "file": source_file},
            year=2025,
            options=options,
            answer="A",
        )
        row = exam_bank._candidate_row(missing, missing["source"], 0)
        self.assertNotIn("url", row["source"])
        self.assertNotIn("url", missing["source"])

    def test_unrelated_destination_is_not_replaced(self):
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.database.write_text("not a question bank\n", encoding="utf-8")
        with self.assertRaises(exam_bank.BankError):
            self._build()
        self.assertEqual(
            self.database.read_text(encoding="utf-8"), "not a question bank\n"
        )

        sqlite_path = Path(self.temporary.name) / "unrelated.sqlite3"
        connection = sqlite3.connect(sqlite_path)
        try:
            connection.execute("CREATE TABLE unrelated(value TEXT)")
            connection.execute("INSERT INTO unrelated VALUES ('keep me')")
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(exam_bank.BankError):
            exam_bank.build_bank(sqlite_path, root=self.root)
        connection = sqlite3.connect(sqlite_path)
        try:
            self.assertEqual(
                connection.execute("SELECT value FROM unrelated").fetchone()[0],
                "keep me",
            )
        finally:
            connection.close()

    def test_question_list_filters_and_limit(self):
        self._build()
        with self._client() as client:
            page = client.get(
                "/api/v1/bank/questions",
                params={"limit": 1, "offset": 0, "q": "Synthetic original"},
            )
            self.assertEqual(page.status_code, 200, page.text)
            self.assertEqual(page.json()["total"], 1)
            self.assertEqual(page.json()["items"][0]["kind"], "choice")
            self.assertEqual(
                client.get(
                    "/api/v1/bank/questions", params={"limit": 101}
                ).status_code,
                422,
            )
            self.assertEqual(
                client.get(
                    "/api/v1/bank/questions", params={"kind": "unknown"}
                ).status_code,
                422,
            )

    # -- project-manager qualification -----------------------------------

    def test_project_manager_bank_is_separate_and_serves_own_content(self):
        arch_summary = self._build()
        pm_summary = self._build_pm()
        self.assertEqual(
            arch_summary["original_counts"], {"choice": 1, "case": 1, "essay": 1}
        )
        self.assertEqual(
            pm_summary["original_counts"], {"choice": 2, "case": 0, "essay": 0}
        )
        self.assertTrue(self.database.is_file())
        self.assertTrue(self.pm_database.is_file())
        self.assertNotEqual(self.database, self.pm_database)

        with self._client() as client:
            arch_overview = client.get("/api/v1/bank").json()
            self.assertEqual(
                arch_overview["original_counts"],
                {"choice": 1, "case": 1, "essay": 1},
            )
            self.assertEqual(arch_overview["syllabus"]["title"], "Synthetic syllabus")
            self.assertNotIn("materials", arch_overview)

            pm_response = client.get(
                "/api/v1/bank", params={"qualification": PROJECT_MANAGER}
            )
            self.assertEqual(pm_response.status_code, 200, pm_response.text)
            pm_overview = pm_response.json()
            self.assertEqual(
                pm_overview["original_counts"],
                {"choice": 2, "case": 0, "essay": 0},
            )
            self.assertEqual(
                pm_overview["syllabus"]["title"], "Synthetic PM syllabus"
            )
            self.assertNotIn("knowledge", pm_overview["syllabus"])
            self.assertNotIn("materials", pm_overview)
            self.assertFalse(pm_overview["local_materials"])
            pm_sessions = {
                session["id"]: session for session in pm_overview["sessions"]
            }
            self.assertEqual(set(pm_sessions), {"2023-h2-b1"})
            pm_papers = {
                paper["id"]: paper
                for paper in pm_sessions["2023-h2-b1"]["papers"]
            }
            self.assertEqual(set(pm_papers), {"2023-h2-b1-choice"})
            self.assertEqual(
                pm_papers["2023-h2-b1-choice"]["materials"],
                [{"id": PM_SAMPLE_ID, "label": PM_SAMPLE_LABEL}],
            )
            self.assertNotIn("sample.pdf", pm_response.text)
            self.assertNotIn("choice/sample.pdf", pm_response.text)

            pm_listing_response = client.get(
                "/api/v1/bank/questions",
                params={"qualification": PROJECT_MANAGER, "limit": 100},
            )
            self.assertEqual(
                pm_listing_response.status_code, 200, pm_listing_response.text
            )
            pm_listing = pm_listing_response.json()
            self.assertEqual(pm_listing["total"], 2)
            pm_ids = {item["excerpt"]: item["id"] for item in pm_listing["items"]}
            self.assertEqual(
                set(pm_ids),
                {"Synthetic PM original alpha", "Synthetic PM original beta"},
            )
            alpha_id = pm_ids["Synthetic PM original alpha"]

            detail_response = client.get(
                f"/api/v1/bank/questions/{alpha_id}",
                params={"qualification": PROJECT_MANAGER},
            )
            self.assertEqual(detail_response.status_code, 200, detail_response.text)
            detail = detail_response.json()
            self.assertEqual(detail["stem"], "Synthetic PM original alpha")
            self.assertNotIn("answer", detail)
            self.assertNotIn("analysis", detail)
            self.assertTrue(detail["answer_available"])
            self.assertEqual(
                detail["options"],
                [
                    {"id": "A", "text": "PM option one"},
                    {"id": "B", "text": "PM option two"},
                    {"id": "C", "text": "PM option three"},
                    {"id": "D", "text": "PM option four"},
                ],
            )

            answer_response = client.get(
                f"/api/v1/bank/questions/{alpha_id}/answer",
                params={"qualification": PROJECT_MANAGER},
            )
            self.assertEqual(answer_response.status_code, 200, answer_response.text)
            self.assertEqual(answer_response.json()["answer"], "A")
            self.assertEqual(
                answer_response.json()["analysis"], "Synthetic PM alpha reason"
            )

            pm_syllabus_response = client.get(
                "/api/v1/bank/syllabus", params={"qualification": PROJECT_MANAGER}
            )
            self.assertEqual(
                pm_syllabus_response.status_code, 200, pm_syllabus_response.text
            )
            pm_syllabus = pm_syllabus_response.json()
            self.assertEqual(pm_syllabus["title"], "Synthetic PM syllabus")
            self.assertEqual(
                pm_syllabus["knowledge"],
                [
                    {
                        "code": "pm-1",
                        "parent_code": None,
                        "name": "Synthetic PM knowledge root",
                        "description": "Synthetic PM root description",
                    }
                ],
            )

            # The arch qualification remains the default and is unaffected by
            # the separately configured project-manager database.
            self.assertEqual(
                client.get("/api/v1/bank/syllabus").json()["title"],
                "Synthetic syllabus",
            )
            self.assertEqual(
                client.get(
                    "/api/v1/bank/questions", params={"limit": 100}
                ).json()["total"],
                3,
            )
            arch_ids = self._ids(client)
            self.assertEqual(
                client.get(
                    f"/api/v1/bank/questions/{arch_ids[0]}",
                    params={"qualification": PROJECT_MANAGER},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.get(f"/api/v1/bank/questions/{alpha_id}").status_code,
                404,
            )
            self.assertEqual(
                client.get(
                    f"/api/v1/bank/questions/{alpha_id}/answer"
                ).status_code,
                404,
            )

            for path in (
                "/api/v1/bank",
                "/api/v1/bank/questions",
                "/api/v1/bank/syllabus",
            ):
                self.assertEqual(
                    client.get(
                        path, params={"qualification": "synthetic-unknown"}
                    ).status_code,
                    422,
                    path,
                )

        wrong = Path(self.temporary.name) / "build" / "wrong-pm.sqlite3"
        _write_text(wrong, "synthetic wrong database\n")
        with patch.dict(os.environ, {PM_BANK_DB_ENV: str(wrong)}):
            with self._client() as client:
                self.assertEqual(
                    client.get(
                        "/api/v1/bank",
                        params={"qualification": PROJECT_MANAGER},
                    ).status_code,
                    503,
                )
                self.assertEqual(
                    client.get(
                        "/api/v1/bank/questions",
                        params={"qualification": PROJECT_MANAGER},
                    ).status_code,
                    503,
                )

    def test_project_manager_material_requires_local_review_and_own_registry(
        self,
    ):
        self._build()
        self._build_pm()
        endpoint = f"/api/v1/bank/materials/{PM_SAMPLE_ID}"
        params = {"qualification": PROJECT_MANAGER}
        logs = self._capture_logs()

        with self._client() as client:
            denied = client.get(endpoint, params=params)
            self.assertEqual(denied.status_code, 403, denied.text)

            with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
                allowed = client.get(endpoint, params=params)
                self.assertEqual(allowed.status_code, 200, allowed.text)
                self.assertEqual(allowed.content, PM_PDF_BYTES)
                self.assertEqual(
                    allowed.headers["content-type"].split(";")[0].strip().lower(),
                    "application/pdf",
                )
                self.assertIn("content-disposition", allowed.headers)
                self.assertTrue(
                    allowed.headers["content-disposition"]
                    .strip()
                    .lower()
                    .startswith("inline")
                )

                overview = client.get(
                    "/api/v1/bank", params={"qualification": PROJECT_MANAGER}
                )
                self.assertEqual(overview.status_code, 200, overview.text)
                self.assertTrue(overview.json()["local_materials"])
                ranged = client.get(
                    endpoint, params=params, headers={"Range": "bytes=0-4"}
                )
                self.assertEqual(ranged.status_code, 206, ranged.text)
                self.assertEqual(ranged.content, b"%PDF-")

                self.assertEqual(
                    client.get(endpoint).status_code,
                    404,
                )
                self.assertEqual(
                    client.get(
                        f"/api/v1/bank/materials/{PM_SAMPLE_ID}-unknown",
                        params=params,
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    client.get(
                        endpoint,
                        params={"qualification": "synthetic-unknown"},
                    ).status_code,
                    422,
                )

                with self._client(address="203.0.113.5") as remote:
                    remote_response = remote.get(endpoint, params=params)
                    self.assertEqual(
                        remote_response.status_code, 403, remote_response.text
                    )
                    self.assertNotEqual(remote_response.content, PM_PDF_BYTES)
                with self._client(host="example.com") as external_host:
                    external_response = external_host.get(endpoint, params=params)
                    self.assertEqual(
                        external_response.status_code,
                        403,
                        external_response.text,
                    )
                    self.assertNotEqual(external_response.content, PM_PDF_BYTES)

        self.assertFalse(
            any(
                "synthetic-pm-benign-material" in message
                for message in logs
            ),
            "material payload must never be logged",
        )

    def test_project_manager_material_rejects_escaped_or_non_pdf_files(self):
        self._build()
        endpoint = f"/api/v1/bank/materials/{PM_SAMPLE_ID}"
        params = {"qualification": PROJECT_MANAGER}
        manifest_path = self.root / PM_SESSIONS_FILE
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        escaped_pdf = self.pm_materials.parent / "escape.pdf"
        escaped_pdf.write_bytes(PM_PDF_BYTES)
        manifest["materials"][0]["path"] = "../escape.pdf"
        _write_json(manifest_path, manifest)
        escaped_database = (
            Path(self.temporary.name) / "build" / "pm-escape.sqlite3"
        )
        try:
            self._build_pm(escaped_database)
        except Exception:
            # A build-time rejection of the escaping path is acceptable.
            pass
        else:
            with patch.dict(
                os.environ,
                {
                    PM_BANK_DB_ENV: str(escaped_database),
                    exam_bank.LOCAL_REVIEW_ENV: "1",
                },
            ):
                with self._client() as client:
                    escaped = client.get(endpoint, params=params)
            self.assertEqual(escaped.status_code, 404, escaped.text)
            self.assertNotEqual(escaped.content, PM_PDF_BYTES)

        manifest["materials"][0]["path"] = "choice/sample.pdf"
        _write_json(manifest_path, manifest)
        self._build_pm()
        sample = self.pm_materials / "choice" / "sample.pdf"
        altered = b"GIF89a-synthetic-non-pdf-payload\n"

        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                original = client.get(endpoint, params=params)
                self.assertEqual(original.status_code, 200, original.text)
                self.assertEqual(original.content, PM_PDF_BYTES)
                sample.write_bytes(altered)
                rejected = client.get(endpoint, params=params)

        self.assertIn(rejected.status_code, (400, 404, 415, 422), rejected.text)
        self.assertNotEqual(rejected.content, altered)

    def test_project_manager_material_pages_render_and_guard_invalid_requests(
        self,
    ):
        self._write_two_page_material_pdf()
        self._build_pm()
        params = {"qualification": PROJECT_MANAGER}
        pages_endpoint = f"/api/v1/bank/materials/{PM_SAMPLE_ID}/pages"

        with self._client() as client:
            disabled = client.get(f"{pages_endpoint}/1", params=params)
            self.assertEqual(disabled.status_code, 403, disabled.text)

            with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
                first = client.get(f"{pages_endpoint}/1", params=params)
                second = client.get(f"{pages_endpoint}/2", params=params)
                self.assertEqual(first.status_code, 200, first.text)
                self.assertEqual(second.status_code, 200, second.text)
                for rendered in (first, second):
                    self.assertEqual(
                        rendered.headers["content-type"].split(";")[0]
                        .strip()
                        .lower(),
                        "image/png",
                    )
                    self.assertEqual(rendered.headers["cache-control"], "no-store")
                    self.assertEqual(
                        rendered.headers["x-content-type-options"], "nosniff"
                    )
                    self.assertTrue(
                        rendered.content.startswith(b"\x89PNG\r\n\x1a\n")
                    )
                    self.assertNotIn(str(self.pm_materials), rendered.text)

                self.assertNotEqual(first.content, second.content)
                with Image.open(io.BytesIO(first.content)) as image:
                    first_size = image.size
                    first_pixel = image.convert("RGB").getpixel(
                        (first_size[0] // 2, first_size[1] // 2)
                    )
                with Image.open(io.BytesIO(second.content)) as image:
                    second_size = image.size
                    second_pixel = image.convert("RGB").getpixel(
                        (second_size[0] // 2, second_size[1] // 2)
                    )
                self.assertNotEqual(first_size, second_size)
                self.assertGreater(first_size[0], first_size[1])
                self.assertGreater(second_size[1], second_size[0])
                self.assertEqual(max(first_size), 1920)
                self.assertEqual(max(second_size), 1920)
                self.assertNotEqual(first_pixel, second_pixel)

                full_width, full_height = first_size
                crops = {}
                for label, bounds in (
                    ("top", {"top": "0", "bottom": "500"}),
                    ("bottom", {"top": "500", "bottom": "1000"}),
                ):
                    with self.subTest(crop=label):
                        cropped = client.get(
                            f"{pages_endpoint}/1",
                            params={**params, **bounds},
                        )
                        self.assertEqual(
                            cropped.status_code, 200, cropped.text
                        )
                        self.assertEqual(
                            cropped.headers["content-type"].split(";")[0]
                            .strip()
                            .lower(),
                            "image/png",
                        )
                        self.assertEqual(
                            cropped.headers["cache-control"], "no-store"
                        )
                        self.assertEqual(
                            cropped.headers["x-content-type-options"],
                            "nosniff",
                        )
                        self.assertTrue(
                            cropped.content.startswith(b"\x89PNG\r\n\x1a\n")
                        )
                        with Image.open(io.BytesIO(cropped.content)) as image:
                            crop_size = image.size
                            crop_pixel = image.convert("RGB").getpixel(
                                (
                                    crop_size[0] // 2,
                                    crop_size[1] // 2,
                                )
                            )
                        self.assertEqual(crop_size[0], full_width)
                        self.assertLessEqual(
                            abs(crop_size[1] * 2 - full_height), 2
                        )
                        crops[label] = (crop_size, crop_pixel)

                top_size, top_pixel = crops["top"]
                bottom_size, bottom_pixel = crops["bottom"]
                self.assertEqual(
                    top_size[1] + bottom_size[1], full_height
                )
                self.assertNotEqual(top_pixel, bottom_pixel)
                # The synthetic PDF is rasterised through JPEG, so allow
                # compression tolerance and assert the dominant channels.
                self.assertGreater(top_pixel[0], top_pixel[1] + 50)
                self.assertGreater(top_pixel[0], top_pixel[2] + 50)
                self.assertGreater(bottom_pixel[1], bottom_pixel[0] + 50)
                self.assertGreater(bottom_pixel[1], bottom_pixel[2] + 50)

                p2_full_width, p2_full_height = second_size
                horizontal_crops = {}
                for label, bounds in (
                    ("left-half", {"left": "0", "right": "500"}),
                    (
                        "right-half",
                        {
                            "top": "0",
                            "bottom": "500",
                            "left": "500",
                            "right": "1000",
                        },
                    ),
                ):
                    with self.subTest(crop=label):
                        cropped = client.get(
                            f"{pages_endpoint}/2",
                            params={**params, **bounds},
                        )
                        self.assertEqual(
                            cropped.status_code, 200, cropped.text
                        )
                        self.assertEqual(
                            cropped.headers["content-type"].split(";")[0]
                            .strip()
                            .lower(),
                            "image/png",
                        )
                        self.assertEqual(
                            cropped.headers["cache-control"], "no-store"
                        )
                        self.assertEqual(
                            cropped.headers["x-content-type-options"],
                            "nosniff",
                        )
                        self.assertTrue(
                            cropped.content.startswith(b"\x89PNG\r\n\x1a\n")
                        )
                        with Image.open(io.BytesIO(cropped.content)) as image:
                            crop_size = image.size
                            crop_pixel = image.convert("RGB").getpixel(
                                (
                                    crop_size[0] // 2,
                                    crop_size[1] // 2,
                                )
                            )
                        horizontal_crops[label] = (crop_size, crop_pixel)

                left_size, left_pixel = horizontal_crops["left-half"]
                right_size, right_pixel = horizontal_crops["right-half"]
                self.assertLessEqual(
                    abs(left_size[0] * 2 - p2_full_width), 2
                )
                self.assertLessEqual(
                    abs(right_size[0] * 2 - p2_full_width), 2
                )
                self.assertEqual(left_size[1], p2_full_height)
                self.assertLessEqual(
                    abs(right_size[1] * 2 - p2_full_height), 2
                )
                # The second page is blue on the left half and green on the
                # right half; JPEG rounding still leaves the dominant channel.
                self.assertGreater(left_pixel[2], left_pixel[0] + 50)
                self.assertGreater(left_pixel[2], left_pixel[1] + 50)
                self.assertGreater(right_pixel[1], right_pixel[0] + 50)
                self.assertGreater(right_pixel[1], right_pixel[2] + 50)

                invalid_horizontal = client.get(
                    f"{pages_endpoint}/2",
                    params={**params, "left": "0"},
                )
                self.assertEqual(
                    invalid_horizontal.status_code, 422,
                    invalid_horizontal.text,
                )

                for bad_crop in (
                    {"top": "0"},
                    {"top": "500", "bottom": "500"},
                    {"top": "-1", "bottom": "500"},
                    {"top": "0", "bottom": "1001"},
                    {"top": "100.5", "bottom": "500"},
                ):
                    with self.subTest(crop=bad_crop):
                        invalid_crop = client.get(
                            f"{pages_endpoint}/1",
                            params={**params, **bad_crop},
                        )
                        self.assertEqual(
                            invalid_crop.status_code, 422,
                            invalid_crop.text,
                        )
                        self.assertEqual(
                            invalid_crop.headers["content-type"]
                            .split(";")[0]
                            .strip()
                            .lower(),
                            "application/json",
                        )
                        self.assertFalse(
                            invalid_crop.content.startswith(b"\x89PNG")
                        )

                ranged = client.get(
                    f"/api/v1/bank/materials/{PM_SAMPLE_ID}",
                    params=params,
                    headers={"Range": "bytes=0-4"},
                )
                self.assertEqual(ranged.status_code, 206, ranged.text)
                self.assertEqual(ranged.content, b"%PDF-")

                for bad_page in (
                    "0",
                    "-1",
                    "1.5",
                    "abc",
                    "3",
                    "9999999999",
                    "9" * 1050,
                ):
                    with self.subTest(page=bad_page):
                        invalid = client.get(
                            f"{pages_endpoint}/{bad_page}", params=params
                        )
                        self.assertEqual(invalid.status_code, 404, invalid.text)
                        self.assertEqual(
                            invalid.headers["content-type"].split(";")[0]
                            .strip()
                            .lower(),
                            "application/json",
                        )
                        self.assertNotIn("pdfium", invalid.text.lower())
                        self.assertNotIn(str(self.pm_materials), invalid.text)
                        self.assertFalse(
                            invalid.content.startswith(b"\x89PNG")
                        )

                unknown_material = client.get(
                    f"/api/v1/bank/materials/pm-unlisted-material/pages/1",
                    params=params,
                )
                self.assertEqual(
                    unknown_material.status_code, 404, unknown_material.text
                )
                wrong_qualification = client.get(
                    f"{pages_endpoint}/1",
                    params={"qualification": "architect"},
                )
                self.assertEqual(
                    wrong_qualification.status_code, 404,
                    wrong_qualification.text,
                )

                with self._client(address="203.0.113.5") as remote:
                    remote_page = remote.get(
                        f"{pages_endpoint}/1", params=params
                    )
                    self.assertEqual(
                        remote_page.status_code, 403, remote_page.text
                    )
                with self._client(host="example.com") as external_host:
                    external_page = external_host.get(
                        f"{pages_endpoint}/1", params=params
                    )
                    self.assertEqual(
                        external_page.status_code, 403, external_page.text
                    )

                self._write_two_page_material_pdf()
                sample = self.pm_materials / "choice" / "sample.pdf"
                sample.write_bytes(
                    b"%PDF-1.4\nsynthetic-corrupt-material\n"
                )
                corrupt = client.get(f"{pages_endpoint}/1", params=params)

        self.assertEqual(corrupt.status_code, 404, corrupt.text)
        self.assertNotIn("pdfium", corrupt.text.lower())
        self.assertNotIn(str(self.pm_materials), corrupt.text)
        self.assertFalse(corrupt.content.startswith(b"\x89PNG"))

    def test_project_manager_slots_hide_raw_material_details_and_check_answers(
        self,
    ):
        self._prepare_pm_slot_materials()
        paper_id = "2023-h2-b1-choice"
        expected = self._pm_expected(paper_id)
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(number, status="verified", flags=())
                    if number == 1
                    else self._located_slot(number)
                    for number in range(1, expected + 1)
                ]
            }
        )
        verified = self._write_verified_slots([self._verified_record()])
        with self._verified_environment(verified):
            self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        endpoint = f"/api/v1/bank/papers/{paper_id}/slots"
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                response = client.get(endpoint, params=params)
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body["paper_id"], paper_id)
                self.assertEqual(body["subject"], "choice")
                self.assertEqual(body["expected"], expected)
                self.assertEqual(len(body["slots"]), expected)
                self.assertEqual(
                    [slot["number"] for slot in body["slots"]],
                    list(range(1, expected + 1)),
                )

                slot = body["slots"][0]
                self.assertEqual(slot["status"], "verified")
                self.assertEqual(slot["flags"], [])
                self.assertTrue(slot["is_scoreable"])
                self.assertEqual(
                    [
                        (ref.get("material_id"), ref.get("page"))
                        for ref in slot["question_refs"]
                    ],
                    [(PM_SAMPLE_ID, 1)],
                )
                self.assertEqual(
                    [
                        (ref.get("material_id"), ref.get("page"))
                        for ref in slot["answer_refs"]
                    ],
                    [(PM_ANSWER_ID, 1)],
                )
                self.assertEqual(slot["question"]["stem"], PM_SLOT_STEM)
                self.assertEqual(
                    slot["question"]["options"],
                    [
                        {"id": option_id, "text": text}
                        for option_id, text in PM_SLOT_OPTIONS
                    ],
                )
                self.assertEqual(
                    slot["question"]["license"], "synthetic-license-1"
                )
                self.assertEqual(
                    slot["question"]["attribution"],
                    "Synthetic permission attribution",
                )

                for forbidden in (
                    "choice/sample.pdf",
                    "choice/answer.pdf",
                    "local_only",
                    "local_transcription",
                    "synthetic-permission-1",
                    "permission_ref",
                    "answer_option_id",
                    "correct_option_id",
                ):
                    self.assertNotIn(forbidden, response.text)
                self._assert_no_raw_slot_fields(body)

                ranged = client.get(
                    f"/api/v1/bank/materials/{PM_SAMPLE_ID}",
                    params=params,
                    headers={"Range": "bytes=0-4"},
                )
                self.assertEqual(ranged.status_code, 206, ranged.text)
                self.assertEqual(ranged.content, b"%PDF-")

                wrong = self._check_slot(client, paper_id, 1, "A")
                self.assertEqual(wrong.status_code, 200, wrong.text)
                self.assertFalse(wrong.json()["correct"])
                self.assertEqual(
                    wrong.json()["correct_option_id"], PM_SLOT_ANSWER
                )
                right = self._check_slot(
                    client, paper_id, 1, PM_SLOT_ANSWER
                )
                self.assertEqual(right.status_code, 200, right.text)
                self.assertTrue(right.json()["correct"])
                self.assertEqual(
                    right.json()["correct_option_id"], PM_SLOT_ANSWER
                )
                for payload in (wrong.json(), right.json()):
                    self.assertLessEqual(
                        {"correct", "correct_option_id"}, set(payload)
                    )
                    self.assertNotIn("permission_ref", json.dumps(payload))

    def test_project_manager_slots_generate_unreviewed_defaults(self):
        self._prepare_pm_slot_materials()
        paper_id = "2023-h2-b1-choice"
        expected = self._pm_expected(paper_id)
        self.assertGreaterEqual(expected, 2)
        self._write_pm_slots({paper_id: [self._located_slot(1)]})
        self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        endpoint = f"/api/v1/bank/papers/{paper_id}/slots"
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                response = client.get(endpoint, params=params)
                self.assertEqual(response.status_code, 200, response.text)
                slots = response.json()["slots"]
                self.assertEqual(
                    [slot["number"] for slot in slots],
                    list(range(1, expected + 1)),
                )
                generated = next(
                    slot for slot in slots if slot["number"] != 1
                )
                self.assertFalse(generated["is_scoreable"])
                self.assertEqual(generated["question_refs"], [])
                self.assertEqual(generated["answer_refs"], [])
                self.assertFalse(generated.get("question"))
                rendered = json.dumps(generated).lower()
                self.assertTrue(
                    "unreviewed" in rendered
                    or "generated" in rendered
                    or generated["status"] not in {"located", "verified"},
                    rendered,
                )

                indexed = self._check_slot(client, paper_id, 1, "A")
                self.assertEqual(indexed.status_code, 409, indexed.text)
                default = self._check_slot(
                    client, paper_id, generated["number"], "A"
                )
                self.assertEqual(default.status_code, 409, default.text)

    def test_project_manager_overview_lists_slot_papers_only_locally(self):
        self._prepare_pm_slot_materials()
        paper_id = "2023-h2-b1-choice"
        expected = self._pm_expected(paper_id)
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(number, status="verified", flags=())
                    if number == 1
                    else self._located_slot(number)
                    for number in range(1, expected + 1)
                ]
            }
        )
        verified = self._write_verified_slots([self._verified_record()])
        with self._verified_environment(verified):
            self._build()
            self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        with self._client() as client:
            arch_overview = client.get("/api/v1/bank").json()
            self.assertNotIn("slot_papers", arch_overview)
            disabled = client.get("/api/v1/bank", params=params).json()
            self.assertEqual(disabled.get("slot_papers", []), [])
            self.assertFalse(disabled["local_review"])

            with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
                enabled = client.get("/api/v1/bank", params=params)
                self.assertEqual(enabled.status_code, 200, enabled.text)
                overview = enabled.json()
                self.assertTrue(overview["local_review"])
                slot_papers = overview.get("slot_papers")
                self.assertIsInstance(slot_papers, list)
                self.assertTrue(slot_papers)
                self.assertIn(paper_id, json.dumps(slot_papers))
                self.assertNotIn("choice/sample.pdf", enabled.text)
                self.assertNotIn("choice/answer.pdf", enabled.text)

                # The architect overview keeps its existing shape.
                arch_enabled = client.get("/api/v1/bank").json()
                self.assertNotIn("slot_papers", arch_enabled)

                with patch.dict(
                    os.environ, {PM_MATERIALS_ROOT_ENV: ""}
                ):
                    unrooted = client.get("/api/v1/bank", params=params)
                    self.assertEqual(
                        unrooted.status_code, 200, unrooted.text
                    )
                    no_materials = unrooted.json()
                    self.assertFalse(no_materials["local_materials"])
                    self.assertEqual(
                        no_materials.get("slot_papers", []), []
                    )
                    known = client.get(
                        f"/api/v1/bank/papers/{paper_id}/slots",
                        params=params,
                    )
                    self.assertEqual(known.status_code, 200, known.text)

    def test_project_manager_slots_require_local_review_and_supported_batch(
        self,
    ):
        self._prepare_pm_slot_materials(
            include_case=True,
            include_essay=True,
            include_other_batch=True,
        )
        paper_id = "2023-h2-b1-choice"
        expected = self._pm_expected(paper_id)
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(number)
                    for number in range(1, expected + 1)
                ],
                "2023-h2-b1-case": [
                    {
                        "number": 1,
                        "status": "verified",
                        "flags": [],
                        "question_refs": [
                            {"material_id": PM_CASE_ID, "page": 1}
                        ],
                        "answer_refs": [],
                    }
                ],
            }
        )
        self._build()
        self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        endpoint = f"/api/v1/bank/papers/{paper_id}/slots"
        with self._client() as client:
            self.assertEqual(client.get(endpoint, params=params).status_code, 403)
            self.assertEqual(
                self._check_slot(
                    client, paper_id, 1, PM_SLOT_ANSWER
                ).status_code,
                403,
            )
            with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
                self.assertEqual(
                    client.get(endpoint, params=params).status_code, 200
                )
                self.assertEqual(
                    client.get(
                        f"/api/v1/bank/papers/2023-h2-b1-case/slots",
                        params=params,
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    client.get(
                        f"/api/v1/bank/papers/2023-h2-b1-essay/slots",
                        params=params,
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    client.get(
                        f"/api/v1/bank/papers/2023-h2-b2-choice/slots",
                        params=params,
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    client.get(
                        "/api/v1/bank/papers/2023-h2-b1-unknown/slots",
                        params=params,
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    client.get(
                        endpoint,
                        params={"qualification": "architect"},
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    self._check_slot(
                        client,
                        "2023-h2-b1-case",
                        1,
                        PM_SLOT_ANSWER,
                    ).status_code,
                    409,
                )

        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client(address="203.0.113.5") as remote:
                self.assertEqual(
                    remote.get(endpoint, params=params).status_code, 403
                )
                self.assertEqual(
                    self._check_slot(
                        remote, paper_id, 1, PM_SLOT_ANSWER
                    ).status_code,
                    403,
                )
            with self._client(host="example.com") as external_host:
                self.assertEqual(
                    external_host.get(endpoint, params=params).status_code,
                    403,
                )

    def test_project_manager_slots_require_an_index_at_runtime(self):
        self._build_pm()
        paper_id = "2023-h2-b1-choice"
        params = {"qualification": PROJECT_MANAGER}
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                self.assertEqual(
                    client.get(
                        f"/api/v1/bank/papers/{paper_id}/slots",
                        params=params,
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    self._check_slot(
                        client, paper_id, 1, PM_SLOT_ANSWER
                    ).status_code,
                    404,
                )

    def test_project_manager_rejects_invalid_verified_slots_without_replacing_bank(
        self,
    ):
        self._prepare_pm_slot_materials()
        paper_id = "2023-h2-b1-choice"
        expected = self._pm_expected(paper_id)
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(number, status="verified", flags=())
                    if number == 1
                    else self._located_slot(number)
                    for number in range(1, expected + 1)
                ]
            }
        )
        verified = self._write_verified_slots([self._verified_record()])
        with self._verified_environment(verified):
            self._build_pm()
        original = self.pm_database.read_bytes()

        missing_option = self._verified_record()
        missing_option["options"] = missing_option["options"][:3]
        missing_rights = self._verified_record(rights=False)
        with self._verified_environment(verified):
            for label, record in (
                ("missing-option", missing_option),
                ("missing-rights", missing_rights),
            ):
                with self.subTest(mutation=label):
                    self._write_verified_slots([record])
                    with self.assertRaises(exam_bank.BankError):
                        self._build_pm()
                    self.assertEqual(
                        self.pm_database.read_bytes(), original
                    )

    def test_project_manager_verified_supplement_approves_located_slot(self):
        self._prepare_pm_slot_materials()
        paper_id = "2023-h2-b1-choice"
        index_path = self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(
                        1,
                        flags=("no_text_permission", "answer_unverified"),
                        question_ref={
                            "material_id": PM_SAMPLE_ID,
                            "page": 1,
                            "top": 100,
                            "bottom": 400,
                        },
                    )
                ]
            }
        )
        original_metadata = index_path.read_bytes()
        verified = self._write_verified_slots([self._verified_record()])
        with self._verified_environment(verified):
            self._build_pm()
        self.assertEqual(index_path.read_bytes(), original_metadata)

        params = {"qualification": PROJECT_MANAGER}
        endpoint = f"/api/v1/bank/papers/{paper_id}/slots"
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                response = client.get(endpoint, params=params)
                self.assertEqual(response.status_code, 200, response.text)
                slot = next(
                    item
                    for item in response.json()["slots"]
                    if item["number"] == 1
                )
                self.assertEqual(slot["status"], "verified")
                self.assertEqual(slot["flags"], [])
                self.assertTrue(slot["is_scoreable"])
                self.assertEqual(
                    slot["question_refs"],
                    [
                        {
                            "material_id": PM_SAMPLE_ID,
                            "page": 1,
                            "top": 100,
                            "bottom": 400,
                        }
                    ],
                )
                self.assertEqual(
                    slot["question"]["license"], "synthetic-license-1"
                )
                correct = self._check_slot(
                    client, paper_id, 1, PM_SLOT_ANSWER
                )
                self.assertEqual(correct.status_code, 200, correct.text)
                self.assertTrue(correct.json()["correct"])

        self.assertEqual(index_path.read_bytes(), original_metadata)
        previous_database = self.pm_database.read_bytes()
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(
                        1,
                        flags=(
                            "no_text_permission",
                            "figure_unconfirmed",
                        ),
                    )
                ]
            }
        )
        with self._verified_environment(verified):
            with self.assertRaises(exam_bank.BankError):
                self._build_pm()
        self.assertEqual(self.pm_database.read_bytes(), previous_database)

    def test_project_manager_slots_reject_cross_paper_and_negative_page_refs(
        self,
    ):
        self._prepare_pm_slot_materials(include_case=True)
        paper_id = "2023-h2-b1-choice"
        references = (
            ("cross-paper", {"material_id": PM_CASE_ID, "page": 1}),
            ("negative-page", {"material_id": PM_SAMPLE_ID, "page": -1}),
        )
        for index, (label, reference) in enumerate(references):
            with self.subTest(reference=label):
                self._write_pm_slots(
                    {
                        paper_id: [
                            self._located_slot(question_ref=reference)
                        ]
                    }
                )
                destination = (
                    Path(self.temporary.name)
                    / "build"
                    / f"invalid-slot-{index}.sqlite3"
                )
                with self.assertRaises(exam_bank.BankError):
                    self._build_pm(destination)

    def test_project_manager_ocr_slots_expose_local_question_only(self):
        paper_id = "2023-h2-b1-choice"
        manifest = self._prepare_pm_slot_materials()
        manifest = json.loads(
            json.dumps(manifest).replace(PM_SAMPLE_ID, PM_OCR_PROMPT_ID)
        )
        _write_json(self.root / PM_SESSIONS_FILE, manifest)
        registered = self._read_pm_manifest()
        choice_paper = next(
            paper
            for session in registered["sessions"]
            for paper in session["papers"]
            if f"{session['id']}-{paper['subject']}" == paper_id
        )
        registered_ids = [item["id"] for item in choice_paper["materials"]]
        self.assertIn(PM_OCR_PROMPT_ID, registered_ids)
        self.assertIn(PM_ANSWER_ID, registered_ids)
        self.assertNotIn(PM_SAMPLE_ID, registered_ids)

        self.assertEqual(self._pm_expected(paper_id), 2)
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(
                        1,
                        question_ref={
                            "material_id": PM_OCR_PROMPT_ID,
                            "page": 2,
                            "end_page": 3,
                        },
                    ),
                    {
                        "number": 2,
                        "status": "missing",
                        "flags": [],
                        "question_refs": [],
                        "answer_refs": [],
                    },
                ]
            }
        )
        ocr = {
            "version": 1,
            "paper_id": paper_id,
            "material_id": PM_OCR_PROMPT_ID,
            "questions": [
                {
                    "number": 1,
                    "stem": PM_OCR_STEM,
                    "options": [
                        {"id": option_id, "text": text}
                        for option_id, text in PM_OCR_OPTIONS
                    ],
                    "figures": [
                        {
                            "page": 3,
                            "top": 100,
                            "bottom": 500,
                            "left": 180,
                            "right": 580,
                            "alt": "Synthetic figure",
                        }
                    ],
                }
            ],
        }
        ocr_path = self.root / pm_slots.OCR_SLOTS_FILE
        _write_json(ocr_path, ocr)
        self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        endpoint = f"/api/v1/bank/papers/{paper_id}/slots"
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                response = client.get(endpoint, params=params)
                self.assertEqual(response.status_code, 200, response.text)
                slots = response.json()["slots"]
                self.assertEqual([slot["number"] for slot in slots], [1, 2])

                slot = slots[0]
                self.assertEqual(slot["status"], "located")
                self.assertFalse(slot["is_scoreable"])
                question = slot["question"]
                self.assertEqual(question["source"], "local_ocr")
                self.assertEqual(question["stem"], PM_OCR_STEM)
                self.assertEqual(
                    question["options"],
                    [
                        {"id": "A", "text": "Synthetic OCR option alpha"},
                        {"id": "B", "text": "Synthetic OCR option beta"},
                        {"id": "C", "text": "Synthetic OCR option gamma"},
                        {"id": "D", "text": "Synthetic OCR option delta"},
                    ],
                )
                self.assertEqual(len(question["figures"]), 1)
                figure = question["figures"][0]
                self.assertEqual(figure["material_id"], PM_OCR_PROMPT_ID)
                self.assertEqual(figure["page"], 3)
                self.assertEqual((figure["top"], figure["bottom"]), (100, 500))
                self.assertEqual((figure["left"], figure["right"]), (180, 580))
                self.assertEqual(figure["alt"], "Synthetic figure")
                self.assertFalse(
                    set(question)
                    & {"answer", "answer_option_id", "correct_option_id"}
                )
                self.assertNotIn('"answer"', json.dumps(question))

                missing = slots[1]
                self.assertEqual(missing["status"], "missing")
                self.assertFalse(missing["is_scoreable"])
                self.assertNotIn("question", missing)

                blocked = self._check_slot(client, paper_id, 1, "B")
                self.assertEqual(blocked.status_code, 409, blocked.text)

            with self._client(address="203.0.113.5") as remote:
                self.assertEqual(
                    remote.get(endpoint, params=params).status_code, 403
                )
                self.assertEqual(
                    self._check_slot(remote, paper_id, 1, "B").status_code,
                    403,
                )
            with self._client(host="example.com") as external_host:
                self.assertEqual(
                    external_host.get(endpoint, params=params).status_code,
                    403,
                )
            with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "0"}):
                with self._client() as client:
                    self.assertEqual(
                        client.get(endpoint, params=params).status_code, 403
                    )
                    self.assertEqual(
                        self._check_slot(
                            client, paper_id, 1, "B"
                        ).status_code,
                        403,
                    )

    def test_project_manager_ocr_rejects_malformed_and_keeps_verified_grading(
        self,
    ):
        paper_id = "2023-h2-b1-choice"
        manifest = self._prepare_pm_slot_materials()
        manifest = json.loads(
            json.dumps(manifest).replace(PM_SAMPLE_ID, PM_OCR_PROMPT_ID)
        )
        _write_json(self.root / PM_SESSIONS_FILE, manifest)
        self._write_pm_slots(
            {
                paper_id: [
                    self._located_slot(
                        1,
                        question_ref={
                            "material_id": PM_OCR_PROMPT_ID,
                            "page": 2,
                            "end_page": 3,
                        },
                    ),
                    {
                        "number": 2,
                        "status": "missing",
                        "flags": [],
                        "question_refs": [],
                        "answer_refs": [],
                    },
                ]
            }
        )
        ocr = {
            "version": 1,
            "paper_id": paper_id,
            "material_id": PM_OCR_PROMPT_ID,
            "questions": [
                {
                    "number": 1,
                    "stem": PM_OCR_STEM,
                    "options": [
                        {"id": option_id, "text": text}
                        for option_id, text in PM_OCR_OPTIONS
                    ],
                    "figures": [
                        {
                            "page": 3,
                            "top": 100,
                            "bottom": 500,
                            "alt": "Synthetic figure",
                        }
                    ],
                }
            ],
        }
        ocr_path = self.root / pm_slots.OCR_SLOTS_FILE
        _write_json(ocr_path, ocr)
        self._build_pm()
        previous_database = self.pm_database.read_bytes()

        outside_ref = json.loads(json.dumps(ocr))
        outside_ref["questions"][0]["figures"][0]["page"] = 4
        partial_x_crop = json.loads(json.dumps(ocr))
        partial_x_crop["questions"][0]["figures"][0]["left"] = 180
        duplicate_options = json.loads(json.dumps(ocr))
        duplicate_option_items = duplicate_options["questions"][0]["options"]
        duplicate_option_items[1]["id"] = duplicate_option_items[0]["id"]
        unknown_field = json.loads(json.dumps(ocr))
        unknown_field["questions"][0]["answer"] = "B"
        unlocated_number = json.loads(json.dumps(ocr))
        unlocated_number["questions"][0]["number"] = 2
        for label, payload, number in (
            ("figure-page-outside-ref", outside_ref, "1"),
            ("figure-partial-x-crop", partial_x_crop, "1"),
            ("duplicate-option-ids", duplicate_options, "1"),
            ("unknown-field", unknown_field, "1"),
            ("unlocated-number", unlocated_number, "2"),
        ):
            with self.subTest(malformation=label):
                _write_json(ocr_path, payload)
                with self.assertRaises(exam_bank.BankError) as caught:
                    self._build_pm()
                message = str(caught.exception)
                self.assertRegex(message, rf"(?<!\d){number}(?!\d)")
                self.assertNotIn(str(self.root), message)
                self.assertNotIn(PM_OCR_STEM, message)
                self.assertEqual(
                    self.pm_database.read_bytes(), previous_database
                )

        _write_json(ocr_path, ocr)
        verified = self._write_verified_slots(
            [
                self._verified_record(
                    question_ref={
                        "material_id": PM_OCR_PROMPT_ID,
                        "page": 2,
                        "end_page": 3,
                    }
                )
            ]
        )
        with self._verified_environment(verified):
            self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        endpoint = f"/api/v1/bank/papers/{paper_id}/slots"
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                response = client.get(endpoint, params=params)
                self.assertEqual(response.status_code, 200, response.text)
                slot = response.json()["slots"][0]
                self.assertTrue(slot["is_scoreable"])
                self.assertEqual(slot["question"]["stem"], PM_SLOT_STEM)
                self.assertEqual(
                    slot["question"]["options"],
                    [
                        {"id": option_id, "text": text}
                        for option_id, text in PM_SLOT_OPTIONS
                    ],
                )
                self.assertEqual(
                    slot["question"]["license"], "synthetic-license-1"
                )
                correct = self._check_slot(
                    client, paper_id, 1, PM_SLOT_ANSWER
                )
                self.assertEqual(correct.status_code, 200, correct.text)
                self.assertTrue(correct.json()["correct"])

    def test_project_manager_four_batch_ocr_slots_coexist_per_paper(self):
        self.assertEqual(
            tuple(
                paper_id
                for paper_id in pm_slots.OCR_SLOTS_FILES
                if paper_id.startswith("2023-h2-")
                and paper_id.endswith("-choice")
            ),
            PM_FOUR_BATCH_IDS,
        )
        payloads = self._write_four_batch_ocr_fixture()
        self.assertIn("2023-h2-b1-choice", payloads)
        self.assertIn("2023-h2-b4-choice", payloads)
        for paper_id in ("2023-h2-b2-choice", "2023-h2-b3-choice"):
            self.assertFalse(self._default_ocr_path(paper_id).exists())
        self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                bodies = {}
                for paper_id in PM_FOUR_BATCH_IDS:
                    response = client.get(
                        f"/api/v1/bank/papers/{paper_id}/slots",
                        params=params,
                    )
                    self.assertEqual(
                        response.status_code, 200, response.text
                    )
                    bodies[paper_id] = response.json()

                for paper_id in (
                    "2023-h2-b1-choice",
                    "2023-h2-b4-choice",
                ):
                    slot = bodies[paper_id]["slots"][0]
                    self.assertEqual(slot["status"], "located")
                    self.assertFalse(slot["is_scoreable"])
                    question = slot.get("question")
                    self.assertIsInstance(question, dict)
                    self.assertEqual(question["source"], "local_ocr")
                    self.assertEqual(
                        question["stem"], _four_batch_ocr_stem(paper_id)
                    )
                    self.assertEqual(
                        question["options"],
                        [
                            {"id": option_id, "text": text}
                            for option_id, text in _four_batch_ocr_options(
                                paper_id
                            )
                        ],
                    )
                    self.assertFalse(
                        set(question)
                        & {"answer", "answer_option_id", "correct_option_id"}
                    )
                    blocked = self._check_slot(client, paper_id, 1, "A")
                    self.assertEqual(blocked.status_code, 409, blocked.text)

                for paper_id in (
                    "2023-h2-b2-choice",
                    "2023-h2-b3-choice",
                ):
                    slot = bodies[paper_id]["slots"][0]
                    self.assertEqual(slot["status"], "located")
                    self.assertNotIn("question", slot)
                    self.assertFalse(slot["is_scoreable"])
                    self.assertNotIn(
                        _four_batch_ocr_stem("2023-h2-b1-choice"),
                        json.dumps(bodies[paper_id]),
                    )
                    self.assertNotIn(
                        _four_batch_ocr_stem("2023-h2-b4-choice"),
                        json.dumps(bodies[paper_id]),
                    )

                self.assertNotIn(
                    _four_batch_ocr_stem("2023-h2-b4-choice"),
                    json.dumps(bodies["2023-h2-b1-choice"]),
                )
                self.assertNotIn(
                    _four_batch_ocr_stem("2023-h2-b1-choice"),
                    json.dumps(bodies["2023-h2-b4-choice"]),
                )
                self._assert_no_raw_slot_fields(bodies)

    def test_project_manager_four_batch_ocr_override_and_rejections(self):
        self._write_four_batch_ocr_fixture()
        self._build_pm()
        b1_payload = self._four_batch_ocr_payload("2023-h2-b1-choice")
        b4_payload = self._four_batch_ocr_payload("2023-h2-b4-choice")

        override = (
            Path(self.temporary.name) / "synthetic-b4-ocr-override.json"
        )
        _write_json(override, b4_payload)
        with patch.dict(
            os.environ, {pm_slots.OCR_SLOTS_ENV: str(override)}
        ):
            self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                b1 = client.get(
                    "/api/v1/bank/papers/2023-h2-b1-choice/slots",
                    params=params,
                )
                self.assertEqual(b1.status_code, 200, b1.text)
                self.assertEqual(
                    b1.json()["slots"][0]["status"], "located"
                )
                self.assertNotIn("question", b1.json()["slots"][0])
                self.assertNotIn(
                    _four_batch_ocr_stem("2023-h2-b4-choice"), b1.text
                )
                b4 = client.get(
                    "/api/v1/bank/papers/2023-h2-b4-choice/slots",
                    params=params,
                )
                self.assertEqual(b4.status_code, 200, b4.text)
                self.assertEqual(
                    b4.json()["slots"][0]["question"]["stem"],
                    _four_batch_ocr_stem("2023-h2-b4-choice"),
                )
        self.assertTrue(
            self._default_ocr_path("2023-h2-b1-choice").exists()
        )

        index_payload = self._read_slot_index_payload()
        paper_info = self._synthetic_paper_info()
        combined = pm_slots.build_slot_index(
            index_payload,
            paper_info,
            ocr_payload=[b1_payload, b4_payload],
        )
        self.assertEqual(
            combined["2023-h2-b1-choice"]["slots"][0]["ocr_question"][
                "stem"
            ],
            _four_batch_ocr_stem("2023-h2-b1-choice"),
        )
        self.assertEqual(
            combined["2023-h2-b4-choice"]["slots"][0]["ocr_question"][
                "stem"
            ],
            _four_batch_ocr_stem("2023-h2-b4-choice"),
        )
        single = pm_slots.build_slot_index(
            index_payload,
            paper_info,
            ocr_payload=b4_payload,
        )
        self.assertNotIn(
            "ocr_question", single["2023-h2-b1-choice"]["slots"][0]
        )
        self.assertEqual(
            single["2023-h2-b4-choice"]["slots"][0]["ocr_question"][
                "stem"
            ],
            _four_batch_ocr_stem("2023-h2-b4-choice"),
        )
        with self.assertRaises(pm_slots.SlotIndexError):
            pm_slots.build_slot_index(
                index_payload,
                paper_info,
                ocr_payload=[b1_payload, b1_payload],
            )

        with self.subTest(acceptance="reference-only-slot"):
            self._write_four_batch_ocr_fixture()
            self._write_four_batch_slot_index(b4_reference=True)
            _write_json(
                self._default_ocr_path("2023-h2-b4-choice"),
                self._four_batch_reference_payload(),
            )
            self._build_pm()
            with patch.dict(
                os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}
            ):
                with self._client() as client:
                    reference = client.get(
                        "/api/v1/bank/papers/2023-h2-b4-choice/slots",
                        params=params,
                    )
                    self.assertEqual(
                        reference.status_code, 200, reference.text
                    )
                    slot = next(
                        item
                        for item in reference.json()["slots"]
                        if item["number"] == 47
                    )
                    self.assertEqual(
                        slot["question"]["stem"], PM_OCR_REFERENCE_STEM
                    )
                    self.assertFalse(slot["is_scoreable"])

        destination = (
            Path(self.temporary.name)
            / "build"
            / "four-batch-reject.sqlite3"
        )
        with self.subTest(rejection="wrong-material"):
            self._write_four_batch_ocr_fixture()
            _write_json(
                self._default_ocr_path("2023-h2-b4-choice"),
                self._four_batch_ocr_payload(
                    "2023-h2-b4-choice",
                    material_id=_ocr_material_id("2023-h2-b1-choice"),
                ),
            )
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

        with self.subTest(rejection="mismatched-filename"):
            self._write_four_batch_ocr_fixture()
            _write_json(
                self._default_ocr_path("2023-h2-b1-choice"),
                self._four_batch_ocr_payload("2023-h2-b4-choice"),
            )
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

        with self.subTest(rejection="missing-slot"):
            self._write_four_batch_ocr_fixture()
            _write_json(
                self._default_ocr_path("2023-h2-b1-choice"),
                self._four_batch_ocr_payload(
                    "2023-h2-b1-choice", number=3
                ),
            )
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

        with self.subTest(rejection="ref-only-slot-without-flag"):
            self._write_four_batch_ocr_fixture()
            self._write_four_batch_slot_index(
                b4_reference=True, b4_reference_flags=()
            )
            _write_json(
                self._default_ocr_path("2023-h2-b4-choice"),
                self._four_batch_reference_payload(),
            )
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

        with self.subTest(rejection="ref-only-slot-without-reference-item"):
            self._write_four_batch_ocr_fixture()
            self._write_four_batch_slot_index(b4_reference=True)
            payload = self._four_batch_ocr_payload("2023-h2-b4-choice")
            payload["questions"].append(
                {
                    "number": 47,
                    "stem": PM_OCR_REFERENCE_STEM,
                    "options": [
                        {"id": option_id, "text": text}
                        for option_id, text in PM_OCR_REFERENCE_OPTIONS
                    ],
                }
            )
            _write_json(
                self._default_ocr_path("2023-h2-b4-choice"), payload
            )
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

        with self.subTest(rejection="reference-material-on-normal-row"):
            self._write_four_batch_ocr_fixture()
            payload = self._four_batch_ocr_payload("2023-h2-b4-choice")
            payload["questions"][0]["material_id"] = PM_OCR_REFERENCE_ID
            _write_json(
                self._default_ocr_path("2023-h2-b4-choice"), payload
            )
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

        with self.subTest(rejection="ref-only-slot"):
            self._write_four_batch_ocr_fixture()
            self._write_four_batch_slot_index(b1_status="missing")
            with self.assertRaises(exam_bank.BankError):
                self._build_pm(destination)

    def test_project_manager_b4_reference_ocr_is_text_only(self):
        papers = {
            "2023-h2-b4-choice": {
                "subject": "choice",
                "expected": 75,
                "materials": [
                    {"id": _ocr_material_id("2023-h2-b4-choice")},
                    {"id": PM_OCR_REFERENCE_ID},
                ],
            }
        }
        slot = {
            "number": 47,
            "status": "located",
            "flags": ["reference_only_prompt"],
            "question_refs": [
                {"material_id": PM_OCR_REFERENCE_ID, "page": 16}
            ],
            "answer_refs": [
                {
                    "material_id": _ocr_material_id("2023-h2-b4-choice"),
                    "page": 16,
                }
            ],
        }
        payload = self._four_batch_ocr_payload(
            "2023-h2-b4-choice", number=47
        )
        payload["questions"][0]["material_id"] = PM_OCR_REFERENCE_ID

        def build(questions=None, slots=None):
            return pm_slots.build_slot_index(
                {
                    "papers": {
                        "2023-h2-b4-choice": {
                            "expected": 75,
                            "slots": slots or [slot],
                        }
                    }
                },
                papers,
                ocr_payload=[
                    {
                        **payload,
                        "questions": questions or payload["questions"],
                    }
                ],
            )

        projected = pm_slots.public_slot_paper(
            build()["2023-h2-b4-choice"]
        )["slots"][46]
        self.assertEqual(projected["status"], "located")
        self.assertFalse(projected["is_scoreable"])
        question = projected["question"]
        self.assertEqual(question["source"], "local_ocr")
        self.assertEqual(
            [option["id"] for option in question["options"]],
            ["A", "B", "C", "D"],
        )
        self.assertEqual(
            set(question),
            {"stem", "options", "license", "attribution", "source"},
        )

        def rejects(name, question_edit=None, slot_edit=None):
            variant = {**payload["questions"][0], **(question_edit or {})}
            variant_slot = {**slot, **(slot_edit or {})}
            with self.subTest(rejection=name), self.assertRaises(
                pm_slots.SlotIndexError
            ):
                build([variant], [variant_slot])

        rejects(
            "figure",
            question_edit={
                "figures": [
                    {"page": 16, "top": 0, "bottom": 1, "alt": "synthetic"}
                ]
            },
        )
        rejects("no-flag", slot_edit={"flags": []})
        rejects("no-question-refs", slot_edit={"question_refs": []})
        rejects("other-number", question_edit={"number": 46})

    def test_project_manager_h1_ocr_registration_projects_three_papers(self):
        fixed_case_prompt = "pm-2023-h1-case-prompt"
        reference_case_prompt = "pm-2023-h1-case-reference"
        materials = {
            "2023-h1-choice": "pm-2023-h1-choice-prompt",
            "2023-h1-case": fixed_case_prompt,
            "2023-h1-essay": "pm-2023-h1-essay-prompt",
        }
        papers = {
            paper_id: {
                "subject": paper_id.rsplit("-", 1)[1],
                "expected": 1,
                "materials": [{"id": material_id}],
            }
            for paper_id, material_id in materials.items()
        }
        # The same-batch reference id is deliberately registered on the case.
        papers["2023-h1-case"]["materials"].append(
            {"id": reference_case_prompt}
        )
        payload = {
            "papers": {
                paper_id: {
                    "expected": 1,
                    "slots": [
                        {
                            "number": 1,
                            "status": "located",
                            "flags": ["no_text_permission"],
                            "question_refs": [
                                {"material_id": material_id, "page": 1}
                            ],
                            "answer_refs": [],
                        }
                    ],
                }
                for paper_id, material_id in materials.items()
            }
        }
        questions = {
            "2023-h1-choice": {
                "number": 1,
                "stem": "Synthetic H1 OCR choice",
                "options": [
                    {
                        "id": option_id,
                        "text": f"Synthetic H1 option {option_id}",
                    }
                    for option_id in "ABCD"
                ],
            },
            "2023-h1-case": {"number": 1, "stem": "Synthetic H1 OCR case"},
            "2023-h1-essay": {
                "number": 1,
                "title": "Synthetic H1 OCR essay",
                "requirements": "Synthetic H1 OCR requirement",
            },
        }
        docs = [
            {
                "version": 1,
                "paper_id": paper_id,
                "material_id": materials[paper_id],
                "questions": [question],
            }
            for paper_id, question in questions.items()
        ]

        index = pm_slots.build_slot_index(payload, papers, ocr_payload=docs)
        self.assertEqual(set(index), set(materials))
        projected = {
            paper_id: pm_slots.public_slot_paper(index[paper_id])["slots"][0]
            for paper_id in materials
        }
        self.assertEqual(
            projected["2023-h1-choice"]["question"]["stem"],
            "Synthetic H1 OCR choice",
        )
        self.assertEqual(
            projected["2023-h1-case"]["written"]["stem"],
            "Synthetic H1 OCR case",
        )
        self.assertEqual(
            projected["2023-h1-essay"]["written"]["title"],
            "Synthetic H1 OCR essay",
        )
        self.assertFalse(
            any(slot["is_scoreable"] for slot in projected.values())
        )

        # The fixed case prompt is required even though the same-batch
        # reference id is registered on the paper metadata.
        with self.assertRaises(pm_slots.SlotIndexError):
            pm_slots.build_slot_index(
                payload,
                papers,
                ocr_payload=[
                    {**doc, "material_id": reference_case_prompt}
                    if doc["paper_id"] == "2023-h1-case"
                    else doc
                    for doc in docs
                ],
            )

    def test_project_manager_case_essay_written_ocr_projection(self):
        expected_papers = {
            f"{session}-{subject}"
            for session in (
                "2023-h1",
                "2023-h2-b1",
                "2023-h2-b2",
                "2023-h2-b3",
                "2023-h2-b4",
            )
            for subject in ("choice", "case", "essay")
        }
        self.assertEqual(len(expected_papers), 15)
        self.assertEqual(set(pm_slots.OCR_SLOTS_FILES), expected_papers)
        payloads = self._write_case_essay_ocr_fixture()
        self._build_pm()

        params = {"qualification": PROJECT_MANAGER}
        case_endpoint = f"/api/v1/bank/papers/{PM_CASE_PAPER_ID}/slots"
        essay_endpoint = f"/api/v1/bank/papers/{PM_ESSAY_PAPER_ID}/slots"
        with patch.dict(os.environ, {exam_bank.LOCAL_REVIEW_ENV: "1"}):
            with self._client() as client:
                case_response = client.get(case_endpoint, params=params)
                self.assertEqual(
                    case_response.status_code, 200, case_response.text
                )
                case_body = case_response.json()
                self.assertEqual(case_body["subject"], "case")
                self.assertEqual(case_body["expected"], 3)
                self.assertNotIn(PM_ESSAY_OCR_TITLE, case_response.text)
                self._assert_no_raw_slot_fields(case_body)
                case_slots = {
                    slot["number"]: slot for slot in case_body["slots"]
                }
                self.assertEqual(set(case_slots), {1, 2, 3})

                first = case_slots[1]
                self.assertEqual(first["status"], "conflict")
                self.assertEqual(
                    first["flags"],
                    [
                        "no_text_permission",
                        "case_context_missing",
                        "answer_conflict",
                    ],
                )
                self.assertEqual(
                    first["question_refs"],
                    [{"material_id": PM_CASE_OCR_REFERENCE_ID, "page": 2}],
                )
                self.assertEqual(
                    first["parts"],
                    [
                        {
                            "number": number,
                            "question_refs": [
                                {
                                    "material_id": PM_CASE_OCR_REFERENCE_ID,
                                    "page": 2,
                                }
                            ],
                            "text": text,
                        }
                        for number, text in enumerate(PM_CASE_OCR_PARTS, 1)
                    ],
                )
                first_written = first["written"]
                self.assertEqual(first_written["stem"], PM_CASE_OCR_STEM)
                self.assertEqual(
                    first_written["figures"],
                    [
                        {
                            "material_id": PM_CASE_OCR_REFERENCE_ID,
                            "page": 2,
                            "top": 80,
                            "bottom": 260,
                            "alt": PM_CASE_OCR_FIGURE_ALT,
                        },
                        {
                            "material_id": PM_CASE_OCR_REFERENCE_ID,
                            "page": 2,
                            "top": 40,
                            "bottom": 200,
                            "left": 120,
                            "right": 880,
                            "alt": PM_CASE_OCR_CROP_ALT,
                        },
                    ],
                )
                for figure in first_written["figures"]:
                    self.assertLess(figure["top"], figure["bottom"])
                    if "left" in figure:
                        self.assertLess(figure["left"], figure["right"])
                self.assertFalse(first["is_scoreable"])
                self.assertNotIn("question", first)

                second = case_slots[2]
                self.assertEqual(second["status"], "located")
                self.assertEqual(
                    second["question_refs"],
                    [{"material_id": PM_CASE_OCR_REFERENCE_ID, "page": 3}],
                )
                self.assertEqual(
                    second["parts"],
                    [
                        {
                            "number": 1,
                            "question_refs": [
                                {
                                    "material_id": PM_CASE_OCR_REFERENCE_ID,
                                    "page": 3,
                                }
                            ],
                        }
                    ],
                )
                self.assertEqual(
                    second["written"]["stem"], PM_CASE_OCR_STEM_ONLY
                )
                self.assertFalse(second["is_scoreable"])
                self.assertNotIn("question", second)

                third = case_slots[3]
                self.assertEqual(third["status"], "located")
                self.assertEqual(
                    third["parts"],
                    [
                        {
                            "number": number,
                            "question_refs": [
                                {
                                    "material_id": PM_CASE_OCR_REFERENCE_ID,
                                    "page": 3,
                                }
                            ],
                            "text": text,
                        }
                        for number, text in enumerate(
                            PM_CASE_OCR_PARTS[:2], 1
                        )
                    ],
                )
                self.assertNotIn("stem", third["written"])
                self.assertNotIn("figures", third["written"])
                self.assertFalse(third["is_scoreable"])

                essay_response = client.get(essay_endpoint, params=params)
                self.assertEqual(
                    essay_response.status_code, 200, essay_response.text
                )
                essay_body = essay_response.json()
                self.assertEqual(essay_body["subject"], "essay")
                self.assertEqual(essay_body["expected"], 1)
                self.assertEqual(len(essay_body["slots"]), 1)
                essay_slot = essay_body["slots"][0]
                self.assertEqual(essay_slot["status"], "located")
                self.assertEqual(
                    essay_slot["question_refs"],
                    [
                        {
                            "material_id": PM_ESSAY_OCR_PROMPT_ID,
                            "page": 2,
                            "end_page": 3,
                        }
                    ],
                )
                essay_written = essay_slot["written"]
                self.assertEqual(essay_written["title"], PM_ESSAY_OCR_TITLE)
                self.assertEqual(
                    essay_written["requirements"], PM_ESSAY_OCR_REQUIREMENTS
                )
                self.assertFalse(essay_slot["is_scoreable"])
                self.assertNotIn("question", essay_slot)
                self.assertNotIn(PM_CASE_OCR_STEM, essay_response.text)

                written_keys = {
                    "title",
                    "stem",
                    "requirements",
                    "figures",
                    "attribution",
                    "source",
                }
                for written in (
                    first_written,
                    second["written"],
                    third["written"],
                    essay_written,
                ):
                    self.assertEqual(
                        written["attribution"], PM_WRITTEN_ATTRIBUTION
                    )
                    self.assertEqual(written["source"], "local_ocr")
                    self.assertLessEqual(set(written), written_keys)

                slot_keys = {
                    "number",
                    "status",
                    "flags",
                    "question_refs",
                    "answer_refs",
                    "is_scoreable",
                    "note",
                    "parts",
                    "written",
                }
                for number, slot in case_slots.items():
                    self.assertLessEqual(set(slot), slot_keys, number)
                self.assertLessEqual(set(essay_slot), slot_keys)

                # The old choice OCR text still projects, and still never grades.
                choice_response = client.get(
                    "/api/v1/bank/papers/2023-h2-b1-choice/slots",
                    params=params,
                )
                self.assertEqual(
                    choice_response.status_code, 200, choice_response.text
                )
                choice_slot = choice_response.json()["slots"][0]
                self.assertEqual(
                    choice_slot["question"]["stem"],
                    _four_batch_ocr_stem("2023-h2-b1-choice"),
                )
                self.assertEqual(
                    choice_slot["question"]["options"],
                    [
                        {"id": option_id, "text": text}
                        for option_id, text in _four_batch_ocr_options(
                            "2023-h2-b1-choice"
                        )
                    ],
                )
                self.assertEqual(choice_slot["question"]["source"], "local_ocr")
                self.assertFalse(choice_slot["is_scoreable"])
                self.assertNotIn("written", choice_slot)

                for paper_id in (PM_CASE_PAPER_ID, PM_ESSAY_PAPER_ID):
                    blocked = self._check_slot(client, paper_id, 1, "A")
                    self.assertEqual(blocked.status_code, 409, blocked.text)

                for body in (case_body, essay_body):
                    rendered = json.dumps(body, ensure_ascii=False)
                    for forbidden in (
                        '"answer"',
                        '"analysis"',
                        '"answer_option_id"',
                        '"correct_option_id"',
                        '"permission_ref"',
                        '"grading"',
                        "case/reference.pdf",
                        "essay/prompt.pdf",
                        "local_transcription",
                    ):
                        self.assertNotIn(forbidden, rendered)
                    self._assert_no_raw_slot_fields(body)

                previous_database = self.pm_database.read_bytes()
                case_path = self._default_ocr_path(PM_CASE_PAPER_ID)
                essay_path = self._default_ocr_path(PM_ESSAY_PAPER_ID)

                def clone(payload):
                    return json.loads(json.dumps(payload))

                def reject(label, path, payload, number=None, stem=None):
                    _write_json(path, payload)
                    with self.subTest(rejection=label):
                        with self.assertRaises(
                            exam_bank.BankError
                        ) as caught:
                            self._build_pm()
                        message = str(caught.exception)
                        self.assertNotIn(str(self.root), message)
                        if number is not None:
                            self.assertRegex(
                                message, rf"(?<!\d){number}(?!\d)"
                            )
                        if stem is not None:
                            self.assertNotIn(stem, message)
                        self.assertEqual(
                            self.pm_database.read_bytes(),
                            previous_database,
                        )

                case_payload = payloads[PM_CASE_PAPER_ID]
                essay_payload = payloads[PM_ESSAY_PAPER_ID]

                wrong_reference = clone(case_payload)
                wrong_reference["material_id"] = PM_ESSAY_OCR_PROMPT_ID
                reject(
                    "case-wrong-reference",
                    case_path,
                    wrong_reference,
                    stem=PM_CASE_OCR_STEM,
                )

                outside_figure = clone(case_payload)
                outside_figure["questions"][0]["figures"][0]["page"] = 4
                reject(
                    "case-figure-outside-ref",
                    case_path,
                    outside_figure,
                    number=1,
                    stem=PM_CASE_OCR_STEM,
                )

                extra_answer = clone(case_payload)
                extra_answer["questions"][0]["answer"] = "B"
                reject(
                    "case-extra-answer-field",
                    case_path,
                    extra_answer,
                    number=1,
                    stem=PM_CASE_OCR_STEM,
                )

                missing_requirements = clone(essay_payload)
                missing_requirements["questions"][0].pop("requirements")
                reject(
                    "essay-missing-requirements",
                    essay_path,
                    missing_requirements,
                    number=1,
                    stem=PM_ESSAY_OCR_TITLE,
                )

        for endpoint in (case_endpoint, essay_endpoint):
            with self.subTest(surface=endpoint):
                with self._client(address="203.0.113.5") as remote:
                    self.assertEqual(
                        remote.get(endpoint, params=params).status_code,
                        403,
                    )
                with patch.dict(
                    os.environ, {exam_bank.LOCAL_REVIEW_ENV: "0"}
                ):
                    with self._client() as client:
                        self.assertEqual(
                            client.get(endpoint, params=params).status_code,
                            403,
                        )

    def test_cli_qualification_flag_selects_project_manager_build(self):
        destination = Path(self.temporary.name) / "build" / "cli-pm.sqlite3"
        summary = {
            "database": str(destination),
            "original_counts": {},
            "candidate_count": 0,
            "papers": {},
        }
        with patch.object(
            exam_bank, "build_bank", return_value=summary
        ) as builder:
            code = exam_bank.main(
                [
                    "--output",
                    str(destination),
                    "--qualification",
                    PROJECT_MANAGER,
                ]
            )

        self.assertEqual(code, 0)
        arguments, keywords = builder.call_args
        called_with = keywords.get("destination")
        if called_with is None:
            called_with = arguments[0]
        self.assertEqual(Path(called_with), destination)
        qualification = keywords.get("qualification")
        if qualification is None and len(arguments) > 2:
            qualification = arguments[2]
        self.assertEqual(qualification, PROJECT_MANAGER)


if __name__ == "__main__":
    unittest.main()
