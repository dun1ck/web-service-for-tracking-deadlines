"""REST API эндпоинты календаря дедлайнов, нагрузки N(d) и экспорта .ics (п. 4.6.2, 4.8 ТЗ)."""

from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_active_member
from app.core.database import get_db
from app.models import User
from app.schemas.calendar import CalendarResponseOut
from app.services.calendar import generate_ics_calendar, get_calendar_data

router = APIRouter(prefix="/calendar", tags=["Файлы и Аналитика"])


@router.get(
    "",
    response_model=CalendarResponseOut,
    summary="Календарь дедлайнов с расчётом пиковой нагрузки N(d) >= 3",
)
def get_calendar_endpoint(
    start_date: date | None = Query(default=None, description="Начало периода (YYYY-MM-DD)"),
    end_date: date | None = Query(default=None, description="Конец периода (YYYY-MM-DD)"),
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> CalendarResponseOut:
    return get_calendar_data(db, user, start_date=start_date, end_date=end_date)


@router.get(
    "/export.ics",
    summary="Экспорт дедлайнов в стандартный формат iCalendar (.ics)",
)
def export_ics_endpoint(
    user: User = Depends(get_active_member),
    db: Session = Depends(get_db),
) -> Response:
    ics_body = generate_ics_calendar(db, user)
    return Response(
        content=ics_body.encode("utf-8"),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="study_pulse_deadlines.ics"'},
    )
