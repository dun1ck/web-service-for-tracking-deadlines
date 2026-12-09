"""Pydantic-схемы для заданий, дедлайнов и вариантов (Карточки 1, 2, 3, п. 4.2.4, 4.2.5 ТЗ)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

WORK_TYPES = {"LAB", "PRACTICE", "COURSEWORK", "TEST", "EXAM", "ESSAY", "OTHER"}
DISTRIBUTION_MODES = {"BY_ROSTER", "RANDOM", "MANUAL"}
TASK_STATUSES = {"NOT_STARTED", "IN_PROGRESS", "SUBMITTED", "VERIFIED", "REJECTED", "EXPIRED"}
URGENCY_LEVELS = {"CRITICAL", "HIGH", "NORMAL", "LOW"}
DEADLINE_SOURCES = {"PERSONAL", "SUBGROUP", "COMMON"}


# --- Subgroup Deadline ---
class SubgroupDeadlineSet(BaseModel):
    subgroup_id: uuid.UUID
    subgroup_deadline: datetime
    reason: str | None = Field(default=None, max_length=255)


class SubgroupDeadlineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    subgroup_id: uuid.UUID
    subgroup_number: int | None = None
    subgroup_deadline: datetime
    reason: str | None = None
    updated_at: datetime


# --- Personal Deadline ---
class PersonalDeadlineSet(BaseModel):
    student_id: uuid.UUID
    personal_deadline: datetime
    reason: str = Field(..., min_length=3, max_length=255, description="Обоснование персонального дедлайна (справка и т.д.)")


# --- Student Task / Variant ---
class StudentTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    student_id: uuid.UUID
    student_full_name: str | None = None
    roster_number: int | None = None
    subgroup_number: int | None = None
    variant_number: int | None = None
    variant_locked: bool = True
    status: str = "NOT_STARTED"
    effective_deadline: datetime
    deadline_source: str = "COMMON"
    days_remaining: float
    hours_remaining: float
    is_overdue: bool
    urgency_level: str
    personal_deadline: datetime | None = None
    personal_deadline_reason: str | None = None
    student_reminder_at: datetime | None = None
    student_personal_note: str | None = None
    submission_url: str | None = None
    submitted_at: datetime | None = None
    score: Decimal | None = None
    verified_at: datetime | None = None
    verification_comment: str | None = None


# --- Task Base & CRUD ---
class TaskBase(BaseModel):
    title: str = Field(..., min_length=2, max_length=255, description="Название задания")
    work_type: str = Field(default="LAB", description="Тип работы: LAB, PRACTICE, COURSEWORK, TEST, EXAM, ESSAY, OTHER")
    description: str | None = Field(default=None, description="Подробное описание задания")
    grading_criteria: str | None = Field(default=None, description="Критерии оценки")
    external_links: str | None = Field(default=None, description="Ссылки на методички и материалы")
    common_deadline: datetime = Field(..., description="Базовый общий дедлайн группы")
    variants_count: int = Field(default=1, ge=1, le=100, description="Количество вариантов задания")
    variant_distribution_mode: str = Field(default="BY_ROSTER", description="Режим распределения: BY_ROSTER, RANDOM, MANUAL")
    random_seed: int | None = Field(default=None, description="Сид генератора случайных чисел для RANDOM")
    max_score: Decimal | None = Field(default=Decimal("10.00"), ge=0, le=100)


class TaskCreate(TaskBase):
    subject_id: uuid.UUID
    auto_distribute_variants: bool = Field(default=True, description="Автоматически распределить варианты и создать карточки студентам")


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    work_type: str | None = None
    description: str | None = None
    grading_criteria: str | None = None
    external_links: str | None = None
    common_deadline: datetime | None = None
    variants_count: int | None = Field(default=None, ge=1, le=100)
    variant_distribution_mode: str | None = None
    max_score: Decimal | None = None
    is_archived: bool | None = None


class TaskOut(TaskBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID
    subject_name: str | None = None
    subject_short_name: str | None = None
    is_archived: bool
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    effective_deadline: datetime | None = None
    urgency_level: str | None = None
    is_overdue: bool = False
    my_task: StudentTaskOut | None = None


class TaskDetailOut(TaskOut):
    subgroup_deadlines: list[SubgroupDeadlineOut] = []
    status_summary: dict[str, int] = {}
    student_tasks: list[StudentTaskOut] | None = None


# --- Action Requests ---
class StudentNotesUpdate(BaseModel):
    student_reminder_at: datetime | None = None
    student_personal_note: str | None = Field(default=None, max_length=500)


class StudentSubmitRequest(BaseModel):
    submission_url: str = Field(..., min_length=3, max_length=500, description="Ссылка на выполненную работу (GitHub, Google Drive и т.д.)")


class StudentStatusUpdate(BaseModel):
    status: str = Field(..., description="Этап работы: NOT_STARTED или IN_PROGRESS")


class PendingVerificationItem(BaseModel):
    student_task_id: uuid.UUID
    task_id: uuid.UUID
    task_title: str
    subject_short_name: str
    student_id: uuid.UUID
    student_full_name: str
    roster_number: int | None = None
    variant_number: int | None = None
    submission_url: str | None = None
    submitted_at: datetime | None = None
    max_score: Decimal | None = None


class StarostaVerifyRequest(BaseModel):
    status: str = Field(..., description="VERIFIED или REJECTED")
    score: Decimal | None = Field(default=None, ge=0, le=100, description="Оценка (до max_score)")
    verification_comment: str | None = Field(default=None, max_length=500, description="Комментарий старосты/преподавателя")


class ReassignVariantRequest(BaseModel):
    student_id: uuid.UUID
    variant_number: int = Field(..., ge=1, le=100)
    lock_variant: bool = True


class RedistributeVariantsRequest(BaseModel):
    distribution_mode: str | None = None
    variants_count: int | None = Field(default=None, ge=1, le=100)
    force_override_locked: bool = Field(default=False, description="Принудительно перезаписать даже зафиксированные варианты (для несданных работ)")


class TaskErrorReportCreate(BaseModel):
    message: str = Field(..., min_length=5, max_length=2000, description="Описание ошибки или неточности в задании")


class TaskErrorReportResolve(BaseModel):
    resolution_comment: str | None = Field(default=None, max_length=500, description="Комментарий старосты о решении")


class TaskErrorReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID
    task_title: str | None = None
    reporter_id: uuid.UUID
    reporter_name: str | None = None
    message: str
    status: str
    resolution_comment: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None
