"""Маршруты REST API (v1)."""

from fastapi import APIRouter

from app.api.routes import (
    analytics,
    announcements,
    auth,
    calendar,
    dashboard,
    files,
    groups,
    notifications,
    subjects,
    tasks,
)
from app.core.config import settings
from app.models import Base

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(groups.router)
api_router.include_router(subjects.router)
api_router.include_router(tasks.router)
api_router.include_router(announcements.router)
api_router.include_router(notifications.router)
api_router.include_router(dashboard.router)
api_router.include_router(files.router)
api_router.include_router(calendar.router)
api_router.include_router(analytics.router)


@api_router.get("/health", tags=["Система и Мониторинг"], summary="Проверка состояния сервиса (Healthcheck)")
def healthcheck() -> dict:
    """Возвращает статус работоспособности REST API и количество зарегистрированных таблиц ORM."""
    return {
        "status": "ok",
        "service": settings.PROJECT_NAME,
        "environment": settings.APP_ENV,
        "orm_tables_registered": len(Base.metadata.tables),
        "tables": sorted(Base.metadata.tables.keys()),
    }
