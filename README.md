# Model Validation Documenting

Flask application for reviewing generated model validation JSON outputs.

The app reads these project-root inputs:

- `validation_scope.json`
- `validation_assessment.json`

It parses the model summary, scoped validation questions, question relevance decisions, matched assessment answer, supporting evidence, and documentation writeup into a browser GUI. The assessment result can be edited in the GUI. User edits are stored in `data/processed/validation_assessment_edits.json`, review progress is stored in `data/processed/validation_review_state.json`, and both are merged into `data/processed/validation_combined.json`.

## Stack

- Python 3.11+
- Flask

## Project Layout

```text
.
|-- app.py
|-- validation_scope.json
|-- validation_assessment.json
|-- requirements.txt
|-- src/
|   `-- model_validation_app/
|       |-- __init__.py
|       |-- config.py
|       |-- routes.py
|       `-- services/
|           `-- json_parser.py
|-- templates/
|   |-- base.html
|   `-- index.html
|-- static/
|   `-- styles.css
`-- data/
    `-- processed/
```

## Quick Start

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

## Current Flow

1. Place `validation_scope.json` and `validation_assessment.json` in the project root.
2. Open the app.
3. Select a validation question from the left panel.
4. Use the left panel filter to show all questions or only questions that still need review.
5. Review the question scope, matched assessment answer, evidence, and documentation writeup.
6. Edit the assessment result fields and save them when needed.
7. Mark reviewed questions as done, or reopen them if they need more work.
8. Read the combined parsed JSON at `data/processed/validation_combined.json`.

## Notes

- Assessment answers are matched to scope questions by `question_id`.
- The parser keeps the raw source JSON inside the combined output for traceability.
- Saved assessment edits are overlaid on top of the generated assessment answer without changing the source input files.
- Review state is persisted separately from the generated source files, with new questions defaulting to `Needs Review`.
- Missing assessment matches are surfaced in the GUI instead of being silently ignored.
