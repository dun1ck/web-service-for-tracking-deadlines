import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';

const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];

const URGENCY_LABELS = {
  CRITICAL: 'Срочно',
  HIGH: 'Скоро',
  NORMAL: 'В запасе',
  LOW: 'Спокойно',
};

function formatDateISO(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export default function CalendarPage() {
  const [view, setView] = useState('month'); // month | list
  const [cursor, setCursor] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [calData, setCalData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const year = cursor.getFullYear();
  const month = cursor.getMonth();

  const loadCalendar = useCallback(async () => {
    try {
      setLoading(true);
      const start = new Date(year, month, 1);
      const end = new Date(year, month + 1, 0);
      const data = await api.getCalendar(formatDateISO(start), formatDateISO(end));
      setCalData(data);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [year, month]);

  useEffect(() => {
    loadCalendar();
  }, [loadCalendar]);

  const handleExportIcs = async () => {
    try {
      await api.downloadIcs();
    } catch (err) {
      setError(err.message);
    }
  };

  const daysByKey = {};
  (calData?.days || []).forEach((d) => {
    daysByKey[d.day] = d;
  });

  // Строим сетку месяца (Пн..Вс)
  const firstDay = new Date(year, month, 1);
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const startOffset = (firstDay.getDay() + 6) % 7; // Пн=0..Вс=6
  const cells = [];
  for (let i = 0; i < startOffset; i += 1) cells.push(null);
  for (let dayNum = 1; dayNum <= daysInMonth; dayNum += 1) {
    cells.push(new Date(year, month, dayNum));
  }

  const monthLabel = cursor.toLocaleDateString('ru-RU', { month: 'long', year: 'numeric' });

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h2>Календарь дедлайнов</h2>
          <p className="muted">
            Дни, на которые выпадает три и более заданий, подсвечиваются красным как перегруженные.
          </p>
        </div>
        <div className="inline-controls">
          <div className="tabs" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className={`tab-btn ${view === 'month' ? 'active' : ''}`}
              onClick={() => setView('month')}
            >
              Месяц
            </button>
            <button
              type="button"
              className={`tab-btn ${view === 'list' ? 'active' : ''}`}
              onClick={() => setView('list')}
            >
              Список
            </button>
          </div>
          <button type="button" className="btn secondary" onClick={handleExportIcs}>
            Экспорт .ics
          </button>
        </div>
      </div>

      <div className="section-head" style={{ marginBottom: '0.75rem' }}>
        <div className="inline-controls">
          <button
            type="button"
            className="btn small secondary"
            onClick={() => setCursor(new Date(year, month - 1, 1))}
          >
            ← Пред.
          </button>
          <strong style={{ textTransform: 'capitalize', minWidth: '150px', textAlign: 'center' }}>
            {monthLabel}
          </strong>
          <button
            type="button"
            className="btn small secondary"
            onClick={() => setCursor(new Date(year, month + 1, 1))}
          >
            След. →
          </button>
          <button
            type="button"
            className="btn small secondary"
            onClick={() => {
              const now = new Date();
              setCursor(new Date(now.getFullYear(), now.getMonth(), 1));
            }}
          >
            Сегодня
          </button>
        </div>
        {calData && (
          <span className={`badge ${calData.high_load_days_count > 0 ? 'urgent' : ''}`}>
            Перегруженных дней: {calData.high_load_days_count}
          </span>
        )}
      </div>

      {error && <div className="alert error">{error}</div>}

      {loading ? (
        <p className="muted">Загрузка календаря...</p>
      ) : view === 'month' ? (
        <div className="calendar-grid">
          {WEEKDAYS.map((w) => (
            <div key={w} className="calendar-weekday">
              {w}
            </div>
          ))}
          {cells.map((dt, idx) => {
            if (!dt) return <div key={`empty-${idx}`} className="calendar-cell empty" />;
            const key = formatDateISO(dt);
            const info = daysByKey[key];
            const isHigh = Boolean(info?.is_high_load);
            return (
              <div key={key} className={`calendar-cell ${isHigh ? 'high-load' : ''}`}>
                <div className="calendar-day-head">
                  <span className="calendar-day-num">{dt.getDate()}</span>
                  {isHigh && (
                    <span className="badge urgent" style={{ fontSize: '0.7rem' }}>
                      {info.load_count} задачи
                    </span>
                  )}
                </div>
                <div className="calendar-events">
                  {(info?.events || []).map((ev) => (
                    <Link
                      key={ev.task_id}
                      to={`/tasks/${ev.task_id}`}
                      className={`cal-event urgency-${ev.urgency_level.toLowerCase()}`}
                      title={`${ev.subject_short_name}: ${ev.title}`}
                    >
                      <strong>{ev.subject_short_name}</strong> · {ev.title}
                    </Link>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : (calData?.days || []).length === 0 ? (
        <p className="muted">В этом месяце дедлайнов нет.</p>
      ) : (
        <div className="list-stack">
          {calData.days.map((d) => (
            <div key={d.day} className={`announcement-card ${d.is_high_load ? 'important' : ''}`}>
              <div className="section-head" style={{ marginBottom: '0.5rem' }}>
                <strong>{new Date(d.day).toLocaleDateString('ru-RU')}</strong>
                <span className={`badge ${d.is_high_load ? 'urgent' : ''}`}>
                  Заданий в этот день: {d.load_count}
                  {d.is_high_load ? ' · Высокая нагрузка' : ''}
                </span>
              </div>
              <div className="list-stack">
                {d.events.map((ev) => (
                  <Link key={ev.task_id} to={`/tasks/${ev.task_id}`} className="task-row-card">
                    <div>
                      <span className="pill">{ev.subject_short_name}</span>{' '}
                      <strong>{ev.title}</strong>
                    </div>
                    <span className={`badge urgency-${ev.urgency_level.toLowerCase()}`}>
                      {URGENCY_LABELS[ev.urgency_level] || ev.urgency_level}
                    </span>
                  </Link>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
