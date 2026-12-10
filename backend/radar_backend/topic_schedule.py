"""Calendar scheduling for personal topics; all user times are Beijing time."""
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

BEIJING = timezone(timedelta(hours=8))


class TopicScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    frequency: Literal["daily", "weekly"] = "weekly"
    hour: int = Field(default=9, ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    weekday: int = Field(default=0, ge=0, le=6)  # Monday = 0
    lookback_days: int = Field(default=7, ge=1, le=365)


def latest_slot(schedule: TopicScheduleRequest, stamp: datetime) -> datetime:
    local = stamp.astimezone(BEIJING)
    slot = local.replace(hour=schedule.hour, minute=schedule.minute, second=0, microsecond=0)
    if schedule.frequency == "weekly":
        slot -= timedelta(days=(slot.weekday() - schedule.weekday) % 7)
    if slot > local:
        slot -= timedelta(days=7 if schedule.frequency == "weekly" else 1)
    return slot.astimezone(timezone.utc)


def next_slot(schedule: TopicScheduleRequest, stamp: datetime) -> datetime:
    return latest_slot(schedule, stamp) + timedelta(days=7 if schedule.frequency == "weekly" else 1)


def settings_from_state(state: dict) -> TopicScheduleRequest:
    return TopicScheduleRequest.model_validate({k: v for k, v in state.items()
                                               if k in TopicScheduleRequest.model_fields})
