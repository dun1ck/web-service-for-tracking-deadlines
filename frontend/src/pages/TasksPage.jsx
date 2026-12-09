import { useCallback, useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

const STATUS_LABELS = {
  NOT_STARTED: 'Не начато',
  IN_PROGRESS: 'В работе',
  SUBMITTED: 'Сдано на проверку',
  VERIFIED: 'Зачтено',
  REJECTED: 'На доработку',
  EXPIRED: 'Просрочено',
};

export function TasksListPage() {
  const { user } = useAuth();
  const isStarosta = user?.role === 'STAROSTA';
  const [searchParams] = useSearchParams();
  const initialSubject = searchParams.get('subject') || '';

  const [tasks, setTasks] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [filterSubject, setFilterSubject] = useState(initialSubject);
  const [viewMode, setViewMode] = useState('list'); // list | kanban
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Форма нового задания
  const [subjectId, setSubjectId] = useState(initialSubject);
  const [title, setTitle] = useState('');
  const [workType, setWorkType] = useState('LAB');
  const [deadline, setDeadline] = useState('');
  const [variantsCount, setVariantsCount] = useState(10);
  const [distMode, setDistMode] = useState('BY_ROSTER');

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const [tList, sList] = await Promise.all([
        api.getTasks(filterSubject || undefined),
        api.getSubjects(),
      ]);
      setTasks(tList);
      setSubjects(sList);
      if (!subjectId && sList.length > 0) setSubjectId(sList[0].id);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [filterSubject, subjectId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setError('');
    try {
      await api.createTask({
        subject_id: subjectId,
        title,
        work_type: workType,
        common_deadline: new Date(deadline).toISOString(),
        variants_count: Number(variantsCount),
        variant_distribution_mode: distMode,
        auto_distribute_variants: true,
      });
      setTitle('');
      setDeadline('');
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h2>Все задания семестра</h2>
          <p className="muted">Каскадный приоритет дедлайнов и двухэтапная сдача работ.</p>
        </div>
        <div className="inline-controls">
          <div className="tabs" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className={`tab-btn ${viewMode === 'list' ? 'active' : ''}`}
              onClick={() => setViewMode('list')}
            >
              Список
            </button>
            <button
              type="button"
              className={`tab-btn ${viewMode === 'kanban' ? 'active' : ''}`}
              onClick={() => setViewMode('kanban')}
            >
              Канбан
            </button>
          </div>
          <select value={filterSubject} onChange={(e) => setFilterSubject(e.target.value)}>
            <option value="">Все дисциплины</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.short_name} — {s.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && <div className="alert error">{error}</div>}

      {isStarosta && subjects.length > 0 && (
        <form onSubmit={handleCreate} className="create-box">
          <h3>Создать задание</h3>
          <div className="grid-2">
            <select required value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.short_name} — {s.name}
                </option>
              ))}
            </select>
            <input
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Название (например: Лабораторная №3)"
            />
            <input
              type="datetime-local"
              required
              value={deadline}
              onChange={(e) => setDeadline(e.target.value)}
            />
            <div className="inline-controls">
              <select value={workType} onChange={(e) => setWorkType(e.target.value)}>
                <option value="LAB">Лабораторная</option>
                <option value="PRACTICE">Практическая</option>
                <option value="COURSEWORK">Курсовая</option>
                <option value="TEST">Тест</option>
              </select>
              <input
                type="number"
                min="1"
                max="100"
                value={variantsCount}
                onChange={(e) => setVariantsCount(e.target.value)}
                title="Количество вариантов"
                style={{ width: '80px' }}
              />
              <select value={distMode} onChange={(e) => setDistMode(e.target.value)}>
                <option value="BY_ROSTER">По списку</option>
                <option value="RANDOM">Случайно</option>
                <option value="MANUAL">Вручную</option>
              </select>
              <button type="submit" className="btn primary">
                Добавить
              </button>
            </div>
          </div>
        </form>
      )}

      {loading ? (
        <p className="muted">Загрузка заданий...</p>
      ) : tasks.length === 0 ? (
        <p className="muted">Заданий пока нет.</p>
      ) : viewMode === 'kanban' ? (
        <div className="kanban-board">
          {[
            ['NOT_STARTED', 'Не начато'],
            ['IN_PROGRESS', 'В работе'],
            ['SUBMITTED', 'На проверке'],
            ['VERIFIED', 'Зачтено'],
            ['REJECTED', 'На доработку'],
          ].map(([colStatus, colTitle]) => {
            const colTasks = tasks.filter((t) => (t.my_task?.status || 'NOT_STARTED') === colStatus);
            return (
              <div key={colStatus} className="kanban-col">
                <div className="kanban-col-head">
                  <strong>{colTitle}</strong>
                  <span className="badge">{colTasks.length}</span>
                </div>
                <div className="list-stack">
                  {colTasks.map((task) => {
                    const dl = task.effective_deadline || task.common_deadline;
                    return (
                      <Link key={task.id} to={`/tasks/${task.id}`} className="kanban-card">
                        <div className="ann-badges">
                          <span className="pill">{task.subject_short_name}</span>
                          {task.urgency_level && (
                            <span className={`badge urgency-${task.urgency_level.toLowerCase()}`}>
                              {task.urgency_level}
                            </span>
                          )}
                        </div>
                        <div className="kanban-card-title">{task.title}</div>
                        <div className="task-row-meta">
                          <span>{new Date(dl).toLocaleDateString('ru-RU')}</span>
                          {task.my_task?.variant_number && (
                            <span>• Вар. №{task.my_task.variant_number}</span>
                          )}
                        </div>
                      </Link>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="list-stack">
          {tasks.map((task) => {
            const dl = task.effective_deadline || task.common_deadline;
            const st = task.my_task;
            return (
              <Link key={task.id} to={`/tasks/${task.id}`} className="task-row-card">
                <div className="task-row-main">
                  <div className="task-row-title">
                    <span className="pill">{task.subject_short_name}</span>
                    <strong>{task.title}</strong>
                  </div>
                  <div className="task-row-meta">
                    <span>Дедлайн: {new Date(dl).toLocaleString('ru-RU')}</span>
                    {st && <span>• Вариант №{st.variant_number ?? '—'}</span>}
                    {st?.score != null && <span>• Оценка: {st.score}</span>}
                  </div>
                </div>
                <div className="task-row-badges">
                  {task.urgency_level && (
                    <span className={`badge urgency-${task.urgency_level.toLowerCase()}`}>
                      {task.urgency_level}
                    </span>
                  )}
                  {st && (
                    <span className={`badge status-${st.status.toLowerCase()}`}>
                      {STATUS_LABELS[st.status] || st.status}
                    </span>
                  )}
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function TaskDetailPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const isStarosta = user?.role === 'STAROSTA';

  const [task, setTask] = useState(null);
  const [files, setFiles] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [submissionUrl, setSubmissionUrl] = useState('');
  const [scores, setScores] = useState({});
  const [comments, setComments] = useState({});
  const [showErrorForm, setShowErrorForm] = useState(false);
  const [errorReportText, setErrorReportText] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const loadDetail = useCallback(async () => {
    try {
      const [data, taskFiles] = await Promise.all([
        api.getTaskDetail(id),
        api.getFiles({ task_id: id }),
      ]);
      setTask(data);
      setFiles(taskFiles);
      if (data.my_task?.submission_url) {
        setSubmissionUrl(data.my_task.submission_url);
      }
      setError('');
    } catch (err) {
      setError(err.message);
    }
  }, [id]);

  const handleUploadFile = async (e, asSubmission) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setMessage('');
    setError('');
    try {
      const uploaded = await api.uploadFile({ file, taskId: id, asSubmission });
      setMessage(
        `Файл «${uploaded.original_filename}» проверен (${uploaded.antivirus_status}) и загружен!`,
      );
      await loadDetail();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const handleDownloadFile = async (f) => {
    try {
      await api.downloadFile(f.id, f.original_filename);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDeleteFile = async (fileId) => {
    try {
      await api.deleteFile(fileId);
      setMessage('Файл удалён');
      await loadDetail();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSendErrorReport = async (e) => {
    e.preventDefault();
    setMessage('');
    setError('');
    try {
      await api.createTaskErrorReport(id, errorReportText);
      setErrorReportText('');
      setShowErrorForm(false);
      setMessage('Сообщение об ошибке отправлено старосте!');
    } catch (err) {
      setError(err.message);
    }
  };

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  const handleStageChange = async (newStatus) => {
    setMessage('');
    setError('');
    try {
      await api.updateMyStatus(id, newStatus);
      setMessage('Этап выполнения обновлён');
      await loadDetail();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSubmitWork = async (e) => {
    e.preventDefault();
    setMessage('');
    setError('');
    try {
      await api.submitTask(id, submissionUrl);
      setMessage('Этап 1 выполнен: работа отправлена на проверку старосте!');
      await loadDetail();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleVerify = async (studentId, decision) => {
    setMessage('');
    setError('');
    try {
      const scoreVal = scores[studentId];
      await api.verifyStudentTask(id, studentId, {
        status: decision,
        score: scoreVal !== undefined && scoreVal !== '' ? Number(scoreVal) : null,
        verification_comment: comments[studentId] || null,
      });
      setMessage(
        decision === 'VERIFIED'
          ? 'Этап 2 выполнен: статус «Зачтено» подтверждён!'
          : 'Работа возвращена студенту на доработку',
      );
      await loadDetail();
    } catch (err) {
      setError(err.message);
    }
  };

  if (error && !task) return <section className="card alert error">{error}</section>;
  if (!task) return <section className="card">Загрузка карточки задания...</section>;

  const my = task.my_task;

  return (
    <div className="dashboard-stack">
      <section className="card">
        <div className="section-head">
          <div>
            <div className="ann-badges">
              <span className="pill">{task.subject_short_name}</span>
              <span className="badge">{task.work_type}</span>
              {task.urgency_level && (
                <span className={`badge urgency-${task.urgency_level.toLowerCase()}`}>
                  {task.urgency_level}
                </span>
              )}
            </div>
            <h2>{task.title}</h2>
          </div>
          <Link to="/tasks" className="btn secondary">
            ← К списку заданий
          </Link>
        </div>

        {task.description && <p>{task.description}</p>}
        <p className="muted">
          Действующий дедлайн:{' '}
          <strong>{new Date(task.effective_deadline || task.common_deadline).toLocaleString('ru-RU')}</strong>{' '}
          • Вариантов: {task.variants_count} ({task.variant_distribution_mode})
          {task.max_score != null && ` • Макс. балл: ${task.max_score}`}
        </p>

        {error && <div className="alert error">{error}</div>}
        {message && <div className="alert success">{message}</div>}

        <div className="create-box">
          <div className="section-head" style={{ marginBottom: '0.5rem' }}>
            <h3>Методические материалы и файлы (до 50 МБ, проверка архивов)</h3>
            {isStarosta && (
              <label className="btn small secondary" style={{ cursor: 'pointer' }}>
                {uploading ? 'Проверка...' : '+ Загрузить методичку'}
                <input
                  type="file"
                  hidden
                  disabled={uploading}
                  onChange={(e) => handleUploadFile(e, false)}
                />
              </label>
            )}
          </div>
          {files.filter((f) => !f.student_task_id).length === 0 ? (
            <p className="muted">Методических файлов пока нет.</p>
          ) : (
            <div className="list-stack">
              {files
                .filter((f) => !f.student_task_id)
                .map((f) => (
                  <div key={f.id} className="task-row-card">
                    <div>
                      <strong>{f.original_filename}</strong>
                      <div className="task-row-meta">
                        <span>{(f.size_bytes / 1024).toFixed(1)} КБ</span>
                        <span>• Антивирус: {f.antivirus_status}</span>
                        {f.is_archive && (
                          <span>
                            • Архив (вложенность: {f.archive_nesting_level}, распаковано:{' '}
                            {((f.unpacked_size_bytes || 0) / 1024).toFixed(1)} КБ)
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="inline-controls">
                      <button
                        type="button"
                        className="btn small secondary"
                        onClick={() => handleDownloadFile(f)}
                      >
                        Скачать
                      </button>
                      {isStarosta && (
                        <button
                          type="button"
                          className="btn small danger"
                          onClick={() => handleDeleteFile(f.id)}
                        >
                          Удалить
                        </button>
                      )}
                    </div>
                  </div>
                ))}
            </div>
          )}
        </div>

        {my && (
          <div className="create-box">
            <div className="section-head" style={{ marginBottom: '0.5rem' }}>
              <h3>Двухэтапная сдача работы</h3>
              {my.status !== 'VERIFIED' && (
                <label className="btn small secondary" style={{ cursor: 'pointer' }}>
                  {uploading ? 'Проверка...' : '📎 Прикрепить файл отчёта'}
                  <input
                    type="file"
                    hidden
                    disabled={uploading}
                    onChange={(e) => handleUploadFile(e, true)}
                  />
                </label>
              )}
            </div>
            {files.filter((f) => f.student_task_id === my.id).length > 0 && (
              <div className="list-stack" style={{ marginBottom: '0.75rem' }}>
                {files
                  .filter((f) => f.student_task_id === my.id)
                  .map((f) => (
                    <div key={f.id} className="task-row-card">
                      <div>
                        <strong>{f.original_filename}</strong>{' '}
                        <span className="badge status-verified">✓ {f.antivirus_status}</span>
                      </div>
                      <div className="inline-controls">
                        <button
                          type="button"
                          className="btn small secondary"
                          onClick={() => handleDownloadFile(f)}
                        >
                          Скачать
                        </button>
                        <button
                          type="button"
                          className="btn small danger"
                          onClick={() => handleDeleteFile(f.id)}
                        >
                          Удалить
                        </button>
                      </div>
                    </div>
                  ))}
              </div>
            )}
            <p>
              Ваш вариант: <strong>№{my.variant_number ?? '—'}</strong> • Текущий статус:{' '}
              <span className={`badge status-${my.status.toLowerCase()}`}>
                {STATUS_LABELS[my.status] || my.status}
              </span>
              {my.score != null && (
                <>
                  {' '}
                  • Оценка: <strong>{my.score}</strong>
                </>
              )}
            </p>
            {my.verification_comment && (
              <div className="alert info">Комментарий старосты: {my.verification_comment}</div>
            )}

            {my.status !== 'VERIFIED' && (
              <>
                <div className="inline-controls" style={{ marginBottom: '0.75rem' }}>
                  <button
                    type="button"
                    className="btn small secondary"
                    onClick={() => handleStageChange('IN_PROGRESS')}
                  >
                    Взять в работу
                  </button>
                  <button
                    type="button"
                    className="btn small secondary"
                    onClick={() => handleStageChange('NOT_STARTED')}
                  >
                    Сбросить в «Не начато»
                  </button>
                </div>
                <form onSubmit={handleSubmitWork} className="inline-controls">
                  <input
                    required
                    value={submissionUrl}
                    onChange={(e) => setSubmissionUrl(e.target.value)}
                    placeholder="Ссылка на репозиторий / отчёт (GitHub, Google Drive)"
                    style={{ flex: 1, minWidth: '240px' }}
                  />
                  <button type="submit" className="btn primary">
                    Отправить на проверку
                  </button>
                </form>
              </>
            )}
          </div>
        )}

        <div style={{ marginTop: '0.75rem' }}>
          <button
            type="button"
            className="btn small secondary"
            onClick={() => setShowErrorForm((v) => !v)}
          >
            {showErrorForm ? 'Скрыть форму' : '⚠ Сообщить об ошибке в задании'}
          </button>
          {showErrorForm && (
            <form onSubmit={handleSendErrorReport} className="create-box" style={{ marginTop: '0.6rem' }}>
              <div className="form-stack">
                <textarea
                  required
                  minLength={5}
                  rows={2}
                  value={errorReportText}
                  onChange={(e) => setErrorReportText(e.target.value)}
                  placeholder="Опишите опечатку в условии, неверный дедлайн или битую ссылку..."
                />
                <button type="submit" className="btn small primary" style={{ alignSelf: 'flex-start' }}>
                  Отправить старосте
                </button>
              </div>
            </form>
          )}
        </div>
      </section>

      {isStarosta && task.student_tasks && (
        <section className="card">
          <h3>Верификация сдачи работ студентами группы («Зачтено»)</h3>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>№</th>
                  <th>Студент</th>
                  <th>Вар.</th>
                  <th>Статус</th>
                  <th>Ссылка на работу</th>
                  <th>Оценка / Комментарий</th>
                  <th>Действие</th>
                </tr>
              </thead>
              <tbody>
                {task.student_tasks.map((st) => (
                  <tr key={st.id}>
                    <td>{st.roster_number ?? '—'}</td>
                    <td>{st.student_full_name}</td>
                    <td>№{st.variant_number ?? '—'}</td>
                    <td>
                      <span className={`badge status-${st.status.toLowerCase()}`}>
                        {STATUS_LABELS[st.status] || st.status}
                      </span>
                    </td>
                    <td>
                      {st.submission_url ? (
                        <a href={st.submission_url} target="_blank" rel="noreferrer">
                          Открыть работу
                        </a>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                    <td>
                      <div className="inline-controls">
                        <input
                          type="number"
                          step="0.5"
                          min="0"
                          max={task.max_score || 10}
                          placeholder={st.score != null ? String(st.score) : 'Балл'}
                          value={scores[st.student_id] ?? ''}
                          onChange={(e) =>
                            setScores((prev) => ({ ...prev, [st.student_id]: e.target.value }))
                          }
                          style={{ width: '72px' }}
                        />
                        <input
                          placeholder={st.verification_comment || 'Комментарий'}
                          value={comments[st.student_id] ?? ''}
                          onChange={(e) =>
                            setComments((prev) => ({ ...prev, [st.student_id]: e.target.value }))
                          }
                        />
                      </div>
                    </td>
                    <td>
                      <div className="inline-controls">
                        <button
                          type="button"
                          className="btn small success"
                          onClick={() => handleVerify(st.student_id, 'VERIFIED')}
                        >
                          Зачтено
                        </button>
                        <button
                          type="button"
                          className="btn small danger"
                          onClick={() => handleVerify(st.student_id, 'REJECTED')}
                        >
                          Доработать
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
