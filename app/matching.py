"""Matches Strava activities to planned days and derives an on-track/behind status.

Strava activity `type` values (e.g. "Run", "WeightTraining", "Workout") don't
share a vocabulary with the plan's `workout_type` (run/lift/rest/cross-train),
so this mapping is the seam most likely to need adjusting once we see what the
plan-generator app actually emits and how a user's real Strava activities are typed.
"""
from datetime import datetime, date as Date
from typing import Optional

WORKOUT_TYPE_TO_STRAVA_TYPES = {
    "run": {"Run", "TrailRun", "VirtualRun"},
    "lift": {"WeightTraining", "Workout"},
    "cross-train": {"Workout", "Elliptical", "Crossfit", "Ride", "Swim", "Rowing", "StairStepper"},
    "rest": set(),  # no activity expected
}

STATUS_LABELS = {
    "ahead": "Ahead of plan",
    "on_track": "On track",
    "behind": "Behind plan",
    "rest_day": "Rest day",
    "no_data": "No data yet",
}

_RECOGNIZED_INTENSITIES = {"easy", "moderate", "hard"}


def normalize_intensity(workout_type: str, intensity: Optional[str]) -> str:
    """Buckets a plan day into one of the intensity color tokens: rest/easy/moderate/hard."""
    if workout_type == "rest":
        return "rest"
    if intensity in _RECOGNIZED_INTENSITIES:
        return intensity
    return "moderate"


def _activity_date(activity: dict) -> Optional[Date]:
    start = activity.get("start_date_local") or activity.get("start_date")
    if not start:
        return None
    return datetime.fromisoformat(start.replace("Z", "+00:00")).date()


def find_match(workout_type: str, target_date: Date, activities: list[dict]) -> Optional[dict]:
    candidate_types = WORKOUT_TYPE_TO_STRAVA_TYPES.get(workout_type, set())
    same_day = [a for a in activities if _activity_date(a) == target_date]
    if not same_day:
        return None
    if candidate_types:
        typed = [a for a in same_day if a.get("type") in candidate_types]
        if typed:
            return max(typed, key=lambda a: a.get("moving_time", 0))
    # Fall back to the day's longest activity if type vocab doesn't line up.
    return max(same_day, key=lambda a: a.get("moving_time", 0))


def compute_status(workout_type: str, target_metrics, activity: Optional[dict]) -> str:
    """Returns one of: rest_day, no_data, ahead, on_track, behind."""
    if workout_type == "rest":
        return "rest_day"
    if activity is None:
        return "no_data"

    target_distance_km = target_metrics.distance_km
    target_duration_min = target_metrics.duration_min

    actual_distance_km = activity.get("distance", 0) / 1000
    actual_duration_min = activity.get("moving_time", 0) / 60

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
