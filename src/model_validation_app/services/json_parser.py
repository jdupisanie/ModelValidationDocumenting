from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


ASSESSMENT_TEXT_FIELDS = {
    "question_id",
    "question_text",
    "answer_status",
    "answer_summary",
    "confidence_level",
    "limitations_or_gaps",
    "validator_commentary",
}

EVIDENCE_TEXT_FIELDS = {
    "source_document",
    "section_reference",
    "evidence_excerpt",
    "relevance_explanation",
}


def parse_validation_files(
    scope_path: Path,
    assessment_path: Path,
    assessment_edits: dict[str, Any] | None = None,
    review_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    scope_data = _load_json(scope_path)
    assessment_data = _load_json(assessment_path)
    edit_entries = _as_dict((assessment_edits or {}).get("entries"))
    review_entries = _as_dict((review_state or {}).get("entries"))

    scope_questions = _as_list(scope_data.get("question_relevance_assessment"))
    assessment = _as_dict(assessment_data.get("question_answer_assessment"))
    documentation_writeup = _as_dict(assessment_data.get("documentation_writeup"))

    questions = []
    assessment_question_id = str(assessment.get("question_id", "")).strip()
    for index, question in enumerate(scope_questions):
        question_record = _as_dict(question)
        question_id = str(question_record.get("question_id", "")).strip()
        relevance_classification = str(question_record.get("relevance_classification", "")).strip()
        matched_assessment = assessment if question_id and question_id == assessment_question_id else {}
        edited_assessment = _as_dict(edit_entries.get(question_id))
        question_review_state = _build_review_state_summary(_as_dict(review_entries.get(question_id)))
        assessment_summary = _build_assessment_summary(
            source_assessment=matched_assessment,
            edited_assessment=edited_assessment,
            fallback_question_id=question_id or f"Question {index + 1}",
            fallback_question_text=str(question_record.get("question_text", "")).strip(),
        )

        questions.append(
            {
                "index": index,
                "question_id": question_id or f"Question {index + 1}",
                "question_text": str(question_record.get("question_text", "")).strip(),
                "underlying_risk": str(question_record.get("underlying_risk", "")).strip(),
                "relevance_classification": relevance_classification,
                "classification_rationale": str(question_record.get("classification_rationale", "")).strip(),
                "inclusion_guidance": str(question_record.get("inclusion_guidance", "")).strip(),
                "assumptions_used": _as_list(question_record.get("assumptions_used")),
                "assessment": assessment_summary,
                "review_state": question_review_state,
                "needs_review": question_review_state["status"] == "Needs Review",
                "review_done": question_review_state["status"] == "Done",
                "has_assessment": bool(matched_assessment),
                "has_user_assessment": bool(edited_assessment),
                "can_edit_assessment": bool(matched_assessment) or relevance_classification.lower() == "relevant",
                "raw_scope": question_record,
            }
        )

    unmatched_assessment = {}
    if assessment and not any(question["has_assessment"] for question in questions):
        unmatched_assessment = _build_assessment_summary(assessment)

    combined = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "source_files": {
            "validation_scope": scope_path.name,
            "validation_assessment": assessment_path.name,
        },
        "model_summary": _as_dict(scope_data.get("model_summary")),
        "questions": questions,
        "documentation_writeup": documentation_writeup,
        "meta": {
            "scope": _as_dict(scope_data.get("meta")),
            "assessment": _as_dict(assessment_data.get("meta")),
        },
        "user_edits": {
            "assessment_entries": edit_entries,
            "review_state_entries": review_entries,
        },
        "unmatched_assessment": unmatched_assessment,
        "raw": {
            "validation_scope": scope_data,
            "validation_assessment": assessment_data,
        },
    }
    combined["summary"] = {
        "question_count": len(questions),
        "relevant_count": _count_classification(questions, "Relevant"),
        "not_relevant_count": _count_classification(questions, "Not Relevant"),
        "assessed_count": sum(1 for question in questions if question["has_assessment"]),
        "user_assessed_count": sum(1 for question in questions if question["has_user_assessment"]),
        "edited_assessment_count": sum(1 for question in questions if question["assessment"].get("edited")),
        "needs_review_count": sum(1 for question in questions if question["needs_review"]),
        "done_count": sum(1 for question in questions if question["review_done"]),
        "unmatched_assessment_count": 1 if unmatched_assessment else 0,
    }
    combined["combined_json"] = json.dumps(combined, indent=2, ensure_ascii=True)
    return combined


def _build_review_state_summary(review_entry: dict[str, Any]) -> dict[str, str]:
    raw_status = str(review_entry.get("status", "")).strip().lower()
    status = "Done" if raw_status == "done" else "Needs Review"
    return {
        "status": status,
        "updated_at_utc": str(review_entry.get("updated_at_utc", "")).strip(),
    }


def persist_combined_validation(parsed_data: dict[str, Any], output_folder: str | Path) -> Path:
    output_dir = Path(output_folder)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "validation_combined.json"
    output_path.write_text(json.dumps(parsed_data, indent=2, ensure_ascii=True), encoding="utf-8")
    return output_path


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    return _as_dict(data)


def _build_assessment_summary(
    source_assessment: dict[str, Any],
    edited_assessment: dict[str, Any] | None = None,
    fallback_question_id: str = "",
    fallback_question_text: str = "",
) -> dict[str, Any]:
    edits = _as_dict(edited_assessment)
    summary = {
        "question_id": str(source_assessment.get("question_id", fallback_question_id)).strip(),
        "question_text": str(source_assessment.get("question_text", fallback_question_text)).strip(),
        "answer_status": str(source_assessment.get("answer_status", "")).strip(),
        "answer_summary": str(source_assessment.get("answer_summary", "")).strip(),
        "supporting_evidence": _clean_evidence(source_assessment.get("supporting_evidence")),
        "confidence_level": str(source_assessment.get("confidence_level", "")).strip(),
        "limitations_or_gaps": str(source_assessment.get("limitations_or_gaps", "")).strip(),
        "validator_commentary": str(source_assessment.get("validator_commentary", "")).strip(),
        "edited": False,
        "raw_assessment": source_assessment,
    }

    if not source_assessment:
        summary["supporting_evidence"] = [_blank_evidence_row()]

    if not edits:
        return summary

    for field_name in ASSESSMENT_TEXT_FIELDS:
        if field_name in edits:
            summary[field_name] = str(edits.get(field_name, "")).strip()
    if "supporting_evidence" in edits:
        summary["supporting_evidence"] = _clean_evidence(edits.get("supporting_evidence")) or [_blank_evidence_row()]
    summary["edited"] = True
    summary["source_assessment"] = source_assessment
    return summary


def _blank_evidence_row() -> dict[str, str]:
    return {field_name: "" for field_name in EVIDENCE_TEXT_FIELDS}


def _clean_evidence(value: Any) -> list[dict[str, str]]:
    evidence_rows = []
    for item in _as_list(value):
        row = _as_dict(item)
        cleaned = {field_name: str(row.get(field_name, "")).strip() for field_name in EVIDENCE_TEXT_FIELDS}
        if any(cleaned.values()):
            evidence_rows.append(cleaned)
    return evidence_rows


def _count_classification(questions: list[dict[str, Any]], classification: str) -> int:
    return sum(1 for question in questions if question["relevance_classification"].lower() == classification.lower())


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
