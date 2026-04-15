from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from .services.json_parser import parse_validation_files, persist_combined_validation

main_bp = Blueprint("main", __name__)

EVIDENCE_FIELDS = (
    "source_document",
    "section_reference",
    "evidence_excerpt",
    "relevance_explanation",
)

VALID_REVIEW_FILTERS = {"all", "needs_review"}


@main_bp.get("/home")
def home():
    return redirect(url_for("main.index"))


@main_bp.get("/")
def index():
    selected_question_id = request.args.get("question_id", "").strip()
    review_filter = normalize_review_filter(request.args.get("review", "all"))
    preview, error = load_validation_preview()
    selected_question = None
    visible_questions = []
    combined_file = None

    if preview:
        visible_questions = filter_questions(preview["questions"], review_filter)
        if selected_question_id and not any(question["question_id"] == selected_question_id for question in visible_questions):
            selected_question_id = ""
        if not selected_question_id and visible_questions:
            selected_question_id = visible_questions[0]["question_id"]
        selected_question = get_selected_question(preview, selected_question_id)
        combined_file = persist_combined_validation(preview, current_app.config["OUTPUT_FOLDER"]).name

    return render_template(
        "index.html",
        preview=preview,
        error=error,
        selected_question=selected_question,
        selected_question_id=selected_question_id,
        visible_questions=visible_questions,
        review_filter=review_filter,
        combined_file=combined_file,
    )


@main_bp.post("/assessment")
def save_assessment():
    question_id = request.form.get("question_id", "").strip()
    review_filter = normalize_review_filter(request.form.get("review_filter", "all"))
    if not question_id:
        flash("No assessment question was supplied.", "error")
        return redirect(url_for("main.index", review=review_filter))

    preview, error = load_validation_preview()
    if not preview:
        flash(error or "Assessment result could not be saved because the validation JSON could not be loaded.", "error")
        return redirect(url_for("main.index", question_id=question_id, review=review_filter))

    answer_status = request.form.get("answer_status", "").strip()
    allowed_answer_statuses = get_allowed_answer_statuses(preview)
    if answer_status and allowed_answer_statuses and answer_status not in allowed_answer_statuses:
        flash("Answer status must match one of the configured assessment statuses.", "error")
        return redirect(url_for("main.index", question_id=question_id, review=review_filter))

    edits = load_assessment_edits()
    entries = dict(edits.get("entries", {}))
    entries[question_id] = build_assessment_edit_payload(request.form)
    persist_assessment_edits({"updated_at_utc": datetime.now(UTC).isoformat(), "entries": entries})

    preview, error = load_validation_preview()
    if preview:
        persist_combined_validation(preview, current_app.config["OUTPUT_FOLDER"])
        flash("Assessment result saved to the combined JSON.", "success")
    else:
        flash(error or "Assessment result was saved, but the combined JSON could not be regenerated.", "error")

    return redirect(url_for("main.index", question_id=question_id, review=review_filter))


@main_bp.post("/review-state")
def toggle_review_state():
    question_id = request.form.get("question_id", "").strip()
    review_filter = normalize_review_filter(request.form.get("review_filter", "all"))
    target_status = request.form.get("target_status", "").strip().lower()
    if not question_id:
        flash("No review question was supplied.", "error")
        return redirect(url_for("main.index", review=review_filter))

    preview, error = load_validation_preview()
    if not preview or not get_selected_question(preview, question_id):
        flash(error or "Review state could not be saved because the question was not found.", "error")
        return redirect(url_for("main.index", review=review_filter))

    review_state = load_review_state()
    entries = dict(review_state.get("entries", {}))
    updated_at = datetime.now(UTC).isoformat()
    if target_status == "done":
        entries[question_id] = {"status": "Done", "updated_at_utc": updated_at}
        flash("Question marked done.", "success")
    else:
        entries.pop(question_id, None)
        flash("Question moved back to Needs Review.", "success")
    persist_review_state({"updated_at_utc": updated_at, "entries": entries})

    preview, error = load_validation_preview()
    if preview:
        persist_combined_validation(preview, current_app.config["OUTPUT_FOLDER"])

    return redirect(url_for("main.index", question_id=question_id, review=review_filter))


