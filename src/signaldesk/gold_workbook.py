from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

COLUMNS = [
    "job_id", "company", "title", "location", "url",
    "language", "description", "label", "standard", "notes",
]
INPUT_COLUMNS = ("label", "standard", "notes")
LABEL_CHOICES = ("strong", "maybe", "none", "vendor")
LANGUAGE_CHOICES = ("de", "en", "nl", "fr", "other")
WIDTHS = {
    "job_id": 24, "company": 24, "title": 32, "location": 18, "url": 26,
    "language": 9, "description": 110, "label": 11, "standard": 22, "notes": 36,
}
COL = {name: get_column_letter(i) for i, name in enumerate(COLUMNS, start=1)}
MAX_CELL = 30000  # Excel allows 32,767 characters per cell
TRUNCATION_NOTE = " [truncated - open the url for the rest]"
ROW_HEIGHT = 170

GUIDE = [
    (
        "Goal",
        "Decide whether the company behind each post is likely to need security-compliance "
        "help (ISO 27001, TISAX, SOC 2, NIS2, an ISMS). Judge what the post says, not what "
        "you know about the company.",
    ),
    (
        "strong",
        "Clear evidence the company is implementing, maintaining or preparing for compliance, "
        "or hiring someone to own it. Example: hiring a person to lead its own ISO 27001 "
        "certification.",
    ),
    (
        "maybe",
        "Possible compliance need, but the evidence is indirect or unclear. Example: a general "
        "information security specialist; a standard named only as a nice-to-have skill.",
    ),
    ("none", "No meaningful compliance-buying signal. Example: hiring a frontend developer."),
    (
        "vendor",
        "The company SELLS compliance software, consulting, auditing or certification services "
        "to other businesses. A company implementing ISO 27001 for ITSELF is a buyer. A "
        "consultancy implementing it for its CLIENTS is a vendor.",
    ),
    (
        "Edge: recruiter",
        "A recruiter posting for an unnamed client: label by the need the post describes.",
    ),
    (
        "Edge: boilerplate",
        "'We are already ISO certified' in the company blurb only: maybe.",
    ),
    ("Edge: nice-to-have", "A standard named only as a nice-to-have skill: maybe."),
    (
        "Edge: security vendors",
        "A security-tool or penetration-testing company is a vendor only if it sells "
        "compliance or audit services. Otherwise judge its own compliance needs.",
    ),
    (
        "Torn?",
        "Between strong and maybe: choose maybe. Between maybe and none: choose none.",
    ),
    (
        "standard column",
        "Fill only for strong and maybe. Separate several with semicolons, e.g. ISO 27001; "
        "NIS2. Allowed: ISO 27001, TISAX, SOC 2, NIS2, other. Blank = no identifiable "
        "standard. other = a specific relevant standard not in the list (e.g. ISO 27701, "
        "DORA). Leave blank for none and vendor.",
    ),
    (
        "language column",
        "Pre-filled by a rough guess. Correct it if wrong (de, en, nl, fr, other).",
    ),
    (
        "Working tips",
        "Click a description cell and expand the formula bar (Ctrl+Shift+U in Excel) to read "
        "long text, or click the url to open the original post. Edit only label, standard, "
        "notes (and language if wrong). Do not delete rows or change job_id. Save often. "
        "You can label in any order.",
    ),
]


def _set_text(cell, value) -> None:
    """Store text as text, so a value starting with '=' is never read as a formula."""
    if not value:
        cell.value = None
        return
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"


def _list_validation(choices: tuple[str, ...], title: str) -> DataValidation:
    return DataValidation(
        type="list",
        formula1='"' + ",".join(choices) + '"',
        allow_blank=True,
        showErrorMessage=True,
        errorTitle=title,
        error="Choose one of: " + ", ".join(choices),
    )


def _add_guide(wb: Workbook) -> None:
    guide = wb.create_sheet("Guide")
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 110
    wrap = Alignment(wrap_text=True, vertical="top")
    for row_number, (topic, text) in enumerate(GUIDE, start=1):
        topic_cell = guide.cell(row=row_number, column=1)
        text_cell = guide.cell(row=row_number, column=2)
        _set_text(topic_cell, topic)
        _set_text(text_cell, text)
        topic_cell.font = Font(bold=True)
        topic_cell.alignment = wrap
        text_cell.alignment = wrap


def build_workbook(records: list[dict], path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Labeling"
    header_fill = PatternFill("solid", fgColor="D9E1F2")
    input_fill = PatternFill("solid", fgColor="FFF2CC")
    for index, name in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=index, value=name)
        cell.font = Font(bold=True)
        cell.fill = input_fill if name in INPUT_COLUMNS else header_fill
        ws.column_dimensions[get_column_letter(index)].width = WIDTHS[name]

    wrap = Alignment(wrap_text=True, vertical="top")
    for row_number, record in enumerate(records, start=2):
        text = record.get("description") or ""
        if len(text) > MAX_CELL:
            text = text[:MAX_CELL] + TRUNCATION_NOTE
        values = {
            "job_id": record["id"],
            "company": record.get("company"),
            "title": record.get("title"),
            "location": record.get("location"),
            "url": record.get("url"),
            "language": record.get("language") or "other",
            "description": text,
        }
        for index, name in enumerate(COLUMNS, start=1):
            cell = ws.cell(row=row_number, column=index)
            _set_text(cell, values.get(name))
            cell.alignment = wrap
            if name in INPUT_COLUMNS:
                cell.fill = input_fill
            if name == "description":
                cell.font = Font(size=10)
        if values["url"]:
            link = ws.cell(row=row_number, column=COLUMNS.index("url") + 1)
            link.hyperlink = values["url"]
            link.font = Font(color="0563C1", underline="single")
        ws.row_dimensions[row_number].height = ROW_HEIGHT

    last_row = len(records) + 1
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{last_row}"
    for column, choices, title in (
        ("label", LABEL_CHOICES, "Invalid label"),
        ("language", LANGUAGE_CHOICES, "Invalid language"),
    ):
        validation = _list_validation(choices, title)
        ws.add_data_validation(validation)
        validation.add(f"{COL[column]}2:{COL[column]}{last_row}")

    _add_guide(wb)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)