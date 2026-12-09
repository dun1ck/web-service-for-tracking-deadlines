import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

const ASSESSMENT_LABELS = {
  EXAM: 'Экзамен',
  CREDIT: 'Зачёт',
  DIFF_CREDIT: 'Дифзачёт',
  COURSE_PROJECT: 'Курсовой проект',
  OTHER: 'Другое',
};

export default function SubjectsPage() {
  const { user } = useAuth();
  const isStarosta = user?.role === 'STAROSTA';

  const [subjects, setSubjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [name, setName] = useState('');
  const [shortName, setShortName] = useState('');
  const [semester, setSemester] = useState(5);
  const [teacher, setTeacher] = useState('');
  const [assessmentType, setAssessmentType] = useState('EXAM');

  const loadSubjects = useCallback(async () => {
    try {
      setLoading(true);
      const data = await api.getSubjects();
      setSubjects(data);
      setError('');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSubjects();
  }, [loadSubjects]);

  const handleCreate = async (e) => {
    e.preventDefault();
    setError('');
    try {
      await api.createSubject({
        name,
        short_name: shortName,
        semester: Number(semester),
        teacher_full_name: teacher || null,
        assessment_type: assessmentType,
      });
      setName('');
      setShortName('');
      setTeacher('');
      await loadSubjects();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <section className="card">
      <h2>Учебные дисциплины (Предметы)</h2>
      <p className="muted">Каталог предметов семестра с активными заданиями и контактами.</p>
      {error && <div className="alert error">{error}</div>}

      {isStarosta && (
        <form onSubmit={handleCreate} className="create-box">
          <h3>Добавить дисциплину</h3>
          <div className="grid-2">
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Название (например: Системное ПО)"
            />
            <input
              required
              value={shortName}
              onChange={(e) => setShortName(e.target.value)}
              placeholder="Кратко (СПО)"
            />
            <input
              value={teacher}
              onChange={(e) => setTeacher(e.target.value)}
              placeholder="ФИО преподавателя"
            />
            <div className="inline-controls">
              <input
                type="number"
                min="1"
                max="12"
                value={semester}
                onChange={(e) => setSemester(e.target.value)}
                style={{ width: '90px' }}
              />
              <select value={assessmentType} onChange={(e) => setAssessmentType(e.target.value)}>
                <option value="EXAM">Экзамен</option>
                <option value="CREDIT">Зачёт</option>
                <option value="DIFF_CREDIT">Дифзачёт</option>
                <option value="COURSE_PROJECT">Курсовой проект</option>
              </select>
              <button type="submit" className="btn primary">
                Создать
              </button>
            </div>
          </div>
        </form>
      )}

      {loading ? (
        <p className="muted">Загрузка дисциплин...</p>
      ) : subjects.length === 0 ? (
        <p className="muted">Дисциплины ещё не добавлены.</p>
      ) : (
        <div className="grid">
          {subjects.map((s) => (
            <div key={s.id} className="subject-card">
              <div className="ann-badges">
                <span className="pill">{s.short_name}</span>
                <span className="badge">Семестр {s.semester}</span>
                <span className="badge">{ASSESSMENT_LABELS[s.assessment_type] || s.assessment_type}</span>
              </div>
              <h4>{s.name}</h4>
              {s.teacher_full_name && <p className="muted">Преподаватель: {s.teacher_full_name}</p>}
              <div className="ann-footer">
                <span>Активных заданий: {s.active_tasks_count}</span>
                <Link to={`/tasks?subject=${s.id}`} className="btn-link">
                  Задания →
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
