"""Matches Garmin activities / Hevy workouts to planned days and derives an
on-track/behind status.

Garmin's activityType.typeKey values don't share a vocabulary with the plan's
workout_type (run/lift/rest/cross-train), so this mapping is the seam most
likely to need adjusting once we see a user's real Garmin activity types.
Lift days are matched against Hevy (if configured) rather than Garmin, since
Garmin doesn't meaningfully track sets/reps/weight.
"""
from datetime import datetime, date as Date
from typing import Optional

WORKOUT_TYPE_TO_GARMIN_TYPES = {
    "run": {"running", "trail_running", "track_running", "treadmill_running", "virtual_run"},
    "cross-train": {
        "cycling", "road_biking", "mountain_biking", "gravel_cycling", "virtual_ride",
        "swimming", "lap_swimming", "open_water_swimming",
        "cardio", "elliptical", "rowing", "indoor_rowing", "stair_climbing",
    },
    "rest": set(),  # no activity expected
}

STATUS_LABELS = {
    "ahead": "Ahead of plan",
    "on_track": "On track",
    "behind": "Behind plan",
    "rest_day": "Rest day",
    "no_data": "No data yet",
    "no_source": "No data source connected",
}

_RECOGNIZED_INTENSITIES = {"easy", "moderate", "hard"}


def normalize_intensity(workout_type: str, intensity: Optional[str]) -> str:
    """Buckets a plan day into one of the intensity color tokens: rest/easy/moderate/hard."""
    if workout_type == "rest":
        return "rest"
    if intensity in _RECOGNIZED_INTENSITIES:
        return intensity
    return "moderate"


def _garmin_date(activity: dict) -> Optional[Date]:
    raw = activity.get("start_time_local")
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()


def _hevy_date(workout: dict) -> Optional[Date]:
    raw = workout.get("start_time")
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()


def hevy_duration_min(workout: dict) -> float:
    start, end = workout.get("start_time"), workout.get("end_time")
    if not start or not end:
        return 0.0
    start_dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
    end_dt = datetime.fromisoformat(end.replace("Z", "+00:00"))
    return max((end_dt - start_dt).total_seconds() / 60, 0.0)


def find_garmin_match(workout_type: str, target_date: Date, activities: list[dict]) -> Optional[dict]:
    candidate_types = WORKOUT_TYPE_TO_GARMIN_TYPES.get(workout_type, set())
    same_day = [a for a in activities if _garmin_date(a) == target_date]
    if not same_day:
        return None
    if candidate_types:
        typed = [a for a in same_day if a.get("type_key") in candidate_types]
        if typed:
            return max(typed, key=lambda a: a.get("duration", 0))
    # Fall back to the day's longest activity if type vocab doesn't line up.
    return max(same_day, key=lambda a: a.get("duration", 0))


def find_hevy_match(target_date: Date, workouts: list[dict]) -> Optional[dict]:
    same_day = [w for w in workouts if _hevy_date(w) == target_date]
    if not same_day:
        return None
    return max(same_day, key=lambda w: len(w.get("sets", [])))


def compute_status(
    workout_type: str,
    target_metrics,
    activity: Optional[dict],
    hevy_configured: bool = True,
) -> str:
    """Returns one of: rest_day, no_data, no_source, ahead, on_track, behind."""
    if workout_type == "rest":
        return "rest_day"
    if workout_type == "lift" and not hevy_configured:
        return "no_source"
    if activity is None:
        return "no_data"

    target_distance_km = target_metrics.distance_km
    target_duration_min = target_metrics.duration_min

    if workout_type == "lift":
        actual_distance_km = 0.0
        actual_duration_min = hevy_duration_min(activity)
    else:
        actual_distance_km = (activity.get("distance", 0) or 0) / 1000
        actual_duration_min = (activity.get("duration", 0) or 0) / 60

    ratios = []
    if target_distance_km:
        ratios.append(actual_distance_km / target_distance_km)
    if target_duration_min:
        ratios.append(actual_duration_min / target_duration_min)

    if not ratios:
        return "on_track"  # activity present but plan gave no measurable target

    completion = sum(ratios) / len(ratios)
    if completion >= 1.1:
        return "ahead"
    if completion >= 0.9:
        return "on_track"
    return "behind"
