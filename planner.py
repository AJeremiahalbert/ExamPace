from datetime import date, timedelta

DAILY_CAP_MINUTES = 120   # rule 4: no course gets more than 2 hours on a normal day
SLOT = 15                 # rule 5: sessions are multiples of 15 minutes
MIN_SESSION = 30          # rule 5: sessions shorter than this are dropped
CATCH_UP_FULL = 240       # missed minutes at which a course's weight is doubled (max boost)


def to_date(value):
    """Accept a date or a 'YYYY-MM-DD' string and return a date."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def score(course):
    """Base priority: units x difficulty x (6 - confidence).

    Multiplying means a course must be heavy AND hard AND weak to dominate;
    6 - confidence turns confidence 1..5 into need 5..1 so it never hits zero.
    """
    return course["units"] * course["difficulty"] * (6 - course["confidence"])


def catch_up(course):
    """Catch-up factor for missed study: 1 + missed/240, at most 2.

    Without this, the planner has no memory: rebalancing after a missed
    session would rebuild exactly the same future. Each missed minute nudges
    that course's weight up, so the lost time is won back over the coming days.
    """
    missed = min(course.get("missed", 0) or 0, CATCH_UP_FULL)
    return 1 + missed / CATCH_UP_FULL


def weight(course, day):
    """Urgency-adjusted weight on a given day: score x (1 + 1/d) x catch-up."""
    days_left = (to_date(course["exam_date"]) - day).days
    return score(course) * (1 + 1 / days_left) * catch_up(course)


def _share_with_cap(budget, weights):
    """Split `budget` minutes by weight, capping each course at 120 minutes.

    Excess from capped courses is shared among the rest in proportion to
    weight (water-filling). If every course is capped, the leftover is free time.
    Returns {course_id: float minutes}.
    """
    alloc = {}
    pool = dict(weights)
    remaining = budget
    while pool and remaining > 0:
        total = sum(pool.values())
        shares = {cid: remaining * w / total for cid, w in pool.items()}
        capped = [cid for cid, m in shares.items() if m > DAILY_CAP_MINUTES]
        if not capped:
            alloc.update(shares)
            break
        for cid in capped:
            alloc[cid] = DAILY_CAP_MINUTES
            remaining -= DAILY_CAP_MINUTES
            del pool[cid]
    return alloc


def _round_and_fit(alloc, budget):
    """Round each share to the nearest 15 minutes, never exceeding the budget."""
    rounded = {cid: int(round(m / SLOT)) * SLOT for cid, m in alloc.items()}
    # Rounding several shares up can overshoot the day; trim the largest.
    while sum(rounded.values()) > budget:
        biggest = max(rounded, key=lambda cid: rounded[cid])
        rounded[biggest] -= SLOT
    return rounded


def _drop_short(rounded, weights, cap):
    """Rule 5: drop sessions under 30 min; give their time to the highest-weight course(s)."""
    kept = {cid: m for cid, m in rounded.items() if m >= MIN_SESSION}
    freed = sum(m for cid, m in rounded.items() if m < MIN_SESSION)

    if not kept:
        # Nothing long enough survived: give all the time to the top course.
        if freed >= MIN_SESSION:
            top = max(weights, key=lambda cid: weights[cid])
            kept[top] = min(freed, cap) if cap else freed
        return kept

    for cid in sorted(kept, key=lambda c: weights[c], reverse=True):
        if freed <= 0:
            break
        room = (cap - kept[cid]) if cap else freed
        give = min(room, freed)
        kept[cid] += give
        freed -= give
    return kept


def plan_day(courses, day, daily_minutes):
    """Return {course_id: minutes} for one day."""
    # Rule 1 and 6: only courses whose exam is strictly after this day.
    active = [c for c in courses if to_date(c["exam_date"]) > day]
    if not active or daily_minutes < MIN_SESSION:
        return {}

    tomorrow = day + timedelta(days=1)
    eve = [c for c in active if to_date(c["exam_date"]) == tomorrow]

    if eve:
        # Rule 2: exam-eve rule. Whole day (no cap), split equally if several.
        weights = {c["id"]: weight(c, day) for c in eve}
        alloc = {c["id"]: daily_minutes / len(eve) for c in eve}
        cap = None
    else:
        # Rule 3 and 4: share by weight, cap each course at 2 hours.
        weights = {c["id"]: weight(c, day) for c in active}
        alloc = _share_with_cap(daily_minutes, weights)
        cap = DAILY_CAP_MINUTES

    rounded = _round_and_fit(alloc, daily_minutes)
    return _drop_short(rounded, weights, cap)


def generate_plan(courses, daily_hours, start, minutes_used_today=0):
    """Build sessions from `start` up to the day before each exam.

    courses: list of dicts with id, units, difficulty, confidence, exam_date,
        and optionally missed (minutes of missed sessions so far).
    daily_hours: hours available per day.
    start: first day to plan (normally today).
    minutes_used_today: minutes already done/missed on `start`, taken off that
        day's budget so rebalancing mid-day doesn't double-book the day.

    Returns a list of {"date": "YYYY-MM-DD", "course_id": id, "minutes": int}.
    """
    start = to_date(start)
    # Budget rounded down to whole 15-minute slots.
    daily_minutes = int(daily_hours * 60) // SLOT * SLOT

    # Exam today or in the past: ignored.
    upcoming = [c for c in courses if to_date(c["exam_date"]) > start]
    if not upcoming:
        return []

    last_exam = max(to_date(c["exam_date"]) for c in upcoming)
    sessions = []
    day = start
    while day < last_exam:
        budget = daily_minutes
        if day == start:
            budget = max(0, budget - minutes_used_today) // SLOT * SLOT
        for cid, minutes in plan_day(upcoming, day, budget).items():
            if minutes > 0:
                sessions.append({"date": day.isoformat(), "course_id": cid, "minutes": minutes})
        day += timedelta(days=1)

    sessions.sort(key=lambda s: (s["date"], -s["minutes"]))
    return sessions

# Planner checks (PRD testing plan). Run: python planner.py
def _run_checks():
    today = date(2027, 1, 4)

    def d(n):
        return (today + timedelta(days=n)).isoformat()

    courses = [
        {"id": 1, "code": "CSC 225", "units": 3, "difficulty": 4, "confidence": 2, "exam_date": d(10)},
        {"id": 2, "code": "MTH 201", "units": 3, "difficulty": 5, "confidence": 1, "exam_date": d(14)},
        {"id": 3, "code": "GST 201", "units": 1, "difficulty": 1, "confidence": 5, "exam_date": d(14)},
        {"id": 4, "code": "DTS 201", "units": 2, "difficulty": 3, "confidence": 3, "exam_date": d(18)},
        {"id": 5, "code": "STA 211", "units": 3, "difficulty": 3, "confidence": 3, "exam_date": d(21)},
        {"id": 6, "code": "CSC 221", "units": 3, "difficulty": 3, "confidence": 4, "exam_date": d(21)},
    ]
    hours = 4
    plan = generate_plan(courses, hours, today)
    by_id = {c["id"]: c for c in courses}

    def day_totals(p):
        totals = {}
        for s in p:
            totals[s["date"]] = totals.get(s["date"], 0) + s["minutes"]
        return totals

    # 1. Total minutes on any day never exceed daily hours
    assert all(t <= hours * 60 for t in day_totals(plan).values()), "day over budget"
    print("ok  daily totals never exceed daily hours")

    # 2. No course gets more than 120 minutes on a normal (non-eve) day
    for s in plan:
        exam = date.fromisoformat(by_id[s["course_id"]]["exam_date"])
        is_eve = date.fromisoformat(s["date"]) + timedelta(days=1) in {
            date.fromisoformat(c["exam_date"]) for c in courses}
        if not is_eve:
            assert s["minutes"] <= 120, f"over cap: {s}"
    print("ok  no course over 120 min on a normal day")

    # 3. The day before each exam belongs to that course (or exams sharing that date)
    for c in courses:
        eve = (date.fromisoformat(c["exam_date"]) - timedelta(days=1)).isoformat()
        same_day = {x["id"] for x in courses if x["exam_date"] == c["exam_date"]}
        on_eve = {s["course_id"] for s in plan if s["date"] == eve}
        assert on_eve <= same_day and c["id"] in on_eve, f"eve rule broken for {c['code']}: {on_eve}"
    print("ok  day before each exam belongs to that course")

    # 4. No sessions for a course on or after its exam date
    for s in plan:
        assert s["date"] < by_id[s["course_id"]]["exam_date"], f"session on/after exam: {s}"
    print("ok  no sessions on or after a course's exam date")

    # 5. Weak, heavy course gets more total time than strong, light course
    def total(cid, p):
        return sum(s["minutes"] for s in p if s["course_id"] == cid)
    assert total(2, plan) > total(3, plan), "priority ordering wrong"
    print(f"ok  MTH 201 ({total(2, plan)} min) > GST 201 ({total(3, plan)} min)")

    # 6. Two exams on the same day split the eve equally
    eve = d(13)
    eve_sessions = [s for s in plan if s["date"] == eve]
    assert len(eve_sessions) == 2 and eve_sessions[0]["minutes"] == eve_sessions[1]["minutes"], eve_sessions
    print("ok  two exams on the same day split the eve equally")

    # 7. Empty course list returns an empty plan
    assert generate_plan([], 4, today) == []
    print("ok  empty course list -> empty plan")

    # Extra edge cases from the PRD
    past = [{"id": 9, "units": 3, "difficulty": 3, "confidence": 3, "exam_date": d(0)}]
    assert generate_plan(past, 4, today) == []
    print("ok  exam today/past is ignored")

    single = [{"id": 1, "units": 3, "difficulty": 3, "confidence": 3, "exam_date": d(5)}]
    p = generate_plan(single, 4, today)
    assert all(s["minutes"] == 120 for s in p[:-1]) and p[-1]["minutes"] == 240
    print("ok  single course capped at 2h, eve gets the whole day")

    tiny = generate_plan(courses, 1, today)
    assert all(s["minutes"] >= 30 for s in tiny)
    assert all(t <= 60 for t in day_totals(tiny).values())
    print("ok  small daily hours drop sessions under 30 min")

    odd = generate_plan(courses, 2.6, today)
    assert all(s["minutes"] % 15 == 0 for s in odd)
    assert all(t <= 156 for t in day_totals(odd).values())
    print("ok  sessions are multiples of 15 min")

    rebal = generate_plan(courses, 4, today, minutes_used_today=90)
    assert day_totals(rebal)[today.isoformat()] <= 150
    print("ok  rebalance takes time already used today off today's budget")

    behind = [dict(c) for c in courses]
    behind[0]["missed"] = 120          # missed 2h of CSC 225
    caught = generate_plan(behind, 4, today)
    assert total(1, caught) > total(1, plan) and caught != plan
    print(f"ok  missed time raises a course's future hours ({total(1, plan)} -> {total(1, caught)} min)")

    # Performance: 10 courses over 30 days in under 1 second
    import time
    many = [{"id": i, "units": 1 + i % 6, "difficulty": 1 + i % 5, "confidence": 1 + (i * 2) % 5,
             "exam_date": d(10 + 2 * i)} for i in range(10)]
    t0 = time.perf_counter()
    generate_plan(many, 6, today)
    elapsed = time.perf_counter() - t0
    assert elapsed < 1
    print(f"ok  10 courses / 30 days planned in {elapsed * 1000:.1f} ms")

    print("\nAll planner checks passed.")
    print("\nSample plan (first 5 days):")
    for s in plan:
        if s["date"] <= d(4):
            print(f"  {s['date']}  {by_id[s['course_id']]['code']:8} {s['minutes']:>4} min")


if __name__ == "__main__":
    _run_checks()
