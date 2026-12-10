from signaldesk.hygiene import is_risky_path, overlap, redact, scan_line, shingles


def found(line: str) -> list[str]:
    return [rule.name for rule, _ in scan_line(line)]


def test_a_telegram_token_is_found_and_never_printed_in_full():
    token = "123456789" + ":" + "A" * 35
    hits = scan_line(f"TELEGRAM_BOT_TOKEN={token}")
    assert [rule.name for rule, _ in hits] == ["Telegram bot token"]
    assert token not in hits[0][1]
    assert hits[0][1].startswith("1234")


def test_a_database_url_with_a_long_password_is_high_severity():
    line = "url = 'postgresql://neondb_owner:" + "x" * 20 + "@host.example/db'"
    hits = scan_line(line)
    assert [(rule.name, rule.severity) for rule, _ in hits] == [
        ("database URL with a real-looking password", "high")
    ]


def test_short_fixture_passwords_and_local_urls_are_ignored():
    assert found("postgresql://u:p@ep-x.aws.neon.tech/signaldesk_test") == []
    assert found("postgresql://postgres:bench@localhost:5433/signaldesk_bench") == []


def test_api_keys_are_found():
    assert found("key = " + "gsk_" + "a" * 24) == ["Groq API key"]
    assert found("key = " + "sk-ant-" + "b" * 24) == ["Anthropic API key"]
    assert found("AKIA" + "A" * 16) == ["AWS access key"]


def test_review_rules_are_marked_review():
    for line in ("0" * 64, "someone" + "@gmail.com", "ep-misty-glitter-abc12345.c-5.neon.tech"):
        assert scan_line(line), line
        assert all(rule.severity == "review" for rule, _ in scan_line(line))


def test_ordinary_code_is_clean():
    for line in (
        'url = os.environ["DATABASE_URL"]',
        "def hash_key(a, b): return sha256(a + b).hexdigest()[:16]",
        "TELEGRAM_BOT_TOKEN=",
    ):
        assert found(line) == []


def test_redact_shows_a_prefix_and_the_length_only():
    assert redact("abcdefghij") == "abcd... (10 chars)"


def test_risky_paths():
    assert is_risky_path("data/gold_pool.jsonl")
    assert is_risky_path(".env")
    assert is_risky_path("kaggle.json")
    assert is_risky_path("notes/predictions_qwen7b_v1.csv")
    assert is_risky_path("gold_labeling.xlsx")
    for fine in (".env.example", "gold/labels.csv", "notebooks/a.ipynb", "docs/agent_eval_v3.json"):
        assert is_risky_path(fine) is None, fine


def test_overlap_finds_copied_runs_of_words_ignoring_case_and_punctuation():
    corpus = shingles("We are hiring a senior security engineer to own our ISO 27001 programme")
    assert overlap("Note: we are hiring a senior security engineer to own", corpus)
    assert overlap("WE ARE HIRING, A SENIOR security engineer to own!!!", corpus)
    assert not overlap("hiring a senior engineer", corpus)
    assert not overlap("a completely different sentence about something else here today", corpus)