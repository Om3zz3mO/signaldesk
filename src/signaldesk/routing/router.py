from datetime import date


def is_available(rep, today: date) -> bool:
    """A rep is out of office through the day their ooo_until date falls on."""
    return rep.ooo_until is None or rep.ooo_until < today


def pick_rep(country: str | None, reps, load: dict[int, int], today: date):
    """Choose a rep for an account, or None.

    Country-matching reps come first, then 'global' reps (no countries listed).
    Reps who are out of office or at their daily cap are skipped.
    """
    open_reps = [r for r in reps if is_available(r, today) and load.get(r.id, 0) < r.capacity]

    def least_loaded(candidates):
        return min(candidates, key=lambda r: (load.get(r.id, 0), r.id)) if candidates else None

    if country:
        match = least_loaded([r for r in open_reps if country in (r.countries or [])])
        if match:
            return match
    return least_loaded([r for r in open_reps if not r.countries])