"""Сервис календаря дедлайнов: расчёт нагрузки N(d) >= 3 и экспорт в формат iCalendar (.ics)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.timeutils import as_aware, utcnow
from app.models import User
from app.schemas.calendar import CalendarDayOut, CalendarEventOut, CalendarResponseOut
from app.services.tasks import list_tasks

HIGH_LOAD_THRESHOLD = 3


def get_calendar_data(
    db: Session,
    user: User,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> CalendarResponseOut:
    """Группирует задания по дате действующего дедлайна и вычисляет пиковую нагрузку N(d)."""
    today = utcnow().date()
    if start_date is None:
        start_date = today.replace(day=1)
    if end_date is None:
        # До конца месяца + запас
        next_month = (start_date.replace(day=28) + timedelta(days=4)).replace(day=1)
        end_date = next_month - timedelta(days=1)

    tasks = list_tasks(db, current_user=user, is_archived=False)
    by_day: dict[date, list[CalendarEventOut]] = defaultdict(list)

    for t in tasks:
        dl = as_aware(t.effective_deadline or t.common_deadline)
        dl_date = dl.date()
        if dl_date < start_date or dl_date > end_date:
            continue

        st = t.my_task
        by_day[dl_date].append(
            CalendarEventOut(
                task_id=t.id,
                subject_id=t.subject_id,
                subject_short_name=t.subject_short_name or "Предмет",
                title=t.title,
                work_type=t.work_type,
                effective_deadline=dl,
                deadline_source=st.deadline_source if st else "COMMON",
                urgency_level=t.urgency_level or "NORMAL",
                is_overdue=t.is_overdue,
                status=st.status if st else None,
                variant_number=st.variant_number if st else None,
            )
        )

    days_out: list[CalendarDayOut] = []
    high_load_days_count = 0

    for d in sorted(by_day.keys()):
        events = sorted(by_day[d], key=lambda e: e.effective_deadline)
        # Нагрузка N(d) — число активных (незачтённых) дедлайнов в этот день
        active_load = sum(1 for e in events if e.status != "VERIFIED")
        is_high = active_load >= HIGH_LOAD_THRESHOLD
        if is_high:
            high_load_days_count += 1
        days_out.append(
            CalendarDayOut(
                day=d,
                load_count=active_load,
                is_high_load=is_high,
                events=events,
            )
        )

    return CalendarResponseOut(
        start_date=start_date,
        end_date=end_date,
        high_load_threshold=HIGH_LOAD_THRESHOLD,
        high_load_days_count=high_load_days_count,
        days=days_out,
    )


def _ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _ics_dt(dt: datetime) -> str:
    return as_aware(dt).strftime("%Y%m%dT%H%M%SZ")


def generate_ics_calendar(db: Session, user: User) -> str:
    """Генерирует валидный файл iCalendar (RFC 5545) со всеми активными дедлайнами пользователя."""
    tasks = list_tasks(db, current_user=user, is_archived=False)
    now_str = _ics_dt(utcnow())

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Study Pulse//Deadline Tracker//RU",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Study Pulse — Дедлайны",
    ]

    for t in tasks:
        dl = as_aware(t.effective_deadline or t.common_deadline)
        start_dt = dl - timedelta(hours=1)
        st = t.my_task
        subj = t.subject_short_name or "Предмет"
        summary = f"[{subj}] {t.title}"
        desc_parts = [f"Тип работы: {t.work_type}"]
        if st:
            if st.variant_number:
                desc_parts.append(f"Вариант: №{st.variant_number}")
            desc_parts.append(f"Источник срока: {st.deadline_source}")
            desc_parts.append(f"Статус: {st.status}")

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:studypulse-task-{t.id}@studypulse.local",
                f"DTSTAMP:{now_str}",
                f"DTSTART:{_ics_dt(start_dt)}",
                f"DTEND:{_ics_dt(dl)}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(' | '.join(desc_parts))}",
                "BEGIN:VALARM",
                "TRIGGER:-PT24H",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_ics_escape('До сдачи осталось 24 часа: ' + summary)}",
                "END:VALARM",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
