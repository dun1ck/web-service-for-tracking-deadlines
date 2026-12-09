import { Navigate, NavLink, Route, Routes } from 'react-router-dom';
import NotificationBell from './components/NotificationBell';
import { AuthProvider, useAuth } from './context/AuthContext';
import AnnouncementsPage from './pages/AnnouncementsPage';
import { LoginPage, RegisterPage } from './pages/AuthPages';
import CalendarPage from './pages/CalendarPage';
import DashboardPage from './pages/DashboardPage';
import SubjectsPage from './pages/SubjectsPage';
import { TaskDetailPage, TasksListPage } from './pages/TasksPage';
import VerificationPage from './pages/VerificationPage';

function ProfilePage() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <section className="card">
      <h2>Личный кабинет</h2>
      <div className="list-stack">
        <div>
          <strong>ФИО:</strong> {user.full_name}
        </div>
        <div>
          <strong>E-mail:</strong> {user.email}
        </div>
        <div>
          <strong>Роль:</strong> {user.role === 'STAROSTA' ? 'Староста группы' : 'Студент'}
        </div>
        <div>
          <strong>Статус участия:</strong> {user.membership_status}
        </div>
        {user.roster_number && (
          <div>
            <strong>Номер в списке группы:</strong> №{user.roster_number}
          </div>
        )}
        <div>
          <strong>Согласие на обработку ПДн (Закон РБ № 99-З):</strong>{' '}
          {user.pdn_consent_given ? 'Предоставлено' : 'Нет'}
        </div>
      </div>
      <div style={{ marginTop: '1.2rem' }}>
        <button type="button" className="btn danger" onClick={logout}>
          Выйти из аккаунта
        </button>
      </div>
    </section>
  );
}

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <section className="card">Проверка авторизации...</section>;
  if (!user) return <Navigate to="/login" replace />;
  if (user.membership_status !== 'ACTIVE') {
    return (
      <section className="card">
        <h2>Ожидание подтверждения старосты</h2>
        <p className="muted">
          Ваша заявка в учебную группу находится на рассмотрении (статус: {user.membership_status}).
          Как только староста подтвердит заявку, откроется доступ к заданиям и объявлениям.
        </p>
      </section>
    );
  }
  return children;
}

function AppShell() {
  const { user, logout } = useAuth();

  return (
    <div className="app-layout">
      <header className="top-header">
        <div className="brand">
          <span className="logo-dot" />
          <strong>Study Pulse</strong>
          <span className="subtitle">Учебная группа</span>
        </div>

        {user && user.membership_status === 'ACTIVE' && (
          <nav className="main-nav" aria-label="Основная навигация (1 клик от Дашборда)">
            <NavLink to="/" end>
              Дашборд
            </NavLink>
            <NavLink to="/calendar">Календарь N(d)</NavLink>
            <NavLink to="/subjects">Предметы</NavLink>
            <NavLink to="/tasks">Все задания</NavLink>
            <NavLink to="/announcements">Объявления</NavLink>
            {user.role === 'STAROSTA' && <NavLink to="/analytics">Старостат</NavLink>}
            <NavLink to="/profile">Профиль</NavLink>
          </nav>
        )}

        <div className="header-actions">
          <NotificationBell />
          {user ? (
            <div className="user-pill">
              <span className="user-name">{user.full_name}</span>
              <button type="button" className="btn small secondary" onClick={logout}>
                Выход
              </button>
            </div>
          ) : (
            <NavLink to="/login" className="btn small primary">
              Войти
            </NavLink>
          )}
        </div>
      </header>

      <main className="main-content">
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/register/:inviteCode" element={<RegisterPage />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <DashboardPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/calendar"
            element={
              <ProtectedRoute>
                <CalendarPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/subjects"
            element={
              <ProtectedRoute>
                <SubjectsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/tasks"
            element={
              <ProtectedRoute>
                <TasksListPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/tasks/:id"
            element={
              <ProtectedRoute>
                <TaskDetailPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/announcements"
            element={
              <ProtectedRoute>
                <AnnouncementsPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/analytics"
            element={
              <ProtectedRoute>
                <VerificationPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/profile"
            element={
              <ProtectedRoute>
                <ProfilePage />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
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
