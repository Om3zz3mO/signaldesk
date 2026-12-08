import math
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook

STATUS_ORDER = ("first_pass", "retried", "flagged")
REQUIRED_COLUMNS = ("item", "unsupported", "notes")


class EmptyCount(ValueError):
    pass


def parse_count(value) -> int:
    """The auditor's count of unsupported statements: a whole number, 0 or more."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise EmptyCount("the unsupported cell is empty")
    if isinstance(value, bool):
        raise ValueError(f"unsupported value {value!r} is not a count")
    try:
        number = float(str(value).strip())
    except ValueError:
        raise ValueError(f"unsupported value {value!r} is not a number") from None
    if not math.isfinite(number) or number < 0 or number != int(number):
        raise ValueError(f"unsupported value {value!r} must be a whole number, 0 or more")
    return int(number)


def read_audit_sheet(path: Path) -> list[dict]:
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if "Audit" not in wb.sheetnames:
            raise ValueError("the workbook has no 'Audit' sheet")
        rows = wb["Audit"].iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            raise ValueError("the Audit sheet is empty")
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


def status_of(text: dict) -> str:
    """How the automatic checker treated a text: passed first time, passed after a retry, or
    still flagged after the retry."""
    if text.get("problems"):
        return "flagged"
    return "retried" if int(text.get("calls", 1)) > 1 else "first_pass"


@dataclass
class AuditJoin:
    records: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unaudited: list[str] = field(default_factory=list)
    missing_from_sheet: list[str] = field(default_factory=list)


def join_audit(rows: list[dict], texts: list[dict]) -> AuditJoin:
    by_item = {t["item"]: t for t in texts if not t.get("error") and not t.get("skipped")}
    result = AuditJoin()
    seen: set[str] = set()
    for row in rows:
        item = str(row.get("item") or "").strip()
        where = f"row {row.get('_row', '?')} ({item or 'no item'})"
        if item not in by_item:
            result.errors.append(f"{where}: not one of the evaluated texts")
            continue
        if item in seen:
            result.errors.append(f"{where}: duplicate item")
            continue
        seen.add(item)
        try:
            count = parse_count(row.get("unsupported"))
        except EmptyCount:
            result.unaudited.append(item)
            continue
        except ValueError as exc:
            result.errors.append(f"{where}: {exc}")
            continue
        text = by_item[item]
        result.records.append(
            {
                "item": item,
                "kind": item.split("-", 1)[1],
                "trap": text.get("trap", ""),
                "unsupported": count,
                "notes": str(row.get("notes") or "").strip(),
                "status": status_of(text),
                "calls": text.get("calls", 1),
                "words": text.get("words", 0),
                "text": text.get("text", ""),
            }
        )
    result.missing_from_sheet = sorted(set(by_item) - seen)
    return result


def _block(rows: list[dict]) -> dict:
    return {
        "texts": len(rows),
        "with_unsupported": sum(r["unsupported"] > 0 for r in rows),
        "unsupported_total": sum(r["unsupported"] for r in rows),
    }


def summarize_audit(records: list[dict]) -> dict[str, dict]:
    summary = {"all": _block(records)}
    for kind in ("note", "email"):
        summary[kind] = _block([r for r in records if r["kind"] == kind])
    for status in STATUS_ORDER:
        summary[f"checker_{status}"] = _block([r for r in records if r["status"] == status])
    summary["checker_passed"] = _block([r for r in records if r["status"] != "flagged"])
    return summary