"""Pydantic-схемы для учебных дисциплин (Карточка 1, п. 4.5.2, 4.6.3 ТЗ)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

ASSESSMENT_TYPES = {"EXAM", "CREDIT", "DIFF_CREDIT", "COURSE_PROJECT", "OTHER"}


class SubjectBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=200, description="Полное название дисциплины")
    short_name: str = Field(..., min_length=1, max_length=40, description="Краткая аббревиатура (ОПБД, СПО, КПО)")
    semester: int = Field(default=1, ge=1, le=12, description="Номер семестра")
    teacher_full_name: str | None = Field(default=None, max_length=150, description="ФИО преподавателя")
    teacher_email: EmailStr | str | None = Field(default=None, max_length=150, description="Контактный e-mail преподавателя")
    teacher_consultation_info: str | None = Field(default=None, max_length=255, description="Дни/время консультаций, ауд.")
    external_course_url: str | None = Field(default=None, max_length=500, description="Ссылка на курс (Moodle / Classroom)")
    assessment_type: str = Field(default="EXAM", description="Форма контроля (EXAM, CREDIT, DIFF_CREDIT, COURSE_PROJECT)")


class SubjectCreate(SubjectBase):
    pass


class SubjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    short_name: str | None = Field(default=None, min_length=1, max_length=40)
    semester: int | None = Field(default=None, ge=1, le=12)
    teacher_full_name: str | None = Field(default=None, max_length=150)
    teacher_email: EmailStr | str | None = Field(default=None, max_length=150)
    teacher_consultation_info: str | None = Field(default=None, max_length=255)
    external_course_url: str | None = Field(default=None, max_length=500)
    assessment_type: str | None = None
    is_archived: bool | None = None


class SubjectOut(SubjectBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    group_id: uuid.UUID
    is_archived: bool
    created_by: uuid.UUID
    created_at: datetime
    active_tasks_count: int = 0
