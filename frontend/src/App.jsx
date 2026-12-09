import { Link, Navigate, NavLink, Route, Routes } from 'react-router-dom';
import NotificationBell from './components/NotificationBell';
import { AuthProvider, useAuth } from './context/AuthContext';
import AnnouncementsPage from './pages/AnnouncementsPage';
import { LoginPage, RegisterPage } from './pages/AuthPages';
import CalendarPage from './pages/CalendarPage';
import DashboardPage from './pages/DashboardPage';
import SubjectsPage from './pages/SubjectsPage';
import { TaskDetailPage, TasksListPage } from './pages/TasksPage';
import VerificationPage from './pages/VerificationPage';

function getInitials(fullName) {
  if (!fullName) return '?';
  const parts = fullName.trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('');
}

function ProfilePage() {
  const { user, logout } = useAuth();
  if (!user) return null;
  const statusLabel =
    user.membership_status === 'ACTIVE'
      ? 'Активный участник'
      : user.membership_status === 'PENDING'
        ? 'Ожидает подтверждения'
        : 'В архиве';

  return (
    <section className="card">
      <div className="section-head">
        <div>
          <h2>Профиль</h2>
          <p className="muted">Личные данные и параметры участия в учебной группе.</p>
        </div>
      </div>
      <div className="list-stack">
        <div>
          <strong>ФИО:</strong> {user.full_name}
        </div>
        <div>
          <strong>Электронная почта:</strong> {user.email}
        </div>
        <div>
          <strong>Роль:</strong> {user.role === 'STAROSTA' ? 'Староста группы' : 'Студент'}
        </div>
        <div>
          <strong>Статус:</strong> {statusLabel}
        </div>
        {user.roster_number && (
          <div>
            <strong>Номер по списку:</strong> №{user.roster_number}
          </div>
        )}
      </div>
      <div style={{ marginTop: '1.5rem' }}>
        <button type="button" className="btn danger" onClick={logout}>
          Выйти из аккаунта
        </button>
      </div>
    </section>
  );
}

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <section className="card">Загрузка...</section>;
  if (!user) return <Navigate to="/login" replace />;
  if (user.membership_status !== 'ACTIVE') {
    return (
      <section className="card">
        <h2>Ожидание подтверждения</h2>
        <p className="muted">
          Ваша заявка на вступление в группу отправлена. Как только староста подтвердит её,
          откроется доступ к заданиям и объявлениям.
        </p>
      </section>
    );
  }
  return children;
}

function AppShell() {
  const { user, logout } = useAuth();
  const isActive = Boolean(user && user.membership_status === 'ACTIVE');

  if (!isActive) {
    return (
      <div className="app-layout guest-layout">
        <header className="guest-header">
          <Link to="/login" className="brand" style={{ padding: 0 }}>
            <span className="logo-mark" />
            <div className="brand-text">
              <strong>StudyPulse</strong>
              <span className="subtitle">Учебная группа</span>
            </div>
          </Link>
          <div className="inline-controls">
            {user ? (
              <button type="button" className="btn small secondary" onClick={logout}>
                Выход
              </button>
            ) : (
              <>
                <NavLink to="/login" className="btn small secondary">
                  Войти
                </NavLink>
                <NavLink to="/register" className="btn small primary">
                  Регистрация
                </NavLink>
              </>
            )}
          </div>
        </header>
        <main className="main-content">
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/register/:inviteCode" element={<RegisterPage />} />
            <Route path="*" element={<ProtectedRoute><DashboardPage /></ProtectedRoute>} />
          </Routes>
        </main>
      </div>
    );
  }

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div>
          <Link to="/" className="brand">
            <span className="logo-mark" />
            <div className="brand-text">
              <strong>StudyPulse</strong>
              <span className="subtitle">Учебная группа</span>
            </div>
          </Link>

          <nav className="side-nav" aria-label="Навигация">
            <NavLink to="/" end>
              Обзор
            </NavLink>
            <NavLink to="/calendar">Календарь</NavLink>
            <NavLink to="/subjects">Предметы</NavLink>
            <NavLink to="/tasks">Задания</NavLink>
            <NavLink to="/announcements">Объявления</NavLink>
            {user.role === 'STAROSTA' && <NavLink to="/analytics">Старостат</NavLink>}
            <NavLink to="/profile">Профиль</NavLink>
          </nav>
        </div>

        <div className="sidebar-footer">
          <div className="user-card">
            <span className="avatar-circle">{getInitials(user.full_name)}</span>
            <div className="user-meta">
              <span className="user-name">{user.full_name}</span>
              <span className="user-role">
                {user.role === 'STAROSTA' ? 'Староста' : 'Студент'}
              </span>
            </div>
          </div>
          <button type="button" className="btn small secondary" onClick={logout}>
            Выйти
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <NotificationBell />
        </header>

        <main className="main-content">
          <Routes>
            <Route path="/login" element={<Navigate to="/" replace />} />
            <Route path="/register" element={<Navigate to="/" replace />} />
            <Route path="/register/:inviteCode" element={<Navigate to="/" replace />} />
            <Route path="/" element={<DashboardPage />} />
            <Route path="/calendar" element={<CalendarPage />} />
            <Route path="/subjects" element={<SubjectsPage />} />
            <Route path="/tasks" element={<TasksListPage />} />
            <Route path="/tasks/:id" element={<TaskDetailPage />} />
            <Route path="/announcements" element={<AnnouncementsPage />} />
            <Route path="/analytics" element={<VerificationPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}
