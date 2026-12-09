import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

const STATUS_LABELS = {
  NOT_STARTED: 'Не начато',
  IN_PROGRESS: 'В работе',
  SUBMITTED: 'На проверке',
  VERIFIED: 'Зачтено',
  REJECTED: 'На доработку',
  EXPIRED: 'Просрочено',
};

const SOURCE_LABELS = {
  PERSONAL: 'Персональный срок',
  SUBGROUP: 'Подгруппа',
  COMMON: 'Общий срок',
};

const URGENCY_LABELS = {
  CRITICAL: 'Срочно',
  HIGH: 'Скоро',
  NORMAL: 'В запасе',
  LOW: 'Спокойно',
};

export default function DashboardPage() {
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const loadDashboard = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getDashboard();
      setData(res);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const handleMarkAnnouncementRead = async (id) => {
    try {
      await api.markAnnouncementRead(id);
      await loadDashboard();
    } catch {
      // ignore
    }
  };

  if (loading) return <section className="card">Загрузка Главного дашборда...</section>;
  if (error) return <section className="card alert error">{error}</section>;
  if (!data) return null;

  const { stats, upcoming_tasks: upcomingTasks, pinned_announcements: pinnedAnnouncements } = data;
  const progressRatio =
    stats.total_tasks_count > 0
      ? Math.round((stats.verified_count / stats.total_tasks_count) * 100)
      : 0;

  return (
    <div className="dashboard-stack">
      <section className="card">
        <div className="section-head">
          <div>
            <h2>Обзор дедлайнов</h2>
            <p className="muted">Ближайшие сроки сдачи, прогресс и важные сообщения группы.</p>
          </div>
          <div className="quick-actions">
            <Link to="/tasks" className="btn secondary">
              Все задания
            </Link>
            <Link to="/announcements" className="btn secondary">
              Объявления
            </Link>
            {user?.role === 'STAROSTA' && (
              <Link to="/analytics" className="btn primary">
                Старостат ({stats.pending_verification_count})
              </Link>
            )}
          </div>
        </div>

        <div className="grid">
          <div className="stat-box urgent">
            <div className="stat-label">Горящие дедлайны (&lt; 24 ч)</div>
            <div className="stat-value">{stats.urgent_count}</div>
          </div>
          <div className="stat-box warning">
            <div className="stat-label">Ближайшие 7 дней</div>
            <div className="stat-value">{stats.upcoming_7d_count}</div>
          </div>
          <div className="stat-box success">
            <div className="stat-label">Зачтено старостой</div>
            <div className="stat-value">
              {stats.verified_count} / {stats.total_tasks_count}
            </div>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${progressRatio}%` }} />
            </div>
          </div>
          {user?.role === 'STAROSTA' ? (
            <Link to="/analytics" className="stat-box info clickable-card">
              <div className="stat-label">Работ на проверке</div>
              <div className="stat-value">{stats.pending_verification_count}</div>
              <div className="stat-sub">Заявок в группу: {stats.pending_members_count}</div>
            </Link>
          ) : (
            <div className="stat-box info">
              <div className="stat-label">Ожидают проверки</div>
              <div className="stat-value">{stats.submitted_pending_count}</div>
              <div className="stat-sub">Просрочено: {stats.overdue_count}</div>
            </div>
          )}
        </div>
      </section>

      <div className="dashboard-cols">
        <section className="card">
          <div className="section-head">
            <h3>Ближайшие задания и дедлайны</h3>
            <Link to="/tasks" className="btn-link">
              Смотреть все →
            </Link>
          </div>
          {upcomingTasks.length === 0 ? (
            <p className="muted">Активных заданий пока нет.</p>
          ) : (
            <div className="list-stack">
              {upcomingTasks.map((task) => {
                const dl = task.effective_deadline || task.common_deadline;
                const st = task.my_task;
                return (
                  <Link key={task.id} to={`/tasks/${task.id}`} className="task-row-card">
                    <div className="task-row-main">
                      <div className="task-row-title">
                        <span className="pill">{task.subject_short_name || 'Предмет'}</span>
                        <strong>{task.title}</strong>
                      </div>
                      <div className="task-row-meta">
                        <span>Срок: {new Date(dl).toLocaleString('ru-RU')}</span>
                        {st && (
                          <>
                            <span>• {SOURCE_LABELS[st.deadline_source] || st.deadline_source}</span>
                            <span>• Вариант №{st.variant_number ?? '—'}</span>
                          </>
                        )}
                      </div>
                    </div>
                    <div className="task-row-badges">
                      {task.urgency_level && (
                        <span className={`badge urgency-${task.urgency_level.toLowerCase()}`}>
                          {URGENCY_LABELS[task.urgency_level] || task.urgency_level}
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

        <section className="card">
          <div className="section-head">
            <h3>Закреплённые объявления старосты</h3>
            <Link to="/announcements" className="btn-link">
              Все объявления →
            </Link>
          </div>
          {pinnedAnnouncements.length === 0 ? (
            <p className="muted">Закреплённых объявлений нет.</p>
          ) : (
            <div className="list-stack">
              {pinnedAnnouncements.map((ann) => (
                <article
                  key={ann.id}
                  className={`announcement-card ${ann.is_important ? 'important' : ''}`}
                >
                  <div className="ann-badges">
                    {ann.is_pinned && <span className="badge pin">📌 Закреплено</span>}
                    {ann.is_important && <span className="badge urgent">Важное</span>}
                    {ann.subject_short_name && <span className="pill">{ann.subject_short_name}</span>}
                    {ann.target_subgroup_number && (
                      <span className="badge">Подгруппа {ann.target_subgroup_number}</span>
                    )}
                  </div>
                  <h4>{ann.title}</h4>
                  <p className="ann-body">{ann.content}</p>
                  <div className="ann-footer">
                    <span className="muted">
                      {ann.author_name} • {new Date(ann.created_at).toLocaleDateString('ru-RU')}
                    </span>
                    {!ann.is_read ? (
                      <button
                        type="button"
                        className="btn small secondary"
                        onClick={() => handleMarkAnnouncementRead(ann.id)}
                      >
                        Ознакомлен
                      </button>
                    ) : (
                      <span className="badge status-verified">✓ Прочитано</span>
                    )}
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