def load_validation_preview():
    scope_path = current_app.config["VALIDATION_SCOPE_FILE"]
    assessment_path = current_app.config["VALIDATION_ASSESSMENT_FILE"]

    missing_files = [path.name for path in (scope_path, assessment_path) if not path.exists()]
    if missing_files:
        return None, f"Missing required input file(s): {', '.join(missing_files)}."

    try:
        return parse_validation_files(scope_path, assessment_path, load_assessment_edits(), load_review_state()), None
    except ValueError as exc:
        return None, f"Could not parse validation JSON: {exc}"
    except json.JSONDecodeError as exc:
        return None, f"Could not parse validation JSON: {exc}"


def load_assessment_edits() -> dict[str, Any]:
    edits_path = current_app.config["ASSESSMENT_EDITS_FILE"]
    if not edits_path.exists():
        return {"entries": {}}
    with edits_path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        return {"entries": {}}
    data.setdefault("entries", {})
    return data


def persist_assessment_edits(edits: dict[str, Any]) -> None:
    edits_path = current_app.config["ASSESSMENT_EDITS_FILE"]
    edits_path.parent.mkdir(parents=True, exist_ok=True)
    edits_path.write_text(json.dumps(edits, indent=2, ensure_ascii=True), encoding="utf-8")


def load_review_state() -> dict[str, Any]:
    state_path = current_app.config["REVIEW_STATE_FILE"]
    if not state_path.exists():
        return {"entries": {}}
    with state_path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        return {"entries": {}}
    data.setdefault("entries", {})
    return data


def persist_review_state(review_state: dict[str, Any]) -> None:
    state_path = current_app.config["REVIEW_STATE_FILE"]
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(review_state, indent=2, ensure_ascii=True), encoding="utf-8")


def build_assessment_edit_payload(form_data) -> dict[str, Any]:
    evidence_count = int(form_data.get("evidence_count", "0") or 0)
    supporting_evidence = []
    for index in range(evidence_count):
        evidence = {field_name: form_data.get(f"evidence_{index}_{field_name}", "").strip() for field_name in EVIDENCE_FIELDS}
        if any(evidence.values()):
            supporting_evidence.append(evidence)

    return {
        "question_id": form_data.get("question_id", "").strip(),
        "question_text": form_data.get("assessment_question_text", "").strip(),
        "answer_status": form_data.get("answer_status", "").strip(),
        "answer_summary": form_data.get("answer_summary", "").strip(),
        "confidence_level": form_data.get("confidence_level", "").strip(),
        "limitations_or_gaps": form_data.get("limitations_or_gaps", "").strip(),
        "validator_commentary": form_data.get("validator_commentary", "").strip(),
        "supporting_evidence": supporting_evidence,
    }


def get_selected_question(preview: dict, question_id: str) -> dict | None:
    for question in preview.get("questions", []):
        if question["question_id"] == question_id:
            return question
    return None


def normalize_review_filter(review_filter: str) -> str:
    return review_filter if review_filter in VALID_REVIEW_FILTERS else "all"


def filter_questions(questions: list[dict[str, Any]], review_filter: str) -> list[dict[str, Any]]:
    if review_filter == "needs_review":
        return [question for question in questions if question.get("needs_review")]
    return questions


def get_allowed_answer_statuses(preview: dict) -> list[str]:
    meta = preview.get("meta", {})
    if not isinstance(meta, dict):
        return []
    assessment_meta = meta.get("assessment", {})
    if not isinstance(assessment_meta, dict):
        return []
    return [str(status).strip() for status in assessment_meta.get("allowed_answer_statuses", []) if str(status).strip()]
