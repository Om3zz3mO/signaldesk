import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from signaldesk.alerts.telegram import send_telegram
from signaldesk.crm.sync import latest_scores
from signaldesk.db.models import Account, AlertSent, OutreachEvent, Rep, Score, Signal
from signaldesk.routing.router import is_available, pick_rep
from signaldesk.transform.score import top_reasons

log = logging.getLogger(__name__)

MIN_SCORE = 60
RISE = 10  # an account is alerted again only when its score is this much higher than last time


@dataclass
class AlertSummary:
    considered: int = 0
    sent: int = 0
    simulated: int = 0
    failed: int = 0
    no_rep: int = 0
    already_alerted: int = 0
    preview: list[str] = field(default_factory=list)


def build_text(account: Account, score: Score, rep: Rep, url: str | None) -> str:
    why = top_reasons(score.reasons) or "compliance signals in recent job posts"
    text = f"Call {account.name} today: {why}. Score {score.score}."
    if url:
        text += f"\nJob post: {url}"
    if not rep.telegram_chat_id:
        text = f"[for {rep.name}] {text}"
    return text


def _can_take(rep: Rep, load: dict, today: date) -> bool:
    return is_available(rep, today) and load.get(rep.id, 0) < rep.capacity


def _choose_rep(account: Account, reps: list[Rep], by_id: dict, load: dict, today: date):
    sticky = by_id.get(account.assigned_rep_id) if account.assigned_rep_id else None
    if sticky and _can_take(sticky, load, today):
        return sticky
    return pick_rep(account.country, reps, load, today)


def _is_repeat(session: Session, account_id: int, score_now: int, today: date, rise: int) -> bool:
    """True when the account was alerted before and nothing has changed enough to alert again."""
    last = session.scalar(
        select(func.max(AlertSent.alert_date)).where(AlertSent.account_id == account_id)
    )
    if last is None:
        return False
    if last >= today:
        return True
    payload = session.scalar(
        select(OutreachEvent.payload)
        .where(OutreachEvent.account_id == account_id, OutreachEvent.type == "alert")
        .order_by(OutreachEvent.id.desc())
        .limit(1)
    )
    previous = payload.get("score") if payload else None
    if not isinstance(previous, int):
        return True  # cannot compare, so do not risk a duplicate
    return score_now < previous + rise


def send_daily_alerts(
    session: Session,
    send: Callable[..., bool] = send_telegram,
    today: date | None = None,
    min_score: int = MIN_SCORE,
    rise: int = RISE,
    dry_run: bool = False,
) -> AlertSummary:
    today = today or datetime.now(UTC).date()
    summary = AlertSummary()
    reps = list(session.scalars(select(Rep).order_by(Rep.id)))
    if not reps:
        log.warning("no reps configured; no alerts sent")
        return summary
    by_id = {r.id: r for r in reps}
    load = dict(
        session.execute(
            select(AlertSent.rep_id, func.count())
            .where(AlertSent.alert_date == today)
            .group_by(AlertSent.rep_id)
        ).all()
    )

    ranked = sorted(latest_scores(session), key=lambda pair: (-pair[1].score, pair[0].id))
    # Counted before the first commit, which expires every loaded object.
    eligible = sum(1 for _, s in ranked if s.score >= min_score)
    for account, score in ranked:
        if score.score < min_score:
            break  # sorted high to low, so nothing below here qualifies
        if not any(_can_take(r, load, today) for r in reps):
            # Every rep is full or away: count the rest, skip the work.
            summary.no_rep += eligible - summary.considered
            summary.considered = eligible
            break
        summary.considered += 1
        points, account_id = score.score, account.id
        if _is_repeat(session, account_id, points, today, rise):
            summary.already_alerted += 1
            continue
        rep = _choose_rep(account, reps, by_id, load, today)
        if rep is None:
            summary.no_rep += 1
            log.warning("no available rep for %s (country=%s)", account.name, account.country)
            continue

        url = session.scalar(
            select(Signal.evidence_url)
            .where(Signal.account_id == account_id, Signal.evidence_url.is_not(None))
            .order_by(Signal.detected_at.desc(), Signal.id.desc())
            .limit(1)
        )
        text = build_text(account, score, rep, url)
        simulated = not rep.telegram_chat_id
        if dry_run:
            summary.preview.append(text)
            load[rep.id] = load.get(rep.id, 0) + 1
            continue

        # Record first, then send: a crash can never cause a double alert.
        row = AlertSent(account_id=account_id, rep_id=rep.id, alert_date=today)
        session.add(row)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            continue
        if not simulated and not send(text, chat_id=rep.telegram_chat_id):
            session.delete(row)  # not delivered: forget it so the next run retries
            session.commit()
            summary.failed += 1
            continue
        account.assigned_rep_id = rep.id
        session.add(
            OutreachEvent(
                account_id=account_id,
                type="alert",
                payload={"rep": rep.name, "score": points, "text": text, "simulated": simulated},
            )
        )
        session.commit()
        load[rep.id] = load.get(rep.id, 0) + 1
        if simulated:
            summary.simulated += 1
        else:
            summary.sent += 1

    log.info(
        "alerts: sent=%s simulated=%s failed=%s no_rep=%s already_alerted=%s",
        summary.sent, summary.simulated, summary.failed, summary.no_rep, summary.already_alerted,
    )
    return summary