import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime

from signaldesk.ingest.base import BaseIngester, JobPost


def _clean(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


class ArbeitnowIngester(BaseIngester):
    source = "arbeitnow"
    url = "https://www.arbeitnow.com/api/job-board-api"

    def fetch(self, max_pages: int = 3) -> Iterator[JobPost]:
        for page in range(1, max_pages + 1):
            payload = self.get_json(self.url, params={"page": page})
            items = payload.get("data", [])
            if not items:
                break
            for item in items:
                post = self.parse(item)
                if post:
                    yield post

    @staticmethod
    def parse(item: dict) -> JobPost | None:
        slug, company = item.get("slug"), item.get("company_name")
        if not slug or not company:
            return None
        created = item.get("created_at")
        posted_at = (
            datetime.fromtimestamp(created, tz=UTC) if isinstance(created, int | float) else None
        )
        return JobPost(
            source="arbeitnow",
            external_id=slug,
            company_name=company.strip(),
            title=_clean(item.get("title", "")),
            description=_clean(item.get("description", "")),
            url=item.get("url"),
            location=item.get("location"),
            posted_at=posted_at,
        )