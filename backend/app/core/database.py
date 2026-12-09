"""Настройка подключения к реляционной СУБД PostgreSQL через SQLAlchemy 2.0."""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


@compiles(INET, "sqlite")
def _compile_inet_sqlite(type_, compiler, **kw):
    return "VARCHAR(45)"


def _get_engine():
    url = settings.DATABASE_URL
    if "sqlite" in url:
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
            future=True,
        )
    try:
        eng = create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
            future=True,
        )
        with eng.connect():
            pass
        return eng
    except Exception:
        # Локальный fallback на SQLite, если PostgreSQL не запущен в dev-режиме
        return create_engine(
            "sqlite:///./study_pulse_local.db",
            connect_args={"check_same_thread": False},
            future=True,
        )


engine = _get_engine()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


class Base(DeclarativeBase):
    """Базовый декларативный класс для всех ORM-моделей."""


def get_db() -> Generator[Session, None, None]:
    """Зависимость FastAPI для получения транзакционной сессии БД."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
