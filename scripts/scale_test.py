import argparse
import json
import logging
import os
import platform
import random
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, event, func, insert, select, text
from sqlalchemy.orm import Session

from signaldesk.alerts.dispatch import send_daily_alerts
from signaldesk.bench import build_posts, check_bench_url, fmt_duration, time_limited
from signaldesk.crm.base import OpportunityChange
from signaldesk.crm.fake import FakeCRM
from signaldesk.crm.poller import poll_opportunities
from signaldesk.crm.sync import sync_accounts
from signaldesk.db.models import Account, AccountAlias, Base, Rep, Signal
from signaldesk.pipeline import run_pipeline
from signaldesk.transform.geo import guess_country
from signaldesk.transform.normalize import account_key, normalize_name
from signaldesk.transform.score import score_all
from signaldesk.transform.signals import extract_signals, make_dedupe_key

DUPLICATE_SHARE = 0.2
CHUNK = 5000


class QueryCounter:
    """Counts SQL statements sent to the database, i.e. network round trips in production."""

    def __init__(self, engine):
        self.count = 0
        event.listen(engine, "before_cursor_execute", self._on_execute)

    def _on_execute(self, *args, **kwargs):
        self.count += 1


def reset_schema(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("create extension if not exists pg_trgm"))
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def top_up(session: Session, posts: list) -> int:
    """Plain bulk inserts for posts the timed ingest never reached (exact-name matching only)."""
    if not posts:
        return 0
    first_post = {}
    for post in posts:
        first_post.setdefault(account_key(post.company_name, None), post)
    known = set(session.scalars(select(Account.signaldesk_id)))
    rows = [
        {
            "signaldesk_id": key,
            "name": post.company_name,
            "name_norm": normalize_name(post.company_name),
            "country": guess_country(post.location),
        }
        for key, post in first_post.items()
        if key not in known
    ]
    for start in range(0, len(rows), CHUNK):
        session.execute(insert(Account), rows[start : start + CHUNK])
    session.commit()
    ids = dict(session.execute(select(Account.signaldesk_id, Account.id)).all())
    signals = []
    for post in posts:
        account_id = ids[account_key(post.company_name, None)]
        for found in extract_signals(post.title, post.description):
            signals.append(
                {
                    "account_id": account_id,
                    "type": found.type,
                    "source": post.source,
                    "strength": found.strength,
                    "evidence_text": found.evidence_text,
                    "evidence_url": post.url,
                    "detected_at": post.posted_at,
                    "dedupe_key": make_dedupe_key(post.source, post.external_id, found.type),
                }
            )
    for start in range(0, len(signals), CHUNK):
        session.execute(insert(Signal), signals[start : start + CHUNK])
    session.commit()
    return len(rows)


