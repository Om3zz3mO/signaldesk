import pytest
from openpyxl import Workbook

from signaldesk.agent_audit import (
    join_audit,
    parse_count,
    read_audit_sheet,
    status_of,
    summarize_audit,
)

TEXTS = [
    {"item": "C01-note", "trap": "rich", "text": "a", "problems": [], "calls": 1, "words": 1},
    {"item": "C01-email", "trap": "rich", "text": "b", "problems": [], "calls": 2, "words": 1},
    {"item": "C02-note", "trap": "one", "text": "c", "problems": ["x"], "calls": 2, "words": 1},
    {"item": "C02-email", "trap": "one", "text": "", "problems": [], "calls": 1, "error": "down"},
]


def row(item, count, notes=None, number=2):
    return {"item": item, "unsupported": count, "notes": notes, "_row": number}


def test_parse_count_accepts_whole_numbers():
    assert [parse_count(v) for v in (0, "2", 3.0, " 1 ")] == [0, 2, 3, 1]


@pytest.mark.parametrize("bad", [-1, 1.5, "x", "nan", float("inf"), True])
def test_parse_count_rejects_everything_else(bad):
    with pytest.raises(ValueError):
        parse_count(bad)


@pytest.mark.parametrize("empty", [None, "", "  "])
def test_parse_count_flags_empty_cells(empty):
    with pytest.raises(ValueError, match="empty"):
        parse_count(empty)


def test_status_of():
    assert status_of(TEXTS[0]) == "first_pass"
    assert status_of(TEXTS[1]) == "retried"
    assert status_of(TEXTS[2]) == "flagged"


def test_join_collects_records_and_ignores_errored_texts():
    rows = [row("C01-note", 0), row("C01-email", 2, "invented a benefit"), row("C02-note", 1)]
    joined = join_audit(rows, TEXTS)
    assert joined.errors == []
    assert joined.unaudited == []
    assert joined.missing_from_sheet == []
    assert [(r["item"], r["unsupported"], r["status"]) for r in joined.records] == [
        ("C01-note", 0, "first_pass"),
        ("C01-email", 2, "retried"),
        ("C02-note", 1, "flagged"),
    ]
    assert joined.records[1]["kind"] == "email"
    assert joined.records[1]["notes"] == "invented a benefit"


def test_join_reports_unknown_duplicate_invalid_and_empty_rows():
    rows = [
        row("ZZ-note", 0, number=2),
        row("C01-note", 0, number=3),
        row("C01-note", 1, number=4),
        row("C01-email", "x", number=5),
        row("C02-note", None, number=6),
    ]
    joined = join_audit(rows, TEXTS)
    assert len(joined.errors) == 3
    assert any("not one of the evaluated texts" in e for e in joined.errors)
    assert any("duplicate" in e for e in joined.errors)
    assert any("not a number" in e for e in joined.errors)
    assert joined.unaudited == ["C02-note"]
    assert [r["item"] for r in joined.records] == ["C01-note"]


def test_join_reports_rows_deleted_from_the_sheet():
    joined = join_audit([row("C01-note", 0)], TEXTS)
    assert joined.missing_from_sheet == ["C01-email", "C02-note"]


def test_summary_separates_what_the_checker_passed_from_what_it_flagged():
    rows = [row("C01-note", 0), row("C01-email", 2), row("C02-note", 1)]
    summary = summarize_audit(join_audit(rows, TEXTS).records)
    assert summary["all"] == {"texts": 3, "with_unsupported": 2, "unsupported_total": 3}
    assert summary["checker_first_pass"] == {
        "texts": 1, "with_unsupported": 0, "unsupported_total": 0,
    }
    assert summary["checker_retried"] == {
        "texts": 1, "with_unsupported": 1, "unsupported_total": 2,
    }
    assert summary["checker_flagged"] == {
        "texts": 1, "with_unsupported": 1, "unsupported_total": 1,
    }
    assert summary["checker_passed"] == {
        "texts": 2, "with_unsupported": 1, "unsupported_total": 2,
    }
    assert summary["note"]["texts"] == 2
    assert summary["email"]["texts"] == 1


def make_sheet(path, rows, title="Audit"):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(["item", "kind", "facts", "text", "unsupported", "notes"])
    for values in rows:
        ws.append(values)
    wb.save(path)


def test_read_audit_sheet_skips_blank_rows(tmp_path):
    path = tmp_path / "audit.xlsx"
    make_sheet(
        path,
        [
            ["C01-note", "note", "f", "t", 0, None],
            [None] * 6,
            ["C01-email", "email", "f", "t", 2, "x"],
        ],
    )
    rows = read_audit_sheet(path)
    assert [(r["item"], r["unsupported"], r["_row"]) for r in rows] == [
        ("C01-note", 0, 2),
        ("C01-email", 2, 4),
    ]


def test_read_audit_sheet_checks_the_structure(tmp_path):
    wrong_sheet = tmp_path / "a.xlsx"
    make_sheet(wrong_sheet, [], title="Other")
    with pytest.raises(ValueError, match="no 'Audit' sheet"):
        read_audit_sheet(wrong_sheet)
    no_column = tmp_path / "b.xlsx"
    wb = Workbook()
    wb.active.title = "Audit"
    wb.active.append(["item", "notes"])
    wb.save(no_column)
    with pytest.raises(ValueError, match="unsupported"):
        read_audit_sheet(no_column)