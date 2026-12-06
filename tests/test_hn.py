import httpx
import pytest
import respx

from signaldesk.ingest.hn import SEARCH_URL, HNIngester, clean_hn_html, extract_company

RAW = (
    "Acme Corp (YC W21) | Security Engineer | Remote<p>We use ISO&#x2F;IEC 27001 &amp; SOC 2."
    '<p>Apply: <a href="https://acme.test/jobs" rel="nofollow">https:&#x2F;&#x2F;acme.test'
    "&#x2F;jobs</a> &lt;3"
)


def thread(object_id, title, ts):
    return {"objectID": object_id, "title": title, "created_at_i": ts}


def comment(object_id, parent, text):
    return {
        "objectID": object_id,
        "parent_id": parent,
        "comment_text": text,
        "created_at_i": 2100,
    }


def page(hits, number, total):
    return httpx.Response(200, json={"hits": hits, "page": number, "nbPages": total})


def test_clean_hn_html_unescapes_after_stripping_tags():
    assert clean_hn_html(RAW).split("\n") == [
        "Acme Corp (YC W21) | Security Engineer | Remote",
        "We use ISO/IEC 27001 & SOC 2.",
        "Apply: https://acme.test/jobs <3",
    ]
    assert clean_hn_html(None) == ""


@pytest.mark.parametrize(
    ("first_line", "expected"),
    [
        ("Acme Corp (YC W21) | Security Engineer | Remote", "Acme Corp"),
        ("Akademeia Technologies | Senior Full-Stack Engineer", "Akademeia Technologies"),
        ("Freelance Senior Software Engineers - AI Evaluation (Remote)", None),
        ("We are hiring engineers", None),
        ("| Remote", None),
        ("A very long first segment " * 5 + "| Role", None),
    ],
)
def test_extract_company(first_line, expected):
    assert extract_company(first_line) == expected


def test_parse_builds_a_post():
    post = HNIngester.parse({"objectID": "123", "comment_text": RAW, "created_at_i": 1764547200})
    assert post is not None
    assert (post.source, post.external_id, post.company_name) == ("hn", "123", "Acme Corp")
    assert post.title == "Acme Corp (YC W21) | Security Engineer | Remote"
    assert post.url == "https://news.ycombinator.com/item?id=123"
    assert "ISO/IEC 27001" in post.description
    assert post.posted_at is not None


def test_parse_skips_deleted_comments_and_respects_require_company():
    assert HNIngester.parse({"objectID": "5", "comment_text": None}) is None
    plain = {"objectID": "6", "comment_text": "Freelance engineers wanted<p>Remote"}
    assert HNIngester.parse(plain) is None
    kept = HNIngester.parse(plain, require_company=False)
    assert kept is not None
    assert kept.company_name == ""


@respx.mock
def test_fetch_reads_the_newest_thread_across_pages_and_skips_replies():
    threads = page(
        [
            thread("300", "Ask HN: Who is hiring? (November 2026)", 1000),
            thread("400", "Ask HN: Who is hiring? (December 2026)", 2000),
            thread("450", "Ask HN: Who wants to be hired? (December 2026)", 2001),
        ],
        0,
        1,
    )
    first = page(
        [comment("1", 400, "Acme | Dev | Remote"), comment("2", 1, "a reply, not a job post")],
        0,
        2,
    )
    second = page(
        [
            comment("3", 400, "Beta GmbH | Dev | Berlin"),
            {"objectID": "4", "parent_id": 400, "comment_text": None},
        ],
        1,
        2,
    )
    route = respx.get(SEARCH_URL).mock(side_effect=[threads, first, second])
    posts = list(HNIngester(sleep=lambda s: None, min_interval=0).fetch(months=1))
    assert [p.external_id for p in posts] == ["1", "3"]
    assert [p.company_name for p in posts] == ["Acme", "Beta GmbH"]
    assert route.call_count == 3
    assert route.calls[1].request.url.params["tags"] == "comment,story_400"
    assert route.calls[2].request.url.params["page"] == "1"