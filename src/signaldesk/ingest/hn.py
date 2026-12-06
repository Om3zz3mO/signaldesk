import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime

from signaldesk.ingest.base import BaseIngester, JobPost

SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
HIRING_TITLE = re.compile(r"who is hiring", re.IGNORECASE)
MAX_COMPANY_LEN = 60
PAGE_SIZE = 100


def clean_hn_html(raw: str | None) -> str:
    """HN comments are HTML: <p> separates paragraphs and entities like &#x2F; are used."""
    text = re.sub(r"<p>|<br\s*/?>", "\n", raw or "", flags=re.IGNORECASE)
    # Strip tags BEFORE unescaping: a literal '<' in the text arrives as &lt;.
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def extract_company(first_line: str) -> str | None:
    """HN job posts usually start 'Company | Role | Location'. Returns None when unsure."""
    parts = [p.strip() for p in first_line.split("|")]
    if len(parts) < 2:
        return None
    name = re.sub(r"\s*\([^)]*\)", "", parts[0]).strip()
    if not name or len(name) > MAX_COMPANY_LEN:
        return None
    return name


class HNIngester(BaseIngester):
    source = "hn"

    def __init__(self, *args, require_company: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        self.require_company = require_company

    def threads(self, months: int) -> list[dict]:
        payload = self.get_json(
            SEARCH_URL,
            params={
                "query": "Ask HN: Who is hiring",
                "tags": "story,author_whoishiring",
                "hitsPerPage": 100,
            },
        )
        hits = [h for h in payload.get("hits", []) if HIRING_TITLE.search(h.get("title", ""))]
        hits.sort(key=lambda h: h.get("created_at_i", 0), reverse=True)
        return hits[:months]

    def comments(self, story_id: str) -> Iterator[dict]:
        page = 0
        while True:
            payload = self.get_json(
                SEARCH_URL,
                params={
                    "tags": f"comment,story_{story_id}",
                    "hitsPerPage": PAGE_SIZE,
                    "page": page,
                },
            )
            yield from payload.get("hits", [])
            page += 1
            if page >= payload.get("nbPages", 0):
                return

    @staticmethod
    def parse(item: dict, require_company: bool = True) -> JobPost | None:
        object_id = item.get("objectID")
        text = clean_hn_html(item.get("comment_text"))
        if not object_id or not text:  # deleted or dead comments have no text
            return None
        first_line = text.split("\n", 1)[0].strip()
        company = extract_company(first_line)
        if company is None and require_company:
            return None
        created = item.get("created_at_i")
        return JobPost(
            source="hn",
            external_id=str(object_id),
            company_name=company or "",
            title=first_line[:200],
            description=text,
            url=f"https://news.ycombinator.com/item?id={object_id}",
            posted_at=datetime.fromtimestamp(created, tz=UTC)
            if isinstance(created, int | float)
            else None,
        )

    def fetch(self, months: int = 3) -> Iterator[JobPost]:
        for thread in self.threads(months):
            story_id = str(thread["objectID"])
            for hit in self.comments(story_id):
                if str(hit.get("parent_id")) != story_id:
                    continue  # a reply to someone, not a job post
                post = self.parse(hit, self.require_company)
                if post:
                    yield post