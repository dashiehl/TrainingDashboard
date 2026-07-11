"""Training plan schema. Parsing is tolerant of missing/extra fields since
the plan-generator app's actual output may drift from this first-draft schema."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date
from typing import Optional


@dataclass
class TargetMetrics:
    distance_km: Optional[float] = None
    duration_min: Optional[float] = None
    intensity: Optional[str] = None

    @classmethod
    def from_dict(cls, data: dict) -> "TargetMetrics":
        data = data or {}
        return cls(
            distance_km=data.get("distance_km"),
            duration_min=data.get("duration_min"),
            intensity=data.get("intensity"),
        )


@dataclass
class PlanDay:
    date: Date
    workout_type: str
    description: str = ""
    target_metrics: TargetMetrics = field(default_factory=TargetMetrics)

    @classmethod
    def from_dict(cls, data: dict) -> "PlanDay":
        return cls(
            date=Date.fromisoformat(data["date"]),
            workout_type=(data.get("workout_type") or "rest").lower(),
            description=data.get("description", ""),
            target_metrics=TargetMetrics.from_dict(data.get("target_metrics", {})),
        )


@dataclass
class PlanWeek:
    week_number: int
    days: list[PlanDay]

    @classmethod
    def from_dict(cls, data: dict) -> "PlanWeek":
        return cls(
            week_number=data.get("week_number", 0),
            days=[PlanDay.from_dict(d) for d in data.get("days", [])],
        )


@dataclass
class TrainingPlan:
    plan_name: str
    weeks: list[PlanWeek]

    @classmethod
    def from_dict(cls, data: dict) -> "TrainingPlan":
        return cls(
            plan_name=data.get("plan_name", "Untitled Plan"),
            weeks=[PlanWeek.from_dict(w) for w in data.get("weeks", [])],
        )

    def all_days(self) -> list[PlanDay]:
        return [day for week in self.weeks for day in week.days]

    def day_for_date(self, target: Date) -> Optional[PlanDay]:
        for day in self.all_days():
            if day.date == target:
                return day
        return None

    def days_in_range(self, start: Date, end: Date) -> list[PlanDay]:
        return [d for d in self.all_days() if start <= d.date <= end]
