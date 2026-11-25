import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

export default function AnnouncementsPage() {
  const { user } = useAuth();
  const isStarosta = user?.role === 'STAROSTA';

  const [items, setItems] = useState([]);
  const [subjects, setSubjects] = useState([]);
  const [subgroups, setSubgroups] = useState([]);
  const [showArchived, setShowArchived] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Форма создания объявления
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [subjectId, setSubjectId] = useState('');
  const [subgroupId, setSubgroupId] = useState('');
  const [isImportant, setIsImportant] = useState(false);
  const [isPinned, setIsPinned] = useState(false);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const [anns, subjs, group] = await Promise.all([
        api.getAnnouncements(showArchived),
        api.getSubjects(),
        api.getMyGroup(),
      ]);
      setItems(anns);
      setSubjects(subjs);
      setSubgroups(group.subgroups || []);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [showArchived]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setError('');
    try {
      await api.createAnnouncement({
        title,
        content,
        subject_id: subjectId || null,
        target_subgroup_id: subgroupId || null,
        is_important: isImportant,
        is_pinned: isPinned,
      });
      setTitle('');
      setContent('');
      setSubjectId('');
      setSubgroupId('');
      setIsImportant(false);
      setIsPinned(false);
      await loadData();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleTogglePin = async (ann) => {
    await api.updateAnnouncement(ann.id, { is_pinned: !ann.is_pinned });
    await loadData();
  };

  const handleToggleArchive = async (ann) => {
    await api.updateAnnouncement(ann.id, { is_archived: !ann.is_archived });
    await loadData();
  };

  const handleDelete = async (id) => {
    await api.deleteAnnouncement(id);
    await loadData();
  };

  const handleMarkRead = async (id) => {
    await api.markAnnouncementRead(id);
    await loadData();
  };

  return (
    <div className="dashboard-stack">
      <section className="card">
        <div className="section-head">
          <div>
            <h2>Объявления старосты</h2>
            <p className="muted">
              Организационные и предметные объявления с закреплением и контролем ознакомления.
            </p>
          </div>
          <div className="tabs">
            <button
              type="button"
              className={`tab-btn ${!showArchived ? 'active' : ''}`}
              onClick={() => setShowArchived(false)}
            >
              Актуальные
            </button>
            <button
              type="button"
              className={`tab-btn ${showArchived ? 'active' : ''}`}
              onClick={() => setShowArchived(true)}
            >
              Архив
            </button>
          </div>
        </div>

        {error && <div className="alert error">{error}</div>}

        {isStarosta && !showArchived && (
          <form onSubmit={handleCreate} className="create-box">
            <h3>Новое объявление</h3>
            <div className="form-stack">
              <input
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Заголовок (например: Перенос защиты лаб по СПО)"
              />
              <textarea
                required
                rows={3}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="Подробный текст объявления для группы..."
              />
              <div className="grid-2">
                <select value={subjectId} onChange={(e) => setSubjectId(e.target.value)}>
                  <option value="">Без привязки к предмету</option>
                  {subjects.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.short_name} — {s.name}
                    </option>
                  ))}
                </select>
                <select value={subgroupId} onChange={(e) => setSubgroupId(e.target.value)}>
                  <option value="">Для всей группы</option>
                  {subgroups.map((sg) => (
                    <option key={sg.id} value={sg.id}>
                      Подгруппа {sg.subgroup_number}
                    </option>
                  ))}
                </select>
              </div>
              <div className="inline-controls">
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={isImportant}
                    onChange={(e) => setIsImportant(e.target.checked)}
                  />
                  <span>Важное объявление</span>
                </label>
                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={isPinned}
                    onChange={(e) => setIsPinned(e.target.checked)}
                  />
                  <span>Закрепить на дашборде</span>
                </label>
                <button type="submit" className="btn primary">
                  Опубликовать
                </button>
              </div>
            </div>
          </form>
        )}

        {loading ? (
          <p className="muted">Загрузка объявлений...</p>
        ) : items.length === 0 ? (
          <p className="muted">Объявлений в этом разделе пока нет.</p>
        ) : (
          <div className="list-stack">
            {items.map((ann) => (
              <article
                key={ann.id}
                className={`announcement-card ${ann.is_important ? 'important' : ''}`}
              >
                <div className="ann-badges">
                  {ann.is_pinned && <span className="badge pin">📌 Закреплено</span>}
                  {ann.is_important && <span className="badge urgent">Важное</span>}
                  {ann.subject_short_name && <span className="pill">{ann.subject_short_name}</span>}
                  {ann.target_subgroup_number ? (
                    <span className="badge">Подгруппа {ann.target_subgroup_number}</span>
                  ) : (
                    <span className="badge">Вся группа</span>
                  )}
                </div>
                <h3>{ann.title}</h3>
                <p className="ann-body">{ann.content}</p>
                <div className="ann-footer">
                  <span className="muted">
                    {ann.author_name || 'Староста'} •{' '}
                    {new Date(ann.created_at).toLocaleString('ru-RU')} • Прочитали: {ann.read_count}
                  </span>
                  <div className="inline-controls">
                    {!ann.is_read ? (
                      <button
                        type="button"
                        className="btn small secondary"
                        onClick={() => handleMarkRead(ann.id)}
                      >
                        Ознакомлен
                      </button>
                    ) : (
                      <span className="badge status-verified">✓ Прочитано</span>
                    )}
                    {isStarosta && (
                      <>
                        <button
                          type="button"
                          className="btn small secondary"
                          onClick={() => handleTogglePin(ann)}
                        >
                          {ann.is_pinned ? 'Открепить' : 'Закрепить'}
                        </button>
                        <button
                          type="button"
                          className="btn small secondary"
                          onClick={() => handleToggleArchive(ann)}
                        >
                          {ann.is_archived ? 'Вернуть' : 'В архив'}
                        </button>
                        <button
                          type="button"
                          className="btn small danger"
                          onClick={() => handleDelete(ann.id)}
                        >
                          Удалить
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