def run_size(engine, counter: QueryCounter, n: int, budget: float, seed: int):
    reset_schema(engine)
    posts = build_posts(n, seed=seed, duplicate_share=DUPLICATE_SHARE)
    stages: list[dict] = []

    def record(name: str, rows: int, seconds: float, queries: int, **extra) -> None:
        stages.append(
            {"stage": name, "rows": rows, "seconds": seconds, "queries": queries, **extra}
        )

    start = time.perf_counter()
    for post in posts:
        extract_signals(post.title, post.description)
    record("signals", n, time.perf_counter() - start, 0)

    with Session(engine) as session:
        counter.count = 0
        start = time.perf_counter()
        run = run_pipeline(session, time_limited(posts, budget), source="synthetic")
        seconds, queries = time.perf_counter() - start, counter.count
        processed = run.rows_in
        record("ingest", processed, seconds, queries, total=n, stopped=processed < n)

        topped_up = top_up(session, posts[processed:])
        accounts = session.scalar(select(func.count()).select_from(Account))
        aliases = session.scalar(select(func.count()).select_from(AccountAlias))
        info = {
            "accounts": accounts,
            "aliases": aliases,
            "ingest_processed": processed,
            "bulk_loaded_accounts": topped_up,
        }

        counter.count = 0
        start = time.perf_counter()
        score_all(session)
        record("score", accounts, time.perf_counter() - start, counter.count)

        crm = FakeCRM()
        counter.count = 0
        start = time.perf_counter()
        sync_run = sync_accounts(session, crm)
        seconds, queries = time.perf_counter() - start, counter.count
        record("sync", sync_run.rows_in, seconds, queries)

        session.add_all(
            [
                Rep(name="dach", telegram_chat_id="1", countries=["DE", "AT", "CH"],
                    languages=[], capacity=5),
                Rep(name="benelux", telegram_chat_id="2", countries=["NL", "BE", "FR", "LU"],
                    languages=[], capacity=5),
                Rep(name="global", telegram_chat_id="3", countries=[], languages=[], capacity=5),
            ]
        )
        session.commit()
        counter.count = 0
        start = time.perf_counter()
        alerts = send_daily_alerts(session, send=lambda message, chat_id=None: True)
        record(
            "alerts", accounts, time.perf_counter() - start, counter.count,
            eligible=alerts.considered, sent=alerts.sent,
        )

        now = datetime.now(UTC)
        crm_ids = sorted(rec["crm_id"] for rec in crm.accounts.values())
        wanted = min(len(crm_ids) // 10, 2000)
        picks = random.Random(seed).sample(crm_ids, wanted)
        crm.changes = [
            OpportunityChange(f"006{i:06d}", crm_id, "Qualification", now - timedelta(minutes=1))
            for i, crm_id in enumerate(picks)
        ]
        counter.count = 0
        start = time.perf_counter()
        poll_opportunities(session, crm, now=now)
        record("poll", wanted, time.perf_counter() - start, counter.count)
        late = build_posts(min(n, 1000), seed=seed + 1)
        for post in late:
            post.external_id = f"late-{post.external_id}"
        counter.count = 0
        start = time.perf_counter()
        late_run = run_pipeline(session, time_limited(late, budget), source="synthetic")
        record("ingest@full", late_run.rows_in, time.perf_counter() - start, counter.count)
    return info, stages


def print_table(n: int, info: dict, stages: list[dict], budget: float, rtt_ms: float) -> None:
    expected = round(n * (1 - DUPLICATE_SHARE))
    print(f"\n=== {n:,} posts ===")
    print(
        f"accounts {info['accounts']:,}, aliases {info['aliases']:,} "
        f"(about {expected:,} distinct companies expected)"
    )
    header = f"{'stage':<12}{'rows':>9}{'time':>9}{'rows/s':>10}{'queries':>10}{'per row':>9}"
    print(header + f"{'@' + format(rtt_ms, 'g') + 'ms':>10}")
    for s in stages:
        rows, seconds, queries = s["rows"], s["seconds"], s["queries"]
        rate = rows / seconds if seconds else 0.0
        per_row = queries / rows if rows else 0.0
        estimate = seconds + queries * rtt_ms / 1000
        print(
            f"{s['stage']:<12}{rows:>9,}{fmt_duration(seconds):>9}{rate:>10,.0f}"
            f"{queries:>10,}{per_row:>9.1f}{fmt_duration(estimate):>10}"
        )
        if s.get("stopped"):
            print(
                f"  ingest stopped at the {budget:g}s budget after {rows:,} of {s['total']:,} "
                "posts; the rest was bulk-loaded so later stages run at full size"
            )
        if s["stage"] == "alerts":
            print(f"  {s['eligible']:,} accounts scored 60 or more; {s['sent']} alerts sent")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("BENCH_DATABASE_URL"))
    parser.add_argument("--sizes", default="1000,10000")
    parser.add_argument("--label", default="before")
    parser.add_argument("--budget", type=float, default=120.0, help="seconds allowed for ingest")
    parser.add_argument("--rtt-ms", type=float, default=50.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()
    if not args.url:
        print("Set BENCH_DATABASE_URL (a LOCAL throwaway database) or pass --url.")
        return 1
    try:
        url = check_bench_url(args.url)
    except ValueError as exc:
        print(exc)
        return 1

    logging.disable(logging.CRITICAL)
    engine = create_engine(url, pool_pre_ping=True)
    counter = QueryCounter(engine)
    print(f"python {platform.python_version()}, {os.cpu_count()} CPUs, label '{args.label}'")
    results = {}
    for n in (int(s) for s in args.sizes.split(",")):
        info, stages = run_size(engine, counter, n, args.budget, args.seed)
        print_table(n, info, stages, args.budget, args.rtt_ms)
        results[str(n)] = {"info": info, "stages": stages}
    if not args.no_save:
        out = Path("docs") / f"scale_{args.label}.json"
        out.parent.mkdir(exist_ok=True)
        payload = {
            "label": args.label,
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "cpus": os.cpu_count(),
            "ingest_budget_s": args.budget,
            "rtt_ms": args.rtt_ms,
            "results": results,
        }
        out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())