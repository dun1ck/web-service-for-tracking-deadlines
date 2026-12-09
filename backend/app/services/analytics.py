"""Сервис сводной матрицы успеваемости группы и экспорта ведомостей XLSX / CSV (п. 4.6.7, 4.13 ТЗ)."""

from __future__ import annotations

import csv
import io
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutils import as_aware, utcnow
from app.models import Group, StudentTask, Subgroup, SubgroupTaskDeadline, Subject, Task, User
from app.schemas.analytics import GroupMatrixOut, MatrixCellOut, MatrixStudentRow, MatrixTaskHeader

STATUS_RU = {
    "VERIFIED": "Зачтено",
    "SUBMITTED": "На проверке",
    "IN_PROGRESS": "В работе",
    "NOT_STARTED": "Не начато",
    "REJECTED": "На доработку",
    "OVERDUE": "Долг",
}


def build_group_matrix(
    db: Session,
    starosta: User,
    *,
    subject_id: uuid.UUID | None = None,
    subgroup_id: uuid.UUID | None = None,
) -> GroupMatrixOut:
    """Формирует матрицу «Студенты × Задания» с вычислением просрочек и общей успеваемости."""
    group = db.get(Group, starosta.group_id)
    group_name = group.name if group else "Группа"

    # Список активных заданий
    t_query = (
        select(Task, Subject.short_name)
        .join(Subject, Task.subject_id == Subject.id)
        .where(
            Subject.group_id == starosta.group_id,
            Task.is_archived.is_(False),
            Subject.is_archived.is_(False),
        )
    )
    if subject_id is not None:
        t_query = t_query.where(Task.subject_id == subject_id)
    t_query = t_query.order_by(Task.common_deadline.asc())
    task_rows = db.execute(t_query).all()

    task_headers = [
        MatrixTaskHeader(
            task_id=t.id,
            subject_id=t.subject_id,
            subject_short_name=short_name,
            title=t.title,
            common_deadline=as_aware(t.common_deadline),
            max_score=t.max_score,
        )
        for t, short_name in task_rows
    ]
    task_ids = [t.id for t, _ in task_rows]
    tasks_by_id = {t.id: t for t, _ in task_rows}

    # Список активных студентов
    s_query = select(User).where(
        User.group_id == starosta.group_id,
        User.role == "STUDENT",
        User.membership_status == "ACTIVE",
    )
    if subgroup_id is not None:
        s_query = s_query.where(User.subgroup_id == subgroup_id)
    s_query = s_query.order_by(User.roster_number.nulls_last(), User.full_name)
    students = list(db.scalars(s_query).all())

    sg_nums = {
        sg.id: sg.subgroup_number
        for sg in db.scalars(select(Subgroup).where(Subgroup.group_id == starosta.group_id)).all()
    }

    # Дедлайны подгрупп и карточки student_tasks
    subgroup_dl_map: dict[tuple[uuid.UUID, uuid.UUID], object] = {}
    st_map: dict[tuple[uuid.UUID, uuid.UUID], StudentTask] = {}

    if task_ids:
        for std in db.scalars(
            select(SubgroupTaskDeadline).where(SubgroupTaskDeadline.task_id.in_(task_ids))
        ).all():
            subgroup_dl_map[(std.task_id, std.subgroup_id)] = as_aware(std.subgroup_deadline)

        for st in db.scalars(
            select(StudentTask).where(StudentTask.task_id.in_(task_ids))
        ).all():
            st_map[(st.student_id, st.task_id)] = st

    now = utcnow()
    rows: list[MatrixStudentRow] = []
    verified_cells = 0

    for student in students:
        cells: list[MatrixCellOut] = []
        st_verified = 0
        st_overdue = 0

        for tid in task_ids:
            task = tasks_by_id[tid]
            st = st_map.get((student.id, tid))

            # Каскадный срок
            if st and st.personal_deadline:
                eff_dl = as_aware(st.personal_deadline)
            elif student.subgroup_id and (tid, student.subgroup_id) in subgroup_dl_map:
                eff_dl = subgroup_dl_map[(tid, student.subgroup_id)]
            else:
                eff_dl = as_aware(task.common_deadline)

            raw_status = st.status if st else "NOT_STARTED"
            is_overdue = raw_status != "VERIFIED" and eff_dl < now
            display_status = "OVERDUE" if (is_overdue and raw_status in ("NOT_STARTED", "IN_PROGRESS")) else raw_status

            if raw_status == "VERIFIED":
                st_verified += 1
                verified_cells += 1
            elif is_overdue:
                st_overdue += 1

            cells.append(
                MatrixCellOut(
                    task_id=tid,
                    status=display_status,
                    is_overdue=is_overdue,
                    variant_number=st.variant_number if st else None,
                    score=st.score if st else None,
                    submission_url=st.submission_url if st else None,
                )
            )

        rows.append(
            MatrixStudentRow(
                student_id=student.id,
                full_name=student.full_name,
                roster_number=student.roster_number,
                subgroup_number=sg_nums.get(student.subgroup_id) if student.subgroup_id else None,
                verified_count=st_verified,
                overdue_count=st_overdue,
                total_tasks=len(task_ids),
                cells=cells,
            )
        )

    total_cells = len(students) * len(task_ids)
    completion_rate = round((verified_cells / total_cells) * 100, 1) if total_cells > 0 else 0.0

    return GroupMatrixOut(
        group_name=group_name,
        total_students=len(students),
        total_tasks=len(task_ids),
        verified_cells=verified_cells,
        total_cells=total_cells,
        completion_rate=completion_rate,
        tasks=task_headers,
        rows=rows,
    )


