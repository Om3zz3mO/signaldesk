from signaldesk.recheck import compare_labels, select_recheck


def make_labels(spec):
    rows, i = [], 0
    for label, n in spec.items():
        for _ in range(n):
            rows.append({"job_id": f"{label}{i}", "label": label})
            i += 1
    return rows


def kind(job_id: str) -> str:
    return job_id.rstrip("0123456789")


def row(label, standard=""):
    return {"label": label, "standard": standard}


def test_select_respects_quotas_and_small_groups():
    rows = make_labels({"strong": 13, "maybe": 29, "none": 349, "vendor": 1})
    quotas = {"strong": 10, "maybe": 12, "none": 6, "vendor": 2}
    picked = select_recheck(rows, quotas=quotas, seed=1)
    kinds = [kind(j) for j in picked]
    assert {k: kinds.count(k) for k in set(kinds)} == {
        "strong": 10, "maybe": 12, "none": 6, "vendor": 1,
    }


def test_select_is_reproducible_and_shuffled():
    rows = make_labels({"strong": 13, "maybe": 29, "none": 349, "vendor": 9})
    first = select_recheck(rows, seed=5)
    assert first == select_recheck(rows, seed=5)
    kinds = [kind(j) for j in first]
    assert kinds != sorted(kinds)


def test_compare_counts_agreement_and_standards():
    original = {
        "a": row("strong", "ISO 27001"),
        "b": row("maybe"),
        "c": row("maybe"),
        "d": row("none"),
    }
    second = {
        "a": row("strong", "ISO 27001; NIS2"),
        "b": row("strong"),
        "c": row("maybe"),
        "d": row("none"),
    }
    result = compare_labels(original, second)
    assert result["n"] == 4
    assert result["exact"] == 3
    assert result["strict_same"] == 3
    assert result["inclusive_same"] == 4
    assert result["confusion"] == {
        "strong": {"strong": 1},
        "maybe": {"strong": 1, "maybe": 1},
        "none": {"none": 1},
    }
    assert (result["standards_compared"], result["standards_same"]) == (3, 2)


def test_compare_ignores_posts_missing_from_either_side():
    result = compare_labels({"a": row("none"), "x": row("none")}, {"a": row("none")})
    assert result["n"] == 1