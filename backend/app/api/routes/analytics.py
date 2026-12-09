"""REST API эндпоинты аналитики, матрицы успеваемости и экспорта ведомостей (п. 4.6.7, 4.13 ТЗ)."""

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import require_starosta
from app.core.database import get_db
from app.models import User
from app.schemas.analytics import GroupMatrixOut
from app.services.analytics import build_group_matrix, export_matrix_csv, export_matrix_xlsx

router = APIRouter(prefix="/analytics", tags=["Файлы и Аналитика"])


@router.get(
    "/matrix",
    response_model=GroupMatrixOut,
    summary="Сводная матрица успеваемости группы (только староста)",
)
def get_group_matrix_endpoint(
    subject_id: uuid.UUID | None = Query(default=None),
    subgroup_id: uuid.UUID | None = Query(default=None),
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> GroupMatrixOut:
    return build_group_matrix(db, starosta, subject_id=subject_id, subgroup_id=subgroup_id)


@router.get(
    "/export.csv",
    summary="Выгрузка ведомости успеваемости группы в CSV (только староста)",
)
def export_matrix_csv_endpoint(
    subject_id: uuid.UUID | None = Query(default=None),
    subgroup_id: uuid.UUID | None = Query(default=None),
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> Response:
    matrix = build_group_matrix(db, starosta, subject_id=subject_id, subgroup_id=subgroup_id)
    content = export_matrix_csv(matrix)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="study_pulse_matrix.csv"'},
    )


@router.get(
    "/export.xlsx",
    summary="Выгрузка ведомости успеваемости группы в Excel XLSX (только староста)",
)
def export_matrix_xlsx_endpoint(
    subject_id: uuid.UUID | None = Query(default=None),
    subgroup_id: uuid.UUID | None = Query(default=None),
    starosta: User = Depends(require_starosta),
    db: Session = Depends(get_db),
) -> Response:
    matrix = build_group_matrix(db, starosta, subject_id=subject_id, subgroup_id=subgroup_id)
    content = export_matrix_xlsx(matrix)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="study_pulse_matrix.xlsx"'},
    )
