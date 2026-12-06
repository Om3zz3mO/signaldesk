import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

LABELS = ("strong", "maybe", "none", "vendor")
LANGUAGES = ("de", "en", "nl", "fr", "other")
STANDARD_ORDER = ("ISO 27001", "TISAX", "SOC 2", "NIS2", "other")
_ALIASES = {
    "iso 27001": "ISO 27001", "iso27001": "ISO 27001", "iso-27001": "ISO 27001",
    "iso/iec 27001": "ISO 27001", "iso/iec27001": "ISO 27001",
    "tisax": "TISAX",
    "soc 2": "SOC 2", "soc2": "SOC 2", "soc-2": "SOC 2",
    "nis2": "NIS2", "nis 2": "NIS2", "nis-2": "NIS2",
    "other": "other",
}
LABEL_FIELDS = ["job_id", "label", "standard", "language", "notes", "strict", "inclusive"]
REQUIRED_COLUMNS = ("job_id", "label", "standard", "language", "notes")


@dataclass
class ImportResult:
    labels: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unlabeled: int = 0
    total: int = 0


def _clean(value) -> str:
    return "" if value is None else str(value).strip()


def parse_standards(text) -> list[str]:
    """Normalise 'iso27001, NIS-2' to ['ISO 27001', 'NIS2']. Unknown values raise ValueError."""
    if text is None:
        return []
    parts = [re.sub(r"\s+", " ", p).strip().lower() for p in re.split(r"[;,]", str(text))]
    found: set[str] = set()
    unknown: list[str] = []
    for part in parts:
        if not part:
            continue
        canonical = _ALIASES.get(part)
        if canonical:
            found.add(canonical)
        else:
            unknown.append(part)
    if unknown:
        allowed = ", ".join(STANDARD_ORDER)
        raise ValueError(f"unknown standard(s): {', '.join(unknown)} (allowed: {allowed})")
    return [s for s in STANDARD_ORDER if s in found]


def check_row(row: dict) -> tuple[dict | None, list[str]]:
    """Return (clean label row, errors). A row with no label is (None, []): not labelled yet."""
    label = _clean(row.get("label")).lower()
    standard_text = _clean(row.get("standard"))
    if not label:
        if standard_text:
            return None, ["standard is filled but label is empty"]
        return None, []

    errors: list[str] = []
    if label not in LABELS:
        errors.append(f"label {label!r} is not one of {', '.join(LABELS)}")
    language = _clean(row.get("language")).lower()
    if language not in LANGUAGES:
        errors.append(f"language {language!r} is not one of {', '.join(LANGUAGES)}")
    standards: list[str] = []
    if label in ("strong", "maybe"):
        try:
            standards = parse_standards(standard_text)
        except ValueError as exc:
            errors.append(str(exc))
    elif label in LABELS and standard_text:
        errors.append(f"standard must be blank for label {label!r}")
    if errors:
        return None, errors
    return (
        {
            "job_id": _clean(row.get("job_id")),
            "label": label,
            "standard": "; ".join(standards),
            "language": language,
            "notes": _clean(row.get("notes")),
            "strict": int(label == "strong"),
            "inclusive": int(label in ("strong", "maybe")),
        },
        [],
    )


def import_labels(rows: list[dict], key: dict[str, dict]) -> ImportResult:
    result = ImportResult()
    seen: set[str] = set()
    for position, row in enumerate(rows, start=2):
        result.total += 1
        job_id = _clean(row.get("job_id"))
        where = f"row {row.get('_row', position)} ({job_id or 'no job_id'})"
        if not job_id or job_id not in key:
            result.errors.append(f"{where}: job_id is not in the sampling key")
            continue
        if job_id in seen:
            result.errors.append(f"{where}: duplicate job_id")
            continue
        seen.add(job_id)
        clean, errors = check_row({**row, "job_id": job_id})
        if errors:
            result.errors.extend(f"{where}: {e}" for e in errors)
        elif clean is None:
            result.unlabeled += 1
        else:
            result.labels.append(clean)
    missing = set(key) - seen
    if missing:
        result.warnings.append(
            f"{len(missing)} job_id(s) from the sampling key are missing from the sheet"
        )
    return result


def summarize(labels: list[dict], key: dict[str, dict]) -> dict:
    by_label = Counter(r["label"] for r in labels)
    by_stratum = Counter(key[r["job_id"]]["stratum"] for r in labels)
    unflagged = [r for r in labels if key[r["job_id"]]["stratum"] == "unflagged"]
    return {
        "labeled": len(labels),
        "by_label": {name: by_label.get(name, 0) for name in LABELS},
        "by_stratum": {s: by_stratum.get(s, 0) for s in ("flagged", "unflagged")},
        "strict_positives": sum(r["strict"] for r in labels),
        "inclusive_positives": sum(r["inclusive"] for r in labels),
        "unflagged_strict_positives": sum(r["strict"] for r in unflagged),
        "unflagged_inclusive_positives": sum(r["inclusive"] for r in unflagged),
    }


def read_sheet(path: Path) -> list[dict]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if "Labeling" not in wb.sheetnames:
            raise ValueError("the workbook has no 'Labeling' sheet")
        rows = wb["Labeling"].iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            raise ValueError("the Labeling sheet is empty")
        names = [str(h).strip().lower() if h is not None else "" for h in header]
        missing = [c for c in REQUIRED_COLUMNS if c not in names]
        if missing:
            raise ValueError(f"missing column(s): {', '.join(missing)}")
        out = []
        for number, values in enumerate(rows, start=2):
            row = dict(zip(names, values, strict=False))
            if all(v is None or str(v).strip() == "" for v in row.values()):
                continue
            row["_row"] = number
            out.append(row)
        return out
    finally:
        wb.close()


def write_labels(path: Path, labels: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        writer.writerows(labels)


def read_labels_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))