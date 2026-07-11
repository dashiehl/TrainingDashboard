"""Pure stats computation over full Strava activity history.

Operates on lists of activity dicts (as returned by app.activity_store) with
no DB coupling, so it's easy to test independently of SQLite.
"""
from dataclasses import dataclass
from datetime import date as Date, datetime, timedelta
from typing import Optional

from app import activity_store
from app.matching import WORKOUT_TYPE_TO_STRAVA_TYPES

RUN_TYPES = WORKOUT_TYPE_TO_STRAVA_TYPES["run"]

TYPE_BUCKETS = {
    "run": RUN_TYPES,
    "ride": {"Ride", "VirtualRide", "EBikeRide", "MountainBikeRide", "GravelRide"},
    "lift": {"WeightTraining"},
}

PACE_BUCKETS_KM = {
    "5k": 5.0,
    "10k": 10.0,
    "half_marathon": 21.0975,
    "marathon": 42.195,
}
BUCKET_TOLERANCE = 0.05  # +/-5%


def _local_date(activity: dict) -> Date:
    raw = activity.get("start_date_local") or activity.get("start_date")
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()


def earliest_activity_date(activities: list[dict]) -> Optional[Date]:
    if not activities:
        return None
    return min(_local_date(a) for a in activities)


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
    pct_of_total_distance: float


@dataclass
class PRBundle:
    pace_buckets: dict
    sport_speed: dict
    longest_run: Optional[dict]
    most_elevation: Optional[dict]


@dataclass
class StatsCache:
    activities: list
    prs: PRBundle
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


def totals_by_period(activities: list[dict], period: str) -> list[PeriodTotal]:
    buckets: dict[Date, dict] = {}
    labels: dict[Date, str] = {}
    for a in activities:
        start, label = _period_key(_local_date(a), period)
        b = buckets.setdefault(start, {"distance": 0.0, "moving_time": 0, "elevation": 0.0, "count": 0})
        b["distance"] += a.get("distance", 0) or 0
        b["moving_time"] += a.get("moving_time", 0) or 0
        b["elevation"] += a.get("total_elevation_gain", 0) or 0
        b["count"] += 1
        labels[start] = label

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
            if a.get("type") in RUN_TYPES
            and a.get("moving_time", 0)
            and low <= (a.get("distance", 0) or 0) / 1000 <= high
        ]
        if not candidates:
            result[bucket] = None
            continue
        best = min(candidates, key=lambda a: a["moving_time"] / (a["distance"] / 1000))
        distance_km = best["distance"] / 1000
        moving_time_min = best["moving_time"] / 60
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
        t = a.get("type")
        if t in RUN_TYPES or not t:
            continue
        if (a.get("distance", 0) or 0) <= 0 or (a.get("moving_time", 0) or 0) <= 0:
            continue
        by_type.setdefault(t, []).append(a)

    result = {}
    for sport_type, acts in by_type.items():
        best = max(acts, key=lambda a: a["distance"] / a["moving_time"])
        distance_km = best["distance"] / 1000
        moving_time_hr = best["moving_time"] / 3600
        result[sport_type] = SportSpeedPR(
            sport_type=sport_type,
            activity_id=best["id"],
            name=best.get("name") or "Activity",
            date=_local_date(best),
            distance_km=distance_km,
            moving_time_min=best["moving_time"] / 60,
            avg_speed_kmh=distance_km / moving_time_hr,
        )
    return result


def pr_longest_run(activities: list[dict]) -> Optional[dict]:
    candidates = [a for a in activities if a.get("type") in RUN_TYPES]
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
    candidates = [a for a in activities if (a.get("total_elevation_gain", 0) or 0) > 0]
    if not candidates:
        return None
    best = max(candidates, key=lambda a: a.get("total_elevation_gain", 0) or 0)
    return {
        "activity_id": best["id"],
        "name": best.get("name") or "Activity",
        "date": _local_date(best),
        "elevation_gain_m": best.get("total_elevation_gain", 0) or 0,
    }


def longest_streak(activities: list[dict]) -> StreakResult:
    days = sorted({_local_date(a) for a in activities})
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
        relevant = [a for a in relevant if a.get("type") in RUN_TYPES]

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
                total_time_min = sum(a["moving_time"] for a in paced) / 60
                value = total_time_min / total_distance_km if total_distance_km else None
            else:
                value = None
        elif metric == "avg_heartrate":
            hr_vals = [a["average_heartrate"] for a in day_activities if a.get("average_heartrate")]
            value = sum(hr_vals) / len(hr_vals) if hr_vals else None
        else:
            raise ValueError(f"Unknown metric: {metric}")
        points.append(TrendPoint(date=day, value=value))
        day += timedelta(days=1)
    return points


def type_breakdown(activities: list[dict], bucket_map: Optional[dict] = None) -> dict[str, TypeTotal]:
    bucket_map = bucket_map or TYPE_BUCKETS
    totals = {bucket: {"distance": 0.0, "moving_time": 0, "count": 0} for bucket in bucket_map}
    totals["other"] = {"distance": 0.0, "moving_time": 0, "count": 0}

    def bucket_for(activity_type: Optional[str]) -> str:
        for bucket, types in bucket_map.items():
            if activity_type in types:
                return bucket
        return "other"

    for a in activities:
        bucket = bucket_for(a.get("type"))
        totals[bucket]["distance"] += a.get("distance", 0) or 0
        totals[bucket]["moving_time"] += a.get("moving_time", 0) or 0
        totals[bucket]["count"] += 1

    grand_total_distance = sum(t["distance"] for t in totals.values()) or 1.0

    return {
        bucket: TypeTotal(
            distance_km=t["distance"] / 1000,
            moving_time_min=t["moving_time"] / 60,
            count=t["count"],
            pct_of_total_distance=100.0 * t["distance"] / grand_total_distance,
        )
        for bucket, t in totals.items()
    }


class StatsController:
    """Owns the cached PR/streak bundle, rebuilt only on sync completion (or
    once at startup if data already exists) -- not on every screen render."""

    def __init__(self):
        self.cache: Optional[StatsCache] = None

    def rebuild(self) -> StatsCache:
        activities = activity_store.get_all_activities()
        prs = PRBundle(
            pace_buckets=pr_pace_buckets(activities),
            sport_speed=pr_best_avg_speed_by_sport(activities),
            longest_run=pr_longest_run(activities),
            most_elevation=pr_most_elevation(activities),
        )
        streak = longest_streak(activities)
        self.cache = StatsCache(activities=activities, prs=prs, streak=streak, computed_at=datetime.utcnow())
        return self.cache
