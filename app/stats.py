"""Pure stats computation over full Garmin activity history and Hevy workout
history. Operates on lists of dicts (as returned by app.activity_store) with
no DB coupling, so it's easy to test independently of SQLite.
"""
from dataclasses import dataclass
from datetime import date as Date, datetime, timedelta
from typing import Optional

from app import activity_store
from app.matching import WORKOUT_TYPE_TO_GARMIN_TYPES, hevy_duration_min

RUN_TYPES = WORKOUT_TYPE_TO_GARMIN_TYPES["run"]
RIDE_TYPES = {"cycling", "road_biking", "mountain_biking", "gravel_cycling", "virtual_ride"}

TYPE_BUCKETS = {
    "run": RUN_TYPES,
    "ride": RIDE_TYPES,
}

PACE_BUCKETS_KM = {
    "5k": 5.0,
    "10k": 10.0,
    "half_marathon": 21.0975,
    "marathon": 42.195,
}
BUCKET_TOLERANCE = 0.05  # +/-5%


def _local_date(activity: dict) -> Date:
    raw = activity.get("start_time_local")
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()


def _hevy_local_date(workout: dict) -> Optional[Date]:
    raw = workout.get("start_time")
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()


def earliest_activity_date(garmin_activities: list[dict], hevy_workouts: list[dict]) -> Optional[Date]:
    dates = [_local_date(a) for a in garmin_activities] + [
        d for w in hevy_workouts if (d := _hevy_local_date(w)) is not None
    ]
    return min(dates) if dates else None


def filter_by_date_range(activities: list[dict], start: Date, end: Date) -> list[dict]:
    return [a for a in activities if start <= _local_date(a) <= end]


@dataclass
class PeriodTotal:
    period_label: str
    period_start: Date
    distance_km: float
    moving_time_min: float
    elevation_gain_m: float
    activity_count: int


@dataclass
class PacePR:
    bucket: str
    activity_id: int
    name: str
    date: Date
    distance_km: float
    moving_time_min: float
    pace_min_per_km: float


@dataclass
class SportSpeedPR:
    sport_type: str
    activity_id: int
    name: str
    date: Date
    distance_km: float
    moving_time_min: float
    avg_speed_kmh: float


@dataclass
class StreakResult:
    longest_length: int
    longest_start: Optional[Date]
    longest_end: Optional[Date]
    current_length: int


@dataclass
class TrendPoint:
    date: Date
    value: Optional[float]


@dataclass
class TypeTotal:
    distance_km: float
    moving_time_min: float
    count: int
    pct_of_total_time: float


@dataclass
class PRBundle:
    pace_buckets: dict
    sport_speed: dict
    longest_run: Optional[dict]
    most_elevation: Optional[dict]


@dataclass
class HevyPRBundle:
    heaviest_set_by_exercise: dict
    weekly_volume_kg: list


@dataclass
class StatsCache:
    garmin_activities: list
    hevy_workouts: list
    prs: PRBundle
    hevy_prs: HevyPRBundle
    streak: StreakResult
    computed_at: datetime


def _period_key(d: Date, period: str) -> tuple[Date, str]:
    if period == "week":
        start = d - timedelta(days=d.weekday())
        return start, start.strftime("Week of %b %d")
    if period == "month":
        start = d.replace(day=1)
        return start, start.strftime("%B %Y")
    if period == "year":
        start = d.replace(month=1, day=1)
        return start, str(d.year)
    raise ValueError(f"Unknown period: {period}")


def totals_by_period(garmin_activities: list[dict], hevy_workouts: list[dict], period: str) -> list[PeriodTotal]:
    buckets: dict[Date, dict] = {}
    labels: dict[Date, str] = {}

    def bucket_for(d: Date) -> dict:
        start, label = _period_key(d, period)
        b = buckets.setdefault(start, {"distance": 0.0, "moving_time": 0.0, "elevation": 0.0, "count": 0})
        labels[start] = label
        return b

    for a in garmin_activities:
        b = bucket_for(_local_date(a))
        b["distance"] += a.get("distance", 0) or 0
        b["moving_time"] += a.get("duration", 0) or 0
        b["elevation"] += a.get("elevation_gain", 0) or 0
        b["count"] += 1

    for w in hevy_workouts:
        d = _hevy_local_date(w)
        if d is None:
            continue
        b = bucket_for(d)
        b["moving_time"] += hevy_duration_min(w) * 60
        b["count"] += 1

    return [
        PeriodTotal(
            period_label=labels[start],
            period_start=start,
            distance_km=b["distance"] / 1000,
            moving_time_min=b["moving_time"] / 60,
            elevation_gain_m=b["elevation"],
            activity_count=b["count"],
        )
        for start, b in sorted(buckets.items())
    ]


