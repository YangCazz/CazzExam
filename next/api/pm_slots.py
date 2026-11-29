"""Deterministic validators for historical answer-position metadata."""

SLOT_INDEX_FILE = "data/sources/project-manager-2023-slots.json"
_OCR_SUBJECTS = ("choice", "case", "essay")
OCR_SLOTS_FILES = {
    f"{session}-{subject}": (
        f"next/api/.local/pm-ocr/project-manager-{session}-{subject}.json"
    )
    for session in ("2023-h1", "2023-h2-b1", "2023-h2-b2", "2023-h2-b3", "2023-h2-b4")
    for subject in _OCR_SUBJECTS
}
OCR_SLOTS_FILE = OCR_SLOTS_FILES["2023-h2-b1-choice"]
OCR_SLOTS_ENV = "CAZZEXAM_PM_OCR_FILE"
SLOT_META_KEY = "paper_slots"
VERIFIED_SLOTS_ENV = "CAZZEXAM_PM_VERIFIED_SLOTS_FILE"

__all__ = [
    "OCR_SLOTS_ENV",
    "OCR_SLOTS_FILE",
    "OCR_SLOTS_FILES",
    "SLOT_INDEX_FILE",
    "SLOT_META_KEY",
    "VERIFIED_SLOTS_ENV",
    "SlotIndexError",
    "build_slot_index",
    "public_slot_paper",
    "valid_page_crop",
]

_MAX = 300
_MAX_OCR_QUESTIONS = 75
_MAX_FIGURES = 4
_NOTE_MAX = 240
_SUBJECTS = frozenset(("choice", "case", "essay"))
_KNOWN_PAPERS = frozenset(
    f"{session}-{subject}"
    for session in ("2023-h1", "2023-h2-b1", "2023-h2-b2", "2023-h2-b3", "2023-h2-b4")
    for subject in _SUBJECTS
)
_STATUSES = frozenset(("unreviewed", "located", "missing", "conflict", "verified"))
_OPTION_IDS = ("A", "B", "C", "D")
_OPTION_SET = frozenset(_OPTION_IDS)
_BAD = "槽位索引数据无效"
_BAD_VERIFIED = "补充槽位数据无效"
_BAD_OCR = "OCR题目数据无效"
_OCR_PAPER = "2023-h2-b1-choice"
_OCR_PAPERS = tuple(OCR_SLOTS_FILES)
_MAX_OCR_PAPERS = len(_OCR_PAPERS)
_OCR_SUBJECT_BY_PAPER = {
    paper_id: subject
    for paper_id in _OCR_PAPERS
    for subject in _OCR_SUBJECTS
    if paper_id.endswith("-" + subject)
}
_OCR_MATERIALS = {
    paper_id: (
        f"pm-{paper_id}-reference"
        if subject == "case" and paper_id.startswith("2023-h2-")
        else f"pm-{paper_id}-prompt"
    )
    for paper_id, subject in _OCR_SUBJECT_BY_PAPER.items()
}
_OCR_MATERIAL = _OCR_MATERIALS[_OCR_PAPER]
_OCR_ATTRIBUTION = "本机原卷 · OCR 校对"
_OCR_ITEM_KEYS = frozenset(("number", "stem", "options", "figures"))
_OCR_CASE_KEYS = frozenset(("number", "title", "stem", "parts", "figures"))
_OCR_ESSAY_KEYS = frozenset(
    ("number", "title", "stem", "requirements", "figures")
)
_OCR_WRITTEN_SUBJECTS = frozenset(("case", "essay"))
_OCR_WRITTEN_ATTRIBUTION = "本机回忆版 · OCR 校对"
_OCR_WRITTEN_STATUSES = frozenset(("located", "verified"))
_OCR_CASE_STATUSES = _OCR_WRITTEN_STATUSES | frozenset(("conflict",))
_OCR_REFERENCE_PAPER = "2023-h2-b4-choice"
_OCR_REFERENCE_NUMBER = 47
_OCR_REFERENCE_MATERIAL = "pm-2023-h2-b4-choice-reference"
_OCR_REFERENCE_FLAG = "reference_only_prompt"


class SlotIndexError(ValueError):
    pass


def _fail(message=_BAD):
    raise SlotIndexError(message)


