import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';

export default function NotificationBell() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [feed, setFeed] = useState({ unread_count: 0, items: [] });
  const containerRef = useRef(null);

  const loadFeed = useCallback(async () => {
    if (!user || user.membership_status !== 'ACTIVE') return;
    try {
      const data = await api.getNotifications(15);
      setFeed(data);
    } catch {
      // ignore transient errors
    }
  }, [user]);

  useEffect(() => {
    loadFeed();
    const timer = setInterval(loadFeed, 30000);
    return () => clearInterval(timer);
  }, [loadFeed]);

  useEffect(() => {
    const handleOutside = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  if (!user || user.membership_status !== 'ACTIVE') return null;

  const handleOpenItem = async (notif) => {
    if (!notif.is_read) {
      try {
        await api.markNotificationRead(notif.id);
        await loadFeed();
      } catch {
        // ignore
      }
    }
    setOpen(false);
    if (notif.related_task_id) {
      navigate(`/tasks/${notif.related_task_id}`);
    } else if (notif.related_announcement_id) {
      navigate('/announcements');
    }
  };

  const handleReadAll = async () => {
    try {
      await api.markAllNotificationsRead();
      await loadFeed();
    } catch {
      // ignore
    }
  };

  return (
    <div className="bell-wrapper" ref={containerRef}>
      <button
        type="button"
        className="bell-btn"
        onClick={() => {
          setOpen((v) => !v);
          loadFeed();
        }}
        title="Уведомления"
        aria-label="Уведомления"
      >
        <span className="bell-icon">🔔</span>
        <span>Уведомления</span>
        {feed.unread_count > 0 && <span className="bell-badge">{feed.unread_count}</span>}
      </button>

      {open && (
        <div className="bell-dropdown">
          <div className="bell-header">
            <strong>Уведомления ({feed.unread_count})</strong>
            {feed.unread_count > 0 && (
              <button type="button" className="btn-link" onClick={handleReadAll}>
                Прочитать все
              </button>
            )}
          </div>
          {feed.items.length === 0 ? (
            <div className="bell-empty">Новых уведомлений пока нет</div>
          ) : (
            <ul className="bell-list">
              {feed.items.map((n) => (
                <li
                  key={n.id}
                  className={`bell-item ${n.is_read ? 'read' : 'unread'}`}
                  onClick={() => handleOpenItem(n)}
                >
                  <div className="bell-item-title">{n.title}</div>
                  <div className="bell-item-body">{n.body}</div>
                  <div className="bell-item-time">
                    {new Date(n.created_at).toLocaleString('ru-RU')}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