def pr_pace_buckets(activities: list[dict]) -> dict[str, Optional[PacePR]]:
    result: dict[str, Optional[PacePR]] = {}
    for bucket, nominal_km in PACE_BUCKETS_KM.items():
        low = nominal_km * (1 - BUCKET_TOLERANCE)
        high = nominal_km * (1 + BUCKET_TOLERANCE)
        candidates = [
            a
            for a in activities
            if a.get("type_key") in RUN_TYPES
            and a.get("duration", 0)
            and low <= (a.get("distance", 0) or 0) / 1000 <= high
        ]
        if not candidates:
            result[bucket] = None
            continue
        best = min(candidates, key=lambda a: a["duration"] / (a["distance"] / 1000))
        distance_km = best["distance"] / 1000
        moving_time_min = best["duration"] / 60
        result[bucket] = PacePR(
            bucket=bucket,
            activity_id=best["id"],
            name=best.get("name") or "Activity",
            date=_local_date(best),
            distance_km=distance_km,
            moving_time_min=moving_time_min,
            pace_min_per_km=moving_time_min / distance_km,
        )
    return result


def pr_best_avg_speed_by_sport(activities: list[dict]) -> dict[str, SportSpeedPR]:
    by_type: dict[str, list[dict]] = {}
    for a in activities:
        t = a.get("type_key")
        if t in RUN_TYPES or not t:
            continue
        if (a.get("distance", 0) or 0) <= 0 or (a.get("duration", 0) or 0) <= 0:
            continue
        by_type.setdefault(t, []).append(a)

    result = {}
    for sport_type, acts in by_type.items():
        best = max(acts, key=lambda a: a["distance"] / a["duration"])
        distance_km = best["distance"] / 1000
        moving_time_hr = best["duration"] / 3600
        result[sport_type] = SportSpeedPR(
            sport_type=sport_type,
            activity_id=best["id"],
            name=best.get("name") or "Activity",
            date=_local_date(best),
            distance_km=distance_km,
            moving_time_min=best["duration"] / 60,
            avg_speed_kmh=distance_km / moving_time_hr,
        )
    return result


def pr_longest_run(activities: list[dict]) -> Optional[dict]:
    candidates = [a for a in activities if a.get("type_key") in RUN_TYPES]
    if not candidates:
        return None
    best = max(candidates, key=lambda a: a.get("distance", 0) or 0)
    return {
        "activity_id": best["id"],
        "name": best.get("name") or "Activity",
        "date": _local_date(best),
        "distance_km": (best.get("distance", 0) or 0) / 1000,
    }


def pr_most_elevation(activities: list[dict]) -> Optional[dict]:
    candidates = [a for a in activities if (a.get("elevation_gain", 0) or 0) > 0]
    if not candidates:
        return None
    best = max(candidates, key=lambda a: a.get("elevation_gain", 0) or 0)
    return {
        "activity_id": best["id"],
        "name": best.get("name") or "Activity",
        "date": _local_date(best),
        "elevation_gain_m": best.get("elevation_gain", 0) or 0,
    }


def longest_streak(garmin_activities: list[dict], hevy_workouts: list[dict]) -> StreakResult:
    days = sorted(
        {_local_date(a) for a in garmin_activities}
        | {d for w in hevy_workouts if (d := _hevy_local_date(w)) is not None}
    )
    if not days:
        return StreakResult(0, None, None, 0)

    best_len = 1
    best_start = best_end = days[0]
    cur_len = 1
    cur_start = days[0]

    for i in range(1, len(days)):
        if (days[i] - days[i - 1]).days == 1:
            cur_len += 1
        else:
            cur_len = 1
            cur_start = days[i]
        if cur_len > best_len:
            best_len = cur_len
            best_start = cur_start
            best_end = days[i]

    today = Date.today()
    current_length = cur_len if days[-1] in (today, today - timedelta(days=1)) else 0

    return StreakResult(best_len, best_start, best_end, current_length)


