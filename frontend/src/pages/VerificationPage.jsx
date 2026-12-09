import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

const MATRIX_STATUS_LABELS = {
  VERIFIED: 'Зачтено',
  SUBMITTED: 'Проверить',
  IN_PROGRESS: 'В работе',
  NOT_STARTED: 'Не начато',
  REJECTED: 'Доработка',
  OVERDUE: 'Долг',
};

export default function VerificationPage() {
  const { user } = useAuth();
  const isStarosta = user?.role === 'STAROSTA';

  const [tab, setTab] = useState('queue'); // queue | matrix | reports
  const [pendingWorks, setPendingWorks] = useState([]);
  const [pendingMembers, setPendingMembers] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [matrixSubjectId, setMatrixSubjectId] = useState('');
  const [matrix, setMatrix] = useState(null);
  const [errorReports, setErrorReports] = useState([]);
  const [resolveComments, setResolveComments] = useState({});
  const [group, setGroup] = useState(null);
  const [scores, setScores] = useState({});
  const [comments, setComments] = useState({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    if (!isStarosta) {
      setLoading(false);
      return;
    }
    try {
      setLoading(true);
      const [works, members, grp, subjs, mat, reps] = await Promise.all([
        api.getPendingVerifications(),
        api.getGroupMembers('PENDING'),
        api.getMyGroup(),
        api.getSubjects(),
        api.getGroupMatrix(matrixSubjectId || undefined),
        api.getTaskErrorReports(),
      ]);
      setPendingWorks(works);
      setPendingMembers(members);
      setGroup(grp);
      setSubjects(subjs);
      setMatrix(mat);
      setErrorReports(reps);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [isStarosta, matrixSubjectId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!isStarosta) {
    return (
      <section className="card">
        <h2>Старостат и матрица успеваемости</h2>
        <p className="muted">Этот раздел доступен только старосте учебной группы.</p>
      </section>
    );
  }

  const handleVerify = async (item, decision) => {
    setMessage('');
    setError('');
    try {
      const scoreVal = scores[item.student_task_id];
      await api.verifyStudentTask(item.task_id, item.student_id, {
        status: decision,
        score: scoreVal !== undefined && scoreVal !== '' ? Number(scoreVal) : null,
        verification_comment: comments[item.student_task_id] || null,
      });
      setMessage(
        decision === 'VERIFIED'
          ? `Работа «${item.task_title}» (${item.student_full_name}) отмечена как «Зачтено»`
          : `Работа «${item.task_title}» возвращена на доработку`,
      );
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleApproveMember = async (memberId) => {
    try {
      await api.approveMember(memberId, { subgroup_number: 1 });
      setMessage('Студент подтверждён и добавлен в группу');
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleExport = async (fmt) => {
    try {
      await api.downloadMatrixExport(fmt, matrixSubjectId || undefined);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleResolveReport = async (reportId) => {
    try {
      await api.resolveTaskErrorReport(reportId, resolveComments[reportId]);
      setMessage('Сообщение об ошибке закрыто, студент уведомлён');
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const openReportsCount = errorReports.filter((r) => r.status === 'OPEN').length;

  return (
    <div className="dashboard-stack">
      <section className="card">
        <div className="section-head">
          <div>
            <h2>Старостат и аналитика группы</h2>
            {group?.invite_code && (
              <p className="muted">
                Группа: <strong>{group.name}</strong> • Инвайт-код: <code>{group.invite_code}</code>
              </p>
            )}
          </div>
          <div className="tabs" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className={`tab-btn ${tab === 'queue' ? 'active' : ''}`}
              onClick={() => setTab('queue')}
            >
              На проверку ({pendingWorks.length})
            </button>
            <button
              type="button"
              className={`tab-btn ${tab === 'matrix' ? 'active' : ''}`}
              onClick={() => setTab('matrix')}
            >
              Матрица группы
            </button>
            <button
              type="button"
              className={`tab-btn ${tab === 'reports' ? 'active' : ''}`}
              onClick={() => setTab('reports')}
            >
              Ошибки ({openReportsCount})
            </button>
          </div>
        </div>

        {error && <div className="alert error">{error}</div>}
        {message && <div className="alert success">{message}</div>}

        {loading ? (
          <p className="muted">Загрузка данных старостата...</p>
        ) : tab === 'queue' ? (
          pendingWorks.length === 0 ? (
            <p className="muted">Нет работ, ожидающих подтверждения старостой.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Предмет / Задание</th>
                    <th>Студент</th>
                    <th>Вар.</th>
                    <th>Работа</th>
                    <th>Оценка и комментарий</th>
                    <th>Решение</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingWorks.map((item) => (
                    <tr key={item.student_task_id}>
                      <td>
                        <span className="pill">{item.subject_short_name}</span>{' '}
                        <Link to={`/tasks/${item.task_id}`}>{item.task_title}</Link>
                      </td>
                      <td>{item.student_full_name}</td>
                      <td>№{item.variant_number ?? '—'}</td>
                      <td>
                        {item.submission_url ? (
                          <a href={item.submission_url} target="_blank" rel="noreferrer">
                            Ссылка
                          </a>
                        ) : (
                          '—'
                        )}
                      </td>
                      <td>
                        <div className="inline-controls">
                          <input
                            type="number"
                            step="0.5"
                            min="0"
                            max={item.max_score || 10}
                            placeholder="Балл"
                            value={scores[item.student_task_id] ?? ''}
                            onChange={(e) =>
                              setScores((p) => ({ ...p, [item.student_task_id]: e.target.value }))
                            }
                            style={{ width: '70px' }}
                          />
                          <input
                            placeholder="Комментарий"
                            value={comments[item.student_task_id] ?? ''}
                            onChange={(e) =>
                              setComments((p) => ({ ...p, [item.student_task_id]: e.target.value }))
                            }
                          />
                        </div>
                      </td>
                      <td>
                        <div className="inline-controls">
                          <button
                            type="button"
                            className="btn small success"
                            onClick={() => handleVerify(item, 'VERIFIED')}
                          >
                            Зачтено
                          </button>
                          <button
                            type="button"
                            className="btn small danger"
                            onClick={() => handleVerify(item, 'REJECTED')}
                          >
                            Отклонить
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : tab === 'matrix' ? (
          <div>
            <div className="section-head" style={{ marginBottom: '0.75rem' }}>
              <div className="inline-controls">
                <select
                  value={matrixSubjectId}
                  onChange={(e) => setMatrixSubjectId(e.target.value)}
                >
                  <option value="">Все дисциплины</option>
                  {subjects.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.short_name} — {s.name}
                    </option>
                  ))}
                </select>
                {matrix && (
                  <span className="badge status-verified">
                    Успеваемость группы: {matrix.completion_rate}% ({matrix.verified_cells}/
                    {matrix.total_cells})
                  </span>
                )}
              </div>
              <div className="inline-controls">
                <button type="button" className="btn small primary" onClick={() => handleExport('xlsx')}>
                  Скачать XLSX
                </button>
                <button type="button" className="btn small secondary" onClick={() => handleExport('csv')}>
                  Скачать CSV
                </button>
              </div>
            </div>
            {!matrix || matrix.rows.length === 0 ? (
              <p className="muted">Нет подтверждённых студентов или заданий для построения матрицы.</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>№</th>
                      <th>Студент</th>
                      <th>ПГ</th>
                      {matrix.tasks.map((t) => (
                        <th key={t.task_id}>
                          <Link to={`/tasks/${t.task_id}`}>
                            {t.subject_short_name} · {t.title}
                          </Link>
                        </th>
                      ))}
                      <th>Зачтено</th>
                      <th>Долги</th>
                    </tr>
                  </thead>
                  <tbody>
                    {matrix.rows.map((row) => (
                      <tr key={row.student_id}>
                        <td>{row.roster_number ?? '—'}</td>
                        <td>
                          <strong>{row.full_name}</strong>
                        </td>
                        <td>ПГ-{row.subgroup_number ?? '—'}</td>
                        {row.cells.map((cell) => (
                          <td key={cell.task_id}>
                            <span
                              className={`badge status-${
                                cell.status === 'OVERDUE' ? 'rejected' : cell.status.toLowerCase()
                              }`}
                            >
                              {MATRIX_STATUS_LABELS[cell.status] || cell.status}
                              {cell.score != null ? ` (${cell.score})` : ''}
                            </span>
                          </td>
                        ))}
                        <td>
                          <strong>
                            {row.verified_count}/{row.total_tasks}
                          </strong>
                        </td>
                        <td>
                          {row.overdue_count > 0 ? (
                            <span className="badge urgent">{row.overdue_count}</span>
                          ) : (
                            '0'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : errorReports.length === 0 ? (
          <p className="muted">Сообщений об ошибках в заданиях пока нет.</p>
        ) : (
          <div className="list-stack">
            {errorReports.map((rep) => (
              <div key={rep.id} className="announcement-card">
                <div className="ann-badges">
                  <span className={`badge ${rep.status === 'OPEN' ? 'urgent' : 'status-verified'}`}>
                    {rep.status === 'OPEN' ? 'Открыто' : 'Решено'}
                  </span>
                  <Link to={`/tasks/${rep.task_id}`}>
                    <strong>{rep.task_title || 'Задание'}</strong>
                  </Link>
                  <span className="muted">от {rep.reporter_name}</span>
                </div>
                <p className="ann-body">{rep.message}</p>
                {rep.status === 'OPEN' ? (
                  <div className="inline-controls">
                    <input
                      placeholder="Комментарий о решении (необязательно)"
                      value={resolveComments[rep.id] ?? ''}
                      onChange={(e) =>
                        setResolveComments((p) => ({ ...p, [rep.id]: e.target.value }))
                      }
                      style={{ flex: 1 }}
                    />
                    <button
                      type="button"
                      className="btn small success"
                      onClick={() => handleResolveReport(rep.id)}
                    >
                      Отметить решённым
                    </button>
                  </div>
                ) : (
                  rep.resolution_comment && (
                    <div className="muted">Решение: {rep.resolution_comment}</div>
                  )
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {pendingMembers.length > 0 && (
        <section className="card">
          <h3>Заявки студентов на вступление ({pendingMembers.length})</h3>
          <div className="list-stack">
            {pendingMembers.map((m) => (
              <div key={m.id} className="task-row-card">
                <div>
                  <strong>{m.full_name}</strong> <span className="muted">({m.email})</span>
                </div>
                <button
                  type="button"
                  className="btn small primary"
                  onClick={() => handleApproveMember(m.id)}
                >
                  Подтвердить в подгруппу 1
                </button>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
