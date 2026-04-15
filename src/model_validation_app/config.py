from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]


class Config:
    SECRET_KEY = "dev-secret-key"
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    VALIDATION_SCOPE_FILE = BASE_DIR / "validation_scope.json"
    VALIDATION_ASSESSMENT_FILE = BASE_DIR / "validation_assessment.json"
    OUTPUT_FOLDER = BASE_DIR / "data" / "processed"
    ASSESSMENT_EDITS_FILE = OUTPUT_FOLDER / "validation_assessment_edits.json"
    REVIEW_STATE_FILE = OUTPUT_FOLDER / "validation_review_state.json"