def trend_series(activities: list[dict], metric: str, start: Date, end: Date) -> list[TrendPoint]:
    relevant = [a for a in activities if start <= _local_date(a) <= end]
    if metric == "pace_min_per_km":
        relevant = [a for a in relevant if a.get("type_key") in RUN_TYPES]

    by_day: dict[Date, list[dict]] = {}
    for a in relevant:
        by_day.setdefault(_local_date(a), []).append(a)

    points = []
    day = start
    while day <= end:
        day_activities = by_day.get(day, [])
        value: Optional[float]
        if metric == "distance_km":
            value = sum(a.get("distance", 0) or 0 for a in day_activities) / 1000
        elif metric == "pace_min_per_km":
            paced = [a for a in day_activities if (a.get("distance", 0) or 0) > 0]
            if paced:
                total_distance_km = sum(a["distance"] for a in paced) / 1000
                total_time_min = sum(a["duration"] for a in paced) / 60
                value = total_time_min / total_distance_km if total_distance_km else None
            else:
                value = None
        elif metric == "avg_heartrate":
            hr_vals = [a["avg_hr"] for a in day_activities if a.get("avg_hr")]
            value = sum(hr_vals) / len(hr_vals) if hr_vals else None
        else:
            raise ValueError(f"Unknown metric: {metric}")
        points.append(TrendPoint(date=day, value=value))
        day += timedelta(days=1)
    return points


def type_breakdown(garmin_activities: list[dict], hevy_workouts: list[dict]) -> dict[str, TypeTotal]:
    totals = {bucket: {"distance": 0.0, "duration": 0.0, "count": 0} for bucket in ("run", "ride", "lift", "other")}

    def bucket_for(type_key: Optional[str]) -> str:
        for bucket, types in TYPE_BUCKETS.items():
            if type_key in types:
                return bucket
        return "other"

    for a in garmin_activities:
        bucket = bucket_for(a.get("type_key"))
        totals[bucket]["distance"] += a.get("distance", 0) or 0
        totals[bucket]["duration"] += a.get("duration", 0) or 0
        totals[bucket]["count"] += 1

    for w in hevy_workouts:
        totals["lift"]["duration"] += hevy_duration_min(w) * 60
        totals["lift"]["count"] += 1

    grand_total_duration = sum(t["duration"] for t in totals.values()) or 1.0

    return {
        bucket: TypeTotal(
            distance_km=t["distance"] / 1000,
            moving_time_min=t["duration"] / 60,
            count=t["count"],
            pct_of_total_time=100.0 * t["duration"] / grand_total_duration,
        )
        for bucket, t in totals.items()
    }


def hevy_heaviest_set_by_exercise(hevy_workouts: list[dict]) -> dict[str, dict]:
    best: dict[str, dict] = {}
    for w in hevy_workouts:
        date = _hevy_local_date(w)
        for s in w.get("sets", []):
            weight = s.get("weight_kg")
            if not weight:
                continue
            name = s["exercise_name"]
            if name not in best or weight > best[name]["weight_kg"]:
                best[name] = {"weight_kg": weight, "reps": s.get("reps"), "date": date, "workout_title": w.get("title")}
    return best


def hevy_weekly_volume(hevy_workouts: list[dict]) -> list[dict]:
    """Total weight*reps ('volume') per Monday-start week."""
    buckets: dict[Date, float] = {}
    for w in hevy_workouts:
        d = _hevy_local_date(w)
        if d is None:
            continue
        week_start = d - timedelta(days=d.weekday())
        volume = sum((s.get("weight_kg") or 0) * (s.get("reps") or 0) for s in w.get("sets", []))
        buckets[week_start] = buckets.get(week_start, 0.0) + volume
    return [{"week_start": k, "volume_kg": v} for k, v in sorted(buckets.items())]


class StatsController:
    """Owns the cached PR/streak bundle, rebuilt only on sync completion (or
    once at startup if data already exists) -- not on every screen render."""

    def __init__(self):
        self.cache: Optional[StatsCache] = None

    def rebuild(self) -> StatsCache:
        garmin_activities = activity_store.get_all_garmin_activities()
        hevy_workouts = activity_store.get_all_hevy_workouts()
        prs = PRBundle(
            pace_buckets=pr_pace_buckets(garmin_activities),
            sport_speed=pr_best_avg_speed_by_sport(garmin_activities),
            longest_run=pr_longest_run(garmin_activities),
            most_elevation=pr_most_elevation(garmin_activities),
        )
        hevy_prs = HevyPRBundle(
            heaviest_set_by_exercise=hevy_heaviest_set_by_exercise(hevy_workouts),
            weekly_volume_kg=hevy_weekly_volume(hevy_workouts),
        )
        streak = longest_streak(garmin_activities, hevy_workouts)
        self.cache = StatsCache(
            garmin_activities=garmin_activities,
            hevy_workouts=hevy_workouts,
            prs=prs,
            hevy_prs=hevy_prs,
            streak=streak,
            computed_at=datetime.utcnow(),
        )
        return self.cache
