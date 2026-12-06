from signaldesk.gold import (
    read_key,
    read_pool,
    select_sample,
    weights_from_sampling,
    write_key,
    write_pool,
)


def make(n_flagged, n_unflagged):
    flagged = [{"id": f"f{i}", "flagged": True} for i in range(n_flagged)]
    unflagged = [{"id": f"u{i}", "flagged": False} for i in range(n_unflagged)]
    return flagged + unflagged


def test_sample_keeps_all_flagged_and_fills_with_unflagged():
    sample, stats = select_sample(make(10, 100), target=30)
    assert len(sample) == 30
    assert stats["sampled_flagged"] == 10
    assert stats["sampled_unflagged"] == 20
    assert stats["flagged_total"] == 10
    assert stats["unflagged_total"] == 100
    assert stats["total_posts"] == 110
    assert sum(r["stratum"] == "flagged" for r in sample) == 10


def test_flagged_cap_limits_the_flagged_group():
    sample, stats = select_sample(make(6, 20), target=10, flagged_cap=4)
    assert (stats["sampled_flagged"], stats["sampled_unflagged"]) == (4, 6)
    assert stats["flagged_total"] == 6
    assert len(sample) == 10


def test_small_pool_returns_what_exists():
    sample, _ = select_sample(make(3, 2), target=10)
    assert len(sample) == 5


def test_sampling_is_reproducible_and_shuffled():
    first, _ = select_sample(make(10, 100), target=30, seed=7)
    again, _ = select_sample(make(10, 100), target=30, seed=7)
    assert [r["id"] for r in first] == [r["id"] for r in again]
    kinds = [r["stratum"] for r in first]
    assert kinds != sorted(kinds)  # flagged posts are not all listed first


def test_weights_scale_each_stratum_to_its_population():
    stats = {
        "flagged_total": 10, "sampled_flagged": 10,
        "unflagged_total": 100, "sampled_unflagged": 20,
    }
    assert weights_from_sampling(stats) == {"flagged": 1.0, "unflagged": 5.0}


def test_weights_with_an_empty_stratum():
    stats = {
        "flagged_total": 5, "sampled_flagged": 0,
        "unflagged_total": 9, "sampled_unflagged": 3,
    }
    assert weights_from_sampling(stats) == {"flagged": 0.0, "unflagged": 3.0}


def test_pool_roundtrip_keeps_unicode(tmp_path):
    path = tmp_path / "data" / "pool.jsonl"
    records = [{"id": "a:1", "company": "Müller AG", "description": "Informationssicherheit"}]
    write_pool(path, records)
    assert read_pool(path) == records


def test_key_roundtrip(tmp_path):
    path = tmp_path / "gold" / "gold_key.csv"
    write_key(
        path,
        [
            {"id": "b:2", "flagged": False, "stratum": "unflagged", "signals": []},
            {"id": "a:1", "flagged": True, "stratum": "flagged", "signals": ["iso27001", "tisax"]},
        ],
    )
    key = read_key(path)
    assert key["a:1"] == {
        "job_id": "a:1",
        "rule_flagged": 1,
        "stratum": "flagged",
        "signal_types": "iso27001;tisax",
    }
    assert key["b:2"]["rule_flagged"] == 0
    assert key["b:2"]["signal_types"] == ""