def _positive(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > _MAX:
        _fail()
    return value


def valid_page_crop(top, bottom):
    """Return True for a thousandth crop measured from the top of a page."""
    if isinstance(top, bool) or isinstance(bottom, bool):
        return False
    if not isinstance(top, int) or not isinstance(bottom, int):
        return False
    return 0 <= top < bottom <= 1000


def _text(value):
    if not isinstance(value, str):
        _fail()
    text = value.strip()
    if not text:
        _fail()
    return text


def _flag_ok(value):
    if not isinstance(value, str) or not value or not ("a" <= value[0] <= "z"):
        return False
    after_underscore = False
    for char in value:
        if ("a" <= char <= "z") or ("0" <= char <= "9"):
            after_underscore = False
        elif char == "_":
            if after_underscore:
                return False
            after_underscore = True
        else:
            return False
    return not after_underscore


def _flags(value):
    if not isinstance(value, list) or len(value) > _MAX:
        _fail()
    result = []
    seen = set()
    for flag in value:
        if not _flag_ok(flag) or flag in seen:
            _fail()
        seen.add(flag)
        result.append(flag)
    return result


def _ref(value, material_ids, integer_page=False):
    if not isinstance(value, dict):
        _fail()
    material_id = value.get("material_id")
    if not isinstance(material_id, str) or not material_id or material_id not in material_ids:
        _fail()
    if "page" not in value:
        _fail()
    page = value.get("page")
    if page is None:
        if integer_page:
            _fail()
    else:
        page = _positive(page)
    result = {"material_id": material_id, "page": page}
    if "end_page" in value:
        if page is None:
            _fail()
        end_page = _positive(value["end_page"])
        if end_page < page:
            _fail()
        result["end_page"] = end_page
    if "top" in value or "bottom" in value:
        top = value.get("top")
        bottom = value.get("bottom")
        if page is None or not valid_page_crop(top, bottom):
            _fail()
        result["top"] = top
        result["bottom"] = bottom
    return result


def _refs(value, material_ids, integer_page=False):
    if not isinstance(value, list) or len(value) > _MAX:
        _fail()
    result = []
    seen = set()
    for item in value:
        ref = _ref(item, material_ids, integer_page)
        key = (ref["material_id"], ref["page"], ref.get("end_page"))
        if key in seen:
            _fail()
        seen.add(key)
        result.append(ref)
    return result


def _ref_key(reference):
    """Legacy reference identity; crop is presentation-only."""
    return (
        reference.get("material_id"),
        reference.get("page"),
        reference.get("end_page"),
    )


def _parts(value, material_ids):
    if not isinstance(value, list) or len(value) > _MAX:
        _fail()
    result = []
    seen = set()
    for part in value:
        if not isinstance(part, dict):
            _fail()
        number = _positive(part.get("number"))
        if number in seen:
            _fail()
        seen.add(number)
        result.append(
            {
                "number": number,
                "question_refs": _refs(part.get("question_refs", []), material_ids),
            }
        )
    return result


def _paper_meta(paper_id, papers):
    if paper_id not in _KNOWN_PAPERS:
        _fail()
    raw = papers.get(paper_id)
    if not isinstance(raw, dict):
        _fail()
    subject = raw.get("subject")
    if not isinstance(subject, str) or subject not in _SUBJECTS:
        _fail()
    if not paper_id.endswith("-" + subject):
        _fail()
    expected = raw.get("expected")
    if expected is not None:
        expected = _positive(expected)
    materials = raw.get("materials")
    if not isinstance(materials, list) or len(materials) > _MAX:
        _fail()
    material_ids = set()
    for material in materials:
        if not isinstance(material, dict):
            _fail()
        material_id = material.get("id")
        if not isinstance(material_id, str) or not material_id or material_id in material_ids:
            _fail()
        material_ids.add(material_id)
    return subject, expected, material_ids


def _slot(raw, expected, material_ids):
    if not isinstance(raw, dict):
        _fail()
    number = _positive(raw.get("number"))
    if expected is not None and number > expected:
        _fail()
    status = raw.get("status")
    if not isinstance(status, str) or status not in _STATUSES:
        _fail()
    slot = {
        "number": number,
        "status": status,
        "flags": _flags(raw.get("flags", [])),
        "question_refs": _refs(raw.get("question_refs", []), material_ids),
        "answer_refs": _refs(raw.get("answer_refs", []), material_ids),
    }
    note = raw.get("note")
    if note is not None:
        if not isinstance(note, str):
            _fail()
        note = note.strip()
        if len(note) > _NOTE_MAX:
            _fail()
        if note:
            slot["note"] = note
    if "parts" in raw:
        parts = _parts(raw["parts"], material_ids)
        if parts:
            slot["parts"] = parts
    return slot


def build_slot_index(payload, papers, verified_payload=None, ocr_payload=None):
    ocr_roots = ()
    if ocr_payload is not None:
        ocr_roots = _ocr_roots(ocr_payload)
    if payload is None:
        if ocr_roots:
            _fail(_BAD_OCR)
        return {}
    if not isinstance(payload, dict):
        _fail()
    raw_papers = payload.get("papers")
    if raw_papers is None:
        if ocr_roots:
            _fail(_BAD_OCR)
        return {}
    if not isinstance(raw_papers, dict):
        _fail()
    if not raw_papers:
        if ocr_roots:
            _fail(_BAD_OCR)
        return {}
    if not isinstance(papers, dict):
        _fail()

    index = {}
    for paper_id, raw_paper in raw_papers.items():
        if not isinstance(paper_id, str) or paper_id not in _KNOWN_PAPERS:
            _fail()
        if not isinstance(raw_paper, dict):
            _fail()
        subject, expected, material_ids = _paper_meta(paper_id, papers)

        if "expected" in raw_paper:
            declared = raw_paper.get("expected")
            if declared is not None:
                declared = _positive(declared)
                if expected is None or declared != expected:
                    _fail()

        raw_slots = raw_paper.get("slots", [])
        if not isinstance(raw_slots, list) or len(raw_slots) > _MAX:
            _fail()

        slots = []
        numbers = set()
        for raw_slot in raw_slots:
            slot = _slot(raw_slot, expected, material_ids)
            if slot["number"] in numbers:
                _fail()
            numbers.add(slot["number"])
            slots.append(slot)

        if expected is not None:
            for number in range(1, expected + 1):
                if number not in numbers:
                    slots.append(
                        {
                            "number": number,
                            "status": "unreviewed",
                            "flags": [],
                            "question_refs": [],
                            "answer_refs": [],
                        }
                    )

        slots.sort(key=lambda item: item["number"])
        index[paper_id] = {
            "paper_id": paper_id,
            "subject": subject,
            "expected": expected,
            "slots": slots,
        }

    if verified_payload is not None:
        _apply_verified(index, papers, verified_payload)
    for paper_id, material_id, questions in ocr_roots:
        _apply_ocr(index, papers, paper_id, material_id, questions)
    return index


def _apply_verified(index, papers, verified_payload):
    if not isinstance(verified_payload, dict):
        _fail(_BAD_VERIFIED)
    records = verified_payload.get("records")
    if records is None:
        return
    if not isinstance(records, list) or len(records) > _MAX:
        _fail(_BAD_VERIFIED)

    seen = set()
    for raw in records:
        try:
            if not isinstance(raw, dict):
                _fail()
            paper_id = raw.get("paper_id")
            if not isinstance(paper_id, str) or paper_id not in _KNOWN_PAPERS:
                _fail()
            paper = index.get(paper_id)
            if not isinstance(paper, dict):
                _fail()
            if paper.get("subject") != "choice":
                _fail()

            number = _positive(raw.get("number"))
            key = (paper_id, number)
            if key in seen:
                _fail()
            seen.add(key)

            if raw.get("confirmed_same_version") is not True:
                _fail()
            rights = raw.get("rights")
            if not isinstance(rights, dict) or rights.get("scope") != "local_transcription":
                _fail()
            license_text = _text(rights.get("license"))
            attribution = _text(rights.get("attribution"))
            _text(rights.get("permission_ref"))

            _, _, material_ids = _paper_meta(paper_id, papers)
            question_ref = _ref(raw.get("question_ref"), material_ids, True)
            answer_ref = _ref(raw.get("answer_ref"), material_ids, True)
            if question_ref["material_id"] == answer_ref["material_id"]:
                _fail()

            target = None
            for slot in paper.get("slots", []):
                if slot.get("number") == number:
                    target = slot
                    break
            if target is None:
                _fail()
            if "grading" in target:
                _fail()
            target_status = target.get("status")
            target_flags = target.get("flags")
            if target_status == "verified":
                eligible = target_flags == []
            elif target_status == "located":
                eligible = isinstance(target_flags, list) and all(
                    flag in {"no_text_permission", "answer_unverified"}
                    for flag in target_flags
                )
            else:
                eligible = False
            if not eligible:
                _fail()
            if (
                _ref_key(question_ref)
                not in {_ref_key(item) for item in target.get("question_refs", [])}
                or _ref_key(answer_ref)
                not in {_ref_key(item) for item in target.get("answer_refs", [])}
            ):
                _fail()

            stem = _text(raw.get("stem"))
            raw_options = raw.get("options")
            if not isinstance(raw_options, list) or len(raw_options) != 4:
                _fail()
            option_text = {}
            for option in raw_options:
                if not isinstance(option, dict):
                    _fail()
                option_id = option.get("id")
                if (
                    not isinstance(option_id, str)
                    or option_id not in _OPTION_IDS
                    or option_id in option_text
                ):
                    _fail()
                option_text[option_id] = _text(option.get("text"))
            if set(option_text) != _OPTION_SET:
                _fail()

            answer_option_id = raw.get("answer_option_id")
            if not isinstance(answer_option_id, str) or answer_option_id not in option_text:
                _fail()

            target["grading"] = {
                "stem": stem,
                "options": [
                    {"id": option_id, "text": option_text[option_id]}
                    for option_id in _OPTION_IDS
                ],
                "license": license_text,
                "attribution": attribution,
                "answer_option_id": answer_option_id,
            }
            target["status"] = "verified"
            target["flags"] = []
        except SlotIndexError:
            _fail(_BAD_VERIFIED)


def _ocr_fail(number, ordinal):
    if number is None:
        _fail(f"第{ordinal}个OCR条目无效")
    _fail(f"第{number}题OCR题目无效")


def _ocr_mark(seen, number, ordinal):
    if number in seen:
        _ocr_fail(number, ordinal)
    seen.add(number)


def _ocr_target(slots_by_number, number, ordinal):
    target = slots_by_number.get(number)
    if not isinstance(target, dict):
        _ocr_fail(number, ordinal)
    return target


def _ocr_source_ranges(target, material_id):
    """Audited direct question ranges for one exact material; never answers."""
    ranges = []
    for reference in target.get("question_refs", []):
        if reference.get("material_id") != material_id:
            continue
        page = reference.get("page")
        if page is None:
            continue
        ranges.append((page, reference.get("end_page", page)))
    return ranges


def _ocr_require_source(target, material_id, figures, number, ordinal):
    ranges = _ocr_source_ranges(target, material_id)
    if not ranges:
        _ocr_fail(number, ordinal)
    for figure in figures:
        page = figure["page"]
        if not any(start <= page <= end for start, end in ranges):
            _ocr_fail(number, ordinal)


def _ocr_figure_list(value, material_id, number, ordinal):
    if not isinstance(value, list) or len(value) > _MAX_FIGURES:
        _ocr_fail(number, ordinal)
    figures = []
    for raw in value:
        figure = _ocr_figure(raw)
        if figure is None:
            _ocr_fail(number, ordinal)
        figures.append({"material_id": material_id, **figure})
    return figures


def _ocr_written_parts(value, number, ordinal):
    if not isinstance(value, list) or len(value) > _MAX:
        _ocr_fail(number, ordinal)
    parts = []
    seen = set()
    for raw in value:
        if not isinstance(raw, dict) or set(raw) != {"number", "text"}:
            _ocr_fail(number, ordinal)
        try:
            part_number = _positive(raw.get("number"))
        except SlotIndexError:
            _ocr_fail(number, ordinal)
        if part_number in seen:
            _ocr_fail(number, ordinal)
        seen.add(part_number)
        try:
            text = _text(raw.get("text"))
        except SlotIndexError:
            _ocr_fail(number, ordinal)
        parts.append({"number": part_number, "text": text})
    parts.sort(key=lambda item: item["number"])
    return parts


def _ocr_written_item(raw, ordinal, paper_id, subject):
    if not isinstance(raw, dict):
        _ocr_fail(None, ordinal)
    try:
        number = _positive(raw.get("number"))
    except SlotIndexError:
        _ocr_fail(None, ordinal)

    allowed = _OCR_ESSAY_KEYS if subject == "essay" else _OCR_CASE_KEYS
    if "number" not in raw or set(raw) - allowed:
        _ocr_fail(number, ordinal)

    material_id = _OCR_MATERIALS[paper_id]
    written = {"number": number}
    for key in ("title", "stem"):
        if key not in raw:
            continue
        try:
            written[key] = _text(raw.get(key))
        except SlotIndexError:
            _ocr_fail(number, ordinal)

    parts = []
    if subject == "essay":
        if "title" not in written or "requirements" not in raw:
            _ocr_fail(number, ordinal)
        try:
            written["requirements"] = _text(raw.get("requirements"))
        except SlotIndexError:
            _ocr_fail(number, ordinal)
    else:
        if "parts" in raw:
            parts = _ocr_written_parts(raw.get("parts"), number, ordinal)
        if "stem" not in written and not parts:
            _ocr_fail(number, ordinal)
        if parts:
            written["parts"] = parts

    figures = []
    if "figures" in raw:
        figures = _ocr_figure_list(
            raw.get("figures"), material_id, number, ordinal
        )
    for figure in figures:
        if _written_full_page_crop(figure):
            _ocr_fail(number, ordinal)
    if figures:
        written["figures"] = figures
    return written


def _ocr_root(payload):
    if not isinstance(payload, dict):
        _fail(_BAD_OCR)
    if set(payload) != {"version", "paper_id", "material_id", "questions"}:
        _fail(_BAD_OCR)
    version = payload.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        _fail(_BAD_OCR)
    paper_id = payload.get("paper_id")
    if not isinstance(paper_id, str) or paper_id not in _OCR_MATERIALS:
        _fail(_BAD_OCR)
    material_id = _OCR_MATERIALS[paper_id]
    if payload.get("material_id") != material_id:
        _fail(_BAD_OCR)
    questions = payload.get("questions")
    if not isinstance(questions, list) or len(questions) > _MAX_OCR_QUESTIONS:
        _fail(_BAD_OCR)
    return paper_id, material_id, questions


def _ocr_roots(payload):
    """Validate a v1 dict or a loader list of v1 dicts into ordered roots."""
    if not isinstance(payload, list):
        return [_ocr_root(payload)]
    if len(payload) > _MAX_OCR_PAPERS:
        _fail(_BAD_OCR)
    roots = []
    seen = set()
    for raw in payload:
        root = _ocr_root(raw)
        if root[0] in seen:
            _fail(_BAD_OCR)
        seen.add(root[0])
        roots.append(root)
    return roots


def _written_full_page_crop(figure):
    """Written figures may not crop a whole page: case pages can hold answers."""
    return figure.get("top") == 0 and figure.get("bottom") == 1000


def _ocr_figure(value):
    """Return a normalized OCR figure, or None for an invalid closed shape.

    Required keys are page, top, bottom and alt; left and right are optional
    but must be supplied together as a thousandth horizontal crop.
    """
    if not isinstance(value, dict):
        return None
    keys = set(value)
    if not {"page", "top", "bottom", "alt"} <= keys:
        return None
    if keys - {"page", "top", "bottom", "alt", "left", "right"}:
        return None
    page = value.get("page")
    if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= _MAX:
        return None
    top = value.get("top")
    bottom = value.get("bottom")
    if not valid_page_crop(top, bottom):
        return None
    alt = value.get("alt")
    if not isinstance(alt, str) or not alt.strip():
        return None
    figure = {"page": page, "top": top, "bottom": bottom, "alt": alt.strip()}
    if "left" in keys or "right" in keys:
        left = value.get("left")
        right = value.get("right")
        if not valid_page_crop(left, right):
            return None
        figure["left"] = left
        figure["right"] = right
    return figure


def _ocr_item(raw, ordinal, paper_id):
    if not isinstance(raw, dict):
        _ocr_fail(None, ordinal)
    try:
        number = _positive(raw.get("number"))
    except SlotIndexError:
        _ocr_fail(None, ordinal)
    # Only B4 #47 may name its own material: its prompt text exists solely on
    # the answer-bearing reference PDF, so the default prompt root cannot back it.
    reference = (
        paper_id == _OCR_REFERENCE_PAPER and number == _OCR_REFERENCE_NUMBER
    )
    allowed = _OCR_ITEM_KEYS | ({"material_id"} if reference else set())
    if not {"number", "stem", "options"} <= set(raw) or set(raw) - allowed:
        _ocr_fail(number, ordinal)
    source_material_id = None
    if "material_id" in raw:
        if not reference or raw.get("material_id") != _OCR_REFERENCE_MATERIAL:
            _ocr_fail(number, ordinal)
        source_material_id = _OCR_REFERENCE_MATERIAL
    try:
        stem = _text(raw.get("stem"))
    except SlotIndexError:
        _ocr_fail(number, ordinal)

    raw_options = raw.get("options")
    if not isinstance(raw_options, list) or len(raw_options) != 4:
        _ocr_fail(number, ordinal)
    for option in raw_options:
        if not isinstance(option, dict) or set(option) != {"id", "text"}:
            _ocr_fail(number, ordinal)
    option_text = _option_text_map(raw_options)
    if option_text is None:
        _ocr_fail(number, ordinal)

    figures = []
    if "figures" in raw:
        raw_figures = raw.get("figures")
        if not isinstance(raw_figures, list) or len(raw_figures) > _MAX_FIGURES:
            _ocr_fail(number, ordinal)
        for raw_figure in raw_figures:
            figure = _ocr_figure(raw_figure)
            if figure is None:
                _ocr_fail(number, ordinal)
            figures.append(figure)
    if source_material_id is not None and figures:
        _ocr_fail(number, ordinal)
    return number, stem, option_text, figures, source_material_id


def _apply_ocr(index, papers, paper_id, material_id, questions):
    if _OCR_MATERIALS.get(paper_id) != material_id:
        _fail(_BAD_OCR)
    if paper_id not in OCR_SLOTS_FILES:
        _fail(_BAD_OCR)
    paper = index.get(paper_id)
    if not isinstance(paper, dict) or paper.get("paper_id") != paper_id:
        _fail(_BAD_OCR)
    subject, _, material_ids = _paper_meta(paper_id, papers)
    if paper.get("subject") != subject:
        _fail(_BAD_OCR)
    if material_id not in material_ids:
        _fail(_BAD_OCR)

    slots_by_number = {slot["number"]: slot for slot in paper.get("slots", [])}
    if subject == "choice":
        _apply_choice_ocr(
            paper_id, material_id, material_ids, questions, slots_by_number
        )
    elif subject in _OCR_WRITTEN_SUBJECTS:
        _apply_written_ocr(
            paper_id, material_id, questions, subject, slots_by_number
        )
    else:
        _fail(_BAD_OCR)


def _apply_choice_ocr(paper_id, material_id, material_ids, questions, slots_by_number):
    seen = set()
    for ordinal, raw in enumerate(questions, 1):
        number, stem, option_text, figures, source_material_id = _ocr_item(
            raw, ordinal, paper_id
        )
        _ocr_mark(seen, number, ordinal)

        target = _ocr_target(slots_by_number, number, ordinal)
        if target.get("status") not in {"located", "verified"}:
            _ocr_fail(number, ordinal)

        if source_material_id is not None:
            # Reference-only row: check the declared material, never its answers.
            if (
                paper_id != _OCR_REFERENCE_PAPER
                or number != _OCR_REFERENCE_NUMBER
                or source_material_id not in material_ids
                or _OCR_REFERENCE_FLAG not in target.get("flags", [])
                or not any(
                    reference.get("material_id") == source_material_id
                    and reference.get("page") is not None
                    for reference in target.get("question_refs", [])
                )
            ):
                _ocr_fail(number, ordinal)
        else:
            _ocr_require_source(
                target, material_id, figures, number, ordinal
            )

        entry = {
            "stem": stem,
            "options": [
                {"id": option_id, "text": option_text[option_id]}
                for option_id in _OPTION_IDS
            ],
            "license": "",
            "attribution": _OCR_ATTRIBUTION,
            "source": "local_ocr",
        }
        if source_material_id is not None:
            entry["source_material_id"] = source_material_id
        if figures:
            entry["figures"] = [
                {"material_id": material_id, **figure} for figure in figures
            ]
        target["ocr_question"] = entry


def _apply_written_ocr(
    paper_id, material_id, questions, subject, slots_by_number
):
    statuses = _OCR_CASE_STATUSES if subject == "case" else _OCR_WRITTEN_STATUSES
    seen = set()
    for ordinal, raw in enumerate(questions, 1):
        written = _ocr_written_item(raw, ordinal, paper_id, subject)
        number = written.pop("number")
        _ocr_mark(seen, number, ordinal)

        target = _ocr_target(slots_by_number, number, ordinal)
        if target.get("status") not in statuses:
            _ocr_fail(number, ordinal)

        _ocr_require_source(
            target,
            material_id,
            written.get("figures", []),
            number,
            ordinal,
        )

        parts = written.get("parts", [])
        if parts:
            existing = target.get("parts")
            if isinstance(existing, list) and existing:
                existing_numbers = {
                    part.get("number")
                    for part in existing
                    if isinstance(part, dict)
                }
                for part in parts:
                    if part["number"] not in existing_numbers:
                        _ocr_fail(number, ordinal)
            else:
                target["parts"] = [
                    {"number": part["number"], "question_refs": []}
                    for part in parts
                ]

        target["ocr_written"] = written


def _project_ref(value):
    if not isinstance(value, dict):
        _fail()
    material_id = value.get("material_id")
    if not isinstance(material_id, str) or not material_id:
        _fail()
    if "page" not in value:
        _fail()
    page = value.get("page")
    if page is not None:
        page = _positive(page)
    result = {"material_id": material_id, "page": page}
    if "end_page" in value:
        if page is None:
            _fail()
        end_page = _positive(value["end_page"])
        if end_page < page:
            _fail()
        result["end_page"] = end_page
    if "top" in value or "bottom" in value:
        top = value.get("top")
        bottom = value.get("bottom")
        if page is None or not valid_page_crop(top, bottom):
            _fail()
        result["top"] = top
        result["bottom"] = bottom
    return result


def _project_refs(value):
    if not isinstance(value, list) or len(value) > _MAX:
        _fail()
    result = []
    for item in value:
        result.append(_project_ref(item))
    return result


def _option_text_map(options):
    if not isinstance(options, list) or len(options) != 4:
        return None
    option_text = {}
    for option in options:
        if not isinstance(option, dict):
            return None
        option_id = option.get("id")
        text = option.get("text")
        if (
            not isinstance(option_id, str)
            or option_id not in _OPTION_IDS
            or option_id in option_text
            or not isinstance(text, str)
            or not text.strip()
        ):
            return None
        option_text[option_id] = text.strip()
    if set(option_text) != _OPTION_SET:
        return None
    return option_text


def _grading_question(grading):
    if not isinstance(grading, dict):
        return None
    stem = grading.get("stem")
    options = grading.get("options")
    license_text = grading.get("license")
    attribution = grading.get("attribution")
    if not isinstance(stem, str) or not stem.strip():
        return None
    if not isinstance(license_text, str) or not license_text.strip():
        return None
    if not isinstance(attribution, str) or not attribution.strip():
        return None
    option_text = _option_text_map(options)
    if option_text is None:
        return None
    return {
        "stem": stem.strip(),
        "options": [
            {"id": option_id, "text": option_text[option_id]}
            for option_id in _OPTION_IDS
        ],
        "license": license_text.strip(),
        "attribution": attribution.strip(),
    }


def _ocr_question(stored, material_id):
    if not isinstance(stored, dict):
        return None
    stem = stored.get("stem")
    license_text = stored.get("license")
    attribution = stored.get("attribution")
    if not isinstance(stem, str) or not stem.strip():
        return None
    if not isinstance(license_text, str):
        return None
    if not isinstance(attribution, str) or not attribution.strip():
        return None
    if stored.get("source") != "local_ocr":
        return None
    option_text = _option_text_map(stored.get("options"))
    if option_text is None:
        return None
    question = {
        "stem": stem.strip(),
        "options": [
            {"id": option_id, "text": option_text[option_id]}
            for option_id in _OPTION_IDS
        ],
        "license": license_text.strip(),
        "attribution": attribution.strip(),
        "source": "local_ocr",
    }
    if "figures" in stored:
        raw_figures = stored.get("figures")
        if not isinstance(raw_figures, list) or len(raw_figures) > _MAX_FIGURES:
            return None
        figures = []
        for raw in raw_figures:
            if not isinstance(raw, dict) or raw.get("material_id") != material_id:
                return None
            figure = _ocr_figure(
                {key: item for key, item in raw.items() if key != "material_id"}
            )
            if figure is None:
                return None
            figures.append({"material_id": material_id, **figure})
        if figures:
            question["figures"] = figures
    return question


def _written_projection(stored, material_id, subject):
    """Return the whitelisted written card and per-part text, or nothing."""
    if not isinstance(stored, dict):
        return None, {}
    allowed = {"title", "stem", "figures"}
    if subject == "essay":
        allowed.add("requirements")
    else:
        allowed.add("parts")
    if set(stored) - allowed:
        return None, {}

    card = {}
    for key in ("title", "stem"):
        if key not in stored:
            continue
        value = stored.get(key)
        if not isinstance(value, str) or not value.strip():
            return None, {}
        card[key] = value.strip()

    if subject == "essay":
        if "title" not in card:
            return None, {}
        requirements = stored.get("requirements")
        if not isinstance(requirements, str) or not requirements.strip():
            return None, {}
        card["requirements"] = requirements.strip()

    part_text = {}
    if subject == "case":
        raw_parts = stored.get("parts", [])
        if not isinstance(raw_parts, list) or len(raw_parts) > _MAX:
            return None, {}
        for part in raw_parts:
            if not isinstance(part, dict) or set(part) != {"number", "text"}:
                return None, {}
            number = part.get("number")
            text = part.get("text")
            if (
                isinstance(number, bool)
                or not isinstance(number, int)
                or not 1 <= number <= _MAX
                or number in part_text
                or not isinstance(text, str)
                or not text.strip()
            ):
                return None, {}
            part_text[number] = text.strip()
        if "stem" not in card and not part_text:
            return None, {}

    figures = []
    if "figures" in stored:
        raw_figures = stored.get("figures")
        if not isinstance(raw_figures, list) or len(raw_figures) > _MAX_FIGURES:
            return None, {}
        for raw in raw_figures:
            if not isinstance(raw, dict) or raw.get("material_id") != material_id:
                return None, {}
            figure = _ocr_figure(
                {key: item for key, item in raw.items() if key != "material_id"}
            )
            if figure is None or _written_full_page_crop(figure):
                return None, {}
            figures.append({"material_id": material_id, **figure})
    if figures:
        card["figures"] = figures

    card["attribution"] = _OCR_WRITTEN_ATTRIBUTION
    card["source"] = "local_ocr"
    return card, part_text


def public_slot_paper(paper):
    if not isinstance(paper, dict):
        _fail()
    paper_id = paper.get("paper_id")
    if not isinstance(paper_id, str) or not paper_id:
        _fail()
    subject = paper.get("subject")
    if not isinstance(subject, str) or subject not in _SUBJECTS:
        _fail()
    expected = paper.get("expected")
    if expected is not None:
        expected = _positive(expected)
    raw_slots = paper.get("slots")
    if not isinstance(raw_slots, list) or len(raw_slots) > _MAX:
        _fail()
    written_material = (
        _OCR_MATERIALS.get(paper_id)
        if (
            subject in _OCR_WRITTEN_SUBJECTS
            and _OCR_SUBJECT_BY_PAPER.get(paper_id) == subject
        )
        else None
    )

    slots = []
    for slot in raw_slots:
        if not isinstance(slot, dict):
            _fail()
        written = None
        written_part_text = {}
        if written_material is not None:
            written, written_part_text = _written_projection(
                slot.get("ocr_written"), written_material, subject
            )
        projected = {
            "number": _positive(slot.get("number")),
            "status": slot.get("status"),
            "flags": _flags(slot.get("flags", [])),
            "question_refs": _project_refs(slot.get("question_refs", [])),
            "answer_refs": _project_refs(slot.get("answer_refs", [])),
            "is_scoreable": False,
        }
        if projected["status"] not in _STATUSES:
            _fail()
        note = slot.get("note")
        if note is not None:
            if not isinstance(note, str):
                _fail()
            note = note.strip()
            if len(note) > _NOTE_MAX:
                _fail()
            if note:
                projected["note"] = note
        if "parts" in slot:
            raw_parts = slot["parts"]
            if not isinstance(raw_parts, list) or len(raw_parts) > _MAX:
                _fail()
            parts = []
            for part in raw_parts:
                if not isinstance(part, dict):
                    _fail()
                number = _positive(part.get("number"))
                projected_part = {
                    "number": number,
                    "question_refs": _project_refs(part.get("question_refs", [])),
                }
                text = written_part_text.get(number)
                if text is not None:
                    projected_part["text"] = text
                parts.append(projected_part)
            projected["parts"] = parts
        question = (
            _grading_question(slot.get("grading"))
            if subject == "choice"
            else None
        )
        if question is not None:
            projected["is_scoreable"] = True
            projected["question"] = question
        elif subject == "choice":
            ocr_material = _OCR_MATERIALS.get(paper_id)
            if ocr_material is not None:
                question = _ocr_question(slot.get("ocr_question"), ocr_material)
            if question is not None:
                projected["question"] = question
        if written is not None:
            projected["written"] = written
        slots.append(projected)

    return {
        "paper_id": paper_id,
        "subject": subject,
        "expected": expected,
        "slots": slots,
    }
