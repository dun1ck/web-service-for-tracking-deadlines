import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [captcha, setCaptcha] = useState(null);
  const [captchaAnswer, setCaptchaAnswer] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const loadCaptcha = async () => {
    try {
      const c = await api.getCaptcha();
      setCaptcha(c);
      setCaptchaAnswer('');
    } catch {
      // ignore
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const payload = { email, password };
      if (captcha) {
        payload.captcha_id = captcha.captcha_id;
        payload.captcha_answer = captchaAnswer;
      }
      await login(payload);
      navigate('/');
    } catch (err) {
      setError(err.message);
      if (err.detail?.captcha_required) {
        await loadCaptcha();
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="card auth-card">
      <h2>Вход в StudyPulse</h2>
      <p className="muted">Войдите в свой аккаунт, чтобы видеть расписание и задания.</p>
      {error && <div className="alert error">{error}</div>}
      <form onSubmit={handleSubmit} className="form-stack">
        <label>
          Электронная почта
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="student@bsu.by"
          />
        </label>
        <label>
          Пароль
          <input
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Введите пароль"
          />
        </label>
        {captcha && (
          <label>
            Проверка: <strong>{captcha.question}</strong>
            <input
              type="text"
              required
              value={captchaAnswer}
              onChange={(e) => setCaptchaAnswer(e.target.value)}
              placeholder="Введите ответ"
            />
          </label>
        )}
        <button type="submit" className="btn primary" disabled={submitting}>
          {submitting ? 'Вход...' : 'Войти'}
        </button>
      </form>
      <div className="auth-links">
        <Link to="/register">Создать группу (Староста) / Вступить по инвайту</Link>
      </div>
    </section>
  );
}

export function RegisterPage() {
  const { inviteCode } = useParams();
  const navigate = useNavigate();
  const [mode, setMode] = useState(inviteCode ? 'student' : 'starosta');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [pdnConsent, setPdnConsent] = useState(true);
  const [code, setCode] = useState(inviteCode || '');
  const [groupName, setGroupName] = useState('');
  const [faculty, setFaculty] = useState('ФКП');
  const [course, setCourse] = useState(3);
  const [academicYear, setAcademicYear] = useState('2026/2027');
  const [subgroupsCount, setSubgroupsCount] = useState(2);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setMessage('');
    try {
      if (mode === 'starosta') {
        const res = await api.registerStarosta({
          email,
          full_name: fullName,
          password,
          pdn_consent: pdnConsent,
          group_name: groupName,
          faculty,
          course: Number(course),
          academic_year: academicYear,
          subgroups_count: Number(subgroupsCount),
        });
        setMessage(
          `Группа «${res.group.name}» создана! Инвайт-код: ${res.group.invite_code}. Теперь войдите в систему.`,
        );
      } else {
        const res = await api.registerStudent({
          invite_code: code,
          email,
          full_name: fullName,
          password,
          pdn_consent: pdnConsent,
        });
        setMessage(res.message || 'Заявка отправлена! Дождитесь подтверждения старосты.');
      }
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <section className="card auth-card">
      <h2>Регистрация</h2>
      <div className="tabs">
        <button
          type="button"
          className={`tab-btn ${mode === 'starosta' ? 'active' : ''}`}
          onClick={() => setMode('starosta')}
        >
          Новая группа (Староста)
        </button>
        <button
          type="button"
          className={`tab-btn ${mode === 'student' ? 'active' : ''}`}
          onClick={() => setMode('student')}
        >
          По коду группы (Студент)
        </button>
      </div>

      {error && <div className="alert error">{error}</div>}
      {message && (
        <div className="alert success">
          {message}{' '}
          <button type="button" className="btn-link" onClick={() => navigate('/login')}>
            Перейти ко входу
          </button>
        </div>
      )}

      <form onSubmit={handleSubmit} className="form-stack">
        {mode === 'student' && (
          <label>
            Инвайт-код группы
            <input
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="GRP-XXXX-XXXX"
            />
          </label>
        )}
        <label>
          ФИО
          <input
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Иванов Иван Иванович"
          />
        </label>
        <label>
          Электронная почта
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="user@bsu.by"
          />
        </label>
        <label>
          Пароль
          <input
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Не менее 8 символов"
          />
          <span className="field-hint">Используйте буквы и цифры</span>
        </label>

        {mode === 'starosta' && (
          <div className="grid-2">
            <label>
              Название группы
              <input
                required
                value={groupName}
                onChange={(e) => setGroupName(e.target.value)}
                placeholder="ИСиТ-31"
              />
            </label>
            <label>
              Факультет
              <input value={faculty} onChange={(e) => setFaculty(e.target.value)} />
            </label>
            <label>
              Курс
              <input
                type="number"
                min="1"
                max="6"
                value={course}
                onChange={(e) => setCourse(e.target.value)}
              />
            </label>
            <label>
              Учебный год
              <input value={academicYear} onChange={(e) => setAcademicYear(e.target.value)} />
            </label>
            <label>
              Подгрупп
              <input
                type="number"
                min="1"
                max="4"
                value={subgroupsCount}
                onChange={(e) => setSubgroupsCount(e.target.value)}
              />
            </label>
          </div>
        )}

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={pdnConsent}
            onChange={(e) => setPdnConsent(e.target.checked)}
          />
          <span>Согласен на обработку персональных данных</span>
        </label>

        <button type="submit" className="btn primary">
          Зарегистрироваться
        </button>
      </form>
      <div className="auth-links">
        <Link to="/login">Уже есть аккаунт? Войти</Link>
      </div>
    </section>
  );
}
