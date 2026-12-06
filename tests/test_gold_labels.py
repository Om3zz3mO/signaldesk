import pytest
from openpyxl import load_workbook

from signaldesk.gold_labels import (
    check_row,
    import_labels,
    parse_standards,
    read_labels_csv,
    read_sheet,
    summarize,
    write_labels,
)
from signaldesk.gold_workbook import COLUMNS, TRUNCATION_NOTE, build_workbook

KEY = {
    "a:1": {"job_id": "a:1", "rule_flagged": 1, "stratum": "flagged", "signal_types": "tisax"},
    "a:2": {"job_id": "a:2", "rule_flagged": 0, "stratum": "unflagged", "signal_types": ""},
    "a:3": {"job_id": "a:3", "rule_flagged": 0, "stratum": "unflagged", "signal_types": ""},
}


def row(job_id="a:1", **kwargs):
    base = {"job_id": job_id, "label": None, "standard": None, "language": "de", "notes": None}
    base.update(kwargs)
    return base


def test_parse_standards_normalises_and_orders():
    assert parse_standards("ISO 27001; NIS2") == ["ISO 27001", "NIS2"]
    assert parse_standards("iso27001, nis-2 ; TISAX") == ["ISO 27001", "TISAX", "NIS2"]
    assert parse_standards("SOC2; soc 2") == ["SOC 2"]
    assert parse_standards("") == []
    assert parse_standards(None) == []


def test_parse_standards_rejects_unknown_values():
    with pytest.raises(ValueError, match="iso 9001"):
        parse_standards("ISO 27001; ISO 9001")


def test_unlabelled_row_is_not_an_error():
    assert check_row(row()) == (None, [])


def test_strong_row_is_cleaned():
    clean, errors = check_row(row(label="Strong", standard="iso27001; NIS2", notes=" hi "))
    assert errors == []
    assert clean == {
        "job_id": "a:1",
        "label": "strong",
        "standard": "ISO 27001; NIS2",
        "language": "de",
        "notes": "hi",
        "strict": 1,
        "inclusive": 1,
    }


def test_maybe_counts_only_under_the_inclusive_definition():
    clean, _ = check_row(row(label="maybe"))
    assert (clean["strict"], clean["inclusive"]) == (0, 1)


@pytest.mark.parametrize("label", ["none", "vendor"])
def test_none_and_vendor_are_negative_under_both_definitions(label):
    clean, errors = check_row(row(label=label))
    assert errors == []
    assert (clean["strict"], clean["inclusive"]) == (0, 0)


@pytest.mark.parametrize(
    "bad",
    [
        row(label="none", standard="TISAX"),
        row(label="vendor", standard="SOC 2"),
        row(label="yes"),
        row(label="strong", language="xx"),
        row(label="strong", standard="ISO 9001"),
        row(standard="TISAX"),
    ],
)
def test_invalid_rows_are_reported(bad):
    clean, errors = check_row(bad)
    assert clean is None
    assert errors


def test_import_collects_labels_and_counts_unlabelled():
    rows = [row("a:1", label="strong", standard="tisax"), row("a:2", label="none"), row("a:3")]
    result = import_labels(rows, KEY)
    assert result.errors == []
    assert result.warnings == []
    assert (result.total, result.unlabeled) == (3, 1)
    assert [r["job_id"] for r in result.labels] == ["a:1", "a:2"]
    assert result.labels[0]["standard"] == "TISAX"


def test_import_flags_unknown_duplicate_and_invalid_rows():
    rows = [
        row("zzz", label="none"),
        row("a:1", label="strong"),
        row("a:1", label="none"),
        row("a:2", label="yes"),
    ]
    result = import_labels(rows, KEY)
    assert len(result.errors) == 3
    assert any("not in the sampling key" in e for e in result.errors)
    assert any("duplicate" in e for e in result.errors)
    assert any("label 'yes'" in e for e in result.errors)


def test_import_warns_when_rows_were_deleted():
    result = import_labels([row("a:1", label="none")], KEY)
    assert result.errors == []
    assert "2 job_id" in result.warnings[0]


def test_summarize_counts_both_definitions():
    labels = [
        {"job_id": "a:1", "label": "strong", "strict": 1, "inclusive": 1},
        {"job_id": "a:2", "label": "maybe", "strict": 0, "inclusive": 1},
        {"job_id": "a:3", "label": "vendor", "strict": 0, "inclusive": 0},
    ]
    s = summarize(labels, KEY)
    assert s["by_label"] == {"strong": 1, "maybe": 1, "none": 0, "vendor": 1}
    assert s["by_stratum"] == {"flagged": 1, "unflagged": 2}
    assert (s["strict_positives"], s["inclusive_positives"]) == (1, 2)
    assert (s["unflagged_strict_positives"], s["unflagged_inclusive_positives"]) == (0, 1)


def test_labels_csv_roundtrip_and_overwrite(tmp_path):
    path = tmp_path / "gold" / "labels.csv"
    assert read_labels_csv(path) == []
    clean, _ = check_row(row(label="strong", standard="tisax"))
    write_labels(path, [clean])
    assert read_labels_csv(path) == [
        {
            "job_id": "a:1",
            "label": "strong",
            "standard": "TISAX",
            "language": "de",
            "notes": "",
            "strict": "1",
            "inclusive": "1",
        }
    ]
    write_labels(path, [])
    assert read_labels_csv(path) == []


def test_workbook_roundtrip(tmp_path):
    records = [
        {
            "id": "a:1", "company": "Acme GmbH", "title": "=SUM(1)", "location": "Berlin",
            "url": "https://x.test/1", "language": "de", "description": "ISO 27001 Aufbau",
        },
        {
            "id": "a:2", "company": "Bob", "title": "Dev", "location": None,
            "url": None, "language": "en", "description": "x" * 40000,
        },
    ]
    path = tmp_path / "w.xlsx"
    build_workbook(records, path)

    wb = load_workbook(path)
    assert wb.sheetnames == ["Labeling", "Guide"]
    ws = wb["Labeling"]
    assert [c.value for c in ws[1]] == COLUMNS
    assert ws["C2"].value == "=SUM(1)"
    assert ws["C2"].data_type == "s"  # stored as text, not a formula
    assert ws["G3"].value.endswith(TRUNCATION_NOTE)
    assert len(ws["G3"].value) < 31000
    formulas = [v.formula1 for v in ws.data_validations.dataValidation]
    assert '"strong,maybe,none,vendor"' in formulas

    ws["H2"] = "strong"
    ws["I2"] = "iso27001"
    ws["H3"] = "none"
    wb.save(path)

    result = import_labels(read_sheet(path), {k: KEY[k] for k in ("a:1", "a:2")})
    assert result.errors == []
    assert result.unlabeled == 0
    assert [(r["job_id"], r["label"], r["standard"]) for r in result.labels] == [
        ("a:1", "strong", "ISO 27001"),
        ("a:2", "none", ""),
    ]
    assert [r["language"] for r in result.labels] == ["de", "en"]