def export_matrix_csv(matrix: GroupMatrixOut) -> bytes:
    """Экспортирует матрицу успеваемости в CSV с UTF-8 BOM (корректно открывается в Excel)."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")

    header = ["№", "ФИО студента", "ПГ"]
    for t in matrix.tasks:
        header.append(f"{t.subject_short_name}: {t.title}")
    header.extend(["Зачтено", "Долги"])
    writer.writerow(header)

    for row in matrix.rows:
        line = [row.roster_number or "", row.full_name, row.subgroup_number or ""]
        for cell in row.cells:
            label = STATUS_RU.get(cell.status, cell.status)
            if cell.score is not None:
                label = f"{label} ({cell.score})"
            line.append(label)
        line.extend([f"{row.verified_count}/{row.total_tasks}", row.overdue_count])
        writer.writerow(line)

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_matrix_xlsx(matrix: GroupMatrixOut) -> bytes:
    """Экспортирует ведомость успеваемости группы в оформленный Excel (.xlsx)."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ведомость группы"

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

    fill_ok = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    fill_warn = PatternFill(start_color="FEF9C3", end_color="FEF9C3", fill_type="solid")
    fill_bad = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

    ws["A1"] = f"Study Pulse — Матрица успеваемости группы {matrix.group_name} (Успеваемость: {matrix.completion_rate}%)"
    ws["A1"].font = Font(name="Segoe UI", size=12, bold=True, color="0F172A")

    headers = ["№", "ФИО студента", "ПГ"] + [f"{t.subject_short_name}: {t.title}" for t in matrix.tasks] + ["Зачтено", "Долги"]
    for col_idx, text in enumerate(headers, start=1):
        c = ws.cell(row=3, column=col_idx, value=text)
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for r_idx, row in enumerate(matrix.rows, start=4):
        ws.cell(row=r_idx, column=1, value=row.roster_number or "—").alignment = Alignment(horizontal="center")
        ws.cell(row=r_idx, column=2, value=row.full_name)
        ws.cell(row=r_idx, column=3, value=row.subgroup_number or "—").alignment = Alignment(horizontal="center")

        for c_offset, cell in enumerate(row.cells, start=4):
            label = STATUS_RU.get(cell.status, cell.status)
            if cell.score is not None:
                label = f"{label} ({cell.score})"
            xc = ws.cell(row=r_idx, column=c_offset, value=label)
            xc.alignment = Alignment(horizontal="center")
            if cell.status == "VERIFIED":
                xc.fill = fill_ok
            elif cell.status == "SUBMITTED":
                xc.fill = fill_warn
            elif cell.status in ("OVERDUE", "REJECTED"):
                xc.fill = fill_bad

        ws.cell(row=r_idx, column=4 + len(matrix.tasks), value=f"{row.verified_count}/{row.total_tasks}").alignment = Alignment(horizontal="center")
        ws.cell(row=r_idx, column=5 + len(matrix.tasks), value=row.overdue_count).alignment = Alignment(horizontal="center")

    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["C"].width = 8
    for idx in range(len(matrix.tasks)):
        col_letter = openpyxl.utils.get_column_letter(4 + idx)
        ws.column_dimensions[col_letter].width = 20

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
