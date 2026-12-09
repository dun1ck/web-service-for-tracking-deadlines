"""Pydantic-схемы для календаря дедлайнов и расчёта пиковой нагрузки N(d) (п. 4.6.2, 4.8 ТЗ)."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel


class CalendarEventOut(BaseModel):
    task_id: uuid.UUID
    subject_id: uuid.UUID
    subject_short_name: str
    title: str
    work_type: str
    effective_deadline: datetime
    deadline_source: str
    urgency_level: str
    is_overdue: bool
    status: str | None = None
    variant_number: int | None = None


class CalendarDayOut(BaseModel):
    day: date
    load_count: int
    is_high_load: bool
    events: list[CalendarEventOut]


class CalendarResponseOut(BaseModel):
    start_date: date
    end_date: date
    high_load_threshold: int = 3
    high_load_days_count: int
    days: list[CalendarDayOut]
