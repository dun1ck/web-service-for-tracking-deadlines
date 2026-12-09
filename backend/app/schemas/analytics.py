"""Pydantic-схемы для сводной матрицы успеваемости группы и аналитики (п. 4.6.7, 4.13 ТЗ)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class MatrixTaskHeader(BaseModel):
    task_id: uuid.UUID
    subject_id: uuid.UUID
    subject_short_name: str
    title: str
    common_deadline: datetime
    max_score: Decimal | None = None


class MatrixCellOut(BaseModel):
    task_id: uuid.UUID
    status: str
    is_overdue: bool
    variant_number: int | None = None
    score: Decimal | None = None
    submission_url: str | None = None


class MatrixStudentRow(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roster_number: int | None = None
    subgroup_number: int | None = None
    verified_count: int
    overdue_count: int
    total_tasks: int
    cells: list[MatrixCellOut]


class GroupMatrixOut(BaseModel):
    group_name: str
    total_students: int
    total_tasks: int
    verified_cells: int
    total_cells: int
    completion_rate: float
    tasks: list[MatrixTaskHeader]
    rows: list[MatrixStudentRow]
